"""Local dialogue separation and automatic active-speaker lip sync."""
from pathlib import Path
import hashlib
import subprocess
import uuid
import numpy as np

CACHE=Path(__file__).resolve().parent/'studio-data/cache/dub-models'
REV='728b9659bd9691bf32cbf7f61af478d94b7ba81e'
HASHES={'kim_vocal_2':'fbde1fd7d35a6b1785add2225ce03255a01ccef6c8a5fb7b2ccd4e0c1e9097f7',
        'wav2lip_gan_96':'8e804de2ae264fdfad607339846dabcc728d84191e2fc3433b156c40c83f906c'}


def model(name,check):
    import requests
    import onnxruntime as ort
    CACHE.mkdir(parents=True,exist_ok=True)
    path=CACHE/(name+'.onnx')
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=HASHES[name]:
        tmp=CACHE/uuid.uuid4().hex
        try:
            url=f'https://huggingface.co/facefusion/models-3.0.0/resolve/{REV}/{name}.onnx'
            with requests.get(url,stream=True,timeout=(15,120)) as response,tmp.open('wb') as out:
                response.raise_for_status()
                for block in response.iter_content(262144):
                    check()
                    out.write(block)
            if hashlib.sha256(tmp.read_bytes()).hexdigest()!=HASHES[name]:
                raise ValueError('Dubbing model verification failed. Please retry.')
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=4
    return ort.InferenceSession(str(path),sess_options=opts,providers=['CPUExecutionProvider'])


def separate(samples,net):
    n=7680
    hop=1024
    window=np.hanning(n+1)[:-1].astype('float32')
    padded=np.pad(samples.T,((0,0),(n//2,n//2)))
    frames=np.lib.stride_tricks.sliding_window_view(padded,n,axis=1)[:,::hop]
    spectrum=np.fft.rfft(frames*window,axis=-1)[:,:,:3072].transpose(0,2,1)
    inputs=np.stack([spectrum.real,spectrum.imag],axis=1).reshape(1,4,3072,256).astype('float32')
    inputs[:,:,:3]=0
    pred=net.run(None,{'input':inputs})[0].reshape(2,2,3072,256)
    signal=np.fft.irfft((pred[:,0]+1j*pred[:,1]).transpose(0,2,1),n=n)*window
    vocals=np.zeros_like(padded)
    norm=np.zeros(padded.shape[1],np.float32)
    for i in range(256):
        span=slice(i*hop,i*hop+n)
        vocals[:,span]+=signal[:,i]
        norm[span]+=window**2
    return (vocals/np.maximum(norm,1e-6))[:,n//2:-n//2].T


def soundtrack(studio,jid,source,folder,voice,duration):
    ff=studio.ENV['FFMPEG_PATH']
    check=lambda:studio.checkpoint(jid)
    studio.event(jid,'Soundtrack','running','Separating speech from music and sound effects.',66)
    net=model('kim_vocal_2',check)
    raw=folder/'original.f32'
    studio.run([ff,'-y','-v','error','-i',str(source),'-vn','-ar','44100','-ac','2','-f','f32le',str(raw)])
    bed=folder/'background.f32'
    size=255*1024
    margin=12*1024
    stride=size-2*margin
    with raw.open('rb') as f,bed.open('wb') as out:
        total=raw.stat().st_size//8
        for pos in range(0,total,stride):
            check()
            start=max(0,pos-margin)
            f.seek(start*8)
            data=np.fromfile(f,dtype='<f4',count=2*(size-max(0,margin-pos))).reshape(-1,2)
            left=max(0,margin-pos)
            chunk=np.pad(data,((left,size-left-len(data)),(0,0)))
            background=chunk-separate(chunk,net)
            background[margin:margin+min(stride,total-pos)].astype('<f4').tofile(out)
    mixed=folder/'mixed.wav'
    studio.run([ff,'-y','-v','error','-i',str(voice),'-f','f32le','-ar','44100','-ac','2','-i',str(bed),
                '-filter_complex','[0:a][1:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.96:level=false:latency=true',
                '-t',str(duration),'-ar','48000',str(mixed)])
    raw.unlink()
    bed.unlink()
    return mixed


def mel(samples):
    # Wav2Lip uses 80 mel channels and a 200-sample step at 16 kHz.
    pre=np.r_[samples[0],samples[1:]-.97*samples[:-1]]
    frames=np.lib.stride_tricks.sliding_window_view(np.pad(pre,400,mode='reflect'),800)[::200]
    spec=np.abs(np.fft.rfft(frames*np.hanning(801)[:-1],axis=1))
    def hz(m):
        return np.where(m<15,m*200/3,1000*np.exp((m-15)*np.log(6.4)/27))
    edges=hz(np.linspace(55*3/200,15+27*np.log(7.6)/np.log(6.4),82))
    freq=np.arange(401)*20
    bank=np.maximum(0,np.minimum((freq-edges[:-2,None])/np.diff(edges)[:-1,None],
                          (edges[2:,None]-freq)/np.diff(edges)[1:,None]))*2/(edges[2:]-edges[:-2])[:,None]
    db=20*np.log10(np.maximum(1e-5,bank@spec.T))-20
    return np.clip(4+db*.08,-4,4).astype('float32')


class SpeakerTracker:
    # Track normalized mouth motion relative to cheek/eye movement.
    def __init__(self):
        self.previous=[]
        self.group_hold=6

    def choose(self, gray, faces):
        import cv2 as cv
        tracks=[]
        remaining=list(self.previous)
        for box in faces:
            x,y,w,h=map(int,box)
            crop=cv.resize(gray[y:y+h,x:x+w],(64,64))
            center=np.array([x+w/2,y+h/2])
            score=0.
            if remaining:
                j=min(range(len(remaining)),key=lambda i:np.linalg.norm(remaining[i][0]-center))
                old,img,history,_=remaining[j]
                if np.linalg.norm(old-center)<w*.25:
                    remaining.pop(j)
                    delta=cv.absdiff(crop,img)
                    mouth=delta[41:55,19:45].mean()
                    baseline=delta[18:37,10:54].mean()
                    if baseline<30:
                        score=.80*history+.20*(max(0,mouth-baseline)+.24*min(mouth,12))
            tracks.append((center,crop,score,box))
        self.previous=sorted(tracks,key=lambda row:-row[2])
        self.group_hold=12 if len(faces)>1 else max(0,self.group_hold-1)
        if len(faces)==1 and (not self.group_hold or tracks[0][2]>1.45):
            return np.asarray(faces[0])
        if len(faces)>1 and self.previous[0][2]>max(1.45,1.6*self.previous[1][2]):
            return np.asarray(self.previous[0][3])
        return None


def lips(studio,jid,source,folder,voice,duration):
    import cv2 as cv
    ff=studio.ENV['FFMPEG_PATH']
    check=lambda:studio.checkpoint(jid)
    studio.event(jid,'Lip sync','running','Matching visible mouths to the isolated dubbed voice.',68)
    net=model('wav2lip_gan_96',check)
    samples=np.frombuffer(studio.run([ff,'-v','error','-i',str(voice),'-ar','16000','-ac','1','-f','f32le','-']),'<f4')
    features=np.pad(mel(samples),((0,0),(0,16)),mode='edge')
    cascade=cv.CascadeClassifier(cv.data.haarcascades+'haarcascade_frontalface_default.xml')
    dest=folder/'synced.mp4'
    stream=next(s for s in studio.probe(source)['streams'] if s['codec_type']=='video')
    w,h=stream['width'],stream['height']
    if any(int(t.get('rotation',0))%180 for t in stream.get('side_data_list',[])):
        w,h=h,w
    w,h=w//2*2,h//2*2
    tracker=SpeakerTracker()
    multi=ambiguous=0
    energy=np.pad(samples,(0,(-len(samples))%640)).reshape(-1,640)
    voiced_frames=np.sqrt((energy**2).mean(axis=1))>.003
    prev=None
    done=0
    voiced=0
    y,x=np.mgrid[0:96,0:96]
    mask=np.clip((1-((x-48)/34)**2-((y-69)/21)**2)*2,0,1).astype('float32')
    with subprocess.Popen([ff,'-v','error','-i',str(source),'-vf',f'fps=25,scale={w}:{h}','-pix_fmt','bgr24','-f','rawvideo','-'],stdout=subprocess.PIPE) as reader, \
         subprocess.Popen([ff,'-v','error','-y','-f','rawvideo','-s',f'{w}x{h}','-r','25','-pix_fmt','bgr24','-i','-','-c:v','libx264','-crf','16','-preset','veryfast','-pix_fmt','yuv420p',str(dest)],stdin=subprocess.PIPE) as writer:
        index=0
        try:
            while data:=reader.stdout.read(w*h*3):
                check()
                frame=np.frombuffer(data,np.uint8).reshape(h,w,3).copy()
                scale=min(1,640/max(w,h))
                gray=cv.resize(cv.cvtColor(frame,cv.COLOR_BGR2GRAY),None,fx=scale,fy=scale)
                faces=cascade.detectMultiScale(gray,1.1,5,minSize=(38,38))
                active=bool(voiced_frames[max(0,index-2):index+3].any())
                chosen=tracker.choose(gray,faces)
                if active and len(faces)>1:
                    if chosen is None:
                        ambiguous+=1
                    else:
                        multi+=1
                voiced+=int(bool(active))
                if chosen is not None:
                    box=chosen/scale
                    if prev is not None and np.linalg.norm(prev[:2]-box[:2])<box[2]*.15:
                        box=.65*prev+.35*box
                    prev=box
                    a,b,c,d=map(int,box)
                    r,t=min(w,a+c),min(h,b+d+round(d*.06))
                    if active:
                        crop=cv.resize(frame[b:t,a:r],(96,96)).astype('float32')/255
                        face=np.concatenate([crop.copy(),crop],axis=2)
                        face[48:,:,:3]=0
                        offset=int(index*80/25)
                        pred=net.run(None,{'source':features[None,None,:,offset:offset+16],
                                            'target':face.transpose(2,0,1)[None]})[0][0].transpose(1,2,0)
                        opacity=cv.resize(mask,(r-a,t-b))[:,:,None]
                        mouth=cv.resize(pred,(r-a,t-b),interpolation=cv.INTER_CUBIC)
                        frame[b:t,a:r]=np.clip(frame[b:t,a:r]*(1-opacity)+mouth*255*opacity,0,255)
                        done+=1
                else:
                    prev=None
                writer.stdin.write(frame.tobytes())
                index+=1
            writer.stdin.close()
            if reader.wait() or writer.wait() or abs(index/25-duration)>.15:
                raise ValueError('Lip sync video failed duration validation.')
        finally:
            for proc in (reader,writer):
                if proc.poll() is None:proc.kill()
    if not done:
        studio.event(jid,'Lip sync','skipped','No clear active speaker. Keeping original frames.',69)
        return source,{'synced_frames':0,'speech_frames':voiced,'multi_face_synced':multi,'ambiguous_frames':ambiguous,'skipped':'No clear active speaker'}
    return dest,{'synced_frames':done,'speech_frames':voiced,'multi_face_synced':multi,'ambiguous_frames':ambiguous,'fps':25}



def speaker_slots(studio,jid,source,parts):
    # Conservative two-seat interviews. Abstain when the face positions are unclear.
    import cv2 as cv
    cap=cv.VideoCapture(str(source))
    detector=cv.CascadeClassifier(cv.data.haarcascades+'haarcascade_frontalface_default.xml')
    seats=[]
    try:
        for part in parts:
            studio.checkpoint(jid)
            start=part['start']
            cap.set(cv.CAP_PROP_POS_MSEC,start*1000)
            tracker=SpeakerTracker()
            votes=[]
            for _ in range(min(28,int(part['seconds']*(cap.get(cv.CAP_PROP_FPS) or 25)))):
                ok,frame=cap.read()
                if not ok:
                    break
                scale=min(1,640/max(frame.shape[:2]))
                gray=cv.resize(cv.cvtColor(frame,cv.COLOR_BGR2GRAY),None,fx=scale,fy=scale)
                faces=detector.detectMultiScale(gray,1.1,5,minSize=(38,38))
                box=tracker.choose(gray,faces)
                if len(faces)==2 and box is not None:
                    centers=[(x+w/2)/gray.shape[1] for x,y,w,h in faces]
                    if min(centers)<.45 and max(centers)>.55:
                        votes.append(int(box[0]+box[2]/2>gray.shape[1]/2))
                if len(votes)>=8:
                    break
            seats.append(round(sum(votes)/len(votes)) if len(votes)>=5 and abs(sum(votes)/len(votes)-.5)>.25 else None)
    finally:
        cap.release()
    if not {0,1}.issubset(seats):
        return [0]*len(parts)
    first=next(i for i in seats if i is not None)
    return [int(i is not None and i!=first) for i in seats]
