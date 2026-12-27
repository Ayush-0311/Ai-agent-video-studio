"""Shared protocol between desktop and the authenticated notebook."""
import hashlib
import json
import re
import shutil
import time
import uuid
from pathlib import Path
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
import requests

EXT={'.png','.jpg','.jpeg','.webp','.mp4','.mov','.mkv','.webm','.mp3','.wav','.m4a','.ogg'}
FILES={'final.mp4','metadata.json','captions.srt','thumbnail.jpg','publishing.json','highlight.mp4'}
ID=r'[0-9a-f]{32}'
def valid(key):
    if not re.fullmatch(ID,key):
        raise HTTPException(400,'Invalid media or job ID')
    return key

def referenced(data):
    if isinstance(data,dict):
        for k,v in data.items():
            if k in ('asset_id','music_id','background_id','overlay_id','presenter_asset_id') and v:
                yield valid(v)
            elif k not in ('production_notes','rendered_asset'):
                yield from referenced(v)
    elif isinstance(data,list):
        for row in data:
            yield from referenced(row)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def dispatch(s,jid,p,kind,opts):
    if kind=='edit':
        from edit_agent import compile_edit
        class Inline:
            def __getattr__(self,key):
                return getattr(s,key)
            def queue(self,name,project,fn):
                self.result=fn(jid,project)
                return {'id':jid}
        proxy=Inline()
        result=compile_edit(s.EditRequest(project=p,**opts),proxy)
        return proxy.result if result.get('status')=='queued' else result
    if kind=='dub':
        import dubbing
        return dubbing.dub(jid,s.DubRequest(project=p,**opts),s)
    if kind=='transcribe':
        return s.transcribe(jid,s.TranscribeRequest(project=p,**opts))
    if kind=='visual':
        return s.create_visual(jid,p,s.TranscribeRequest(project=p,**opts).scene_id)
    if kind=='agent':
        req=s.AgentRequest(project=p,**opts)
        return s.run_specialist(jid,p,req.agent,req.language)
    return {'generate':s.generate,'render':s.render,'storyboard':s.plan,'polish':s.polish,
            'presenter_test':s.presenter_test}[kind](jid,p)

def mount(app,s,base,token,model):
    from functools import lru_cache
    @lru_cache(maxsize=1)
    def whisper():
        from faster_whisper import WhisperModel
        return WhisperModel('small',device='cpu',compute_type='int8')
    def extract(raw):
        return json.loads(raw[raw.index('{'):raw.rindex('}')+1])
    s.ENV.update(FFMPEG_PATH=shutil.which('ffmpeg'),get_whisper_model=whisper,
                 extract_json_object=extract,cloud=True)
    s.DATA.mkdir(exist_ok=True,parents=True)
    (s.DATA/'assets').mkdir(exist_ok=True)
    @app.get('/cloud/media/{key}')
    def media(key:str):
        meta,path=s.asset(valid(key))
        return FileResponse(path,headers={'X-SHA256':digest(path),'X-Extension':meta['extension']})
    @app.get('/cloud/meta/{key}')
    def metadata(key:str):
        path=s.path_for('assets',valid(key))
        if not path.is_file():
            return {}
        meta,path=s.asset(key)
        return dict(meta,sha256=digest(path)) if path.is_file() else {}
    @app.put('/cloud/media/{key}')
    async def upload(key:str,request:Request):
        valid(key)
        ext=request.headers.get('x-extension')
        if ext not in EXT:
            raise HTTPException(400,'Unsupported extension')
        dest=s.path_for('assets',key,ext)
        tmp=dest.with_name(uuid.uuid4().hex+ext)
        total=0
        sha=hashlib.sha256()
        try:
            with tmp.open('wb') as f:
                async for chunk in request.stream():
                    total+=len(chunk)
                    if total>500*1024**2:
                        raise HTTPException(413,'Upload exceeds 500 MiB')
                    f.write(chunk)
                    sha.update(chunk)
            if sha.hexdigest()!=request.headers.get('x-sha256') or not total:
                raise HTTPException(422,'Incomplete upload')
            from starlette.concurrency import run_in_threadpool
            info=await run_in_threadpool(s.probe,tmp)
            kinds={v['codec_type'] for v in info['streams']}
            if not kinds.intersection({'video','audio'}):
                raise HTTPException(422,'Invalid media')
            kind='image' if ext in {'.jpg','.png','.webp','.jpeg'} else 'video' if 'video' in kinds else 'audio'
            with s.LOCK:
                tmp.replace(dest)
                s.write_json(s.path_for('assets',key),dict(id=key,name=dest.name,extension=ext,kind=kind,
                    duration=float(info.get('format',{}).get('duration',5)),has_audio='audio' in kinds))
            return {'sha256':sha.hexdigest()}
        finally:
            tmp.unlink(missing_ok=True)

    @app.post('/cloud/jobs/{jid}')
    def submit(jid:str,body:dict):
        valid(jid)
        kind=body['kind']
        if kind not in {'generate','render','storyboard','polish','agent','visual','edit','transcribe','dub','presenter_test'}:
            raise HTTPException(400,'Unknown job')
        p=s.Project.model_validate(body['project'])
        valid(p.id)
        prefs=body['preferences']
        cfg=s.Settings(**{k:prefs[k] for k in ('voice_gender','speech_rate','image_quality') if k in prefs})
        if cfg.compute_mode!='colab':
            raise HTTPException(400,'Invalid profile')
        cfg.ollama_url=cfg.image_url=base
        cfg.model=model
        cfg.bridge_token=token
        def execute(job,project):
            s.write_json(s.DATA/'settings.json',cfg.model_dump())
            return dispatch(s,job,project,kind,body.get('options',{}))
        with s.LOCK:
            if jid not in s.JOBS:
                s.JOBS[jid]=dict(id=jid,kind=kind,project_id=p.id,status='running',progress=0,events=[])
                s.POOL.submit(s.worker,jid,execute,p)
        return {'id':jid}
    @app.get('/cloud/jobs/{jid}')
    def status(jid:str):
        with s.LOCK:
            job=s.JOBS.get(valid(jid))
            if not job:
                raise HTTPException(404,'Colab session lost. Reconnect and retry.')
            return dict(job,events=job['events'][-1:])
    @app.post('/cloud/jobs/{jid}/cancel')
    def cancel(jid:str):
        with s.LOCK:
            if valid(jid) in s.JOBS:
                s.JOBS[jid]['cancel_requested']=True
        return {'id':jid}
    @app.get('/cloud/jobs/{jid}/files/{name}')
    def file(jid:str,name:str):
        if name not in FILES or status(jid)['status']!='completed':
            raise HTTPException(404,'Unknown export')
        path=s.DATA/'renders'/jid/name
        return FileResponse(path,headers={'X-SHA256':digest(path)})


def remote(s,jid,p,kind,opts,cfg):
    base=cfg.image_url.rstrip('/')
    if not cfg.bridge_token or not base.startswith(('https://','http://127.0.0.1:')):
        raise ValueError('Paste the private ONE-PASTE link from the new notebook.')
    def call(path,method='GET',**kw):
        headers={**s.headers(cfg),**kw.pop('headers',{})}
        r=requests.request(method,base+'/cloud/'+path,headers=headers,timeout=(15,300),allow_redirects=False,**kw)
        if r.status_code in (429,502,503,504):
            raise requests.ConnectionError(f'Colab temporarily unavailable (HTTP {r.status_code})')
        if not 200<=r.status_code<300:
            raise RuntimeError(f'Colab processing returned HTTP {r.status_code}. Check the current notebook and link.')
        return r
    def download(route,path,expected=None):
        path.parent.mkdir(exist_ok=True,parents=True)
        tmp=path.with_name(uuid.uuid4().hex+'.part')
        try:
            for attempt in range(3):
                try:
                    with call(route,stream=True) as r,tmp.open('wb') as f:
                        for block in r.iter_content(1024**2):
                            s.checkpoint(jid)
                            f.write(block)
                    if digest(tmp)!=(expected or r.headers.get('X-SHA256')):
                        raise requests.ConnectionError('Incomplete Colab file')
                    tmp.replace(path)
                    return
                except requests.RequestException:
                    if attempt==2:
                        raise
        finally:
            tmp.unlink(missing_ok=True)
    path='jobs/'+valid(jid)
    body=dict(kind=kind,project=p.model_dump(),options=opts,preferences=cfg.model_dump(
        include={'voice_gender','speech_rate','image_quality'}))
    sent=set(referenced(body['project']))
    s.event(jid,'Colab','running',f'Preparing {len(sent)} media files for your Colab runtime.',1)
    for key in sent:
        s.checkpoint(jid)
        meta,src=s.asset(key)
        sha=digest(src)
        if call('meta/'+key).json().get('sha256')!=sha:
            with src.open('rb') as f:
                call('media/'+key,'PUT',data=f,headers={'X-Extension':meta['extension'],'X-SHA256':sha})
    try:
        for attempt in range(3):
            try:
                call(path,'POST',json=body)
                break
            except requests.RequestException:
                if attempt==2:
                    raise
                time.sleep(2)
        last=None
        failures=0
        while True:
            s.checkpoint(jid)
            try:
                job=call(path).json()
                failures=0
            except requests.RequestException:
                failures+=1
                if failures>40:
                    raise
                time.sleep(3)
                continue
            if job['status']=='completed':
                break
            if job['status']!='running':
                raise RuntimeError(job.get('error') or 'Colab job stopped.')
            if job['events'] and job['events'][-1]!=last:
                last=job['events'][-1]
                s.event(jid,'Colab · '+last['agent'],last['status'],last['message'],min(93,job['progress']))
            time.sleep(3)
        result=job['result']
        s.event(jid,'Colab','running','Downloading and verifying output files.',96)
        output_ids=set(referenced(result))-sent
        for key in output_ids:
            meta=call('meta/'+key).json()
            if meta.get('id')!=key or meta.get('extension') not in EXT:
                raise RuntimeError('Invalid Colab asset')
            download('media/'+key,s.path_for('assets',key,meta['extension']),meta.pop('sha256'))
            s.write_json(s.path_for('assets',key),meta)
        if kind in ('render','generate','dub','presenter_test'):
            names=['final.mp4']
            if kind!='presenter_test':
                names+=['metadata.json','captions.srt']
                names.extend(s.auto_specialists.FILES[k][0] for k in result.get('extras',{}))
            for name in names:
                download(path+'/files/'+name,s.DATA/'renders'/jid/name)
        project=result.get('project',result)
        if kind!='edit' and project.get('id')==p.id:
            s.write_json(s.path_for('projects',p.id),s.Project.model_validate(project).model_dump())
        return result
    except Exception:
        if s.JOBS[jid].get('cancel_requested'):
            try:
                call(path+'/cancel','POST')
            except Exception:
                pass
        raise


def session_key(cfg):
    return hashlib.sha256(json.dumps([cfg.image_url,cfg.bridge_token]).encode()).hexdigest()

def restore(s,job,path):
    try:
        cfg=s.settings()
        value=json.loads(path.read_text('utf8'))
        if not cfg.cloud_jobs or value['session']!=session_key(cfg):
            return False
        p=s.Project.model_validate(value['project'])
        if p.id!=job['project_id']:
            return False
        opts=value['options']
    except (OSError,KeyError,ValueError,TypeError):
        return False
    s.JOBS[job['id']]=job
    s.POOL.submit(s.worker,job['id'],lambda jid,project:remote(s,jid,project,job['kind'],opts,cfg),p)
    return True
