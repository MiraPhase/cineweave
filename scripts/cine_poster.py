"""High contrast sports print, contact sheet trails and kinetic headlines."""
from functools import lru_cache
import math
import cv2 as cv
import numpy as np

from cine_base import ensure,as_color,check_keys,full,numeric,media_info,thumb
from cine_picture import rgb,stamp,stock,mask_blend,crop,ease,mix,type_mask
from cine_strip import label_face,q,raw
from cine_project import pair


@lru_cache(28)
def headline(value,width,lean,angle,weight):
    # Rasterize once at display scale and rotate the complete line as one plate.
    path=label_face(value,True)
    em=min(1248,max(48,round(width/max(1,len(value)*.88))))
    ink=type_mask(value,path,em,0,round(weight*em),'center')
    hh,ww=ink.shape
    k=width/(ww+abs(lean)*hh)
    hh,ww=max(round(hh*k),2),max(round(ww*k),2)
    out=round(ww+abs(lean)*hh)
    hi=round(hh+out*abs(math.sin(math.radians(angle))))
    skew=np.asarray([[k,-lean*k,hh*lean*.5],[0,k,0],[0,0,1]],np.float32)
    rot=cv.getRotationMatrix2D((ww*.5,hh*.5),angle,1)
    rot[:,2]+=((out-ww)*.5,(hi-hh)*.5)
    return cv.warpAffine(ink,rot@skew,(out,hi),flags=cv.INTER_LINEAR)


def halftone(source,lo,hi,grid):
    h,w=source.shape[:2]
    mono=cv.cvtColor(source,cv.COLOR_RGB2GRAY)
    lo1,hi1=np.percentile(mono[::4,::4],[6,92])
    y,x=np.ogrid[:h,:w]
    f=math.pi*2/grid
    grain=(np.cos((.899*x+.438*y)*f)+np.cos((-.438*x+.899*y)*f)).astype('float32')
    value=(mono.astype('float32')-np.float32(lo1))/max(38.,float(hi1-lo1))
    a=np.clip((value-.49)*2.04+.35*grain+.47,0,1).astype('float32')
    return mask_blend(rgb(w,h,lo),rgb(w,h,hi),a)


def canvas(p,base,ledger):
    w,h=p['size']
    mode=p.get('mode','impact')
    ensure(mode in ('impact','bounce','lockup'),'poster mode must be impact, bounce or lockup')
    words=p.get('words',[])
    ensure(isinstance(words,list) and len(words)==(2 if mode=='lockup' else 1) and
           all(isinstance(a,str) and 1<=len(a.strip())<=12 for a in words),
           'Use short headline(s) in words. Two for lockup, one otherwise.')
    accent=as_color(p.get('accent','#ddfe30'))
    bg=as_color(p.get('bg','#111413'))
    paper=as_color(p.get('fg','#f1eedf'))
    lc=p.get('tone','paper')
    ensure(lc in ('paper','accent','inverse'),'tone must be paper, accent or inverse')
    two={'paper':(bg,paper,accent),'accent':(bg,accent,paper),'inverse':(paper,bg,accent)}
    lo,hi,title=two[lc]
    source=None
    if p.get('photo'):
        source=raw(base,p['photo'],ledger,min(3600,max(w,h)*2))
        focus=p.get('focus',[.5,.5])
        pair(focus,'crop center')
        z=numeric(p.get('scale',1),1,9,'scale')
        source=crop(source,w,h,(z,*focus,0))
    else:
        ensure(mode=='lockup','Link a photo or video sample in photo')
    return w,h,source,words,bg,paper,accent,lo,hi,title


def paint(w,h,source,words,bg,paper,accent,lo,hi,title,p):
    u=min(w,h)
    n=p['frames']
    mode=p.get('mode','impact')
    color=bg if mode=='lockup' else title
    if source is not None:
        board=halftone(source,lo,hi,max(3,u*.0088))
    else:
        board=stock(w,h,accent)
    labelx=p.get('at',[.5,.67])
    pair(labelx,'headline center')
    size=numeric(p.get('width',.85),.05,1.8,'headline width')
    angle=numeric(p.get('tilt',7),-24.,24.,'tilt')
    end=p.get('land',[.72,.78])
    pair(end,'land')
    text=[headline(x,round(w*size),.154,angle,.021) for x in words]
    def circle(dst,x,y,r,c,thick=-1):
        cv.circle(dst,(round(4*x),round(4*y)),max(2,round(4*r)),c,thick,cv.LINE_AA,2)
    def mark(dst,m,x,y,t,col):
        if t>.001:stamp(dst,m,round(x-m.shape[1]*.5),round(y-m.shape[0]*.5),col,t)
    def draw(t):
        if mode=='impact':
            u1=q(t,0,.46,'brake')
            a=crop(board,w,h,(1.17-.14*u1+.042*t,.5,.5,0))
            y=h*labelx[1]
            x=labelx[0]*w+(1.-u1)*w*.55
            # One print register, displaced on the first frames only.
            if t<.35:mark(a,text[0],x-.095*w*(1.-u1),y-.018*w,.72,hi)
            mark(a,text[0],x+.008*u,y+.009*u,.92,lo)
            mark(a,text[0],x,y,1.,color)
            return a
        if mode=='bounce':
            v=q(t,.73,1.)
            a=mix(board,source,v)
            m=text[0]
            x=labelx[0]*w-.53*w*q(t,.54,.89,'cubic')
            y=labelx[1]*h
            mark(a,m,x+.014*u,y+.016*u,(1.-v)*.94,bg)
            mark(a,m,x,y,1.-v,accent)
            def pos(z):
                xx=w*(-.064+(end[0]+.064)*z)
                yy=h*(end[1]-.603*(1.-z*z))
                return xx,yy
            for j in range(7,0,-1):
                z=t-j*.035
                if z>0 and t<.97:
                    circle(a,*pos(z),u*(.13-.038*z),paper if j<3 else accent,max(2,round(u*.004)))
            circle(a,*pos(t),u*(.13-.038*t),tuple(round(a*(1-v)+b*v) for a,b in zip(accent,paper)))
            return a
        # Final type. A moving dot follows two ballistic arcs, then stays as punctuation.
        a=board.copy()
        d1=q(t,.064,.272,'brake')
        d2=q(t,.158,.361,'brake')
        center=labelx[1]*h
        h0,h1=len(text[0]),len(text[1])
        x0=labelx[0]*w
        y0=center-.45*h0
        y1=center+.45*h1
        mark(a,text[0],x0+.045*w-(1.-d1)*.84*w,y0,d1,color)
        mark(a,text[1],x0-.045*w+(1.-d2)*.76*w,y1,d2,color)
        r=.044*u
        tx=x0-.045*w+.5*text[1].shape[1]+r*.58
        ty=y1+.206*h1-.5*text[1].shape[1]*math.tan(math.radians(angle))
        t1=min(1.,t/.54)
        x=w*.5+(tx-w*.5)*q(t1,0,.747,'out')
        bounce=math.sin(math.pi*q(t1,.38,.75,'linear'))*.124+math.sin(math.pi*q(t1,.75,1.,'linear'))*.041
        y=h*.5+(ty-h*.5)*q(t1,0,.38,'in')-h*bounce
        circle(a,x,y,r+u*.77*(1.-q(t1,0,.37,'brake')),bg)
        return a
    for f in range(n):
        yield draw(f/(n-1))


def poster(p,base,tmp,ledger,warnings):
    yield from paint(*canvas(p,base,ledger),p)
