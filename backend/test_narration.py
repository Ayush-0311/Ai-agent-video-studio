"""Neural selection + real local encoding, with only the online TTS boundary substituted."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import main
import studio
import narration
import speech_timing
from fastapi.testclient import TestClient


class NarrationTests(unittest.TestCase):
    def test_local_omni(self):
        cfg=studio.Settings(compute_mode='local',voice_gender='female')
        with patch.object(studio.local_setup,'omni_audio') as synth:
            studio.voice_asset('Hindi','hi',Path('unused.mp3'),cfg)
            self.assertEqual(synth.call_args.args[:4],('Hindi','hi','female',-5))

    def test_cache_includes_all_voice_controls(self):
        cfg=studio.Settings(voice_engine='neural')
        key=json.dumps(narration.cache_identity(cfg,'hi'),sort_keys=True)
        for change in [{'voice_gender':'female'},{'speech_rate':4},{'compute_mode':'local'}]:
            other=cfg.model_copy(update=change)
            self.assertNotEqual(key,json.dumps(narration.cache_identity(other,'hi'),sort_keys=True))

    def test_bridge_cache_uses_actual_pace_not_ignored_delivery(self):
        cfg=studio.Settings(voice_engine='bridge',voice_delivery='energetic',speech_rate=19)
        self.assertNotEqual(narration.cache_identity(cfg,'hi'),narration.cache_identity(cfg.model_copy(update={'speech_rate':20}),'hi'))
        self.assertEqual(narration.cache_identity(cfg,'hi'),narration.cache_identity(cfg.model_copy(update={'voice_delivery':'calm','voice_profile':'hi-swara'}),'hi'))

    def test_voice_save_preserves_services_and_blocks_queued_renders(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(studio,'DATA',Path(folder)),patch.object(studio,'JOBS',{}):
            cfg=studio.Settings(ollama_url='https://planner.test',image_url='https://images.test',bridge_token='test-token',model='test-model')
            studio.write_json(Path(folder)/'settings.json',cfg.model_dump())
            client=TestClient(main.app)
            request=studio.VoiceSettings(voice_profile='hi-swara').model_dump()
            response=client.put('/api/studio/voice-settings',json=request)
            self.assertEqual(response.status_code,200,response.text)
            saved=studio.settings()
            self.assertEqual(saved.voice_profile,'auto')
            self.assertEqual((saved.ollama_url,saved.image_url,saved.bridge_token),(cfg.ollama_url,cfg.image_url,cfg.bridge_token))
            studio.JOBS['test']={'status':'queued'}
            self.assertEqual(client.put('/api/studio/voice-settings',json=request).status_code,409)
            self.assertEqual(client.put('/api/studio/voice-settings',json={**request,'speech_rate':99}).status_code,422)

    def test_real_audio_normalization_and_atomic_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);fixture=folder/'fixture.mp3';out=folder/'output.mp3'
            studio.run([main.FFMPEG_PATH,'-y','-v','error','-f','lavfi','-i',
                        'sine=frequency=220:duration=1','-af','volume=0.15',str(fixture)])
            actual_run=subprocess.run
            captured=[]
            def fake_tts(args,**kwargs):
                if not any(str(arg).endswith('narration_worker.py') for arg in args):
                    return actual_run(args,**kwargs)
                captured.append(args)
                self.assertIn('नमस्ते',Path(args[args.index('--file')+1]).read_text('utf-8'))
                Path(args[args.index('--write-media')+1]).write_bytes(fixture.read_bytes())
                Path(args[args.index('--write-timings')+1]).write_text(json.dumps([{'text':'नमस्ते।','start':.1,'end':.9}]),encoding='utf-8')
                return subprocess.CompletedProcess(args,0)
            cfg=studio.Settings(voice_delivery='calm').model_copy(update={'voice_profile':'hi-swara'})
            with patch.object(narration.subprocess,'run',side_effect=fake_tts):
                self.assertTrue(narration.synthesize('नमस्ते।', 'hi',out,cfg,main.FFMPEG_PATH,studio.run,studio.probe))
            self.assertIn('hi-IN-SwaraNeural',captured[0])
            self.assertIn('--rate=-10%',captured[0]);self.assertIn('--pitch=-2Hz',captured[0])
            info=studio.probe(out)
            self.assertEqual(info['streams'][0]['sample_rate'],'48000')
            self.assertAlmostEqual(float(info['format']['duration']),1,delta=.15)
            self.assertEqual(len(speech_timing.load(out, 'नमस्ते।')), 1)
            original=out.read_bytes()
            with patch.object(narration.subprocess,'run',return_value=subprocess.CompletedProcess([],1)):
                with self.assertRaisesRegex(RuntimeError,'No basic-voice fallback'):
                    narration.synthesize('Hello','en',out,cfg,main.FFMPEG_PATH,studio.run,studio.probe)
            self.assertEqual(out.read_bytes(),original)
            self.assertEqual(list(folder.glob('narration-*')),[])

    def test_legacy_neural_migrates_and_rejects_non_omni(self):
        cfg=studio.Settings(voice_engine='neural',image_url='https://offline.test')
        self.assertEqual(cfg.voice_engine,'bridge')
        with patch.object(studio.requests,'post') as post:
            for provider in ('edge','mms',None):
                post.return_value.headers={'X-SmartEdit-Voice-Provider':provider}
                with self.assertRaisesRegex(RuntimeError,'OmniVoice required'):
                    studio.voice_asset('Hindi','hi',Path('unused.mp3'),cfg)


if __name__=='__main__':
    unittest.main()


class SharedVoiceRoutingTests(unittest.TestCase):
    def test_legacy_generation_uses_shared_hindi_and_english_voice(self):
        with tempfile.TemporaryDirectory() as folder:
            for language,text in [('hi','नमस्ते। यह हिंदी आवाज़ की जाँच है।'),('en','Hello. This is a voice check.')]:
                output=Path(folder)/language/'speech.mp3'
                with patch.object(studio,'voice_asset',return_value=True) as shared:
                    self.assertTrue(main.synthesize_voice_file(text,language,output))
                    shared.assert_called_once_with(text,language,output)
                    self.assertTrue(output.parent.exists())

    def test_shared_voice_failure_does_not_silently_switch_provider(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(studio,'voice_asset',side_effect=RuntimeError('Bridge offline')):
            with self.assertRaisesRegex(RuntimeError,'Bridge offline'):
                main.synthesize_voice_file('नमस्ते','hi',Path(folder)/'speech.mp3')

    def test_voice_agent_reports_bridge_and_preserves_hindi(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(main,'AUDIO_OUT_DIR',Path(folder)), patch.object(studio,'settings',return_value=studio.Settings()):
            def voice(text,language,out):
                self.assertEqual(language,'hi')
                out.write_bytes(b'test-audio')
                return True
            with patch.object(studio,'voice_asset',side_effect=voice):
                result=main.synthesize_voice(main.VoiceSynthesisRequest(text='नमस्ते',language='hi'))
            self.assertEqual(result['engine'],'omnivoice')
            self.assertEqual(result['language'],'hi')
            self.assertFalse(list(Path(folder).glob('*.mp3')))
