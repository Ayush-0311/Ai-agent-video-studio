"""Install the embedded SmartEdit modules. The desktop never sends code."""
import base64, io, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path

def attach(app, archive, base, token, model, ltx=False):
    root=Path('/content/smartedit-studio')
    root.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(archive))) as z:
        z.extractall(root)
    sys.path.insert(0,str(root/'backend'))
    import studio, cloud_jobs
    cloud_jobs.mount(app,studio,base,token,model)
    studio.ENV['cloud_nvenc']=studio.local_gpu.hardware(studio.ENV['FFMPEG_PATH'])['nvenc']
    studio.ENV['cloud_ltx']=ltx
    studio.animation.cartoon.render=character
    return studio.ENV['cloud_nvenc']

def character(ff,path,w,h,seconds,brief,check,speech):
    import cartoon, numpy as np
    from playwright.sync_api import sync_playwright
    n=max(2,round(seconds*24))
    spec=dict(cartoon.describe(brief),w=w,h=h,count=n,seconds=seconds)
    if speech and speech[0]:
        raw=subprocess.check_output([ff,'-v','error','-i',str(speech[0]),'-af',f'atempo={speech[1]}','-ar','12000','-ac','1','-f','f32le','-'])
        samples=np.frombuffer(raw,'<f4')[:n*500]
        spec['speech']=np.clip(np.sqrt((np.pad(samples,(0,n*500-len(samples))).reshape(n,500)**2).mean(axis=1))*6,0,1).tolist()
    if '.glb' in brief.lower():
        raise ValueError('Use desktop rendering for custom GLB files.')
    root=cartoon.ROOT
    if not (root/'browser-ready').exists():
        subprocess.run([sys.executable,'-m','playwright','install','--with-deps','chromium'],check=True,timeout=600)
        (root/'browser-ready').touch()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=['--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=browser.new_page()
        def route(req):
            from urllib.parse import urlsplit
            name=urlsplit(req.request.url).path.lstrip('/')
            file=(root/name).resolve()
            if not file.is_relative_to(root) or file.suffix not in ('.html','.js','.mjs') or not file.is_file():
                return req.abort()
            req.fulfill(path=file,content_type='text/html' if file.suffix=='.html' else 'text/javascript')
        page.route('**/*',route)
        page.goto('http://studio.invalid/scripts/cartoon.html')
        page.evaluate('(spec)=>window.start(spec)',spec)
        with subprocess.Popen([ff,'-y','-v','error','-r','24','-f','mjpeg','-i','pipe:0','-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p',str(path)],stdin=subprocess.PIPE) as proc:
            for i in range(n):
                check()
                proc.stdin.write(base64.b64decode(page.evaluate('(i)=>window.drawFrame(i)',i)))
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError('Cloud cartoon encoding failed')
        browser.close()

