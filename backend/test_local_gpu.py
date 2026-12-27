import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from fastapi.testclient import TestClient
import main
import studio
import local_gpu


class LocalTests(unittest.TestCase):
    def test_switch_restore(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(studio,'DATA',Path(directory)),patch.object(studio,'JOBS',{}):
            client=TestClient(main.app)
            original=studio.Settings(bridge_token='private',image_url='https://bridge.invalid')
            studio.write_json(studio.DATA/'settings.json',original.model_dump())
            cfg=client.put('/api/studio/compute',json={'mode':'local'}).json()
            self.assertEqual(cfg['ollama_url'],local_gpu.OLLAMA)
            self.assertEqual(cfg['bridge_token'],'')
            self.assertFalse(cfg['image_url'])
            tags=Mock()
            tags.json.return_value={'models':[{'name':cfg['model']}]}
            with patch.object(studio.requests,'get',return_value=tags) as get, patch.object(local_gpu,'inventory',return_value={'device':'cuda','motion_model':None,'image_model':'sd15'}):
                status=client.get('/api/studio/health').json()
                self.assertTrue(status['image'] and status['ollama'])
                self.assertFalse(status['video_available'])
                self.assertEqual(get.call_count,1)
                self.assertEqual(get.call_args.args[0],local_gpu.OLLAMA+'/api/tags')
            studio.JOBS['test']={'status':'running'}
            self.assertEqual(client.put('/api/studio/compute',json={'mode':'colab'}).status_code,409)
            studio.JOBS.clear()
            self.assertEqual(client.put('/api/studio/compute',json={'mode':'colab'}).json(),original.model_dump())

    def test_workflows(self):
        models=dict(image_model='sd15',motion_model='wan',clip='umt5',vae='wanvae')
        for motion in (False,True):
            graph=local_gpu.graph(models,'forest','9:16',10,motion,'preview')
            self.assertEqual(graph['4']['inputs']['height'],512 if motion else 768)
            self.assertEqual(graph['9']['class_type'],'SaveImage')
            self.assertEqual(graph['4']['inputs'].get('length',1),49 if motion else 1)
        self.assertIn('libx264',local_gpu.codec(False))
        self.assertIn('h264_nvenc',local_gpu.codec(True))

