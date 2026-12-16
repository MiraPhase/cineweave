"""Three gestures for product films: a transport, a deck of sources, a sonic mark.

Stills from any linked film are sampled only at authored points. The pose is
computed from the plate frame so a second run has no spring-state dependency.
"""
from functools import lru_cache
import math
from pathlib import Path
import os

import numpy as np
import cv2 as cv
from cine_base import as_color, full, ensure, numeric, check_keys, thumb, media_info
from cine_picture import ease, mask_blend, rgb, mix, stamp, font_path, type_mask, crop

def q(t,low,high,c='smooth'):
    return ease((t-low)/(high-low),c)


def raw(base,spec,ledger,w):
    check_keys(spec,'file in origin rights note','strip still')
    src=full(base,spec['file'])
    meta=media_info(src)
    ensure(not meta.get('hdr'),'Use an SDR thumbnail')
    t=numeric(spec.get('in',0),0,86400,'thumbnail cue')
    ensure((meta['kind']=='image' and t==0) or t<meta.get('duration',0),'Thumbnail starts after EOF')
    ledger.append((src,spec))
    return thumb(src,t,w)


@lru_cache(8)
def label_face(value,weight):
    cjk=any(ord(k)>0x3000 for k in value)
    system_root=os.getenv('WINDIR') or os.getenv('SystemRoot')
    win=Path(system_root)/'Fonts' if system_root else None
    names=(['Noto Sans SC Medium (TrueType).otf','msyh.ttc'] if not weight else
           ['Noto Sans SC Bold (TrueType).otf','msyhbd.ttc']) if cjk else (
           ['seguisb.ttf','arialbd.ttf'] if weight else ['segoeui.ttf','arial.ttf'])
    for f in names:
        if win and (win/f).is_file():return str(win/f)
    return font_path('bold' if weight else 'sans',cjk)


def label(value,em,strong=False):
    return type_mask(value,label_face(value,strong),max(7,round(em)),0,0,'left')


def rr(w,h,r):
    r=max(0,min(round(r),min(w,h)//2-1))
    a=np.full((h,w),255,np.uint8)
    if r<1:return a
    c=np.zeros((r,r),np.uint8)
    cv.circle(c,(r,r),r,255,-1,16)
    a[:r,:r],a[:r,-r:]=c,c[:,::-1]
    a[-r:,:r],a[-r:,-r:]=c[::-1],c[::-1,::-1]
    return a


def place(canvas,im,x,y,w,h,r=0,alpha=1.,rim=0,angle=0.,shadow=0.,tone=1.,fill=None):
    """Insert a photo or a flat swatch with fractional positioning."""
    hh,ww=canvas.shape[:2]
    if w<1 or h<1 or alpha<=.002:return
    w,h=max(2,round(w)),max(2,round(h))
    if x+w<0 or x-w>ww or y+h<0 or y-h>hh:return
    if im is None:
        content=rgb(w,h,fill)
    else:
        content=crop(im,w,h,(1.,.5,.5,0))
    if tone!=1.:content=cv.convertScaleAbs(content,alpha=tone)
    mask=rr(w,h,r)
    if rim>0:
        rimmed=mask.copy()
        rimmed[1:-1,1:-1]=0
        if r>0 and min(w,h)>2:
            rimmed[1:-1,1:-1]=cv.subtract(mask[1:-1,1:-1],rr(w-2,h-2,r-1))
        stamp(content,rimmed,0,0,(255,255,255),rim)
    x0,y0=int(round(x-w/2)),int(round(y-h/2))
    if abs(angle)>.06 or shadow>.1:
        a=cv.getRotationMatrix2D(((w-1)*.5,(h-1)*.5),angle,1)
        dx,dy=abs(math.sin(math.radians(angle))*h*.5)+shadow*3+2,abs(math.sin(math.radians(angle))*w*.5)+shadow*3+2
        x1,y1=math.floor(x-w/2-dx),math.floor(y-h/2-dy)
        dims=math.ceil(w+2*dx),math.ceil(h+2*dy)
        a[:,2]+=(x-x1-w/2,y-y1-h/2)
        mask=cv.warpAffine(mask,a,dims)
        content=cv.warpAffine(content,a,dims,borderMode=cv.BORDER_REPLICATE)
        if shadow>.1:
            block=cv.resize(mask,(max(2,dims[0]//4),max(2,dims[1]//4)),interpolation=cv.INTER_AREA)
            fog=cv.GaussianBlur(block,(0,0),max(.55,shadow*.25))
            stamp(canvas,cv.resize(fog,dims),x1,y1+shadow*.8,(0,0,0),alpha*.67)
        x0,y0=x1,y1
        w,h=dims
    l,b=max(x0,0),max(y0,0)
    ri,d=min(ww,x0+w),min(hh,y0+h)
    if l>=ri or b>=d:return
    sl=np.s_[b-y0:d-y0,l-x0:ri-x0]
    m=mask[sl].astype('f')*(alpha/255)
    dest=canvas[b:d,l:ri]
    cv.blendLinear(dest,content[sl],1.-m,m,dst=dest)


def back(w,h,bg,col,x,y,spread=.58):
    ny,nx=np.mgrid[0:90,0:160].astype(np.float32)
    a=np.exp(-(((nx/160-x)*(w/h))**2*.67+(ny/90-y)**2*2.1)/spread**2)
    return cv.resize((np.array(bg)[None,None]+a[:,:,None]*col).clip(0,255).astype('uint8'),(w,h),
                     interpolation=cv.INTER_CUBIC)


class Studio:
    def __init__(self,p,base,ledger):
        self.w,self.h=w,h=p['size']
        self.u=u=min(w,h)
        self.bg=as_color(p.get('bg','#09090c'))
        self.ink=as_color(p.get('fg','#f8f8f9'))
        self.accent=as_color(p.get('accent','#ff632c'))
        self.mode=p.get('mode','transport')
        ensure(self.mode in ('transport','deck','signature'),'Choose transport, deck or signature')
        self.words=p['words']
        length={'transport':3,'deck':1,'signature':2}[self.mode]
        ensure(isinstance(self.words,list) and len(self.words)==length and
               all(isinstance(s,str) and 1<=len(s.strip())<=24 for s in self.words),
               f'{self.mode} requires {length} short labels (words)')
        tiles=p.get('tiles',[])
        count=len(tiles)
        ensure((self.mode=='signature' and count in (0,1)) or
               (self.mode!='signature' and 3<=count<=24),'Use 3–24 stills, or 0–1 in signature')
        self.markers=p.get('markers',[])
        ensure(isinstance(self.markers,list) and len(self.markers)<=150,'Use up to 150 normalized reference points.')
        for v in self.markers:numeric(v,0,1,'marker')
        self.n=p['frames']
        self.tiles=[raw(base,t,ledger,min(2560,w) if i==0 else min(900,w)) for i,t in enumerate(tiles)]
        self.lead=None
        if 'head' in p:
            ensure(self.mode=='transport','head is used by transport')
            self.lead=crop(raw(base,p['head'],ledger,max(w,h)),w,h,(1,.5,.5,0))
        self.scale=min(1.,w/(1.45*h))
        self.ambient=back(w,h,self.bg,(9,14,34),.48,.51,.55)
        self.cardbg=back(w,h,self.bg,(32,16,19),.42,.38,.57)
        self.static=rgb(w,h,self.bg)
        self.p=p
        self.size=min(w/1.67,h)
        self.xmid=w/2
    def create(self,j):
        return getattr(self,self.mode)(j/(self.n-1))
    def cursor(self,a,x,y,h,t,f=1):
        col=self.accent
        place(a,None,x,y,.046*h,h*1.15,.022*h,alpha=f,fill=col)
    def transport(self,t):
        w,h,u=self.w,self.h,self.u
        a=self.static.copy()
        v=q(t,.382,.479)
        glow=q(t,.43,.62)*(1-q(t,.88,.99))
        if glow:a=mix(a,self.ambient,glow)
        if self.lead is not None:a=mix(a,self.lead,1-v)
        # A reel fans outward under a stationary playhead. This is an illustrative
        # pulse display, not a measurement of the recording.
        scale=1.+.42*q(t,0,.35)-.77*q(t,.345,.49)
        ty=h*.546-h*.086*q(t,.356,.49)
        count=len(self.tiles)
        travel=4.7*(1.-q(t,-.04,.382,'out'))+.36*(1.-q(t,0,.379))
        tw,th=scale*u*.394,scale*u*.226
        glow0=math.sin(math.pi*q(t,0,.5))
        if t<.50:
            for i in range(-7,9):
                x=w/2+(i+travel)*(tw+.009*u)
                if x+tw<0 or x-tw>w:continue
                delay=abs(x-w/2)/w*.123
                f=q(t,.003+delay,.15+delay,'out')*(1-q(t,.369-delay*.47,.49-delay*.18))
                if f<=.005:continue
                y=ty+u*.068*(1.-f)
                r=i%count
                tone=.99-.28*min(1,abs(i+travel))
                place(a,self.tiles[r],x,y,tw*f,th*f,.015*u*f,rim=.29,alpha=f,tone=tone)
                if t<.393:
                    for l in range(53):
                        amp=(.008+.047*abs(math.sin(l*.131+i*1.3))**4*(.41+.59*abs(math.cos(l*2.27+i))))
                        left=round(x+tw*(l/53-.491))
                        y0=ty+th*f*.5+u*.052
                        length=h*amp*f*glow0
                        col=self.accent if left<=w/2 else (101,107,130)
                        b=tuple(round(z*f) for z in col)
                        cv.line(a,(left,round(y0-length/2)),(left,round(y0+length/2)),b,max(1,round(.00145*u)),16)
            if self.lead is not None:
                R=max(1,round(w*.00236))
                L=round(w/2)
                a[:,L-R:L+R]=mix(a[:,L-R:L+R],self.lead[:,L-R:L+R],1-v)
            else:
                f=1-v
                self.cursor(a,w/2,h*.55,h*.37,t,f)
        if t<=.437:return a
        first,center,last=self.words
        r=self.size
        em=r*.111
        col=self.ink
        b=label(first,em)
        small=label(center,em*.69,True)
        c=label(last,em)
        chip=em*1.54+small.shape[1]+em*.61
        whole=b.shape[1]+.54*em+chip+c.shape[1]
        if whole>w*.89:
            ratio=.89*w/whole
            em*=ratio
            b=label(first,em)
            small=label(center,em*.69,True)
            c=label(last,em)
            chip=em*1.54+small.shape[1]+em*.61
            whole=b.shape[1]+.54*em+chip+c.shape[1]
        y=h*.50
        start=w/2-whole/2
        left=start
        x1=left+b.shape[1]+.26*em
        z=.99+.01*q(t,.45,.81)
        # A real chip-sized frame stays visible as the command is formed.
        f=q(t,.47,.51,'out')
        s=q(t,.51,.592,'brake')
        count=len(last)
        k=min(count,max(0,math.floor((t-.58)/.158*count)+1))
        if f:stamp(a,b,left,y-len(b)*.5+.23*em*(1-f),col,f)
        if s:
            up=.28*em*(1.-s)
            place(a,None,x1+chip/2,y+up,chip,1.32*em,.34*em,s,rim=.25,fill=(51,53,63))
            if self.markers:
                x0=x1+.239*em
                fade=1.-q(t,.852,.905)
                play=q(t,.536,.883)
                for j,x in enumerate(self.markers):
                    height=em*(.28+.387*(.5+.5*math.cos(j*2.63))+.22*math.exp(-((x-play)*8)**2))
                    col=self.accent if x<play else (177,182,195)
                    place(a,None,x0+x*1.164*em,y+up,max(2,.045*em),height,em*.021,s*fade,fill=col)
                if fade<1:place(a,self.tiles[0],x1+.827*em,y+up,1.33*em,.981*em,.22*em,1-fade,rim=.18)
            else:
                place(a,self.tiles[0],x1+.827*em,y+up,1.33*em,.981*em,.22*em,s,rim=.18)
            stamp(a,small,x1+1.704*em,y-len(small)/2+up,col,s)
        pos=x1+chip+.28*em
        if k>0:
            m=label(last[:k],em)
            stamp(a,m,pos,y-len(m)*.5,col)
        x=x1-.122*em if s<.01 else x1+chip+.128*em if k<=0 else pos+m.shape[1]+.12*em
        x=w/2+(x-w/2)*q(t,.44,.48,'out')
        self.cursor(a,x,y,em,t,q(t,.444,.481)*(1-q(t,.867,.92)))
        if t>.90:
            j=q(t,.904,1,'cubic')
            place(a,self.tiles[0],(x1+.827*em)*(1-j)+w*.5*j,y,
                1.33*em*(1-j)+w*j,.981*em*(1-j)+h*j,.22*em*(1-j),1)
        return a
    def deck(self,t):
        w,h,u=self.w,self.h,self.u
        a=self.cardbg.copy()
        lift=q(t,.015,.337,'brake')
        drop=q(t,.764,1,'cubic')
        dist=lift*(1-drop)
        f=q(t,.096,.44,'out')*(1-q(t,.745,.94))
        n=min(9,len(self.tiles))
        n=n if n%2 else n-1
        # Card edges share a rotation centre below the frame.
        r=self.size
        for i in sorted(range(-n//2+1,n//2+1),key=abs,reverse=True):
            j=abs(i)
            phi=i*(12.1+1.7*math.sin(t*4.6))*math.pi/180
            frame=self.tiles[i%n]
            u0=(f**.84)*r
            x=w/2+math.sin(phi)*.862*u0
            y=h*.5-dist*h*.196+(1.-math.cos(phi))*u0*.72
            k=dist if i==0 else 1.
            ww=w*(1-k)+r*.425*k
            hh=h*(1-k)+r*.358*k
            alpha=1. if i==0 else f
            place(a,frame,x,y,ww,hh,.029*r*k,alpha,.43*dist,-phi*180/math.pi*f,.018*u*k,1.-.092*j)
        fade=q(t,.19,.35)*(1-q(t,.78,.879))
        if fade:
            value=self.words[0]
            em=min(r*.102,.85*w/(len(value)+.45))
            total=label(value,em)
            count=len(value)
            # Punctuation shares the same baseline as the following glyph.
            k=min(count,max(0,math.floor((t-.235)/.278*count)+1))
            x=(w-total.shape[1])/2
            y=h*.745+em*.22*(1.-fade)
            right=x
            if k>0:
                shown=label(value[:k],em)
                stamp(a,shown,x,y-.5*len(shown),self.ink,fade)
                right=x+shown.shape[1]
            self.cursor(a,right+.12*em,y,em,t,fade*(1-q(t,.665,.74)))
        return a
    def signature(self,t):
        w,h,u=self.w,self.h,self.u
        a=self.static.copy()
        r=self.size
        first,last=self.words
        # Optical rather than bounding-box size matching for Latin and CJK.
        em=.107*r
        l=label(first,em)
        z=label(last,em*1.159,True)
        width=l.shape[1]+z.shape[1]+em*2.65
        if width>w*.91:
            em*=.91*w/width
            l=label(first,em)
            z=label(last,em*1.159,True)
            width=l.shape[1]+z.shape[1]+em*2.65
        cx=(w-width)/2+l.shape[1]+em*1.30
        horiz=q(t,.31,.624,'cubic')
        xx=w*.5*(1-horiz)+cx*horiz
        cy=h*.50
        photo=self.tiles[0] if self.tiles else None
        if photo is not None and t<.398:
            photo=crop(photo,w,h,(1.,.5,.5,0))
            # Delay each blade by its distance from the axis. Preserve the
            # exact source view on frame zero, before the aperture closes.
            count=21
            for i in range(count):
                lo=round(w*i/count)
                hi=round(w*(i+1)/count)
                j=i-count//2
                k=abs(j)/10
                d=q(t,.002+.064*(1.-k),.285+.085*(1-k),'smooth')
                if d>.999:continue
                p=photo[:,lo:hi]
                height=h*(1.-d)+h*.20*d*abs(math.cos(i*7.92))
                X=w*.5+((lo+hi-w)/2)*(1.-d*.86)
                Y=h*.5+h*.07*d*math.sin(j*5.54)
                ww=max(1,(hi-lo)*(1-.88*d-.32*math.sin(d*math.pi)))
                # As the aperture closes the picture is cropped, never squeezed.
                p=crop(p,round(ww),round(height),(1.,.5,.5,0))
                place(a,p,X,Y,ww,height,ww*d*.48,alpha=max(0.,1.-d**2),tone=1.-.47*d)
        illum=math.sin(math.pi*q(t,.176,.635))
        if illum>0:
            glow=back(w,h,(0,0,0),np.multiply(self.accent,.21*illum),xx/w,.5,.23)
            a=cv.add(a,glow)
        beat=q(t,.194,.348,'out') if photo is not None else q(t,.01,.19)
        if beat>0:
            bars=(.46,1.20,.78,1.06,.48)
            opening=q(t,.254,.435)
            for j,m in enumerate(bars):
                y=cy-(j-2)*.022*em
                k=em*(1+.74*(1-horiz))
                u0=(j-2)*k*(.302+.159*(1-opening))
                level=(.24+abs(math.sin(j*.88+t*23.)))*.9*(1-horiz)
                height=k*(m+level)*beat
                width1=k*(.16+.027*(1.-opening))
                tint=tuple(round(a+(255-a)*.55*math.exp(-((t-.36-j*.012)/.036)**2)) for a in self.accent)
                place(a,None,xx+u0,y,width1,height,width1*.5,alpha=beat,fill=tint,angle=-13.2)
        # Both sides unmask from the emblem, then stay still for recognition.
        f=q(t,.453,.686,'brake')
        if f:
            x=xx-em*1.31
            v=xx+em*1.33
            par=q(t,.49,.69,'brake')
            span=max(0,round(l.shape[1]*.93*(1.-f)))
            if f>0:stamp(a,l[:,span:],x-l.shape[1]+span,cy-.5*len(l),self.ink,f**2)
            span=max(0,round(z.shape[1]*.93*(1.-par)))
            if par>0:stamp(a,z[:,:(z.shape[1]-span)],v,cy-.46*len(z),self.ink,par**2)
        return a


def strip(p,base,tmp,ledger,warnings):
    studio=Studio(p,base,ledger)
    for j in range(studio.n):
        yield studio.create(j)
