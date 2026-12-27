"""User-confirmed, per-project portable local AI installation for Windows x64."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
import threading
import time
import zipfile

import requests
import cartoon
import local_gpu

G=1024**3
ROOT=Path(__file__).resolve().parent/'studio-data'/'local-ai'
COMFY='ComfyUI_windows_portable'
WAN='Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/ddc3310a3aea914622253a6ef0f14b114ef62f3d/split_files/'
FILES={
 'ollama':('ollama/ollama/releases/download/v0.40.26/ollama-windows-amd64.zip',1812044673,'29af00634c3e9122d0c48bc4973b96b5a1fd62ce359b0a25043c36c522bfc891'),
 'extract':('ip7z/7zip/releases/download/26.06/7zr.exe',600064,'e80db2dad715a6c5adabe292d31ed54e11f4e9b99ca349827b50573b175891bc'),
 'comfy':('Comfy-Org/ComfyUI/releases/download/v0.50.0/ComfyUI_windows_portable_nvidia_cu126.7z',1861634192,'13708eed38230bd4da56f689d46dea0e9308dcf487381baff997553f46b5d309'),
 'blackwell':('Comfy-Org/ComfyUI/releases/download/v0.50.0/ComfyUI_windows_portable_nvidia.7z',1970315900,'ee186ed7678eba4ce4afde6c1d4c0ff8eff708043fa7bf926c2bdb28e7b59f1d'),
 'sd15':('stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/451f4fe16113bff5a5d2269ed5ad43b0592e9a14/v1-5-pruned-emaonly.safetensors',4265146304,'6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa'),
 'sdxl':('stabilityai/stable-diffusion-xl-base-1.0/resolve/462165984030d82259a11f4367a4eed129e94a7b/sd_xl_base_1.0.safetensors',6938078334,'31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b'),
 'wan':(WAN+'diffusion_models/wan2.1_t2v_1.3B_fp16.safetensors',2838303560,'be531024cd9018cb5b48c40cfbb6a6191645b1c792eb8bf4f8c1c6e10f924dc5'),
 'text':(WAN+'text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors',6735906897,'c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68'),
 'vae':(WAN+'vae/wan_2.1_vae.safetensors',253815318,'2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b')}
VOICES={'hi':('hin','1d83b223ec78e30b944f7d96bd117eb3d7023303',145253624,'675b45f0c34c5f7f8c78baf0403a6afb16a3e5fac0c2740601dad877d1f5cb0c'),
        'en':('eng','c71de0fe7204c83f1c10820a7d696d0b450048ba',145227512,'69cf8b651c1493f1801dfd2311c298d694a38357bc9a1e41f410491ea6f0e1be')}
LOCK=threading.RLock()
STATE={'status':'idle','message':''}
PENDING={}
HIDDEN=getattr(subprocess,'CREATE_NO_WINDOW',0)


def ram():
    class Memory(ctypes.Structure):
        _fields_=[('length',ctypes.c_uint32),('load',ctypes.c_uint32),('total',ctypes.c_uint64),('rest',ctypes.c_uint64*6)]
    mem=Memory()
    mem.length=ctypes.sizeof(mem)
    if os.name=='nt' and ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
        return round(mem.total/G)
    return 0


def profile(gpu,mb,gb):
    rtx='RTX' in gpu.upper() and mb>=3800 and gb>=8
    high=rtx and mb>=7900 and gb>=16
    return ('qwen2.5:7b' if high else 'qwen2.5:3b' if rtx or gb>=16 else 'qwen2.5:1.5b',
            'sdxl' if high else 'sd15' if rtx else None,high)


def tags():
    try:
        return [m['name'] for m in requests.get(local_gpu.OLLAMA+'/api/tags',timeout=2).json()['models']]
    except (requests.RequestException,KeyError,ValueError,TypeError):
        return None


def comfy_up():
    try:
        return bool(local_gpu.get('/system_stats',timeout=2).json().get('devices'))
    except (requests.RequestException,RuntimeError,ValueError):
        return False


def destination(key):
    filename=FILES[key][0].split('/')[-1]
    if key in ('ollama','comfy','blackwell','extract'):
        return ROOT/filename
    sub={'wan':'diffusion_models','text':'text_encoders','vae':'vae'}.get(key,'checkpoints')
    return ROOT/COMFY/'ComfyUI'/'models'/sub/filename


VOICE_LOCK=threading.Lock()
WORKER=Path(__file__).resolve().parents[1]/'colab/omnivoice_support.py'

def speech_ready():
    root=ROOT/'omni'
    try:
        model=Path(json.loads((root/'model-path.json').read_text())['path'])
        return (root/'ready').is_file() and (root/'Scripts/python.exe').is_file() and WORKER.is_file() and (model/'config.json').is_file() and any(model.glob('*.safetensors'))
    except (OSError,ValueError,KeyError,TypeError):
        return False


def omni_audio(text, language, gender, rate, output, ff=None, installing=False):
    import tempfile
    if not installing and not speech_ready():
        raise ValueError('Install OmniVoice from Local GPU setup before generating speech.')
    if language not in ('en','hi','fr','es','de') or gender not in ('male','female'):
        raise ValueError('Unsupported OmniVoice language or gender.')
    root=ROOT/'omni'
    with VOICE_LOCK, tempfile.TemporaryDirectory(dir=root) as folder:
        req=Path(folder)/'request.json'
        req.write_text(json.dumps(dict(text=text,language=language,gender=gender,rate=rate)),encoding='utf8')
        wav=Path(folder)/'voice.wav'
        env=dict(os.environ,SMARTEDIT_OMNI_ROOT=str(root),HF_HOME=str(root/'hf'),HF_HUB_OFFLINE='0' if installing else '1')
        with (ROOT/'install.log').open('ab') as log:
            subprocess.run([str(root/'Scripts/python.exe'),'-X','utf8',str(WORKER),str(req),str(wav)],
                           env=env,stdout=log,stderr=log,check=True,timeout=3600,creationflags=HIDDEN)
        if ff:
            command([ff,'-y','-v','error','-i',wav,'-b:a','192k',output])
        else:
            shutil.copyfile(wav,output)


def plan():
    hardware=local_gpu.hardware(None)
    gb=ram()
    gpu,mb=hardware['gpu'],hardware['vram_mb']
    model,image,motion=profile(gpu,mb,gb)
    installed=tags()
    items=[]
    notes=[]
    def add(key,label,exists=False,size=None,expanded=None):
        n=FILES[key][1] if size is None else size
        items.append(dict(key=key,label=label,ready=bool(exists),download=0 if exists else n,
                          installed=0 if exists else expanded or n))
    managed=(ROOT/'ollama/ollama.exe').exists() and (ROOT/'ollama.complete').exists()
    add('ollama','Ollama for Windows',managed or installed is not None,expanded=5*G)
    cached=(ROOT/'models/manifests/registry.ollama.ai/library/qwen2.5'/model.split(':')[1]).exists()
    add('planner',model,model in installed if installed is not None else cached,
        size=int({'qwen2.5:1.5b':1.2,'qwen2.5:3b':2.2,'qwen2.5:7b':4.8}[model]*G))
    if installed is not None and not items[-1]['ready'] and not managed:
        notes.append('Running Ollama will store the planner in its configured models folder. Check that drive too.')
    external=False
    if image:
        portable=(ROOT/COMFY/'ComfyUI/main.py').exists() and (ROOT/COMFY/'python_embeded/python.exe').exists() and (ROOT/'comfy.complete').exists()
        external=comfy_up() and not portable
        if external:
            notes.append('Another ComfyUI is using port 8188. Close it and rescan to set up the managed copy. Its files will stay untouched.')
        else:
            if not portable:
                add('extract','7-Zip extractor',destination('extract').is_file())
            add('blackwell' if 'RTX 50' in gpu.upper() else 'comfy','ComfyUI portable + CUDA runtime',portable,expanded=12*G)
            for key in [image]+(['wan','text','vae'] if motion else []):
                path=destination(key)
                add(key,path.name,path.is_file() and path.stat().st_size==FILES[key][1])
        if not motion:
            notes.append('Low-memory profile. Image stories and 3D enabled. Wan is skipped below 8 GB VRAM or 16 GB RAM.')
    else:
        notes.append('CPU profile. RTX and sufficient memory were not detected. Skipping ComfyUI, SD and Wan. Local planning, voice and procedural cartoons are available after setup.')
    cuda=bool(gpu and mb>=8192)
    add('speech','OmniVoice multilingual · '+('CUDA' if cuda else 'CPU'),speech_ready(),size=(12 if cuda else 8)*G,expanded=(19 if cuda else 12)*G)
    notes.append('OmniVoice storage is estimated. First setup tests Hindi and English. CPU generation can be slow. Model license CC-BY-NC.')
    download=sum(x['download'] for x in items)
    disk=sum(x['installed'] for x in items)
    free=shutil.disk_usage(ROOT.parent).free
    required=disk+(max(x['download'] for x in items)+4*G if download else 0)
    return dict(**hardware,port_conflict=external,ram=gb,model=model,items=items,notes=notes,download=download,disk=disk,required=required,
                free=free,folder=str(ROOT),allowed=not external and free>=required and os.name=='nt' and platform.machine().lower() in ('amd64','x86_64'))


def report(message):
    with LOCK:
        STATE.update(message=message)


def fetch(url,path,size,digest):
    path.parent.mkdir(exist_ok=True,parents=True)
    if digest and path.is_file() and path.stat().st_size==size:
        with path.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()==digest:
                return
    part=path.with_name(path.name+'.part')
    hash_=hashlib.sha256()
    done=0
    with requests.get(url,stream=True,timeout=(15,90)) as response:
        if response.status_code!=200:
            raise RuntimeError(f'{path.name} download returned HTTP {response.status_code}.')
        with part.open('wb') as out:
            for chunk in response.iter_content(1024**2):
                done+=len(chunk)
                if done>size:
                    raise RuntimeError('Unexpected download size for '+path.name)
                hash_.update(chunk)
                out.write(chunk)
                report(f'{path.name} · {done/1048576:.0f} MiB downloaded')
    if digest and (done!=size or hash_.hexdigest()!=digest):
        raise RuntimeError('Checksum mismatch for '+path.name)
    if not digest:
        json.loads(part.read_bytes())
    part.replace(path)


def command(args):
    with (ROOT/'install.log').open('ab') as log:
        subprocess.run(list(map(str,args)),check=True,creationflags=HIDDEN,stdout=log,stderr=log,
                       env=dict(os.environ,TEMP=str(ROOT),TMP=str(ROOT),UV_PYTHON_INSTALL_DIR=str(ROOT/'python'),UV_CACHE_DIR=str(ROOT/'uv-cache')))


def install_file(key):
    src,size,digest=FILES[key]
    path=destination(key)
    fetch(('https://github.com/' if '/releases/' in src else 'https://huggingface.co/')+src,path,size,digest)
    if key=='ollama':
        report('Extracting Ollama…')
        with zipfile.ZipFile(path) as archive:
            archive.extractall(ROOT/'ollama')
        if not (ROOT/'ollama/ollama.exe').is_file():
            raise RuntimeError('Ollama archive did not include ollama.exe.')
        (ROOT/'ollama.complete').touch()
        path.unlink()
    if key in ('comfy','blackwell'):
        report('Extracting ComfyUI…')
        install_file('extract')
        command([destination('extract'),'x','-y','-o'+str(ROOT),path])
        if not (ROOT/COMFY/'python_embeded/python.exe').is_file() or not (ROOT/COMFY/'ComfyUI/main.py').is_file():
            raise RuntimeError('ComfyUI archive layout was not recognized.')
        (ROOT/'comfy.complete').touch()
        path.unlink()


def boot(service):
    if service=='ollama':
        if tags() is not None or not (ROOT/'ollama.complete').exists() or not (ROOT/'ollama/ollama.exe').exists():
            return
        args=[ROOT/'ollama/ollama.exe','serve']
        work=ROOT/'ollama'
        env=dict(os.environ,OLLAMA_MODELS=str(ROOT/'models'),OLLAMA_HOST='127.0.0.1:11434',OLLAMA_KEEP_ALIVE='0')
    else:
        work=ROOT/COMFY
        if not (ROOT/'comfy.complete').exists() or not (work/'ComfyUI/main.py').exists() or comfy_up():
            return
        args=[work/'python_embeded/python.exe','-s','ComfyUI/main.py','--listen','127.0.0.1','--port','8188',
              '--lowvram','--disable-auto-launch','--disable-all-custom-nodes']
        env=dict(os.environ,HF_HUB_OFFLINE='1',PIP_NO_INDEX='1')
    with (ROOT/(service+'.log')).open('ab') as log:
        proc=subprocess.Popen(list(map(str,args)),cwd=work,env=env,creationflags=HIDDEN,stdout=log,stderr=log)
    for _ in range(90):
        if proc.poll() is not None:
            break
        if (tags() is not None if service=='ollama' else comfy_up()):
            return
        time.sleep(1)
    raise RuntimeError(service+' startup failed. Check '+str(ROOT/(service+'.log')))


def execute(p,done):
    try:
        ROOT.mkdir(exist_ok=True,parents=True)
        for item in p['items']:
            key=item['key']
            if key=='planner':
                report('Starting Ollama…')
                boot('ollama')
            if item['ready']:
                continue
            if shutil.disk_usage(ROOT).free<item['installed']+2*G:
                raise RuntimeError('Free storage changed. Rescan before continuing.')
            report('Installing '+item['label'])
            if key in FILES:
                install_file(key)
            elif key=='planner':
                with requests.post(local_gpu.OLLAMA+'/api/pull',json={'model':p['model'],'stream':True},stream=True,timeout=(10,300)) as r:
                    r.raise_for_status()
                    msg={}
                    for line in r.iter_lines():
                        if not line:
                            continue
                        msg=json.loads(line)
                        if msg.get('error'):
                            raise RuntimeError(msg['error'])
                        report(p['model']+' · '+msg.get('status','')+' '+str(msg.get('completed',0)//1048576)+' MiB')
                    if msg.get('status')!='success':
                        raise RuntimeError('Planner download interrupted.')
            elif key=='speech':
                import venv
                root=ROOT/'omni'
                if not WORKER.is_file():
                    raise RuntimeError('Missing colab/omnivoice_support.py. Extract the complete SmartEdit package.')
                tools=ROOT/'voice-tools'
                uv=tools/'Scripts/uv.exe'
                if not uv.is_file():
                    venv.EnvBuilder(with_pip=True).create(tools)
                    command([tools/'Scripts/python.exe','-m','pip','install','--no-cache-dir','uv==0.8.22'])
                if not uv.is_file():
                    raise RuntimeError('Voice installer unavailable. Check local-ai/install.log.')
                command([uv,'venv','--python','3.11','--seed','--allow-existing',root])
                (root/'ready').unlink(missing_ok=True)
                pip=[root/'Scripts/python.exe','-m','pip','install','--no-cache-dir']
                wheel='cu128' if p['gpu'] and p['vram_mb']>=8192 else 'cpu'
                command(pip+['--index-url','https://download.pytorch.org/whl/'+wheel,'torch==2.8.0','torchaudio==2.8.0'])
                command(pip+['omnivoice==0.2.1','transformers==5.3.0','torch==2.8.0','torchaudio==2.8.0'])
                report('Testing Hindi and English OmniVoice…')
                for lang,line in [('hi','नमस्ते। आप कैसे हैं?'),('en','Hello, how are you?')]:
                    omni_audio(line,lang,'male',0,root/(lang+'.wav'),installing=True)
                (root/'ready').touch()
                if not speech_ready():
                    raise RuntimeError('OmniVoice model verification failed.')
        if p['model'] not in (tags() or []):
            raise RuntimeError('Ollama did not list the installed planner.')
        if any(x['key'] in ('comfy','blackwell') for x in p['items']):
            report('Starting ComfyUI and checking models…')
            boot('comfy')
            models=local_gpu.inventory()
            if not models['image_model'] or any(x['key']=='wan' for x in p['items']) and not models['motion_model']:
                raise RuntimeError('ComfyUI could not see the new models. Restart ComfyUI and retry.')
        done(p['model'])
        with LOCK:
            (ROOT/'configured').write_text(p['model'],encoding='utf8')
            STATE.update(status='complete',message='Setup complete. Check GPU & services for model availability.')
    except Exception as exc:
        with LOCK:
            STATE.update(status='failed',message=str(exc)[:450]+' Retry setup to reuse completed files.')


def preview():
    p=plan()
    with LOCK:
        token=secrets.token_urlsafe(24)
        PENDING.clear()
        PENDING[token]=(time.monotonic(),p)
    return dict(p,token=token)


def start(token,done):
    with LOCK:
        if STATE['status']=='running':
            raise ValueError('Setup is already running.')
        created,p=PENDING.pop(token,(0,None))
        if not p or time.monotonic()-created>600 or not p['allowed']:
            raise ValueError('Rescan hardware and storage before installing.')
        if shutil.disk_usage(ROOT.parent).free<p['required']:
            raise ValueError('Not enough free storage. Rescan before installing.')
        STATE.update(status='running',message='Preparing local setup…')
        threading.Thread(target=execute,args=(p,done),daemon=True).start()
        return dict(STATE)



def resume():
    if not (ROOT/'configured').is_file():
        return
    with LOCK:
        if STATE['status']=='running':
            return
        STATE.update(status='running',message='Starting previously installed workers…')
    def restart():
        try:
            boot('ollama')
            boot('comfy')
            with LOCK:
                STATE.update(status='complete',message='Local workers checked.')
        except Exception as exc:
            with LOCK:
                STATE.update(status='failed',message=str(exc)[:350])
    threading.Thread(target=restart,daemon=True).start()
