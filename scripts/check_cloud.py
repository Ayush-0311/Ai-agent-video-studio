"""Exercise the actual notebook payload over authenticated loopback HTTP."""
from pathlib import Path
import os,sys,json,base64,tempfile,subprocess,socket,time,uuid,zipfile,io,hashlib
root=Path(__file__).resolve().parents[1]
if len(sys.argv)>1:
    sys.path.insert(0,str(Path.cwd()/'backend'))
    import studio,cloud_jobs,uvicorn
    from fastapi import FastAPI,Request
    from fastapi.responses import JSONResponse
    app=FastAPI()
    @app.middleware('http')
    async def auth(request:Request,call_next):
        if request.headers.get('authorization')!='Bearer sample':
            return JSONResponse({},status_code=401)
        return await call_next(request)
    cloud_jobs.mount(app,studio,'http://127.0.0.1:'+sys.argv[1],'sample','fake')
    studio.ENV['FFMPEG_PATH']=sys.argv[2]
    uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[1]),log_level='warning')
    sys.exit()
sys.path.insert(0,str(root/'backend'))
sys.path.insert(0,str(root/'colab'))
import main,studio,cloud_jobs,SmartEdit_Colab as notebook,requests
from unittest.mock import patch
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as d, patch.object(studio,'DATA',Path(d)/'pc'),patch.object(studio,'JOBS',{}):
    remote=Path(d)/'remote'
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(notebook.STUDIO_ARCHIVE))) as z:
        z.extractall(remote)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    base='http://127.0.0.1:'+str(port)
    proc=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),str(port),str(main.FFMPEG_PATH)],cwd=remote)
    try:
        for _ in range(50):
            if proc.poll()!=None: raise RuntimeError('bridge failed')
            try:
                assert requests.get(base+'/cloud/jobs/0',timeout=1).status_code==401
                break
            except requests.ConnectionError:time.sleep(.3)
        link=base+'/#smartedit='+base64.urlsafe_b64encode(json.dumps(dict(token='sample',model='fake',cloud_jobs=1)).encode()).decode()
        cfg=studio.Settings(ollama_url=link)
        assert cfg.cloud_jobs
        studio.write_json(studio.DATA/'settings.json',cfg.model_dump())
        client=TestClient(main.app)
        file=root/'output'/'Orbit-wave.mp4'
        if not file.exists():
            file=Path(d)/'clip.mp4'
            studio.run([main.FFMPEG_PATH,'-v','error','-f','lavfi','-i','testsrc2=s=320x180:d=2',str(file)])
        asset=client.post('/api/studio/assets',files={'file':(file.name,file.read_bytes())}).json()
        p=studio.Project(narration=False,resolution='720p',scenes=[studio.Scene(asset_id=asset['id'],media_kind='video',end=2,text='Hello from SmartEdit')])
        def wait(resp):
            resp.raise_for_status()
            jid=resp.json().get('job_id') or resp.json()['id']
            for _ in range(300):
                job=client.get('/api/studio/jobs/'+jid).json()
                if job['status']=='completed':return job['result']
                if job['status']!='running':raise RuntimeError(job.get('error'))
                time.sleep(.4)
            raise TimeoutError()
        edit=wait(client.post('/api/studio/edit',json=dict(project=p.model_dump(),command='mute audio')))
        assert edit['project']['scenes'][0]['mute']
        result=wait(client.post('/api/studio/render',json=edit['project']))
        dest=root/'output/Cloud-loopback.mp4'
        dest.write_bytes(client.get(result['video_url']).content)
        assert 'Hello from SmartEdit' in client.get(result['subtitles_url']).text
        assert cloud_jobs.digest(dest)==cloud_jobs.digest(next(remote.rglob('final.mp4')))
        assert studio.asset(result['scene_assets'][0]['asset_id'])[1].is_file()
        previous=next(j for j in studio.JOBS.values() if j['kind']=='render')
        jid=previous['id']
        pending=studio.path_for('pending',jid)
        studio.write_json(pending,dict(session='wrong',project=edit['project'],options={}))
        assert not cloud_jobs.restore(studio,previous,pending)
        studio.write_json(pending,dict(session=cloud_jobs.session_key(cfg),project=edit['project'],options={}))
        before=(remote/'backend/studio-data/renders'/jid/'final.mp4').stat().st_mtime_ns
        previous.update(status='running')
        assert cloud_jobs.restore(studio,previous,pending)
        for _ in range(100):
            if previous['status']!='running':break
            time.sleep(.2)
        assert previous['status']=='completed' and (remote/'backend/studio-data/renders'/jid/'final.mp4').stat().st_mtime_ns==before
        print('PASS reattach without rerender, reject wrong session')
        print('PASS upload, auth, edit, render, SHA256, SRT, editable clip, duration',studio.probe(dest)['format']['duration'])
    finally:
        proc.terminate()
        proc.wait()

