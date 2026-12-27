"""Local-only workers. No bridge credentials are sent to Ollama or ComfyUI."""
from pathlib import Path
import shutil
import subprocess
import time
import uuid

import requests

OLLAMA='http://127.0.0.1:11434'
COMFY='http://127.0.0.1:8188'


def hardware(ff):
    result={'gpu':'NVIDIA not detected','vram_mb':0,'nvenc':False}
    smi=shutil.which('nvidia-smi') or r'C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe'
    try:
        raw=subprocess.check_output([smi,'--query-gpu=name,memory.total','--format=csv,noheader,nounits'],
                                    stderr=subprocess.DEVNULL,timeout=5,text=True)
        name,mb=raw.splitlines()[0].rsplit(',',1)
        result.update(gpu=name.strip(),vram_mb=int(mb))
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):
        pass
    if ff:
        try:
            result['nvenc']=subprocess.run([ff,'-v','error','-f','lavfi','-i','color=s=1280x720',
                '-frames:v','1',*codec(True),'-f','null','-'],capture_output=True,timeout=10).returncode==0
        except (OSError,subprocess.SubprocessError):
            pass
    return result


def codec(enabled):
    return (['-c:v','h264_nvenc','-preset','p5','-rc','vbr','-cq','18','-b:v','0'] if enabled
            else ['-c:v','libx264','-preset','medium','-crf','18'])


def get(route,**kwargs):
    r=requests.get(COMFY+route,timeout=kwargs.pop('timeout',4),allow_redirects=False,**kwargs)
    if r.status_code!=200:
        raise RuntimeError('Local ComfyUI did not accept '+route)
    return r


def inventory():
    devices=get('/system_stats').json()['devices']
    gpu=next((d for d in devices if d.get('type')=='cuda'),None)
    if not gpu:
        raise RuntimeError('ComfyUI needs a CUDA device for GPU mode.')
    nodes=get('/object_info').json()
    def options(node,key):
        values=nodes.get(node,{}).get('input',{}).get('required',{}).get(key,[[]])[0]
        return values if isinstance(values,list) else []
    def pick(names,keywords):
        return next((v for v in names if any(k in v.lower() for k in keywords)),None)
    checkpoints=options('CheckpointLoaderSimple','ckpt_name')
    image=pick(checkpoints,['sd15','sd_1','v1-5','v1_5','sdxl','sd_xl','dreamshaper','realisticvision'])
    unet=pick(options('UNETLoader','unet_name'),['wan2.1_t2v_1.3b','wan2.1-t2v-1.3b'])
    clip=pick(options('CLIPLoader','clip_name'),['umt5_xxl'])
    vae=pick(options('VAELoader','vae_name'),['wan_2.1_vae','wan2.1_vae'])
    core={'KSampler','CLIPTextEncode','VAEDecode','SaveImage'}
    return dict(device=gpu.get('name'),image_model=image if core.union({'EmptyLatentImage'})<=nodes.keys() else None,
                motion_model=unet if clip and vae and core.union({'EmptyHunyuanLatentVideo'})<=nodes.keys() else None,
                clip=clip,vae=vae)


def graph(models,prompt,ratio,seed,motion,preset):
    nodes={}
    def add(i,kind,**args):
        nodes[str(i)]={'class_type':kind,'inputs':args}
        return [str(i),0]
    w,h=(512,288) if motion else (768,448)
    if ratio=='9:16':
        w,h=h,w
    if ratio=='1:1':
        w=h=384 if motion else 512
    if motion:
        if not models['motion_model']:
            raise RuntimeError('Missing local Wan 2.1 T2V 1.3B, UMT5 or VAE.')
        model=add(1,'UNETLoader',unet_name=models['motion_model'],weight_dtype='default')
        clip=add(2,'CLIPLoader',clip_name=models['clip'],type='wan',device='default')
        vae=add(3,'VAELoader',vae_name=models['vae'])
        latent=add(4,'EmptyHunyuanLatentVideo',width=w,height=h,length=49 if preset=='preview' else 81,batch_size=1)
    else:
        if not models['image_model']:
            raise RuntimeError('No supported SD checkpoint found in ComfyUI.')
        model=add(1,'CheckpointLoaderSimple',ckpt_name=models['image_model'])
        clip,vae=['1',1],['1',2]
        latent=add(4,'EmptyLatentImage',width=w,height=h,batch_size=1)
    positive=add(5,'CLIPTextEncode',text=prompt,clip=clip)
    negative=add(6,'CLIPTextEncode',text='blurry, watermark, illegible text, distorted anatomy',clip=clip)
    samples=add(7,'KSampler',seed=seed,steps={'preview':16,'balanced':30,'quality':50,'high':32}.get(preset,24),
                cfg=6.,sampler_name='euler',scheduler='simple' if motion else 'normal',denoise=1.,
                model=model,positive=positive,negative=negative,latent_image=latent)
    if models.get('tiled'):
        decoded=add(8,'VAEDecodeTiled',samples=samples,vae=vae,tile_size=256,overlap=32,temporal_size=16,temporal_overlap=4)
    else:
        decoded=add(8,'VAEDecode',samples=samples,vae=vae)
    add(9,'SaveImage',images=decoded,filename_prefix='SmartEdit/'+uuid.uuid4().hex)
    return nodes


def render(prompt,ratio,seed,output,ff,preset,motion=False,check=lambda:None):
    import tempfile
    check()
    models=inventory()
    if not motion and 0<hardware(None)['vram_mb']<7900:
        try:
            models['tiled']='VAEDecodeTiled' in get('/object_info/VAEDecodeTiled',timeout=5).json()
        except (requests.RequestException,RuntimeError,ValueError):
            pass
    nodes=graph(models,prompt,ratio,seed,motion,preset)
    response=requests.post(COMFY+'/prompt',json={'prompt':nodes},timeout=30,allow_redirects=False)
    if response.status_code!=200:
        raise RuntimeError('ComfyUI rejected the workflow. Check model filenames and node versions.')
    ident=str(uuid.UUID(response.json()['prompt_id']))
    until=time.monotonic()+3600
    while time.monotonic()<until:
        check()
        row=get('/history/'+ident).json().get(ident)
        if row:
            break
        time.sleep(1)
    else:
        raise RuntimeError('Local GPU job timed out. Check the ComfyUI queue.')
    frames=row.get('outputs',{}).get('9',{}).get('images',[])
    expected=nodes['4']['inputs'].get('length',1)
    if len(frames)!=expected:
        raise RuntimeError('ComfyUI returned incomplete frames. Check VRAM and the local worker log.')
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder=Path(tmp)
        for i,frame in enumerate(frames):
            check()
            params={k:frame[k] for k in ('filename','subfolder','type')}
            (folder/f'{i:04}.png').write_bytes(get('/view',params=params,timeout=30).content)
        result=folder/'0000.png'
        if motion:
            result=folder/'clip.mp4'
            subprocess.run([ff,'-v','error','-framerate','16','-i',str(folder/'%04d.png'),'-c:v','libx264',
                            '-pix_fmt','yuv420p',str(result)],check=True)
        check()
        result.replace(output)

