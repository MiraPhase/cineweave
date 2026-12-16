"""Rotating light-thread studies for a self-contained offline spot."""
import math
import numpy as np
import cv2 as cv

from cine_base import as_color,numeric
from cine_project import integer

PAIRS=[('#ff7838','#ffe7a9'),('#2e63ec','#4afef9'),('#d44878','#ffdfbc'),('#b390f7','#ff6c31'),
       ('#ffb820','#ff4e18'),('#58d2a1','#dcf896'),('#392dd8','#ff96ef'),('#ffe7c5','#ff6a35'),
       ('#7db5ff','#fef6d7'),('#fcaee1','#e23b84')]

def filament(p,base,tmp,ledger,warnings):
    # A pleated toroid in perspective, independently sampled in two parameters.
    # Rotate the sculpture in 3D around a fixed optical axis, retaining parallax.
    W,H=p['size']
    factor=2 if W*H<=1100000 else 1
    w,h=W*factor,H*factor
    i=integer(p.get('variant',1),1,10,'variant')-1
    speed=numeric(p.get('speed',1),-8,8,'speed')
    a,b=PAIRS[i]
    body=np.float32(as_color(p.get('fg',a)))
    glint=np.float32(as_color(p.get('accent',b)))
    base_color=np.float32(as_color(p.get('bg','#070911')))
    phase=i/10*math.tau
    poles=np.random.default_rng(365).integers(2,6,size=10)[i]
    axis=.6*math.sin(phase*.8)+.36
    m=integer(p.get('lines',293),24,1300,'lines')
    phi=np.linspace(0,math.tau,240,dtype='f',endpoint=False)[None,:]
    t=np.linspace(0,math.tau,m,dtype='f',endpoint=False)[:,None]
    cs=np.cos(phi)
    sn=np.sin(phi)
    col_curve=.5+.5*np.sin(phase+3*t)
    colors=(1-col_curve)*body+col_curve*glint
    pitch=math.cos(phase)
    yaw=math.sin(phase)
    fp=(1.36+.44*math.cos(phase*2.75))*min(w/1.35,h)
    glow=np.uint8(np.minimum(255,255*(1-np.exp(-np.arange(256)/148))))
    morph=None
    if 'target' in p:
        from cine_thread import ThreadTitle
        morph=ThreadTitle(p,warnings,m*phi.shape[1])
    for frame in range(p['frames']):
        if morph is not None:
            progress=morph.progress(frame/(p['frames']-1))
            if frame and progress==1. and last==1.:
                yield final.copy()
                continue
            last=progress
        at=frame/p['fps']*speed
        time=at*.31
        a=.374+.087*np.cos(t*2+phase+.642*time)
        b=.236+.060*np.sin(t*poles+phase-.84*time)
        r=a+b*cs+.039*np.sin(phi*3+phase+3*t+.73*time)
        x=r*np.cos(t+.4*time)
        y=r*np.sin(t+.4*time)
        z=sn*b+.182*np.cos(t*poles+.35*time)
        a=axis+.31*math.sin(1.16*time)
        y,z=y*math.cos(a)+z*math.sin(a),z*math.cos(a)-y*math.sin(a)
        b=.28*math.sin(.7*time)
        x,z=x*math.cos(b)+z*math.sin(b),z*math.cos(b)-x*math.sin(b)
        xp=x*pitch-y*yaw
        yp=y*pitch+x*yaw
        lens=fp/(1.-z*.52)
        verts=np.empty((*z.shape,2),'int32')
        verts[:,:,0]=np.rint(16*(w*.5+xp*lens+.22*min(w,h)*pitch))
        verts[:,:,1]=np.rint(16*(h*.5+yp*lens+.16*min(w,h)*yaw))
        if morph is not None and progress>=.23:
            final=morph.expose(verts,16*factor,None,progress,body,glint,base_color)
            yield final.copy()
            continue
        light=.52+.57*(.5+.5*np.cos(4*t+phase+time))**2
        ink=colors*light
        pixels=np.zeros((h,w,3),np.uint8)
        for j in np.argsort(z.mean(axis=1)):
            cv.polylines(pixels,[verts[j]],True,tuple(map(float,ink[j])),1,cv.LINE_AA,4)
        if factor>1:pixels=cv.resize(pixels,(W,H),interpolation=cv.INTER_AREA)
        fog=cv.resize(pixels,(max(2,W//5),max(2,H//5)),interpolation=cv.INTER_AREA)
        fog=cv.GaussianBlur(fog,(0,0),max(.8,min(W,H)*.007))
        watercolor=cv.addWeighted(pixels,1.20,cv.resize(fog,(W,H)),.95,0)
        out=cv.add(cv.LUT(watercolor,glow),tuple(map(float,base_color)))
        if morph is not None:
            out=morph.expose(verts,16*factor,out,progress,body,glint,base_color)
        yield out
