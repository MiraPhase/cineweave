"""Move persistent material points from a rotating 3D thread to the strokes of a title."""
from __future__ import annotations

import math
import numpy as np
import cv2 as cv

from cine_base import numeric,ensure
from cine_picture import draw_type
from cine_project import check_text


def smooth(t):
    x=np.clip(t,0.,1.)
    return x*x*(3-2*x)


def assign(x,y,u,v):
    """Pair equal-size samples by alternating quantile splits, once per shot."""
    a=np.arange(x.size)
    b=a.copy()
    def split(lo,hi,axis):
        if hi-lo<2:return
        s=(x,y)[axis]
        d=(u,v)[axis]
        ia=a[lo:hi]
        ib=b[lo:hi]
        ia[:]=ia[np.argsort(s[ia],kind='stable')]
        ib[:]=ib[np.argsort(d[ib],kind='stable')]
        if hi-lo>24:
            mid=(lo+hi)//2
            split(lo,mid,1-axis)
            split(mid,hi,1-axis)
    split(0,len(a),0)
    out=np.empty_like(a)
    out[a]=b
    return out


class ThreadTitle:
    """Turn every thread sample into a point with its own delay, arc and destination.

    The mask is used to distribute endpoints only. It never becomes a picture
    layer. All light on the last frame is traced back to the initial filaments.
    """
    def __init__(self,p,warnings,count):
        self.w,self.h=w,h=p['size']
        self.start=numeric(p.get('unravel',.23),0,.87,'unravel')
        self.end=numeric(p.get('settle',.78),.11,1,'settle')
        ensure(self.end>self.start+.08,'Allow time for the light to travel')
        self.swirl=numeric(p.get('swirl',1.),-2,2,'swirl')
        self.u=min(w,h)
        clean=np.zeros((h,w,3),np.uint8)
        ensure(p.get('target'),'Use at least one field in target')
        for field in p['target']:
            s={**field,'color':'#ffffff','anim':'none','start':0,'end':1,'fade_out':0,'anim_frames':1}
            check_text(s,1,'thread title')
            draw_type(clean,s,0,1,p,warnings,0)
        mask=clean[:,:,0]
        rows,cols=np.nonzero(mask)
        ensure(len(cols)>12,'Empty thread title')
        cdf=mask[rows,cols].cumsum(dtype=np.float64)
        self.area=cdf[-1]/255
        if self.area>1.65*count:
            warnings.append('Sparse title. Increase lines, reduce title size or inspect the grain.')
        # Stratified samples keep serifs intact even when they are one pixel wide.
        samples=(np.arange(count)+.5)*(cdf[-1]/count)
        ids=np.searchsorted(cdf,samples)
        rng=np.random.default_rng(p.get('seed',42))
        self.gx=np.float32(cols[ids]+rng.uniform(-.49,.49,count))
        self.gy=np.float32(rows[ids]+rng.uniform(-.49,.49,count))
        self.order=None
        self.count=count
        self.flutter=rng.normal(0,1,count).astype('float32')
        self.mass=np.zeros((h,w),np.float32)
        self.prev=None

    def progress(self,t):
        return min(1.,max(0.,(t-self.start)/(self.end-self.start)))

    def coordinates(self,x,y,time):
        # x and y are projections of the very same material vertices every frame.
        if self.order is None:
            self.order=assign(x,y,self.gx,self.gy)
            self.tx=self.gx[self.order]
            self.ty=self.gy[self.order]
            self.arc=np.sin(3.2*x/self.w-1.6)+.36*np.sin(2.8*y/self.h+2.1)
            self.delay=np.clip(.097+.154*(self.tx/self.w-.5)+.062*self.arc+.012*self.flutter,0,.245)
        f=smooth((time-self.delay)/.755)
        # A wave breaks the loop; this interpolates the moving source trajectory,
        # never a still. Radius and derivative both vanish at the landing.
        a=np.sin(np.pi*f)**2
        phase=self.arc*3.2-f*5.7
        lift=self.swirl*a*self.u
        px=x+f*(self.tx-x)+lift*(.196*np.sin(phase)+.023*self.flutter)
        py=y+f*(self.ty-y)+lift*(.14*np.cos(phase)+.018*self.flutter)
        return px,py

    def light(self,x,y,level,amount=1.):
        w,h=self.w,self.h
        x0=np.floor(x).astype('int32')
        y0=np.floor(y).astype('int32')
        dx=np.float32(x-x0)
        dy=np.float32(y-y0)
        # Leave a narrow subpixel trail. Assumes a black optical base.
        for sx,weight in ((0,1-dx),(1,dx)):
            for sy,v in ((0,1-dy),(1,dy)):
                valid=(x0+sx>=0)&(x0+sx<w)&(y0+sy>=0)&(y0+sy<h)
                np.add.at(self.mass,(y0[valid]+sy,x0[valid]+sx),(level*weight*v*amount)[valid])

    def expose(self,verts,scale,motion,time,body,glint,bg):
        """Motion is the lit image of the connected thread at the same instant."""
        if time<=0:return motion
        v=verts.reshape(-1,2).astype('float32')/scale
        x,y=self.coordinates(v[:,0],v[:,1],time)
        self.mass.fill(0)
        w,h=self.w,self.h
        k=float(smooth((time-.51)/.45))
        bright=(1-k)*np.clip(.82+.23*self.flutter,.1,1.55)+k
        if self.prev is None or time>.93:
            self.light(x,y,bright)
        else:
            for a,r in [(0.,.58),(.19,.27),(.39,.15)]:
                self.light(x*(1-a)+self.prev[0]*a,y*(1-a)+self.prev[1]*a,bright,r)
        self.prev=x,y
        a=cv.GaussianBlur(self.mass,(0,0),max(.47,min(1.85,self.u*.0007)))
        energy=(1.-k)*np.clip(.53*w*h/self.count,.38,2.3)+k*max(.018,2.54*self.area/self.count)
        # The number of particles per pixel rises sharply while strokes form.
        # Compress optical density during that passage, before the RGB shoulder.
        d=a*energy
        strength=smooth((time-.10)/.29)*(1.-smooth((time-.64)/.29))
        core=1.-np.exp(-d/(1.+strength*d*.78))
        fog=cv.resize(core,(max(8,w//4),max(8,h//4)),interpolation=cv.INTER_AREA)
        fog=cv.resize(cv.GaussianBlur(fog,(0,0),max(1.,self.u*.006)),(w,h))
        output=np.empty((h,w,3),'uint8')
        # Outer blue and core pale gold. Cooling light at the stroke edges.
        for j in range(3):
            q=core*(.68*body[j]+.32*glint[j])+core**2*(.55*glint[j]-.34*body[j])+fog*(.59-.35*k)*body[j]+bg[j]
            toe=np.maximum(0,q-165.)
            output[:,:,j]=np.uint8(np.minimum(q,165.)+89.*(1.-np.exp(-toe/88.)))
        if motion is not None and time<.23:
            t=float(smooth(time/.23))
            output=cv.addWeighted(motion,1-t,output,t,0)
        return output
