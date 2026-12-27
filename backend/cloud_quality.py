"""Bounded postprocessing of generated shots. Never modifies imported originals."""
import hashlib
import subprocess
from functools import lru_cache
import cv2 as cv
import numpy as np
import requests

SHA='366b33f0084c7b3f2bf6724f0a2c77bca94fcec9d7b6d72389d330073b380d5c'

class Shuffle:
    def __init__(self,*args):pass
    def getMemoryShapes(self,inputs):
        n,c,h,w=inputs[0]
        return [[n,c//4,h*2,w*2]]
    def forward(self,inputs):
        x=inputs[0]
        n,c,h,w=x.shape
        return [x.reshape(n,2,2,c//4,h,w).transpose(0,3,4,1,5,2).reshape(n,c//4,h*2,w*2)]

@lru_cache(maxsize=1)
def model(folder):
    path=folder/'FSRCNN_x2.pb'
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=SHA:
        r=requests.get('https://raw.githubusercontent.com/Saafke/FSRCNN_Tensorflow/master/models/FSRCNN_x2.pb',timeout=30)
        r.raise_for_status()
        if hashlib.sha256(r.content).hexdigest()!=SHA:
            raise RuntimeError('Super-resolution weights failed verification.')
        path.write_bytes(r.content)
    cv.dnn_registerLayer('DepthToSpace',Shuffle)
    return cv.dnn.readNetFromTensorflow(str(path))

def upscale(net,frame):
    ycc=cv.cvtColor(frame,cv.COLOR_BGR2YCrCb)
    net.setInput(cv.dnn.blobFromImage(ycc[:,:,0],1/255.))
    y=net.forward()[0,0]
    large=cv.resize(ycc,None,fx=2,fy=2,interpolation=cv.INTER_CUBIC)
    large[:,:,0]=np.clip(y*255,0,255).astype(np.uint8)
    return cv.cvtColor(large,cv.COLOR_YCrCb2BGR)

def inspect(s,path,motion):
    raw=s.run([s.ENV['FFMPEG_PATH'],'-v','error','-i',str(path),'-vf',
        ('fps=4,' if motion else '')+'scale=96:54,format=gray','-frames:v','48','-f','rawvideo','-'])
    frames=np.frombuffer(raw,np.uint8).reshape(-1,54,96)
    if not len(frames) or np.mean(frames.mean(axis=(1,2))<6)>.75:
        return 'black frames'
    if motion and len(frames)>4 and np.abs(np.diff(frames.astype(float),axis=0)).mean()<.12:
        return 'frozen motion'
    return ''

def enhance(s,jid,path,cache):
    """Enhance only short generated motion, with scene-cut aware luminance smoothing."""
    with path.open('rb') as src:
        key=hashlib.file_digest(src,'sha256').hexdigest()
    out=cache/(key+'-enhance2.mp4')
    if out.is_file():
        return out
    cap=cv.VideoCapture(str(path))
    w,h,fps=[cap.get(x) for x in (3,4,5)]
    temp=out.with_suffix('.partial.mp4')
    try:
        if not fps or w*h>1024*768:
            return path
        net=model(cache)
        faces=cv.CascadeClassifier(cv.data.haarcascades+'haarcascade_frontalface_default.xml')
        vf='tpad=stop_mode=clone:stop_duration=0.15,minterpolate=fps=30:mi_mode=blend:scd=fdiff,format=yuv420p'
        last=None
        with subprocess.Popen([s.ENV['FFMPEG_PATH'],'-v','error','-y','-f','rawvideo','-s',f'{int(w)*2}x{int(h)*2}',
                '-pix_fmt','bgr24','-r',str(fps),'-i','-','-vf',vf,'-t',str(cap.get(7)/fps),
                '-c:v','libx264','-crf','16','-preset','veryfast',str(temp)],stdin=subprocess.PIPE) as encoder:
            while True:
                s.checkpoint(jid)
                ok,frame=cap.read()
                if not ok:break
                gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
                level=gray.mean()
                if last is None or abs(last-level)>16:
                    last=level
                last=.7*last+.3*level
                shift=np.clip(last-level,-4,4)
                frame=cv.addWeighted(frame,1,frame,0,shift)
                for x,y,a,b in faces.detectMultiScale(gray,1.2,6,minSize=(35,35)):
                    crop=frame[y:y+b,x:x+a]
                    crop[:]=cv.addWeighted(crop,1.22,cv.GaussianBlur(crop,(5,5),1),-.22,0)
                encoder.stdin.write(upscale(net,frame).tobytes())
            encoder.stdin.close()
            if encoder.wait():
                raise RuntimeError('Enhancement encoder failed')
        if abs(float(s.probe(temp)['format']['duration'])-float(s.probe(path)['format']['duration']))>.08:
            raise RuntimeError('Enhancement duration mismatch')
        temp.replace(out)
        return out
    finally:
        cap.release()
        temp.unlink(missing_ok=True)

