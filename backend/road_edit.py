"""Front-on vehicle replacement for a stationary overpass camera."""
from pathlib import Path
import cv2 as cv
import numpy as np
from PIL import Image


def candidates(ref,gray,features,frame):
    g=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
    p,ok,_=cv.calcOpticalFlowPyrLK(gray,g,features,None)
    if ok.sum()<10:
        raise ValueError('Cannot align the road. Use a fixed-camera shot.')
    matrix,_=cv.estimateAffinePartial2D(features[ok==1],p[ok==1])
    if matrix is None or abs(matrix[0,0]-1)>.06:
        raise ValueError('Use a steady front-facing traffic shot.')
    plate=cv.warpAffine(ref,matrix,(frame.shape[1],frame.shape[0]),borderMode=cv.BORDER_REPLICATE)
    mask=(cv.absdiff(frame,plate).max(2)>32).astype('uint8')
    mask=cv.morphologyEx(mask,cv.MORPH_OPEN,np.ones((3,3),np.uint8))
    mask=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((9,9),np.uint8))
    boxes=[cv.boundingRect(c) for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0] if cv.contourArea(c)>400]
    return plate,boxes


def select(studio,jid,path,scene):
    from vision_editor import identify
    stream=cv.VideoCapture(str(path))
    stream.set(cv.CAP_PROP_POS_MSEC,scene.start*1000)
    fps=stream.get(cv.CAP_PROP_FPS)
    if not stream.isOpened() or abs(fps-30)>.1:
        stream.release()
        raise ValueError('Use 30 fps overpass footage for this rider.')
    frames=[]
    best=None
    try:
        for index in range(min(300,round((scene.end-scene.start)*fps))):
            studio.checkpoint(jid)
            ok,frame=stream.read()
            if not ok:break
            h,w=frame.shape[:2]
            if index==0:
                gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
                features=cv.goodFeaturesToTrack(gray,400,.005,10)
                if features is None:raise ValueError('Cannot identify road markings.')
                ref=frame
            _,boxes=candidates(ref,gray,features,frame)
            frames.append(boxes)
            if index%8==4 and best is None:
                det=identify(cv.cvtColor(frame,cv.COLOR_BGR2RGB),'closest car')
                if det:
                    _,(cx,cy,bw,bh)=det
                    for x,y,b,d in boxes:
                        if .18<cy<.8 and b>.1*w and y+d<h*.96 and x<cx*w<x+b and y<cy*h<y+d and .6<b/(bw*w)<1.8:
                            best=index,(x,y,b,d)
                            break
            if best and index-best[0]>45:break
    finally:
        stream.release()
    if not best:
        raise ValueError('No isolated approaching car found. Try a clear front-facing highway clip.')
    i,base=best
    track={i:base}
    for step in (1,-1):
        a=base
        for j in range(i+step,len(frames) if step==1 else -1,step):
            x,y,b,d=a
            possible=[r for r in frames[j] if abs(r[0]+r[2]/2-x-b/2)<.45*b and .55<r[2]/b<1.5 and abs(r[1]-y)<max(15,.60*d)]
            if not possible:break
            a=min(possible,key=lambda r:abs(r[0]-x)+abs(r[1]-y))
            track[j]=a
    if len(track)<12:raise ValueError('Vehicle track is too short.')
    first=min(track)
    if first<=4 and track[first][1]==0:
        x,y,b,d=track[first]
        for j in range(first):
            track[j]=(x,0,b,max(10,d-2*(first-j)))
    return {i:tuple(float(v) for v in box) for i,box in track.items()}


class Rider:
    def __init__(self,track):
        self.track=track
        self.ref=None
        im=Image.open(Path(__file__).with_name('rider-front.png')).convert('RGBA')
        self.rider=np.asarray(im.crop(im.getbbox()))
        self.tail=None

    def apply(self,image,i):
        frame=np.array(image)
        if self.ref is None:
            self.ref=frame
            self.gray=cv.cvtColor(frame,cv.COLOR_RGB2GRAY)
            self.features=cv.goodFeaturesToTrack(self.gray,400,.005,10)
        if i not in self.track:return image
        h,w=frame.shape[:2]
        plate,_=candidates(self.ref,self.gray,self.features,frame)
        x,y,b,d=self.track[i]
        # Estimate depth from silhouette, ignoring bottom-clipped boxes as the vehicle exits.
        rows=[self.track[j] for j in range(i-2,i+3) if j in self.track]
        cx=np.mean([a+.57*c for a,_,c,_ in rows])
        bottom=y+d
        height=(.68*b+.32*d)*.87
        if y<1:
            height=.74*b
        if self.tail:
            old_x,old_y,old_height=self.tail
            if bottom>=h-2:
                height=old_height*1.105
                bottom=old_y+height*.32
                cx=old_x+(old_x-w*.5)*.115
            else:
                height=.78*height+.22*old_height
        self.tail=(cx,bottom,height)
        margin=max(5,int(b*.065))
        l,t=max(0,int(x-margin)),max(0,int(y-margin))
        r,bt=min(w,int(x+b+margin)),min(h,int(y+d+margin))
        soft=np.zeros((h,w),np.uint8)
        soft[t:bt,l:r]=255
        if y<1:
            # Avoid reintroducing the car from the first frame of the shot.
            cv.rectangle(soft,(l,0),(r,bt),255,-1)
            plate=cv.inpaint(plate,soft,5,cv.INPAINT_TELEA)
        soft=cv.GaussianBlur(soft,(9,9),2)
        image.paste(Image.fromarray(plate),(0,0),Image.fromarray(soft))
        ground=bottom-.05*height
        left=int(cx-.28*height)
        top=int(ground-height)
        ht=max(4,round(height))
        wd=max(3,round(height*.55))
        shadow=np.zeros((h,w),np.uint8)
        cv.ellipse(shadow,(int(cx-.12*height),round(ground-.11*height)),(round(.23*height),round(.12*height)),30,0,360,78,-1)
        cv.ellipse(shadow,(int(cx),round(ground-.03*height)),(round(.067*height),round(.038*height)),0,0,360,172,-1)
        image.paste((10,12,18),(0,0,w,h),Image.fromarray(cv.GaussianBlur(shadow,(0,0),max(.7,height*.019))))
        rider=cv.resize(self.rider,(wd,ht),interpolation=cv.INTER_AREA)
        rider[:,:,:3]=np.clip(rider[:,:,:3]*.86+14,0,255).astype(np.uint8)
        if ht>95:rider=cv.blur(rider,(2,max(2,round(ht/60))))
        sprite=Image.fromarray(rider)
        image.paste(sprite,(left,top),sprite)
        return image

