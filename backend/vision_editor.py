"""Open-vocabulary shot detection and local tracking for visual edits."""
import hashlib
import os
import re
import threading
import uuid
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent/'studio-data'/'cache'/'owlvit'
REV = 'b75f4e52949639c3bb0b96546ea4149482f6e7ef'
FILES = {'onnx/model_quantized.onnx':'06af49bd5db977936bcddad2b45d0031072673517579d15b8cb42bf015a94156',
         'tokenizer.json':'50b24e94079fb11cb1503f65fef0ed08044186a1cd118c79683991554d9a5b23'}
LOCK = threading.Lock()


def weights(name):
    import requests
    ROOT.mkdir(parents=True,exist_ok=True)
    path=ROOT/Path(name).name
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==FILES[name]:
        return path
    tmp=ROOT/uuid.uuid4().hex
    try:
        url=f'https://huggingface.co/Xenova/owlvit-base-patch32/resolve/{REV}/{name}'
        with requests.get(url,stream=True,timeout=(15,120)) as response, tmp.open('wb') as out:
            response.raise_for_status()
            for block in response.iter_content(1024*256):
                out.write(block)
        if hashlib.sha256(tmp.read_bytes()).hexdigest()!=FILES[name]:
            raise ValueError('Vision model integrity check failed. Retry the download.')
        os.replace(tmp,path)
        return path
    finally:
        tmp.unlink(missing_ok=True)


@lru_cache(maxsize=1)
def detector():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    options=ort.SessionOptions()
    options.intra_op_num_threads=4
    return (ort.InferenceSession(str(weights('onnx/model_quantized.onnx')),sess_options=options,
                                 providers=['CPUExecutionProvider']),
            Tokenizer.from_file(str(weights('tokenizer.json'))))


def identify(image,subject):
    with LOCK:
        model,tok=detector()
    closest=subject=='closest car'
    if closest:subject='car'
    names=[subject,'a '+subject,'a cartoon '+subject,'a photo of a '+subject]
    ids=[tok.encode(q).ids for q in names]
    if max(map(len,ids))>16:
        raise ValueError('Use a shorter object name, such as tennis racket.')
    ids=np.array([q+[0]*(16-len(q)) for q in ids],dtype=np.int64)
    rgb=np.asarray(Image.fromarray(image).resize((768,768),Image.Resampling.BICUBIC),np.float32)
    pixels=((rgb/255-[.48145466,.4578275,.40821073])/[.26862954,.26130258,.27577711])
    logits,boxes=model.run(['logits','pred_boxes'],dict(input_ids=ids,attention_mask=(ids!=0).astype(np.int64),
                              pixel_values=pixels.astype('float32').transpose(2,0,1)[None]))
    scores=1/(1+np.exp(-np.clip(logits[0].max(axis=1),-60,60)))
    best=int(scores.argmax())
    if closest:
        choices=[j for j in np.flatnonzero(scores>.12) if boxes[0,j,2]<.60 and boxes[0,j,3]<.85]
        if not choices:return None
        best=max(choices,key=lambda j:boxes[0,j,2]*boxes[0,j,3])
        return float(scores[best]),tuple(map(float,boxes[0,best]))
    x,y,w,h=boxes[0,best]
    if min(w,h)<.012 or max(w,h)>.91:
        return None
    for i in np.flatnonzero(scores>scores[best]*.85):
        if abs(boxes[0,i,0]-x)>w or abs(boxes[0,i,1]-y)>h:
            return None
    return float(scores[best]),(float(x),float(y),float(w),float(h))


def parse(command):
    text=command.lower().strip(' .!')
    insert=re.fullmatch(r'(?:add|insert|generate) (?:a |an )?(.+?) (?:cutaway|shot) (?:when|where) (?:the )?(.+?) (?:appears|is visible)',text)
    if insert:
        return insert[2],'',insert[1]
    parts=re.split(r'\s*(?:,|;|\band\b|\baur\b|\bthen\b)\s*',text,maxsplit=1)
    match=re.fullmatch(r'(?:please )?replace (?:the )?(.+?) with (?:a |an |the )?(.+?)',parts[0])
    if not match:
        match=re.fullmatch(r'(.+?) (?:ki jagah|ko) (.+?)(?: se replace karo| lagao| laga do| bana do)',parts[0])
    if not match:
        return None
    subject,kind=match.groups()
    extra=''
    if len(parts)>1:
        shot=re.fullmatch(r'(?:add|generate|insert) (?:a |an )?(.+?) (?:cutaway|shot)(?: where appropriate)?|(.+?) ka shot (?:lagao|laga do)',parts[1])
        if not shot:
            return None
        extra=shot[1] or shot[2]
    if any(len(v)>160 for v in [subject,kind,extra]) or re.search(r'\b(?:face|background|audio|music|caption|text|voice)\b',subject):
        return None
    return subject,kind,extra


def scan(studio,jid,source,scene,subject):
    import cv2
    # Decode in display orientation and normalize timestamps to the same 30 fps as the compositor.
    import subprocess
    ff=studio.ENV['FFMPEG_PATH']
    duration=scene.end-scene.start
    frames=[]
    samples_rgb={}
    cuts=[0]
    with subprocess.Popen([ff,'-v','error','-ss',str(scene.start),'-i',str(source),'-t',str(duration),
            '-vf','fps=30,scale=480:270','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE) as proc:
        try:
            while data:=proc.stdout.read(480*270*3):
                studio.checkpoint(jid)
                rgb=np.frombuffer(data,np.uint8).reshape(270,480,3)
                gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
                if frames and cv2.absdiff(gray,frames[-1]).mean()>28:
                    cuts.append(len(frames))
                if (len(frames)-cuts[-1])%15==7:
                    samples_rgb[len(frames)]=rgb
                frames.append(gray)
            if proc.wait()!=0:
                raise ValueError('Could not decode the selected footage.')
        finally:
            if proc.stdout and proc.stdout.closed is False:
                proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
    cuts.append(len(frames))
    shots=[]
    for a,b in zip(cuts,cuts[1:]):
        if b-a<8:
            continue
        samples=list(range(a+7,b,15))
        anchors={}
        for i in samples:
            studio.checkpoint(jid)
            studio.event(jid,'Vision','running',f'Looking for {subject} at {i/30:.1f}s',5+int(52*i/len(frames)))
            if i not in samples_rgb:
                continue
            result=identify(samples_rgb[i],subject)
            if result and result[0]>=.012:
                anchors[i]=result
        anchors=consistent(anchors)
        strength=max((v[0] for v in anchors.values()),default=0.)
        if strength<.023:
            anchors.clear()
        shots.append((a,b,anchors,strength))
    return frames,shots


def consistent(anchors):
    if len(anchors)<3:
        return anchors if len(anchors)==2 or all(score>.08 for score,_ in anchors.values()) else {}
    median=np.median([box for _,box in anchors.values()],axis=0)
    return {i:(score,box) for i,(score,box) in anchors.items()
            if all(.5<=box[k]/median[k]<=1.85 for k in (2,3))
            and any(abs(j-i)<=45 and np.hypot(other[0]-box[0],other[1]-box[1])<.35
                    for j,(_,other) in anchors.items() if j!=i)}


def follow(frames,a,b,anchors):
    """Track in grayscale in both directions from detections. Never track across a cut."""
    import cv2
    points={}
    for i,(_,box) in anchors.items():
        x,y,w,h=np.array(box)*[480,270,480,270]
        for step in (-1,1):
            cx,cy=x,y
            for j in range(i,i+step*25,step):
                if not a<=j<b:
                    break
                if j!=i:
                    left,top=max(0,round(cx-w*.45)),max(0,round(cy-h*.45))
                    right,bottom=min(480,round(cx+w*.45)),min(270,round(cy+h*.45))
                    patch=frames[j-step][top:bottom,left:right]
                    if patch.size==0 or patch.std()<3:
                        break
                    l,t=max(0,left-15),max(0,top-15)
                    region=frames[j][t:bottom+15,l:right+15]
                    _,score,_,(dx,dy)=cv2.minMaxLoc(cv2.matchTemplate(region,patch,cv2.TM_CCOEFF_NORMED))
                    if score<.56:
                        break
                    cx+=dx+l-left
                    cy+=dy+t-top
                if j not in points or abs(j-i)<points[j][0]:
                    points[j]=(abs(j-i),(cx/480,cy/270,w/480,h/270))
    return {j:np.mean([points[k][1] for k in range(j-2,j+3) if k in points],axis=0)
            for j in points}



def composite(frame,box,kind,custom):
    import cv2
    from visual_edits import replace
    w,h=frame.size
    x,y,bw,bh=np.array(box)*[w,h,w,h]
    side=max(bw,bh)
    l,t=max(0,int(x-bw)),max(0,int(y-bh))
    r,b=min(w,int(x+bw)),min(h,int(y+bh))
    crop=np.array(frame.crop((l,t,r,b)))
    mask=np.zeros(crop.shape[:2],np.uint8)
    # Reconstruct the area under the new graphic from the immediate neighbourhood.
    cv2.rectangle(mask,(max(1,int(x-l-bw*.49)),max(1,int(y-t-bh*.49))),
                  (min(r-l-2,int(x-l+bw*.49)),min(b-t-2,int(y-t+bh*.49))),255,-1)
    small=cv2.resize(crop,(112,112))
    fill=cv2.inpaint(small,cv2.resize(mask,(112,112)),4,cv2.INPAINT_TELEA)
    alpha=Image.fromarray(cv2.GaussianBlur(mask,(9,9),2))
    frame.paste(Image.fromarray(cv2.resize(fill,(r-l,b-t))),(l,t),alpha)
    replace(frame,(x*256/w,y*256/w,side*256/w*.92),kind,custom)
    return frame


def execute(studio,jid,project,subject,kind,extra,selected='',span=None):
    from edit_agent import slice_timeline,duration
    from visual_edits import create
    if not 1<=len(subject)<=120 or len(kind)>160 or not (kind or extra) or len(extra)>500:
        raise ValueError('Use a short object and replacement description.')
    if not (ROOT/'model_quantized.onnx').exists():
        studio.event(jid,'Vision','running','Downloading OWL-ViT detector (158 MB)',1)
    start,end=span or (0,duration(project))
    if not 0<=start<end<=duration(project)+.000001:
        raise ValueError('Choose a time range within the video.')
    work=slice_timeline(project,start,end) if span else project.scenes
    pieces=[]
    cursor=start
    for scene in work:
        length=(scene.end-scene.start)/scene.speed
        if scene.media_kind=='video' and scene.asset_id and (not selected or scene.id==selected):
            meta,source=studio.asset(scene.asset_id)
            if scene.end>meta['duration']+.01:
                raise ValueError('The edit extends beyond source footage.')
            if subject in ('closest car','nearest car') and kind in ('bike','motorcycle','motorbike') and not extra and scene.end-scene.start<=10.1:
                import road_edit
                studio.event(jid,'Vision','running','Checking vehicle perspective',8)
                try:
                    track=road_edit.select(studio,jid,source,scene)
                except ValueError:
                    studio.event(jid,'Vision','running','Using general object tracking for this shot',9)
                else:
                    pieces.append((cursor,cursor+length,track,1.))
                    cursor+=length
                    continue
            offset=0.
            while offset < scene.end-scene.start-1e-6:
                # Avoid an undersized trailing window on a nearly exact boundary.
                step=min(30.,scene.end-scene.start-offset)
                if 0<scene.end-scene.start-offset-step<.5:
                    step+=scene.end-scene.start-offset-step
                chunk=scene.model_copy(update={'start':scene.start+offset,'end':min(scene.end,scene.start+offset+step)})
                studio.checkpoint(jid)
                frames,shots=scan(studio,jid,source,chunk,subject)
                base=cursor+offset/scene.speed
                chunk_length=(chunk.end-chunk.start)/scene.speed
                for a,b,anchors,score in shots:
                    if not anchors:
                        continue
                    points=follow(frames,a,b,anchors)
                    if len(points)<.55*(b-a):
                        continue
                    for lo in range(a,b,450):
                        hi=min(lo+450,b)
                        if hi-lo<7:
                            continue
                        boxes={i-lo:v for i,v in points.items() if lo<=i<hi}
                        if not boxes:
                            continue
                        left=base+lo/30/scene.speed
                        right=base+min(chunk_length,hi/30/scene.speed)
                        if b-hi==0 and abs(right-base-chunk_length)<.04:
                            right=base+chunk_length
                        pieces.append((left,right,boxes,score))
                del frames
                offset+=step
        cursor+=length
    if not pieces:
        raise ValueError('No reliable match for “'+subject+'”. Try an English object name or a clearer shot.')
    if len(pieces)>120:
        raise ValueError('More than 120 matching ranges. Select a shorter range.')
    cut=None
    if extra and not kind:
        cut=max(pieces,key=lambda p:p[3]*min(3,p[1]-p[0]))
        pieces=[cut]
    elif extra:
        # Use an interior matching shot after the strongest introduction, keeping the ending intact.
        candidates=pieces[1:-1] or pieces[1:]
        if not candidates:
            raise ValueError('No separate matching shot for a cutaway. Specify a time for the new footage.')
        cut=max(candidates,key=lambda p:p[3]*min(3,p[1]-p[0]))
    edits=[]
    before=0.
    result=[]
    for item in pieces:
        left,right,boxes,_=item
        result.extend(slice_timeline(project,before,left))
        part=slice_timeline(project,left,right)
        if len(part)!=1:
            raise ValueError('An object edit must stay inside one shot.')
        changes={'footage':extra} if item is cut else {'replace':[subject,kind]}
        studio.checkpoint(jid)
        result.append(create(studio,jid,project,part[0],changes,None if item is cut else boxes))
        edits.append(f'{left:.2f}–{right:.2f}s · '+(extra if item is cut else f'{subject} → {kind}'))
        before=right
    result.extend(slice_timeline(project,before,duration(project)))
    project.scenes=result
    studio.Project.model_validate(project.model_dump())
    return dict(status='applied',project=project.model_dump(),changes=edits,engine='OWL-ViT visual editor')

