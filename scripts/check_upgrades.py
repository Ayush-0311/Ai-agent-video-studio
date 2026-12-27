from pathlib import Path
import tempfile,sys,time
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'backend'))
import main,studio
out=root/'output'
with tempfile.TemporaryDirectory(dir=out) as tmp:
    folder=Path(tmp)
    args=(main.FFMPEG_PATH,folder,folder,'3d',640,360,2,'wave | teal alien with visor jetpack and antenna forest none day',lambda:None,(None,1))
    for step in range(2):
        start=time.monotonic()
        video=studio.cached_animation(*args)
        print(step,time.monotonic()-start,studio.probe(video)['format']['duration'])
    import shutil
    shutil.copyfile(video,out/'Orbit-wave.mp4')
    studio.run([main.FFMPEG_PATH,'-y','-v','error','-ss','0.6','-i',str(video),'-frames:v','1',str(out/'Orbit-wave.jpg')])
