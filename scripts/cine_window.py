"""A moving type window, the same shot in context, three variations, then its chosen cut.
The visual clock is in project frames. Local source clips are decoded one at a time.
"""
from pathlib import Path
import math
import tempfile
import subprocess as sp

import cv2 as cv
import numpy as np

from cine_base import DECODER,as_color,digest,ensure,full,media_info,numeric,read_json,save_json,thumb,check_keys
from cine_picture import rgb, mix, stamp, font_path, type_mask
from cine_strip import label, place, rr

# Fractions are deliberately editable. Each anchor is a movement, not a hard cut.
DEFAULT=(.070,.133,.196,.256,.315,.375,.443,.53,.608,.814,.86,.902)
ANCHORS=('select','open','reveal','inspect','offer','first','again','choose','play','close','read','sign')
def timeline(n,markers):
    if markers is None:markers=DEFAULT
    ensure(isinstance(markers,(list,tuple)) and len(markers)==12,'Supply twelve gesture positions')
    marks=[round(n*numeric(v,.005,.995,'gesture')) for v in markers]
    expected=[round(n*value) for value in DEFAULT]
    ensure(all(abs(f-e)<=n*.046 for f,e in zip(marks,expected)) and all(
        b-a>=n*.025 for a,b in zip([0]+marks,marks+[n])),'Gestures too close or out of order. Review the guide or remove markers.')
    gaps=(20,23,31,24,28,25,24,25,26,54,23,22,35)
    ensure(all((b-a)*576/n+.1>=k for k,a,b in zip(gaps,[0]+marks,marks+[n])),
           'Movement windows overlap. Give the carousel and the sign more room, or omit the guide.')
    return marks


def phase(t,a,b):
    v=max(0.,min(1.,(t-a)/max(.001,b-a)))
    return v*v*v*(10+v*(6*v-15))


def interp(a,b,t):
    return a+(b-a)*t


def medial(items,t):
    """Zero acceleration on both sides of each hold."""
    for at,arrive,a,b in items:
        if t<=arrive:return interp(a,b,phase(t,at,arrive))
    return items[-1][-1]


def safe_caption(t):
    return type(t) is str and 0<len(t.strip())<=18 and t.isprintable()


def arrange(p,base,ledger):
    w,h=p['size']
    ensure(1.6<=w/h<=2.45 and w<=2560 and h>=180 and 12<=p['frames']/p['fps']<=30,
           'window uses landscape format from 1.60 to 2.45, up to 2560 wide, 12–30 s')
    labels=p['words']
    ensure(isinstance(labels,list) and len(labels)==6 and all(safe_caption(s) for s in labels),
           'Use six short visible words: prefix, three options and the two halves of the final mark')
    tiles=p['tiles']
    ensure(type(tiles) is list and len(tiles)==3,'Use three rendered versions of the same sequence')
    cuts=p['cuts']
    ensure(type(cuts) is list and 3<=len(cuts)<=10 and cuts[0]==0,'Use the cut times in seconds, including zero and the exclusive out')
    for v in cuts:numeric(v,0.,30.,'cut')
    ensure(all(b-a>=.075 for a,b in zip(cuts,cuts[1:])) and 1<=cuts[-1]<=30,
           'Need 2 to 9 shots with at least 0.075 s each and 1–30 s in total')
    for field,limit in [('lead',3),('choice',3),('slot',len(cuts)-1)]:
        ensure(type(p[field]) is int and 1<=p[field]<=limit,'Invalid one-based '+field)
    ensure(p['lead']!=p['choice'],'Contrast two different selections')
    markers=timeline(p['frames'],p.get('markers'))
    files=[]
    for tile in tiles:
        check_keys(tile,'file origin rights note sha256','version')
        src=full(base,tile['file'])
        meta=media_info(src)
        ensure(meta['kind']=='video' and not meta.get('hdr') and 1.15<=meta['width']/meta['height']<=3.5,
               'Use three landscape SDR clips')
        ensure(abs(meta['duration']-cuts[-1])<.55/max(1.,meta['fps']),'Version length differs from the time rail')
        if tile.get('sha256'):
            ensure(digest(src)==tile['sha256'],'Variant changed. Review footage and update the hash.')
        files.append((src,meta))
        ledger.append((src,tile))
    ensure(len({m['width']/m['height'] for _,m in files})==1,'Match the aspect ratios of all clips')
    return markers,files


class Excerpt:
    """Short, finite video selections in a disk-backed cache. No material from adjacent shots."""
    def __init__(self,file,t0,t1,max_width,cache):
        src,m=file
        fps=m['fps']
        w=max(2,round(min(max_width,m['width'])/2)*2)
        h=max(2,round(w*m['height']/m['width']/2)*2)
        self.frames=[]
        self.cache=cache
        # Only the time between the actual source cuts is eligible. Uniformly
        # downsample long segments to cap the disk footprint, never extrapolate.
        span=t1-t0
        sample=min(fps,max(1.,180./span),30.)
        end=min(m['duration'],t1)
        vf=f'trim=end={end-t0:.9f},setpts=PTS-STARTPTS,fps={sample:.9f}:round=near:eof_action=pass,scale={w}:{h}:flags=lanczos,setsar=1'
        total=max(1,round(span*sample))
        count=w*h*3
        args=DECODER+['-ss',f'{t0:.9f}','-i',str(src),'-map','0:'+str(m['stream']),'-vf',vf,
            '-threads','1','-frames:v',str(total),'-f','rawvideo','-pix_fmt','rgb24','pipe:1']
        with tempfile.TemporaryFile() as log,sp.Popen(args,stdout=sp.PIPE,stderr=log) as proc:
            try:
                while raw:=proc.stdout.read(count):
                    ensure(len(raw)==count,'Incomplete frame')
                    mat=np.frombuffer(raw,dtype=np.uint8).reshape((h,w,3))
                    ok,jpg=cv.imencode('.jpg',mat,[cv.IMWRITE_JPEG_QUALITY,96])
                    ensure(ok,'Cannot cache preview')
                    self.frames.append((cache.tell(),jpg.nbytes))
                    cache.write(jpg.tobytes())
                if proc.wait(timeout=30):
                    log.seek(0)
                    raise ValueError(log.read(360).decode('utf8','replace'))
            finally:
                if proc.poll() is None:
                    proc.kill();proc.wait()
        ensure(self.frames,'The chosen shot has no decoded frames')
        self.last=None
        self.im=None

    def get(self,t):
        k=max(0,min(len(self.frames)-1,math.floor(len(self.frames)*t+1.e-6)))
        if k!=self.last:
            pos,n=self.frames[k]
            self.cache.seek(pos)
            self.im=cv.imdecode(np.frombuffer(self.cache.read(n),dtype=np.uint8),cv.IMREAD_COLOR)
            self.last=k
        return self.im


def serif(value,em):
    mask=type_mask(value,font_path('serif',any(ord(s)>0x3000 for s in value)),max(10,round(em)),0,0,'left')
    rect=cv.boundingRect(mask)
    x,y,w,h=rect
    return mask[y:y+h,x:x+w].copy() if w and h else mask


def glyph(canvas,mask,x,y,scale,col,opacity=1.):
    if opacity<=.003 or scale<=.02:return
    w,h=max(1,round(mask.shape[1]*scale)),max(1,round(mask.shape[0]*scale))
    if x+w*.55<0 or x-w*.55>canvas.shape[1]:return
    m=cv.resize(mask,(w,h),interpolation=cv.INTER_AREA if scale<=1 else cv.INTER_CUBIC)
    dx=int(math.floor(x-(w-1)*.5))
    dy=int(math.floor(y-(h-1)*.5))
    mx=x-dx-(w-1)*.5
    my=y-dy-(h-1)*.5
    if mx+my>.025:
        m=cv.warpAffine(m,np.float32([[1,0,mx],[0,1,my]]),(w+1,h+1))
    stamp(canvas,m,dx,dy,col,min(opacity,1.))


def line(canvas,a,b,hue,weight):
    cv.line(canvas,tuple(round(16*x) for x in a),tuple(round(16*x) for x in b),hue,max(1,round(weight)),cv.LINE_AA,4)


def dot(canvas,x,y,r,hue):
    cv.circle(canvas,(round(x*16),round(y*16)),max(1,round(r*16)),hue,-1,cv.LINE_AA,4)


def brackets(canvas,x,y,w,h,size,col):
    if size<.45:return
    for i in (-1,1):
        for j in (-1,1):
            xx=x+i*w/2
            yy=y+j*h/2
            line(canvas,(xx,yy-j*size),(xx,yy),col,size*.12)
            line(canvas,(xx,yy),(xx-i*size,yy),col,size*.12)


def tint(a,b,q):
    return tuple(round(interp(i,j,q)) for i,j in zip(a,b))

class Window:
    def __init__(self,p,base,tmp,ledger,cache):
        self.w,self.h=w,h=p['size']
        self.n=p['frames']
        self.unit=self.n/576
        self.ink=as_color(p.get('fg','#22211d'))
        self.ruby=as_color(p.get('accent','#e84f29'))
        self.bg=as_color(p.get('bg','#f8f7f0'))
        self.grey=tint(self.bg,self.ink,.62)
        self.bgframe=rgb(w,h,self.bg)
        self.slots=p['cuts']
        self.slot=p['slot']-1
        self.lead=p['lead']-1
        self.chosen=p['choice']-1
        self.other=3-self.lead-self.chosen
        self.count=len(self.slots)-1
        self.m,self.files=arrange(p,base,ledger)
        self.text=p['words']
        self.col=p['words'][1:4]
        self.family=[serif(s,200) for s in self.text[:4]]
        self.logo=[label(s,180,True) for s in self.text[4:]]
        self.small=[label(s,92,True) for s in self.col]
        self.num=[label(f'{j+1:02}',88,False) for j in range(self.count)]
        self.cue=label('第 '+str(self.slot+1)+' 镜',106,True)
        self.length=label('{:.2f} s'.format(self.slots[self.slot+1]-self.slots[self.slot]),98,False)
        self.label=label('回看',92,True)
        em=min(h*.132,.73*w*200/(self.family[0].shape[1]+max(a.shape[1] for a in self.family[1:])+90))
        self.em=em
        self.prewidth=self.family[0].shape[1]*em/200
        self.wordwidth=[self.family[i+1].shape[1]*em/200 for i in range(3)]
        self.ar=min(2.32,max(1.58,self.files[0][1]['width']/self.files[0][1]['height']))
        self.middle=min(w*.61,h*.60*self.ar)
        self.side=[thumb(self.files[self.chosen][0],(x+y)/2,min(w,800))
                   for x,y in zip(self.slots,self.slots[1:])]
        self.clips=[Excerpt(file,self.slots[self.slot],self.slots[self.slot+1],min(w,1700),cache) for file in self.files]
        self.play=Excerpt(self.files[self.chosen],0,self.slots[-1],min(w,2000),cache)
        self.unit_w=w*.90/self.count

    def word(self,a,t,i,opening):
        """An inline word becomes the film gate, a chip of footage becomes the same word again."""
        w,h=self.w,self.h
        A,B,C,D,E,F,G,H,I,J,K,L=self.m
        u=self.unit
        e=self.em
        l=self.prewidth
        z=self.wordwidth[i]
        mid=w*.5
        # In the first sentence, change the measure of the word without losing its baseline.
        if opening:
            fill=phase(t,A-8*u,A+9*u)
            unfold=phase(t,B-15*u,B+16*u)
            start=phase(t,-6*u,10*u)
            wordin=phase(t,3*u,21*u)
            aside=unfold
            appear=1.
        else:
            fill=1-phase(t,K-9*u,K+3*u)
            unfold=1-phase(t,J-11*u,J+12*u)
            start=wordin=1.
            aside=unfold
            appear=1-phase(t,L-12*u,L+3*u)
        core=e*.158
        cw=interp(z,w*.202,fill)
        ch=interp(e,e*1.19,fill)
        preleft=mid-(l+core+cw+.32*e)*.5
        focus=preleft+l+core+cw*.5
        facing=1-aside
        yy=h*.50
        # A round red stop will later resolve into a five-stroke emblem.
        x=interp(focus,mid,unfold)
        y=interp(yy,h*.485,unfold)
        tipx=focus+cw*.5+e*.245
        tipy=yy+e*.36
        xpre=preleft+l*.5-w*.66*aside
        if opening:
            # Subtle line ascent. The sentence stands still before the word opens.
            glyph(a,self.family[0],xpre,yy+e*.18*(1-start),e/200,self.ink,start*facing)
            cue=phase(t,A-26*u,A-10*u)*(1-phase(t,A+4*u,A+14*u))
            marker=e*.1
            if cue:
                high=phase(t,A-24*u,A-9*u)
                span=(cw+marker*2)*high
                left=focus-cw*.5-marker
                place(a,None,left+span*.5,yy,span,e*1.17,e*.054,cue,fill=tint(self.bg,self.ruby,.23))
                for xx,v in [(left,1),(left+span,-1)]:
                    col=tint(self.bg,self.ruby,cue)
                    line(a,(xx,yy-e*.57),(xx,yy+e*.57),col,h*.0033)
                    dot(a,xx,yy+e*v*.61,e*.044,col)
        else:
            glyph(a,self.family[0],xpre-w*.49*(1-appear),yy,e/200,self.ink,appear*facing)
        glyph(a,self.family[i+1],focus-w*.32*(1-appear),yy+e*.20*(1-wordin),e/200,
              self.ink,wordin*appear*(1-fill))
        if opening:
            if wordin*facing>.03:
                dot(a,tipx+.55*w*aside,tipy,e*.068*wordin,tint(self.bg,self.ruby,facing))
        elif t<L+1:
            sign=phase(t,L-10*u,L+1*u)
            dot(a,interp(tipx+.55*w*aside,mid,sign),interp(tipy,yy,sign),
                 e*.067,tint(self.bg,self.ruby,facing*(1-sign)))
        return x,y,cw,ch,fill,unfold

    def band(self,a,t):
        w,h=self.w,self.h
        A,B,C,D,E,F,G,H,I,J,K,L=self.m
        u=self.unit
        z=self.lead
        if t<=B+16*u:
            cx,cy,cw,ch,fill,unfold=self.word(a,t,z,True)
            if fill<.001:return
        else:
            cx,cy,cw,ch,fill,unfold=.5*w,.485*h,.2*w,.13*h,1.,1.
        wide=min(.835*w,h*.786*self.ar)
        rw=interp(cw,wide,unfold)
        rh=interp(ch,wide/self.ar,unfold)
        rad=interp(ch*.48,h*.016,unfold)
        expose=phase(t,C-19*u,C+17*u)
        pick=phase(t,D-12*u,D+14*u)
        chooser=phase(t,E-15*u,E+13*u)
        side=self.unit_w*.935
        width=interp(interp(side,w*.333,pick),self.middle,chooser)
        base=(self.slot-(self.count-1)*.5)*self.unit_w
        cx=interp(cx,w*.5+base*(1-pick),expose)
        cy=interp(cy,h*interp(.502,.453,chooser),expose)
        rw=interp(rw,width,expose)
        rh=interp(rh,width/self.ar,expose)
        rad=interp(rad,h*interp(.007,.017,pick),expose)
        gate=expose*(1-chooser)
        filmindex=(t-(A-2*u))/(C-A)
        im=self.clips[z].get(min(1.,filmindex))
        if expose:
            spacing=rw+interp(self.unit_w*.065,w*.014,pick)
            for j,other in enumerate(self.side):
                if j==self.slot:continue
                dist=j-self.slot
                fx=cx+dist*spacing
                if fx+rw*.51<0 or fx-rw*.51>w:continue
                quant=phase(t,C-11*u+abs(dist)*1.4*u,C+14*u+abs(dist)*1.4*u)
                opacity=(1-chooser)*(1-.55*pick)*quant
                fy=cy+h*.065*(1.-quant)*(1. if j%2 else -1.)+h*.42*chooser
                place(a,other,fx,fy,rw,rh,rad,opacity,shadow=h*.006)
                m=self.num[j]
                glyph(a,m,fx,fy+rh*.5+h*.048,h*.026/88,self.grey,opacity)
            opacity=phase(t,C-3*u,C+11*u)*(1-chooser)
            if opacity:
                glyph(a,self.num[self.slot],cx,cy+rh*.5+h*.048,h*.026/88,self.ruby,opacity)
                high=h*(.040+.007*pick)
                glyph(a,self.cue,w*.5,cy-rh*.5-h*.106,high/106,self.ink,opacity)
                glyph(a,self.length,w*.5,cy+rh*.5+h*.124,h*.034/98,self.grey,pick*opacity)
        if chooser:
            self.offers(a,t,phase(chooser,.35,1.))
        place(a,im,cx,cy,rw,rh,rad,alpha=fill,shadow=h*.011*fill)
        if gate>.01:
            brackets(a,cx,cy,rw+h*.016,rh+h*.016,h*(.014+.014*pick),tint(self.bg,self.ruby,min(1.,gate*1.75)))

    def offers(self,a,t,amount=1):
        w,h=self.w,self.h
        A,B,C,D,E,F,G,H,I,J,K,L=self.m
        u=self.unit
        slide=medial([(F-9*u,F+9*u,self.lead,self.other),(G-10*u,G+10*u,self.other,self.lead),
                      (H-12*u,H+12*u,self.lead,self.chosen)],t)
        masks=self.small
        maxwidth=max(v.shape[1] for v in masks)
        scale=min(h*.038/92,w*.133/maxwidth)
        pitch=max(w*.112,scale*maxwidth+h*.072)
        center=.5*w
        y=.854*h+(1-amount)*.056*h
        xx=center+(slide-1)*pitch
        # Invert glyphs only where the moving selection actually covers them.
        # This keeps both labels readable at the midpoint of the swipe.
        bw,bh=round(pitch*.90),round(h*.087)
        l=round(xx-bw/2)
        top=round(y-bh/2)
        capsule=rgb(bw,bh,self.ink)
        for i,m in enumerate(masks):
            x=center+(i-1)*pitch
            glyph(a,m,x,y,scale,self.ink,amount)
            glyph(capsule,m,x-l,y-top,scale,self.bg)
        mask=rr(bw,bh,bh*.5).astype('f')*(amount/255)
        area=a[top:top+bh,l:l+bw]
        cv.blendLinear(area,capsule,1.-mask,mask,dst=area)
        if amount>.4:
            height=h*.010
            dot(a,xx,y-h*.073,height,tint(self.bg,self.ruby,amount))

    def carousel(self,a,t):
        w,h=self.w,self.h
        u=self.unit
        A,B,C,D,E,F,G,H,I,J,K,L=self.m
        slide=medial([(F-9*u,F+9*u,self.lead,self.other),(G-10*u,G+10*u,self.other,self.lead),
                      (H-12*u,H+12*u,self.lead,self.chosen)],t)
        gather=phase(t,E+13*u,F-8*u)
        openplay=phase(t,I-15*u,I+1)
        x,y=w*.5,h*interp(.453,.434,openplay)
        size=min(w*.787,h*.721*self.ar)
        rw=interp(self.middle,size,openplay)
        rh=rw/self.ar
        for i,clip in enumerate(self.clips):
            distance=i-slide
            side=min(1.,abs(distance))
            opacity=(1.-side*(1.-gather))*(1.-side*openplay)
            if opacity<.002:continue
            cx=x+distance*(self.middle+(.020+(1-gather)*.17+openplay*.44)*w)
            if cx+rw*.52<0 or cx-rw*.52>w:continue
            if i==self.lead:
                playback=1 if t<(F+G)*.5 else (t-(G-9*u))/(H-G+16*u)
            elif i==self.other:playback=(t-E-12*u)/max(1,G-E-12*u)
            else:playback=(t-(H-18*u))/max(1,I-H+9*u)
            place(a,clip.get(playback),cx,y,rw,rh,h*.017,opacity,
                  shadow=h*.011,tone=1.-.115*side)
        if openplay<.51:self.offers(a,t,1-phase(openplay,0,.51))
        if openplay>.51:self.transport(a,t,phase(openplay,.51,1.),0)

    def transport(self,a,t,appear,fraction):
        w,h=self.w,self.h
        y=h*(.879+.09*(1-appear))
        portion=w*.58
        x=w*.5-portion*.5
        scale=portion/self.slots[-1]
        head=x+portion*fraction
        ink=tint(self.bg,self.ink,appear)
        red=tint(self.bg,self.ruby,appear)
        for j,(start,end) in enumerate(zip(self.slots,self.slots[1:])):
            mid=x+scale*(start+end)*.5
            width=(end-start)*scale-h*.007
            if width<h*.004:continue
            active=start<=fraction*self.slots[-1]<end or (j==self.count-1 and fraction>=1.)
            color=red if j==self.slot else ink
            place(a,None,mid,y,width,h*.009,h*.004,appear*(1. if active else .25),
                  fill=self.ruby if j==self.slot else self.ink)
            if width>h*.048:
                glyph(a,self.num[j],mid,y+.041*h,h*.024/88,color,1 if active else .59)
        line(a,(head,y-h*.021),(head,y+h*.018),red,.0027*h)
        dot(a,head,y-h*.021,.0044*h,red)
        glyph(a,self.label,x-w*.051,y,h*.03/92,self.ink,appear)

    def reprise(self,a,t):
        w,h=self.w,self.h
        u=self.unit
        *_,I,J,K,L=self.m
        fraction=min(1.,(math.floor(t+.5)-I-1)/(J-I-1))
        im=self.play.get(fraction)
        size=min(w*.787,h*.721*self.ar)
        if t<J-11*u:
            x,y,rw,rh,rad,fill=.5*w,.434*h,size,size/self.ar,h*.017,1.
            self.transport(a,t,1,fraction)
        else:
            x,y,cw,ch,fill,unfold=self.word(a,t,self.chosen,False)
            if fill>.001:
                rw=interp(cw,size,unfold)
                rh=interp(ch,size/self.ar,unfold)
                y-=h*.051*unfold
                rad=interp(ch*.48,h*.017,unfold)
                leave=1-phase(t,J-11*u,J+4*u)
                if leave:self.transport(a,t,leave,fraction)
            if t>=J:
                # Let the six-shot preview finish, then return to the selected word.
                pick=phase(t,J,J+6*u)
                shot=self.clips[self.chosen].get(.46+.54*phase(t,J,K))
                im=shot if pick>=1 else mix(im,shot,pick)
            if t>L-10*u:self.signature(a,t)
        if fill>.001:
            place(a,im,x,y,rw,rh,rad,fill,shadow=h*.011*fill)

    def signature(self,a,t):
        w,h=self.w,self.h
        u=self.unit
        L=self.m[-1]
        ma,mb=self.logo
        scale=min(h*.067/180,w*.51/(ma.shape[1]+mb.shape[1]))
        gap=h*.178
        leftspan=ma.shape[1]*scale
        rightspan=mb.shape[1]*scale
        center=.5*w+(leftspan-rightspan)*.5
        split=phase(t,L-1*u,L+14*u)
        x=interp(.5*w,center,split)
        y=.5*h
        for j,high in enumerate([.36,.70,1.,.69,.41]):
            amount=phase(t,L-5*u+abs(j-2)*2.5*u,L+11*u+abs(j-2)*2*u)
            if not amount:continue
            speed=phase(t,L-6*u,L+8*u)
            xx=x+(j-2)*.0185*h*speed
            height=interp(.013*h,h*.095*high,amount)
            place(a,None,xx,y,.0128*h,height,h*.007,phase(t,L-5*u,L+u),
                  angle=-13*speed,fill=self.ruby)
        for m,side in [(ma,-1),(mb,1)]:
            rise=phase(t,L+(1 if side==-1 else 4)*u,L+(18 if side==-1 else 21)*u)
            if rise:
                span=m.shape[1]*scale
                glyph(a,m,x+side*(span+gap)*.5,y+(1-rise)*h*.032,scale,self.ink,rise)

    def frame(self,t):
        a=self.bgframe.copy()
        E,I=self.m[4],self.m[8]
        if t<=E+13*self.unit:self.band(a,t)
        elif t<I+1:self.carousel(a,t)
        else:self.reprise(a,t)
        return a


def window(p,base,tmp,ledger,warnings):
    with tempfile.TemporaryFile(dir=tmp) as cache:
        studio=Window(p,base,tmp,ledger,cache)
        u=studio.unit
        A,B,C,D,E,F,G,H,I,J,K,L=studio.m
        for f in range(studio.n):
            # Shutter integration on large moves only. The actual replay is frame-exact.
            if any(abs(f-x)<span*u for x,span in ((B,15),(C,19),(D,13),(E,15),
                       (F,9),(G,10),(H,12),(I-7*u,7),(J+1*u,11),(L,9))):
                rapid=any(abs(f-x)<7*u for x in (B,C,D,F,G,H,J,L))
                steps=7 if rapid else 3
                total=None
                for j in range(steps):
                    pose=studio.frame(f+.217*(j/(steps-1)-.5))
                    if total is None:total=pose.astype(np.uint16)
                    else:total+=pose
                total+=steps//2
                total//=steps
                yield total.astype('uint8')
            else:yield studio.frame(f)


def window_score(dest,frames,slots):
    """A short suite in D. Four phrases breathe at the camera positions.
    The three takes are variations of the opening motif. Re-entry point
    and harmony move with the authored gesture anchors."""
    from cine_bright import Score
    s=Score(24,801439)
    A,B,C,D,E,F,G,H,I,J,K,L=[i/24 for i in frames]
    def spread(t,chord,vol=.124,dur=1.95,instr='felt',lag=.036):
        for i,k in enumerate(chord):
            s.tone(t+lag*i,instr,k,dur,vol*(.90**i),-.49+.98*i/max(1,len(chord)-1))
    def rustle(t,seconds,vol,pan=0):
        s.sweep(max(0,t-seconds*.64),seconds,vol*.31,130,1400,.68,pan)
        s.sweep(max(0,t-seconds*.47),seconds*.84,vol*.14,850,10500,.62,pan)
    def pat(t,k=69,pan=0,power=1):
        s.fx(t,'click',.145*power,pan)
        s.tone(t+.004,'wood',k,.58,.185*power,pan)
    # A held interval, a quiet pen touch, two answering upper notes.
    spread(.03,[50,57,64,66],.13,2.35,lag=.057)
    s.tone(.47,'felt',73,1.7,.135,.15)
    s.tone(.76,'pluck',74,.68,.104,.25)
    pat(max(.05,A-.76),74,.14,.58)
    pat(A-.07,69,.31,.91)
    s.fx(A-.19,'page',.144,.17)
    s.tone(A+.046,'felt',69,1.75,.14)
    s.pad(A-.61,[54,61,64],B-A+1.24,.029)
    rustle(B,.82,.187,-.2)
    s.tone(B-.042,'bass',43,1.49,.194)
    s.tone(B-.035,'bass',31,1.18,.21)
    spread(B,[59,66,69,74],.139,1.68,lag=.04)
    s.pad(B-.19,[50,59,66,74],C-B+.74,.026,.28,.63)
    s.tone(B+(C-B)*.48,'crystal',78,.94,.081,.47)
    rustle(C,.65,.147,.14)
    for j,k in enumerate([66,64,59,57,54,52]):
        v=(j-1.4)*.057
        pat(C+v,k,.15*j-.45,.37+.044*j)
    spread(C+.109,[40,52,59,66],.117,1.98,lag=.05)
    s.tone(C+.2,'bow',62,max(.71,D-C+.39),.048,-.31)
    s.fx(D-.27,'page',.126,-.24)
    pat(D,64,.1)
    spread(D+.04,[45,61,64,71],.13,1.44)
    s.sweep(D+.24,max(.33,E-D-.08),.007,1400,11500)
    # The same three accents turn in space with the horizontal carousel.
    for j,(now,nxt,bass,chord) in enumerate([
         (E,F,38,[54,61,66,69]),(F,G,42,[52,57,64,68]),
         (G,H,43,[54,59,62,69]),(H,I,45,[55,59,62,64])]):
        dt=nxt-now
        lr=[0,-.58,.14,.58][j]
        rustle(now,.43+.035*j,.22,lr)
        pat(now+.055,chord[-1],lr,.86)
        s.fx(now+.035,'kick',.195)
        s.tone(now+.071,'bass',bass-12,dt*.54,.168)
        s.tone(now+.053,'bass',bass,dt*.71,.215)
        spread(now+.13,chord,.091,min(1.38,dt+.21),lag=.025)
        s.pad(now-.1,chord[:3],dt+.27,.024,.29,.7)
        for frac,idx,vol in [(.26,2,.122),(.47,3,.118),(.66,1,.093),(.83,0,.069)]:
            pan=(-1)**(idx+j)*.37
            s.tone(now+dt*frac,'pluck',chord[idx]+(12 if j==3 else 0),.39,vol,pan)
            s.fx(now+dt*frac+.015,'hat',vol*.31,pan)
        s.fx(now+dt*.47,'snap',.073,lr)
    # Air before the playback, a broader bowed phrase. Cut-length-aware accents.
    rustle(I-.18,.75,.158)
    pat(I+.037,74,0,.74)
    begin=I+1/24
    duration=J-begin
    for i,(b,chord) in enumerate([(38,[54,61,64,69]),(35,[54,59,62,66]),
                                  (43,[55,59,62,69]),(45,[55,59,64,69])]):
        start=begin+duration*i*.25
        s.fx(start,'kick',.172)
        s.tone(start,'bass',b-12,duration*.19,.139)
        s.tone(start,'bass',b,duration*.236,.16)
        spread(start+.019,chord,.097,1.6,lag=.075)
        s.pad(start-.22,chord,duration*.32+.08,.033,.29,.6)
        if i!=2:s.fx(start+.48,'hat',.028,-.5+.25*i)
    for j,k in enumerate([66,69,71,74]):
        tm=begin+duration*.213*j
        s.tone(tm,'bow',k,1.33,.052 if j!=3 else .068,(-1)**j*.48)
    for j,f in enumerate(slots[1:-1]):
        pos=begin+duration*f/slots[-1]
        s.tone(pos,'wood',[69,74,71,69,64,62,59,57][j],.6,.132,(-1)**j*.3)
    # Red punctuation becomes the last note of the ident.
    rustle(J,.7,.23,.27)
    spread(J+.1,[47,57,62,66],.137,1.87,lag=.063)
    pat(K-.16,73,.16,.68)
    spread(K+.027,[45,61,64,69],.126,1.38,lag=.028)
    s.tone(L-.117,'wood',62,.6,.135,.04)
    spread(L+.023,[38,57,64,66],.119,2.3,lag=.021)
    spread(L+.052,[69,74,78,81,86],.112,1.74,'crystal',.065)
    s.pad(L-.08,[50,57,61,66],2.27,.033,.21,.55)
    s.tone(L+.03,'bass',26,1.6,.18)
    s.room('memory')
    s.save(dest,1.1,1.12)


def variant_clips(folder):
    """Require a common shot plan with exactly one changed slot. Use the delivered
    media for playback, even if the off-line source has since moved."""
    folder=Path(folder).resolve(strict=True)
    times=[]
    tiles=[]
    signatures=[]
    for i in (1,2,3):
        f=folder/f'option-{i}.json'
        edit=read_json(f)
        ensure(edit['format']=='cineweave.1' and 2<=len(edit['shots'])<=9,'Use 2–9 shots per option')
        movie=f.with_suffix('.mp4')
        ensure(movie.is_file(),f'Render {f.name} alongside its JSON before using window')
        meta=media_info(movie)
        fps=numeric(edit['fps'],12,60,'fps')
        ensure(meta['kind']=='video' and abs(meta['fps']-fps)<.002,'Expected the movie at the edit frame rate')
        n=[0]
        keys=[]
        for shot in edit['shots']:
            uid=shot['asset']
            item=edit['assets'][uid]
            ensure(isinstance(shot['frames'],int) and shot['frames']>0,'Expected frame counts')
            n.append(n[-1]+shot['frames'])
            # Same media may be catalogued under different names. A filename
            # change alone never counts as creative work when the digest is present.
            keys.append(dict(media=item.get('sha256') or item.get('file'),
                       shot={k:v for k,v in shot.items() if k not in ('asset','note','source_out','source_db')}))
        config=(n,fps,edit['size'],[meta['width'],meta['height']])
        if not times:
            times=[k/fps for k in n]
            previous=config
        ensure(config==previous,'Frame counts, frame rate and picture size must match across the three edits')
        signatures.append(keys)
        sha=digest(movie)
        review=f.with_suffix('.review')/'qc.json'
        if review.exists():
            record=read_json(review)
            ensure(record['sha256']==sha and record['edit_sha256']==digest(f) and record['decoded']==n[-1],
                   'Version no longer matches its QC or edit. Render it again first.')
        tiles.append(dict(file=str(movie),sha256=sha,origin=f'Local audition / option-{i}.mp4',
            rights='Follow the rights of the underlying clips. Inspect the audition material before publishing.',
            note='edit sha256 '+digest(f)))
    changes=[j for j,(a,b,c) in enumerate(zip(*signatures)) if not a==b==c]
    ensure(len(changes)==1,'For this film, change exactly one shot. Lock the other choices in the audition board.')
    j=changes[0]
    ensure(all(signatures[x][j]!=signatures[y][j] for x,y in [(0,1),(0,2),(1,2)]),
           'Give the variable slot three distinct takes')
    ensure(len({i['sha256'] for i in tiles})==3,'Three different rendered options are required')
    ensure(len({Path(a['file']).parent for a in tiles})==1,'Expected a shared input directory')
    return tiles,times,j+1


def make_window(source,dest,lead=2,choice=3,prefix='这一刻，',labels=('清晨','午后','傍晚'),
                brand=('映序','选镜室'),height=720,guide=None,draft=False):
    from cine_bundle import transfer
    dst=Path(dest).resolve()
    ensure(not dst.exists(),'Choose a new directory for the film')
    tiles,slots,index=variant_clips(source)
    ensure(height in (360,540,720,1080),'Use 360, 540, 720 or 1080')
    ensure(lead in (1,2,3) and choice in (1,2,3) and lead!=choice,'Choose different opening and final versions')
    words=[prefix,*labels,*brand]
    ensure(len(words)==6 and all(safe_caption(t) for t in words) and len(set(labels))==3,
           'Use a prefix, three different labels and a two-part end mark')
    n=576
    markers=list(DEFAULT)
    notes=dict(mode='director',style='window',motion_demo=True,slot=index,
               lead=lead,choice=choice,warnings=[])
    if guide:
        g=read_json(guide)
        ensure(g.get('format')=='cineweave.guide.1' and g['basis']=='reviewed_visual_events',
               'Use a reviewed 12-mark guide or omit --guide')
        dur=numeric(g['duration'],.01,86400,'guide length')
        markers=[numeric(s['start'],0,dur,'reviewed mark')/dur for s in g['shots'][1:]]
        notes.update(mode='director + visual guide',basis=g['basis'],reference_sha256=g['source_sha256'],
                     reference_duration=dur,reviewed=g['anchors'])
    marks=timeline(n,markers)
    notes['camera']=[dict(gesture=k,frame=j,position=t) for k,j,t in zip(ANCHORS,marks,markers)]
    props=dict(format='cineweave.plate.1',kind='window',size=[height*16//9,height],frames=n,
               fps=24,tiles=tiles,slot=index,cuts=slots,lead=lead,choice=choice,words=words,markers=markers)
    dst.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent,prefix='.cw-window-') as tmp:
        path=Path(tmp)
        save_json(path/'window.json',props)
        track=path/'window.wav'
        window_score(track,marks,slots)
        project=dict(format='cineweave.1',size=props['size'],fps=24,name=' / '.join(brand),notes=notes,
            assets=dict(movement=dict(recipe='window.json',origin='Cineweave / window',
                     rights='See the three original audition clips and their source notes.')),
            shots=[dict(asset='movement',frames=n,note='Continuous camera study with embedded footage')],
            audio=dict(mood='foley',music=dict(file=track.name,origin='Cineweave / window_score',
                  rights='Original synthesized score',sha256=digest(track)),target_lufs=-15.7))
        f=path/'edit.json'
        save_json(f,project)
        report=transfer(f,dst,rebuild=True,draft=draft,quality=16)
    report.update(slot=index,gestures=marks,replay_frames=[marks[8]+1,marks[9]],version=choice)
    return report
