import unittest
from unittest.mock import patch,Mock
import numpy as np
from PIL import Image
import main,studio,cartoon,dub_media,vision_editor,local_gpu,object_compositor,explainer_research,dubbing

class Upgrades(unittest.TestCase):
    def test_mouth_selection(self):
        t=dub_media.SpeakerTracker()
        frame=np.zeros((64,128),np.uint8)
        faces=np.array([[0,0,64,64],[64,0,64,64]])
        self.assertIsNone(t.choose(frame,faces))
        frame[41:55,83:109]=150
        self.assertEqual(t.choose(frame,faces[::-1])[0],64)
        self.assertIsNone(t.choose(frame,[]))
        self.assertIsNone(t.choose(frame,faces))
        frame[41:55,19:45]=180
        self.assertEqual(t.choose(frame,faces)[0],0)

    def test_identity(self):
        a,b=(cartoon.describe(v) for v in ('wave | teal alien visor jetpack forest star night','run | teal alien visor jetpack snow none day'))
        for k in ['wide','tall','scarf','coat','body','antenna','visor','jetpack']:
            self.assertEqual(a[k],b[k])
        self.assertTrue(a['visor'] and a['antenna'] and a['jetpack'])

    def test_hindi(self):
        self.assertEqual(studio.spoken_text('AI और GPU 20%','hi'),'ए आई और जी पी यू 20 प्रतिशत')
        self.assertEqual(studio.spoken_text('TRAIN 20%','en'),'TRAIN 20%')

    def test_long_scan(self):
        project=studio.Project(scenes=[studio.Scene(media_kind='video',asset_id='a'*32,start=3,end=80)])
        with patch.object(studio,'asset',return_value=({'duration':80},'file')),patch.object(studio,'event'),patch.object(studio,'checkpoint'),patch.object(vision_editor,'scan',return_value=([],[])) as scan:
            with self.assertRaisesRegex(ValueError,'No reliable match'):
                vision_editor.execute(studio,'test',project,'book','mug','')
            self.assertEqual([(c.args[3].start,c.args[3].end) for c in scan.call_args_list],[(3,33),(33,63),(63,80)])

    def test_tiling(self):
        g=local_gpu.graph(dict(image_model='sd',tiled=True),'test','16:9',1,False,'balanced')
        self.assertEqual(g['8']['class_type'],'VAEDecodeTiled')

    def test_color(self):
        comp=object_compositor.Compositor(Image.new('RGBA',(60,60),'white'))
        with patch.object(object_compositor,'segment',return_value=None):
            a=comp.render(Image.new('RGB',(320,180),(180,120,90)),(.5,.5,.2,.3))
        r,g,b=a.getpixel((160,90))
        self.assertGreater(r,b)
        self.assertEqual(a.getpixel((0,0)),(180,120,90))

    def test_academic(self):
        resp=Mock()
        row=dict(id='https://openalex.org/W42',title='Solar energy',abstract_inverted_index={'power':[1],'solar':[0]})
        resp.json.return_value=dict(results=[dict(row,is_retracted=True),dict(row,id='https://bad.invalid'),row])
        with patch.object(explainer_research,'lookup',return_value=dict(query='solar energy',sources=[])),patch.object(explainer_research.requests,'get',return_value=resp):
            result=explainer_research.combined('solar energy')
        self.assertEqual([s['excerpt'] for s in result['sources']],['solar power'])

    def test_long_translation(self):
        import json
        def chat(prompt,msg,**kw):
            rows=json.loads(msg)['segments']
            self.assertLessEqual(len(rows),8)
            return {'segments':[dict(id=r['id'],text='नमस्ते') for r in rows]}
        parts=[dict(id=str(i),text='hi') for i in range(35)]
        self.assertEqual(len(dubbing.translate(parts,'en','hi',chat)),35)
