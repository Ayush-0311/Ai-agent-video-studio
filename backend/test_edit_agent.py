"""Edit planner transactions, source-time mapping, and actual rendered pixels."""
import json
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
import main
import studio


class EditAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='smartedit-agent-')
        cls.root=Path(cls.temp.name);cls.old_data=studio.DATA;studio.DATA=cls.root
        cls.client=TestClient(main.app)
        source=cls.root/'source.mp4'
        studio.run([main.FFMPEG_PATH,'-y','-v','error','-f','lavfi','-i','color=c=gray:size=160x90:rate=30','-t','4','-c:v','libx264','-pix_fmt','yuv420p',str(source)])
        with source.open('rb') as file:
            cls.media=cls.client.post('/api/studio/assets',files={'file':('source.mp4',file)}).json()

    @classmethod
    def tearDownClass(cls):
        studio.DATA=cls.old_data;cls.temp.cleanup()

    def project(self):
        return studio.Project(narration=False,captions=False,resolution='720p',scenes=[studio.Scene(asset_id=self.media['id'],media_kind='video',end=4)])

    def edit(self,command,project=None,**kwargs):
        return self.client.post('/api/studio/edit',json={'project':(project or self.project()).model_dump(),'command':command,**kwargs})

    def test_hinglish_compound_and_quoted_caption_are_offline(self):
        with patch.object(studio,'chat',side_effect=AssertionError('Local edit contacted AI')):
            response=self.edit('Reel banao, volume 50%, thoda bright karo, caption "Hello, World and नमस्ते" lagao')
        self.assertEqual(response.status_code,200,response.text)
        p=response.json()['project'];s=p['scenes'][0]
        self.assertEqual(p['aspect_ratio'],'9:16');self.assertEqual(s['volume'],.5)
        self.assertEqual(s['brightness'],.04);self.assertEqual(s['fit'],'cover')
        self.assertEqual(s['text'],'Hello, World and नमस्ते');self.assertTrue(p['captions'])

    def test_timed_commands(self):
        with patch.object(studio,'chat',side_effect=AssertionError('Unexpected planner call')):
            r=self.edit('yaha se 2 sec ke liye volume kam karo',playhead=1)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual([s['volume'] for s in r.json()['project']['scenes']],[1,.5,1])
            for cmd in ['1 se 3 sec tak mute karo','mute 00:01 to 00:03','1s-3s mute']:
                r=self.edit(cmd)
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual([s['mute'] for s in r.json()['project']['scenes']],[False,True,False])
            r=self.edit('0 to 1 sec slow motion aur 2 se 3 sec tak caption "Go, Now" lagao')
            self.assertEqual(r.status_code,200,r.text)
            scenes=r.json()['project']['scenes']
            self.assertEqual(scenes[0]['speed'],.5)
            self.assertEqual((scenes[2]['start'],scenes[2]['end'],scenes[2]['text']),(2,3,'Go, Now'))
            for cmd in ['1 to 9 mute','3 to 1 mute','1 to 3 mute and 2 to 4 brighten','1 to 2 portrait','1 to 2 mute and replace face']:
                self.assertGreaterEqual(self.edit(cmd).status_code,400)
            p=self.project()
            p.scenes[0].speed=2
            p.scenes.append(studio.Scene(asset_id=self.media['id'],media_kind='video',start=1,end=4))
            r=self.edit('1 se 3 seconds tak volume 25% aur brighten',p)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual([(s['start'],s['end'],s['volume']) for s in r.json()['project']['scenes']],[(0,2,1),(2,4,.25),(1,2,.25),(2,4,1)])

    def test_speed_aware_keep_range_spans_clips(self):
        p=self.project();p.scenes[0].speed=2
        p.scenes.append(studio.Scene(asset_id=self.media['id'],media_kind='video',start=1,end=4))
        response=self.edit('Keep 1 to 3 seconds',p)
        self.assertEqual(response.status_code,200,response.text)
        a,b=response.json()['project']['scenes']
        self.assertEqual((a['start'],a['end'],a['speed']),(2,4,2))
        self.assertEqual((b['start'],b['end']),(1,2))

    def test_fade_commands_are_local_and_validate(self):
        with patch.object(studio,'chat',side_effect=AssertionError('Local fade contacted model')):
            for command,expected in [('Fade through black','fade_black'),('Fade white','fade_white'),('Remove transitions','cut')]:
                response=self.edit(command)
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.json()['project']['transition'],expected)

    def test_remove_middle_and_unique_split_ids(self):
        response=self.edit('Remove 1 to 3 seconds')
        a,b=response.json()['project']['scenes']
        self.assertEqual((a['start'],a['end'],b['start'],b['end']),(0,1,3,4))
        self.assertNotEqual(a['id'],b['id'])

    def test_selected_scope_and_explicit_clip(self):
        p=self.project();p.scenes.append(studio.Scene(asset_id=self.media['id'],media_kind='video',end=3))
        response=self.edit('Mute',p,scope='selected',selected_id=p.scenes[1].id)
        a,b=response.json()['project']['scenes'];self.assertFalse(a['mute']);self.assertTrue(b['mute'])
        response=self.edit('Clip 2 ko 1.5x speed do',p)
        self.assertEqual(response.json()['project']['scenes'][1]['speed'],1.5)
        self.assertEqual(self.edit('mute',p,scope='selected').status_code,422)

    def test_late_invalid_operation_does_not_write_project(self):
        p=self.project();self.client.put('/api/studio/projects/'+p.id,json=p.model_dump())
        saved=studio.path_for('projects',p.id).read_bytes()
        response=self.edit('Mute, keep 0 to 90 seconds',p)
        self.assertEqual(response.status_code,422)
        self.assertEqual(studio.path_for('projects',p.id).read_bytes(),saved)
        self.assertFalse(p.scenes[0].mute)

    def test_unsupported_part_blocks_whole_request(self):
        response=self.edit('Mute and replace background with a beach')
        self.assertEqual(response.json()['status'],'unsupported')
        self.assertNotIn('project',response.json())

    def test_model_plan_validated_and_reports_actual_changes(self):
        plan={'status':'ready','message':'Everything is perfect','operations':[{'op':'clip','target':[1],'changes':{'contrast':1.06,'sharpness':.2}}]}
        with patch.object(studio,'chat',return_value=plan) as chat:
            response=self.edit('Gently improve definition while keeping a realistic look')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['project']['scenes'][0]['contrast'],1.06)
        self.assertNotIn('perfect',response.json()['message'])
        self.assertEqual(chat.call_args.kwargs['timeout'],90)

    def test_model_cannot_inject_commands_assets_or_invalid_values(self):
        for changes in ({'ffmpeg':'delete everything'},{'asset_id':'a'*32},{'volume':8},{'brightness':float('inf')},{'mute':'yes'}):
            with self.subTest(changes=changes),patch.object(studio,'chat',return_value={'operations':[{'op':'clip','changes':changes}]}):
                self.assertEqual(self.edit('An unusual detailed request').status_code,422)

    def test_clarification_and_offline_model_leave_timeline_untouched(self):
        with patch.object(studio,'chat',return_value={'status':'clarify','message':'Which clip should move?','operations':[]}):
            response=self.edit('Move that one over there')
        self.assertEqual(response.json()['status'],'clarify');self.assertNotIn('project',response.json())
        with patch.object(studio,'chat',side_effect=ConnectionError('offline')):
            response=self.edit('Please reorganize the second half intelligently')
        self.assertEqual(response.status_code,422);self.assertIn('Connect',response.json()['detail'])

    def test_empty_captions_not_falsely_reported_as_transcription(self):
        self.assertEqual(self.edit('Show captions').status_code,422)
        self.assertEqual(self.edit('Add Hindi subtitles').json()['status'],'unsupported')

    def test_natural_preset_black_white_and_numeric_limits(self):
        response=self.edit('Video ko natural aur clean banao')
        self.assertTrue(response.json()['project']['denoise'])
        self.assertEqual(response.json()['project']['scenes'][0]['sharpness'],.2)
        self.assertEqual(self.edit('Black and white').json()['project']['color'],'noir')
        self.assertEqual(self.edit('Speed 8').status_code,422)
        self.assertEqual(self.edit('Clip 9 mute').status_code,422)

    def test_custom_timed_planner(self):
        command='1 se 3 sec tak dreamy look chahiye, details soft rakhna'
        with patch.object(studio,'chat',return_value={'operations':[{'op':'range','start':1,'end':3,'changes':{'contrast':.9,'brightness':.03}}]}) as chat:
            r=self.edit(command)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual([s['contrast'] for s in r.json()['project']['scenes']],[1,.9,1])
            context=json.loads(chat.call_args.args[1])
            self.assertEqual(context['clips'][0]['timeline_end'],4)
            self.assertNotIn('asset_id',context['clips'][0])
        for op in [{'op':'clip','changes':{'contrast':.9}},
                   {'op':'range','start':0,'end':3,'changes':{'contrast':.9}},
                   {'op':'range','start':1,'end':3,'changes':{'asset_id':'test'}}]:
            with patch.object(studio,'chat',return_value={'operations':[op]}):
                self.assertEqual(self.edit(command).status_code,422)

    def test_relative_prompt(self):
        r=self.edit('Pehle 1 second black and white rakho aur title "First 4 seconds" lagao, 1 se 3 sec tak rang thode gehre karo, aakhri 1 second fade to black')
        self.assertEqual(r.status_code,200,r.text)
        a,b,c=r.json()['project']['scenes']
        self.assertEqual((a['saturation'],a['overlay_text'],b['contrast'],c['fade_out']),(0,'First 4 seconds',1.06,True))

    def test_visual_plan_validation(self):
        import visual_edits
        from PIL import Image, ImageDraw
        im=Image.new('RGB',(256,144),'black')
        with self.assertRaises(ValueError):
            visual_edits.locate(im,'gold',None)
        ImageDraw.Draw(im).ellipse((60,40,90,70),fill='#ffbb00')
        point=visual_edits.locate(im,'gold',None)
        visual_edits.replace(im,point,'planet')
        self.assertGreater(im.getpixel((75,55))[2],100)
        with patch.object(studio,'chat',return_value={'operations':[{'op':'range','start':0,'end':2,'changes':{'replace':['bad','ball']}}]}):
            self.assertEqual(self.edit('Give the intro a different object').status_code,422)
        with patch.object(studio,'queue',return_value={'id':'job'}) as queue:
            r=self.edit('0 to 2 seconds replace gold star with planet, 2 to 4 seconds generate footage of 3D Saturn')
            self.assertEqual(r.json(),{'status':'queued','job_id':'job'})
            queue.assert_called_once()
            self.assertEqual(self.edit('0 se 2 sec tak golden star ki jagah planet lagao, 2 se 4 sec tak 3D Saturn ka shot lagao').json()['status'],'queued')
        with patch.object(studio,'chat',return_value={'operations':[{'op':'range','start':1,'end':3,'changes':{'footage':'sunrise'}}]}),patch.object(studio,'queue',return_value={'id':'job'}):
            self.assertEqual(self.edit('Choose a cutaway for the sunrise line').json()['status'],'queued')

    def test_named_object_without_time_or_colour(self):
        import vision_editor
        self.assertEqual(vision_editor.parse('Add a 3D Saturn shot when the star appears'),('star','','3d saturn'))
        self.assertEqual(vision_editor.parse('Replace the backpack with a suitcase'),('backpack','suitcase',''))
        self.assertEqual(vision_editor.parse('star ki jagah planet lagao aur 3D Saturn ka shot lagao'),('star','planet','3d saturn'))
        with patch.object(studio,'queue',return_value={'id':'vision'}) as q, patch.object(studio,'chat') as model:
            result=self.edit('Replace the star with a planet and add a 3D Saturn cutaway')
            self.assertEqual(result.json()['job_id'],'vision')
            model.assert_not_called()
            with patch.object(vision_editor,'execute',return_value={}) as run:
                q.call_args.args[2]('test',self.project())
                self.assertEqual(run.call_args.args[3:6],('star','planet','3d saturn'))
        with patch.object(studio,'chat',return_value={'operations':[{'op':'vision','changes':{'subject':'mug','replacement':'vase'}}]}),patch.object(studio,'queue',return_value={'id':'vision'}):
            self.assertEqual(self.edit('Swap out the cup for a vase').json()['job_id'],'vision')

    def test_custom_replacement_generation_and_reuse(self):
        from visual_edits import generated_sprite
        from object_compositor import sprite, Compositor
        from PIL import Image,ImageDraw
        def generate(prompt,style,aspect,path):
            art=Image.new('RGB',(128,128),'blue')
            ImageDraw.Draw(art).ellipse((22,16,106,110),fill='green')
            art.save(path)
        with patch.object(studio,'image_asset',side_effect=generate) as service:
            a=sprite(studio,'green planter',self.root,generated_sprite)
            b=sprite(studio,'green planter',self.root,generated_sprite)
            self.assertEqual(a.size,b.size)
            service.assert_called_once()
            self.assertEqual(a.getpixel((a.width//2,a.height//2))[3],255)
            renderer=Compositor(a)
            for x in (100,104,110):
                img=Image.new('RGB',(200,180),'gray')
                ImageDraw.Draw(img).rectangle((x-30,55,x+30,125),fill='red')
                result=renderer.render(img,(x/200,.5,.30,.39))
                self.assertGreater(result.getpixel((x,90))[1],result.getpixel((x,90))[0])
                self.assertEqual(result.getpixel((0,0)),(128,128,128))

    def test_vision_outlier(self):
        import vision_editor
        anchors={1:(.02,(.1,.2,.3,.4)),16:(.06,(.6,.3,.1,.1)),31:(.05,(.62,.33,.1,.12))}
        self.assertEqual(set(vision_editor.consistent(anchors)),{16,31})

    def test_real_export_brightness_changes_pixels(self):
        means=[]
        for brightness in (0,.1):
            p=self.project();p.scenes[0].end=.5;p.scenes[0].brightness=brightness;p.scenes[0].sharpness=.2
            jid=uuid.uuid4().hex
            studio.JOBS[jid]={'id':jid,'kind':'render','project_id':p.id,'status':'running','progress':0,'events':[]}
            studio.worker(jid,studio.render,p)
            self.assertEqual(studio.JOBS[jid]['status'],'completed',studio.JOBS[jid].get('error'))
            output=studio.DATA/'renders'/jid/'final.mp4'
            pixels=studio.run([main.FFMPEG_PATH,'-v','error','-i',str(output),'-frames:v','1','-vf','scale=16:16','-f','rawvideo','-pix_fmt','gray','pipe:1'])
            means.append(sum(pixels)/len(pixels))
        self.assertGreater(means[1]-means[0],15)


if __name__=='__main__':
    unittest.main()
