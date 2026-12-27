import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,Mock

import local_setup as setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for name,value in [('ROOT',Path(directory.name)/'test'),('PENDING',{}),('STATE',{'status':'idle'})]:
            p=patch.object(setup,name,value)
            p.start()
            self.addCleanup(p.stop)

    def test_memory_profiles(self):
        self.assertEqual(setup.profile('GeForce GT 730',4096,16)[1:],(None,False))
        self.assertEqual(setup.profile('RTX 3050',4096,8)[1:],('sd15',False))
        self.assertEqual(setup.profile('RTX 4050',6144,16)[1:],('sd15',False))
        self.assertEqual(setup.profile('RTX 4070',8192,16)[1:],('sdxl',True))

    def test_clean_laptop(self):
        with patch.object(setup,'tags',return_value=None),patch.object(setup,'comfy_up',return_value=False),patch.object(setup.cartoon,'local_runtime',return_value=None),patch.object(setup,'ram',return_value=16):
            for card,mb,image in [('3050',4096,'sd15'),('4050',6144,'sd15'),('4070',8192,'sdxl'),('5070',8192,'sdxl')]:
                with patch.object(setup.local_gpu,'hardware',return_value=dict(gpu='RTX '+card,vram_mb=mb)):
                    plan=setup.plan()
                    keys={i['key'] for i in plan['items'] if not i['ready']}
                    self.assertTrue({'ollama','planner','extract','speech',image}<=keys)
                    self.assertIn('blackwell' if card=='5070' else 'comfy',keys)
                    self.assertEqual('wan' in keys,mb>=8192)
                    self.assertFalse(setup.ROOT.exists())

    def test_preview_is_read_only(self):
        with patch.object(setup,'tags',return_value=['qwen2.5:7b']),patch.object(setup,'comfy_up',return_value=False),patch.object(setup.local_gpu,'hardware',return_value=dict(gpu='RTX 4070',vram_mb=8192)),patch.object(setup,'ram',return_value=16),patch.object(setup.requests,'post') as post,patch.object(setup.requests,'get') as get:
            p=setup.preview()
            self.assertFalse(setup.ROOT.exists())
            self.assertFalse(post.called or get.called)
            self.assertIn('wan',[i['key'] for i in p['items']])
            self.assertTrue(p['required']>p['disk']>p['download'])
            self.assertEqual(sum(i['download'] for i in p['items'] if i['key']=='planner'),0)

    def test_existing_comfy_port_blocks_false_success(self):
        with patch.object(setup,'tags',return_value=None),patch.object(setup,'comfy_up',return_value=True),patch.object(setup,'ram',return_value=16),patch.object(setup.local_gpu,'hardware',return_value=dict(gpu='RTX 4050',vram_mb=6144)):
            p=setup.preview()
            self.assertFalse(p['allowed'])
            self.assertTrue(p['port_conflict'])

    def test_consent_and_storage(self):
        with patch.object(setup,'plan',return_value=dict(allowed=True,required=100)),patch.object(setup.threading,'Thread') as thread,patch.object(setup.shutil,'disk_usage') as drive:
            token=setup.preview()['token']
            with self.assertRaises(ValueError):
                setup.start('wrong',None)
            drive.return_value.free=10
            with self.assertRaises(ValueError):
                setup.start(token,None)
            thread.assert_not_called()
            drive.return_value.free=1000
            token=setup.preview()['token']
            setup.start(token,None)
            thread.return_value.start.assert_called_once()
            setup.STATE['status']='complete'
            with self.assertRaises(ValueError):
                setup.start(token,None)

    def test_verified_download(self):
        target=setup.ROOT/'test.bin'
        with patch.object(setup.requests,'get') as get:
            response=get.return_value.__enter__.return_value
            response.status_code=200
            response.iter_content.return_value=[b'abc']
            with self.assertRaises(RuntimeError):
                setup.fetch('mock',target,3,'invalid')
            self.assertFalse(target.exists())
            setup.fetch('mock',target,3,hashlib.sha256(b'abc').hexdigest())
            self.assertEqual(target.read_bytes(),b'abc')

    def test_simulated_install(self):
        done=Mock()
        p=dict(items=[dict(key='ollama',label='Ollama',ready=False,installed=1),
                      dict(key='planner',label='model',ready=False,installed=1)],model='test')
        with patch.object(setup,'install_file') as download,patch.object(setup,'boot'),patch.object(setup,'tags',return_value=['test']),patch.object(setup.requests,'post') as post:
            post.return_value.__enter__.return_value.iter_lines.return_value=[b'{"status":"success"}']
            setup.execute(p,done)
            self.assertEqual(setup.STATE['status'],'complete')
            done.assert_called_once_with('test')
            download.assert_called_once_with('ollama')

