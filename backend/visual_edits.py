"""Non-destructive visual edits. Render a new asset, retaining original source audio."""
import math
import re
import subprocess
import tempfile
import uuid
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HUES = {'yellow':43, 'gold':37, 'red':0, 'green':85, 'blue':160, 'pink':232, 'purple':195}


def locate(frame, color, previous):
    small = frame.resize((256, round(256*frame.height/frame.width)))
    h,s,v = np.asarray(small.convert('HSV'),dtype=np.int16).transpose(2,0,1)
    diff = abs(h-HUES[color])
    mask = (np.minimum(diff,256-diff)<(7 if color=='yellow' else 11)) & (s>145) & (v>175)
    candidates = []
    for y,x in zip(*np.nonzero(mask)):
        if not mask[y,x]:
            continue
        stack=[(int(x),int(y))]
        mask[y,x]=False
        left=right=int(x)
        top=bottom=int(y)
        n=0
        while stack:
            i,j=stack.pop()
            left,right,top,bottom=min(left,i),max(right,i),min(top,j),max(bottom,j)
            n+=1
            for a,b in ((i-1,j),(i+1,j),(i,j-1),(i,j+1)):
                if 0<=a<small.width and 0<=b<small.height and mask[b,a]:
                    mask[b,a]=False
                    stack.append((a,b))
        w,h=right-left+1,bottom-top+1
        if n<30 or not .45<w/h<2 or n<.24*w*h or max(w,h)>100:
            continue
        point=((left+right+1)/2,(top+bottom+1)/2,max(w,h))
        distance=math.dist(previous[:2],point[:2]) if previous else 0
        if previous and (distance>max(12,previous[2]) or not .55<point[2]/previous[2]<1.75):
            continue
        candidates.append((n/(1+distance),point))
    if not candidates:
        raise ValueError('Lost the colour target. Choose a shorter shot with one clear, bright object.')
    if not previous and len(candidates)>1 and sorted(candidates)[-2][0]>.65*max(candidates)[0]:
        raise ValueError('Several similar objects found. Choose a shot with a single distinct colour target.')
    return max(candidates)[1]


@lru_cache(maxsize=8)
def sphere(kind):
    y,x=np.mgrid[-1:1:360j,-1:1:360j]
    z=np.sqrt(np.maximum(0,1-x*x-y*y))
    light=np.clip(.34-.42*x-.62*y+.58*z,.16,1.15)
    base=np.array([74,189,255] if kind=='planet' else [255,68,100])
    if kind=='planet':
        light*=1+.12*np.sin(23*y+3*x+2*z)+.07*np.cos(48*y+6*x)
    shine=np.exp(-((x+.37)**2+(y+.48)**2)*24)
    rgb=np.clip(base*light[:,:,None]+shine[:,:,None]*150,0,255)
    return Image.fromarray(np.dstack((rgb,255*(z>0))).astype('uint8'))


def generated_sprite(studio,kind,folder):
    path=folder/'replacement.png'
    import cv2 as cv
    # A connected backdrop matte preserves green foliage and interior details.
    background='blue' if re.search(r'green|plant|leaf|flower|succulent|tree',kind,re.I) else 'green'
    studio.image_asset('One isolated '+kind+', centred, complete silhouette with a clear margin, realistic product photograph, diffuse light, no cast shadow',
                       'solid pure '+background+' chroma key background, no text','1:1',path)
    with Image.open(path) as source:
        sprite=source.convert('RGBA')
    rgb=np.array(sprite,dtype=np.float32)
    alpha=rgb[:,:,3].astype(np.uint8)
    if np.min(alpha)>240:
        pixels=rgb[:,:,:3]
        edges=np.concatenate((pixels[0],pixels[-1],pixels[:,0],pixels[:,-1]))
        key=np.median(edges,axis=0)
        distance=np.linalg.norm(pixels-key,axis=2)
        candidates=(distance<80).astype(np.uint8)
        _,labels=cv.connectedComponents(candidates)
        outside=np.unique(np.r_[labels[0],labels[-1],labels[:,0],labels[:,-1]])
        backdrop=np.isin(labels,outside[outside!=0])
        alpha=np.where(backdrop,np.clip((distance-44)*7,0,255),255).astype(np.uint8)
        alpha=cv.GaussianBlur(alpha,(3,3),.7)
    if not .04 < np.mean(alpha>128) < .90:
        raise ValueError('Could not isolate the generated object. Try a clearer object description.')
    sprite.putalpha(Image.fromarray(alpha))
    return sprite.crop(sprite.getbbox())


def replace(frame, point, kind, custom=None):
    x,y,size=point
    scale=frame.width/256
    r=round(size*scale*.66)
    x,y=round(x*scale),round(y*scale)
    if custom is not None:
        # Soften the tracked area under transparent parts of the generated cutout.
        box=(x-r,y-r,x+r,y+r)
        mask=Image.new('L',(2*r,2*r))
        ImageDraw.Draw(mask).ellipse((0,0,2*r,2*r),255)
        patch=frame.crop(box).filter(ImageFilter.GaussianBlur(r*.65))
        frame.paste(patch,box,mask.filter(ImageFilter.GaussianBlur(max(1,r*.12))))
        obj=custom.copy()
        obj.thumbnail((3*r,3*r),Image.Resampling.LANCZOS)
        frame.paste(obj,(x-obj.width//2,y-obj.height//2),obj)
        return
    sprite=sphere(kind).resize((2*r,2*r),Image.Resampling.LANCZOS)
    frame.paste(sprite,(x-r,y-r),sprite)
    if kind=='planet':
        d=ImageDraw.Draw(frame)
        d.arc((x-1.55*r,y-.42*r,x+1.55*r,y+.42*r),-29,209,fill='#fff2bb',width=max(2,r//10))


def track(studio,jid,source,scene,path,color,kind,w,h,boxes=None):
    ff=studio.ENV['FFMPEG_PATH']
    rider=None
    if color in ('closest car','nearest car') and kind in ('bike','motorcycle','motorbike') and boxes and max(next(iter(boxes.values())))>1:
        from road_edit import Rider
        rider=Rider(boxes)
    from object_compositor import Compositor, sprite
    custom=None if rider or kind in ('ball','planet') else sprite(studio,kind,path.parent,generated_sprite)
    compositor=Compositor(custom) if custom is not None and boxes else None
    size=w*h*3
    with subprocess.Popen([ff,'-v','error','-ss',str(scene.start),'-i',str(source),'-t',str(scene.end-scene.start),
            '-vf',f'scale={w}:{h},fps=30','-pix_fmt','rgb24','-f','rawvideo','-'],stdout=subprocess.PIPE) as reader, \
         subprocess.Popen([ff,'-v','error','-f','rawvideo','-s',f'{w}x{h}','-pix_fmt','rgb24','-r','30','-i','-',
            '-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p',str(path)],stdin=subprocess.PIPE) as writer:
        point=None
        index=0
        try:
            while data:=reader.stdout.read(size):
                studio.checkpoint(jid)
                frame=Image.frombytes('RGB',(w,h),data)
                if rider:
                    frame=rider.apply(frame,index)
                    point=True
                elif boxes is None:
                    point=locate(frame,color,point)
                    replace(frame,point,kind,custom)
                elif index in boxes:
                    from vision_editor import composite
                    frame=compositor.render(frame,boxes[index]) if compositor else composite(frame,boxes[index],kind,custom)
                    point=True
                index+=1
                writer.stdin.write(frame.tobytes())
            writer.stdin.close()
            if reader.wait() or writer.wait() or not point:
                raise ValueError('Cannot decode or encode this shot.')
        finally:
            for proc in (reader,writer):
                if proc.poll() is None:
                    proc.kill()


def create(studio,jid,project,scene,changes,boxes=None):
    from animation import render, theme
    meta,source=studio.asset(scene.asset_id)
    length=scene.end-scene.start
    if not .2<=length<=15.001 or scene.end>meta['duration']+.01:
        raise ValueError('Choose 0.2–15 source seconds within one video clip.')
    ff=studio.ENV['FFMPEG_PATH']
    ident=uuid.uuid4().hex
    output=studio.path_for('assets',ident,'.mp4')
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        shot=Path(folder)/'shot.mp4'
        if 'replace' in changes:
            color,kind=changes['replace']
            stream=next(s for s in studio.probe(source)['streams'] if s['codec_type']=='video')
            w,h=stream['width'],stream['height']
            if any(int(t.get('rotation',0))%180 for t in stream.get('side_data_list',[])):
                w,h=h,w
            scale=min(1,1920/max(w,h))
            studio.event(jid,'Object tracking','running',f'Tracking {color} and compositing {kind}',15)
            track(studio,jid,source,scene,shot,color,kind,2*round(w*scale/2),2*round(h*scale/2),boxes)
        else:
            prompt=changes['footage']
            ratio=project.aspect_ratio
            w,h={'16:9':(1280,720),'9:16':(720,1280),'1:1':(960,960)}[ratio]
            studio.event(jid,'Footage','running','Generating cutaway footage',15)
            if re.search(r'\b3d\b',prompt,re.I) and theme(prompt) in ('space','robot'):
                render(ff,shot,'3d',w,h,length,prompt,lambda:studio.checkpoint(jid))
            else:
                _,profile=studio.motion_service(project.motion_preset,True)
                image=None
                if profile.get('image_to_video'):
                    image=Path(folder)/'key.png'
                    studio.image_asset(prompt,project.style,ratio,image)
                studio.motion_asset(jid,prompt,project.style,ratio,shot,project.motion_preset,source_image=image)
        studio.checkpoint(jid)
        studio.run([ff,'-v','error','-stream_loop','-1','-i',str(shot),'-ss',str(scene.start),'-i',str(source),
            '-map','0:v:0','-map','1:a:0?','-vf','scale=out_range=tv,format=yuv420p,setsar=1','-color_range','tv','-t',str(length),'-c:v','libx264','-crf','16','-preset','veryfast',
            '-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(output)])
        info=studio.probe(output)
        if not any(s['codec_type']=='video' for s in info['streams']) or float(info['format']['duration'])<length-.05:
            raise ValueError('Generated video failed duration validation.')
        studio.write_json(studio.path_for('assets',ident),dict(id=ident,name='Edited shot',extension='.mp4',
            kind='video',duration=length,has_audio=any(s['codec_type']=='audio' for s in info['streams'])))
        words=[]
        for word in scene.caption_words:
            if word.end>scene.start and word.start<scene.end:
                words.append(word.model_copy(update={'start':max(0,word.start-scene.start),'end':min(length,word.end-scene.start)}))
        return scene.model_copy(update=dict(asset_id=ident,start=0.,end=length,rendered_asset=None,caption_words=words))

