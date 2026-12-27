"""Local procedural shots. Briefs are data only, never executable source."""
import cartoon
import math
import re
import subprocess
from functools import lru_cache


import numpy as np
from PIL import Image, ImageDraw, ImageFont

MODES = ('code', '3d')
ROBOT = r'robot|rover|\bbot\b|रोबोट'
SPACE = r'saturn|planet|solar system|orbit|ग्रह|शनि|सौर'

def theme(text):
    if cartoon.battle(text) or ' | ' in text or '.glb' in text.lower():
        return 'character'
    if re.search(ROBOT, text, re.I):
        return 'robot'
    if re.search(SPACE, text, re.I):
        return 'space'
    return 'character'

def storyboard(p):
    if p.scene_mode == 'ready':
        raise ValueError('For timed scripts use Image story or AI motion. Local animation uses untimed text.')
    if p.generation_mode == '3d':
        kind = theme(p.prompt)
        titles = {'robot': ('A little robot discovers a crystal in the forest.', 'एक छोटे रोबोट को जंगल में एक चमकता पत्थर मिला।'),
                  'space': ('A ringed planet turns among the stars.', 'तारों के बीच एक छल्लेदार ग्रह घूमता है।')}
        if p.language not in ('en','hi') and (p.narration or p.captions):
            raise ValueError('Local 3D narration and captions support English and Hindi.')
        if kind=='character':
            return cartoon.plan(p)
        return [(titles[kind][int(p.language=='hi')], p.prompt[:4000])]
    text = re.sub(r'^(?:code animation|motion graphics|animate|infographic)\s*[:\-]?\s*','',p.prompt.strip(), flags=re.I)
    lines = [v.strip() for v in re.split(r'\n+|(?<=[.!?।])\s+',text) if v.strip()]
    if not lines or len(lines)>min(30,p.duration//2) or any(len(v)>180 for v in lines):
        raise ValueError('Use short lines for motion graphics. Allow two seconds per line, up to 180 characters per line and 30 lines.')
    return [(line,line) for line in lines]

def ease(x):
    x = min(1,max(0,x))
    return x*x*(3-2*x)

@lru_cache(maxsize=32)
def font(size, hindi):
    for name in (['NirmalaB.ttf','NotoSansDevanagari-Bold.ttf'] if hindi else ['segoeuib.ttf','DejaVuSans-Bold.ttf']):
        try:
            return ImageFont.truetype(name,size)
        except OSError:
            pass
    raise ValueError('Install Nirmala UI for Hindi or Segoe UI for English.')

def graphic(w,h,t,line):
    im = Image.new('RGB',(w,h),'#0b1630')
    d = ImageDraw.Draw(im)
    unit = min(w,h)
    for x in range(0,w,unit//14):
        for y in range(0,h,unit//14):
            d.point((x,y),'#536888')
    nums = [float(n) for n in re.findall(r'(?<![\w.])\d{1,9}(?:\.\d+)?',line)][:8]
    chart = len(nums)>1 and not re.search(r'-\d',line)
    if chart:
        for i,n in enumerate(nums):
            x = w*(.14+.74*i/len(nums))
            y = h*(.49-.35*n/max(max(nums),1)*ease(2.1*t-i*.09))
            d.rounded_rectangle((x,y,x+w*.53/len(nums),h*.5),unit*.012,('#54e3c1','#859aff')[i%2])
    else:
        for i in range(4):
            a = t*math.tau+i*math.pi/4
            pts = [(w/2+unit*(.2*math.cos(q)*math.cos(a)-.075*math.sin(q)*math.sin(a)),
                    h*.31+unit*(.2*math.cos(q)*math.sin(a)+.075*math.sin(q)*math.cos(a))) for q in np.linspace(0,math.tau,120)]
            d.line(pts,('#54e3c1','#859aff')[i%2],max(2,unit//200))
    for size in range(int(unit*.074),8,-2):
        f = font(size,bool(re.search('[ऀ-ॿ]',line)))
        rows = ['']
        for word in line.split():
            new = (rows[-1]+' '+word).strip()
            if d.textlength(new,font=f)>w*.84:
                rows.append(word)
            else:
                rows[-1]=new
        if len(rows)*size*1.45<h*.29 and all(d.textlength(row,font=f)<=w*.85 for row in rows):
            break
    d.multiline_text((w/2,h*(.695-.04*ease(t*4))),'\n'.join(rows),font=f,anchor='mm',align='center',fill='white')
    d.rectangle((0,h*.986,w*t,h),'#54e3c1')
    return im

# Meshes are rings stacked along Y. Each face carries a directional light value.
@lru_cache(maxsize=64)
def mesh(shape, sides):
    if shape=='ball':
        rings = [(math.sin(q),math.cos(q)) for q in np.linspace(-1.56,1.56,9)]
    elif shape=='cone':
        rings = [(-1,.001),(-.99,1),(1,.002)]
    elif shape=='ring':
        rings = [(0,.74),(0,1)]
    else:
        rings = [(-1,.002),(-.99,.85),(-.77,1),(.77,1),(.99,.85),(1,.002)]
    q = np.arange(sides)*math.tau/sides
    v = np.array([np.stack([np.cos(q)*r,q*0+y,np.sin(q)*r],1) for y,r in rings])
    b = np.roll(v,-1,axis=1)
    return np.stack([v[:-1],v[1:],b[1:],b[:-1]],2).reshape(-1,4,3)

def unit(v):
    return v/np.linalg.norm(v)

class World:
    def __init__(self):
        self.parts=[]

    def add(self,pos,size,color,shape='ball',sides=12,yaw=0):
        v=mesh(shape,sides)*size
        if yaw:
            c,s=math.cos(yaw),math.sin(yaw)
            v=v@np.array([[c,0,-s],[0,1,0],[s,0,c]])
        self.parts.append((v+pos,np.tile(bytes_rgb(color),(len(v),1))))

    def draw(self,im,eye,target):
        w,h=im.size
        z=unit(np.subtract(target,eye))
        x=unit(np.cross(z,[0,1,0]))
        y=np.cross(z,x)
        verts,colors=map(np.concatenate,zip(*self.parts))
        n=np.cross(verts[:,1]-verts[:,0],verts[:,2]-verts[:,0])
        n/=np.maximum(1e-12,np.linalg.norm(n,axis=1)[:,None])
        d=verts-eye
        use=(n*d[:,0]).sum(1)<0
        use |= abs(n[:,1])>.9999
        p=d[use]@np.stack([x,y,z],axis=1)
        light=np.clip(.69+.39*(n[use]@unit(np.array([-.6,1,.55]))),.28,1.15)
        rgb=np.clip(colors[use]*light[:,None],0,255).astype('uint8').tolist()
        depth=p[:,:,2]
        uv=p[:,:,:2]*(min(h*1.32,w*1.12)/np.maximum(.01,depth[:,:,None]))+[w/2,h/2]
        visible=(depth.min(1)>.1)&(uv.max(1)>0).all(1)&(uv.min(1)<[w,h]).all(1)
        draw=ImageDraw.Draw(im)
        for i in np.argsort(-depth.mean(1)):
            if visible[i]:
                draw.polygon(uv[i].ravel().tolist(),tuple(rgb[i]))
        return im

@lru_cache(maxsize=64)
def bytes_rgb(color):
    return tuple(bytes.fromhex(color))

def frame(w,h,t,seconds,brief):
    space=theme(brief)=='space'
    rng=np.random.default_rng(71)
    a=World()
    add=a.add
    if space:
        im=Image.new('RGB',(w,h),'#090f29')
        d=ImageDraw.Draw(im)
        for x,y,r in rng.random((450,3)):
            d.ellipse((x*w,y*h,x*w+r*2,y*h+r*2),'#d5ebff')
        add((0,0,0),(1.36,1.25,1.36),'ff9657',sides=48)
        for r,c in [(2.45,'edab76'),(1.78,'ffdb9c')]:
            add((0,0,0),(r,1,r),c,'ring',100)
        q=t*math.tau
        add((2.8*math.sin(q),.4*math.sin(2*q),2.8*math.cos(q)),(.26,)*3,'abe3ed')
        return a.draw(im,(3*math.cos(q),2+math.sin(q),8-t*2),(0,0,0))

    sky=np.linspace([66,156,192],[255,230,177],h//2).astype('uint8')
    im=Image.fromarray(np.vstack([sky,np.tile([95,162,122],(h-h//2,1))]).astype('uint8')[:,None,:]).resize((w,h))
    d=ImageDraw.Draw(im)
    sun=w*(.75-.12*t)
    radius=min(w,h)*.105
    d.ellipse((sun-radius,h*.19-radius,sun+radius,h*.19+radius),'#fff5c2')
    for i in range(26):
        x,z=rng.uniform(-12,12),rng.uniform(-12,-4)
        height=rng.uniform(1.5,4)
        add((x,height*.5,z),(.15,height*.5,.15),'764533','tube',6)
        for j,c in enumerate(('205952','29776a','45a27f')):
            add((x,height*(.55+j*.22),z),(1.1-j*.2,height*.45,1.1-j*.2),c,'cone',8)
    for x,z,r in rng.uniform([-7,-4,.08],[7,3,.39],(65,3)):
        if abs(z)<1.1 and abs(x)<3:
            continue
        add((x,0,z),(r,r*.8,r),'57887a' if r>.23 else 'ffce64','cone',6)
    step=seconds*t*7
    walk=ease(t/.61)
    x=-1.85+2.12*walk
    y=.06+.11*abs(math.sin(step))*(1-walk)+.033*math.sin(step*.6)
    turn=.58-.55*ease((t-.56)*4)
    shell='489bfd' if re.search('blue|नीला',brief,re.I) else 'ff9629'
    dark='20344c'
    add((x,.01,0),(.89,.025,.54),'396e60',sides=16)
    for side in (-1,1):
        stride=side*math.sin(step)*(1-walk)
        add((x+side*.31+.19*stride,.18+.19*max(0,stride),.09),(.29,.21,.4),dark)
        add((x+side*.31,.43,.0),(.15,.25,.15),'8f9eaf','tube')
        lift=ease((t-.52)*5) if side==1 else 0
        for j in range(5):
            u=j/4
            add((x+side*(.5+.42*u),y+1.14+u*(-.5+lift*(.99+.11*math.sin(step))),.23*u-.22*stride),(.18,)*3,shell if j==4 else dark)
    add((x,.91+y,0),(.59,.54,.47),shell,'tube',16)
    add((x,1+y,.46),(.24,.12,.07),'fff3ca')
    def head(dx,dy,dz,size,c):
        add((x+dx*math.cos(turn)+dz*math.sin(turn),y+dy,dz*math.cos(turn)-dx*math.sin(turn)),size,c,sides=20,yaw=turn)
    head(0,1.88,0,(.88,.69,.66),shell)
    head(0,1.89,.48,(.73,.49,.42),'17273d')
    for side in (-1,1):
        head(.29*side,1.91,.89,(.09,.015 if (seconds*t+1)%3.2<.12 else .16,.06),'87ffff')
        head(.83*side,1.88,0,(.14,.27,.24),'e3e4ca')
    head(0,2.61,0,(.032,.24,.032),dark)
    head(0,2.85,0,(.11,)*3,'ff5346')
    height=.49+ease((t-.48)*4)*1.64+.09*math.sin(step*.5)
    add((1.78,.03,0),(.46,.028,.38),'396e60')
    add((1.78,height,0),(.34,.54,.34),'54fff2',sides=5,yaw=step*.4)
    for i in range(10):
        q=step*.36+i*2.4
        add((1.78+.47*math.cos(q),height+.54*math.sin(i*4+step*.4),.47*math.sin(q)),(.032,)*3,'ffffaa',sides=4)
    focus=x*.59+.60
    return a.draw(im,(focus+1.3*math.cos(t*3),2.32-.52*t,7.55-1.55*walk+.42*math.sin(t*6)),(focus,1.46,0))

def render(ff,path,mode,w,h,seconds,brief,check,speech=None):
    if not .1 <= seconds <= 300:
        raise ValueError('Local animation shots must be between 0.1 and 300 seconds.')
    if mode == '3d' and theme(brief)=='character':
        return cartoon.render(ff,path,w,h,seconds,brief,check,speech)
    fps=24
    count=max(2,round(seconds*fps))
    with subprocess.Popen([ff,'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}',
                           '-r',str(fps),'-i','-','-c:v','libx264','-preset','veryfast','-crf','16',
                           '-pix_fmt','yuv420p',str(path)],stdin=subprocess.PIPE) as proc:
        for i in range(count):
            if i%6==0:
                check()
            t=i/(count-1)
            image=frame(w,h,t,seconds,brief) if mode=='3d' else graphic(w,h,t,brief)
            proc.stdin.write(image.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError('Local animation encoding failed.')

