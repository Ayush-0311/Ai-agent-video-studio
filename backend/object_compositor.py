"""Tracked cutouts with local foreground segmentation, contact shadows and lighting."""
import hashlib
from pathlib import Path
import uuid
import cv2 as cv
import numpy as np
from PIL import Image

def cached_asset(studio, description):
    key=hashlib.sha256(('object-v2:'+description.strip().casefold()).encode()).hexdigest()
    return studio.DATA/'cache'/'objects'/(key+'.png')


def sprite(studio,description,folder,generate):
    path=cached_asset(studio,description)
    if path.exists():
        with Image.open(path) as src:
            return src.convert('RGBA')
    result=generate(studio,description,folder)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(uuid.uuid4().hex+'.png')
    result.save(tmp)
    tmp.replace(path)
    return result


def segment(rgb,box):
    h,w=rgb.shape[:2]
    cx,cy,bw,bh=box
    x0,y0=max(0,int(cx-.81*bw)),max(0,int(cy-.8*bh))
    region=rgb[y0:int(cy+.8*bh),x0:int(cx+.81*bw)]
    rh,rw=region.shape[:2]
    scale=min(1,176/max(rh,rw))
    small=cv.resize(region,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA)
    sh,sw=small.shape[:2]
    x=max(1,int((cx-x0-.58*bw)*scale))
    y=max(1,int((cy-y0-.56*bh)*scale))
    rect=(x,y,min(sw-x-1,int(1.16*bw*scale)),min(sh-y-1,int(1.12*bh*scale)))
    if min(rect[2:])<5:return None
    mask=np.zeros((sh,sw),np.uint8)
    cv.grabCut(small,mask,rect,None,None,2,cv.GC_INIT_WITH_RECT)
    m=(mask%2).astype(np.uint8)
    count,labels,stats,centers=cv.connectedComponentsWithStats(m)
    if count<2:return None
    largest=1+np.argmax(stats[1:,4])
    area=stats[largest,4]/(scale**2*bw*bh)
    if not .18<area<1.16:return None
    x,y,ww,hh=stats[largest,:4]/scale
    obj=np.array([x0+x+ww/2,y0+y+hh/2,ww,hh])
    if abs(obj[0]-cx)>.28*bw or abs(obj[1]-cy)>.24*bh:return None
    return obj,(x0,y0,cv.resize((labels==largest).astype(np.uint8),(rw,rh),interpolation=cv.INTER_NEAREST))


class Compositor:
    def __init__(self,asset):
        self.asset=np.asarray(asset.crop(asset.getbbox()).convert('RGBA'))
        self.prev=None
        self.light=None
        self.tint=None
        self.angle=0.
        self.gray=None

    def render(self,image,box):
        frame=np.array(image)
        h,w=frame.shape[:2]
        proposal=np.array(box)*[w,h,w,h]
        found=segment(frame,proposal)
        target=found[0] if found else proposal
        gray=cv.cvtColor(frame,cv.COLOR_RGB2GRAY)
        if self.prev is not None:
            px,py,pw,ph=self.prev
            roi=np.zeros_like(gray)
            cv.ellipse(roi,(round(px),round(py)),(round(.36*pw),round(.37*ph)),0,0,360,255,-1)
            pts=cv.goodFeaturesToTrack(self.gray,45,.01,6,mask=roi)
            if pts is not None and len(pts)>5:
                nxt,ok,_=cv.calcOpticalFlowPyrLK(self.gray,gray,pts,None)
                if ok.sum()>=5:
                    mat,_=cv.estimateAffinePartial2D(pts[ok==1],nxt[ok==1])
                    if mat is not None:
                        s=np.hypot(*mat[0,:2])
                        pred=np.r_[mat@[px,py,1],pw*s,ph*s]
                        if .85<s<1.16 and np.all(np.abs(pred[:2]-proposal[:2])<proposal[2:]*.32):
                            target=.88*pred+.12*target
                            self.angle=float(np.clip(.94*self.angle+np.degrees(np.arctan2(mat[1,0],mat[0,0])),-5,5))
        self.prev=target
        self.gray=gray
        cx,cy,bw,bh=target
        bottom=cy+bh/2
        ah,aw=self.asset.shape[:2]
        scale=max(bh/ah,bw/aw)*1.035
        width,height=max(3,round(aw*scale)),max(3,round(ah*scale))
        left,top=round(cx-width/2),round(bottom-height)
        # Repair only uncovered source pixels; leave the surrounding scene intact.
        mask=np.zeros((h,w),np.uint8)
        if found:
            x,y,cut=found[1]
            mask[y:y+cut.shape[0],x:x+cut.shape[1]]=cut*255
        else:
            cv.ellipse(mask,(int(cx),int(cy)),(round(bw*.53),round(bh*.52)),0,0,360,255,-1)
        # The detector and segmentation may disagree on an open top or a thin handle.
        # Cover the tracked core even when foreground clustering misses a moving edge.
        cv.ellipse(mask,(round(cx),round(cy)),(round(.51*bw),round(.57*bh)),0,0,360,255,-1)
        # Preserve the full silhouette at the top when the visible object narrows at its base.
        tx,ty,tw,th=target
        cv.rectangle(mask,(int(tx-.49*tw),int(ty-.55*th)),
                     (int(tx+.49*tw),int(ty+.23*th)),255,-1)
        pad=max(7,round(.08*min(bw,bh))|1)
        mask=cv.dilate(mask,cv.getStructuringElement(cv.MORPH_ELLIPSE,(pad,pad)))
        obj=cv.resize(self.asset,(width,height),interpolation=cv.INTER_AREA)
        if abs(self.angle)>.1:
            rotation=cv.getRotationMatrix2D((width/2,height*.9),-self.angle,1)
            obj=cv.warpAffine(obj,rotation,(width,height))
        x0,y0,x1,y1=max(left,0),max(top,0),min(w,left+width),min(h,top+height)
        if x0>=x1 or y0>=y1:return image
        patch=obj[y0-top:y1-top,x0-left:x1-left]
        visible=mask.copy()
        visible[y0:y1,x0:x1][patch[:,:,3]>248]=0
        if cv.countNonZero(visible):
            reduced=cv.resize(frame,(w//3,h//3),interpolation=cv.INTER_AREA)
            fill=cv.inpaint(reduced,cv.resize(mask,(w//3,h//3)),4,cv.INPAINT_TELEA)
            frame[visible>0]=cv.resize(fill,(w,h))[visible>0]
        shadow=np.zeros((h,w),np.uint8)
        cv.ellipse(shadow,(int(cx),int(bottom-height*.025)),(max(1,int(width*.41)),max(1,int(height*.09))),0,0,360,145,-1)
        shadow=cv.GaussianBlur(shadow,(0,0),max(1.,width*.035))
        frame=(frame*(1-shadow[:,:,None]/255.)).astype(np.uint8)
        # Sample surrounding pixels, excluding the object we are replacing.
        border=max(5,min(width,height)//5)
        ys=slice(max(0,y0-border),min(h,y1+border))
        xs=slice(max(0,x0-border),min(w,x1+border))
        ring=mask[ys,xs]==0
        ring[y0-ys.start:y1-ys.start,x0-xs.start:x1-xs.start]=False
        rgb=frame[ys,xs][ring][::5].mean(axis=0) if ring.any() else np.full(3,145.)
        tone=np.clip((rgb+40)/(rgb.mean()+40),.89,1.11)
        self.tint=tone if self.tint is None else .9*self.tint+.1*tone
        light=np.clip(.71+rgb.mean()/510,.77,1.08)
        self.light=light if self.light is None else self.light*.92+light*.08
        alpha=patch[:,:,3:]/255.
        shaded=cv.GaussianBlur(patch[:,:,:3],(3,3),.65)*self.light*self.tint
        frame[y0:y1,x0:x1]=np.clip(shaded*alpha+frame[y0:y1,x0:x1]*(1-alpha),0,255)
        return Image.fromarray(frame)

