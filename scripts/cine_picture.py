"""Frame-addressed stills, photographic layouts, live type and optical transitions."""
import math
import os
from pathlib import Path
import re
from functools import lru_cache

import numpy as np
import cv2 as cv
from PIL import Image, ImageDraw, ImageFont
from cine_base import as_color, ensure

EASES = {'linear','smooth','cubic','out','in','brake','step'}
LOOK = {'clean','warm','silver','night','punch','cyan','mono','print','raw'}
MOVES = {'hold','push','pull','left','right','up','down','punch','float','dolly'}
LAYOUTS = {'full','fit','print','film','matte','split','window','cyan','circle','spread','stack','scan','screenprint'}
ENTRIES = {'cut','dip','dissolve','iris','slide','reveal','whip','zoom','light'}
TYPE_ANIMS = {'none','rise','track','wipe','fade','snap','type'}
FONTS = {'serif','sans','bold','italic','mono','heavy','brush','book','narrow'}

def ease(t, curve='smooth'):
    u = min(1.,max(0.,t))
    if curve=='linear':
        return u
    if curve=='out':
        return 1-(1-u)**3
    if curve=='in':
        return u**3
    if curve=='brake':
        return 1-(1-u)**5
    if curve=='step':
        return int(u*10)/10
    if curve=='cubic':
        return (4*u**3 if u<.5 else 1-4*(1-u)**3)
    return u*u*(3-2*u)


def camera(s,t):
    t = t if 'keys' in s else ease(t,s.get('ease','smooth'))
    focus = s.get('focus',[.5,.5])
    if 'keys' in s:
        frame=t*(s['frames']-1)
        ix=next((i for i,k in enumerate(s['keys']) if k[0]>=frame),len(s['keys'])-1)
        ka,kb=s['keys'][max(0,ix-1)],s['keys'][ix]
        ratio=ease((frame-ka[0])/max(1,kb[0]-ka[0]),s.get('ease','smooth'))
        return [x+(y-x)*ratio for x,y in zip(ka[1:],kb[1:])]
    if 'pose' in s:
        a,b = s['pose']
        return [v+(w-v)*t for v,w in zip(a,b)]
    x,y=focus
    move=s.get('move','hold')
    if move=='float':
        return 1.12+.06*t,x+.014*math.sin(t*math.pi),y+.04*(1-2*t),1.3-2.5*t
    if move=='push':
        return 1+.13*t,x,y,0
    if move=='pull':
        return 1.16-.16*t,x,y,0
    if move=='punch':
        return 1+.29*(1-t)**4,x,y,0
    if move=='dolly':
        return 1.05+.36*t,x,y,0
    if move in ('left','right','up','down'):
        v=(.5-t)*(.13 if move in ('left','up') else -.13)
        return (1.18,x+v,y,0) if move in ('left','right') else (1.18,x,y+v,0)
    return 1,x,y,0


def crop(a,w,h,pose,fit=False,matte=(0,0,0)):
    z,x,y,ang=pose
    iw,ih=a.shape[1],a.shape[0]
    r=math.radians(ang)
    ca,sa=abs(math.cos(r)),abs(math.sin(r))
    if fit:
        k=z*min(w/(iw*ca+ih*sa),h/(ih*ca+iw*sa))
        u,v=iw*x,ih*y
    else:
        k=max(1.,z)*max((w*ca+h*sa)/iw,(h*ca+w*sa)/ih)
        dx,dy=(w*ca+h*sa)/(2*k),(h*ca+w*sa)/(2*k)
        u,v=max(dx,min(iw*x,iw-dx)),max(dy,min(ih*y,ih-dy))
    if w==iw and h==ih and k==1.0 and u==iw/2 and v==ih/2 and not ang:
        return a.copy()
    mat=cv.getRotationMatrix2D((float(u-.5),float(v-.5)),ang,k)
    mat[:,2] += (w*.5-u,h*.5-v)
    return cv.warpAffine(a,mat,(w,h),flags=cv.INTER_LINEAR,
                         borderMode=cv.BORDER_CONSTANT if fit else cv.BORDER_REPLICATE,borderValue=matte)


def mix(a,b,u):
    return cv.addWeighted(a,1-u,b,u,0)


def rgb(w,h,col):
    return np.full((h,w,3),col,dtype='uint8')


def mask_blend(a,b,m):
    alpha=m.astype(np.float32,copy=False)
    return cv.blendLinear(a,b,1-alpha,alpha)


@lru_cache(18)
def lut(low,high):
    return np.linspace(low,high,256).round().clip(0,255).astype('uint8').reshape(1,256,3)


def duotone(a,low,high):
    y=cv.cvtColor(a,cv.COLOR_RGB2GRAY)
    return cv.LUT(cv.cvtColor(y,cv.COLOR_GRAY2RGB),lut(low,high))


def grade(a,preset):
    if preset in ('clean','raw'):
        return a
    if preset=='mono':
        return duotone(a,(7,8,9),(239,239,234))
    if preset=='silver':
        return mix(duotone(a,(14,26,34),(230,224,199)),a,.16)
    if preset=='warm':
        return mix(duotone(a,(30,23,31),(255,234,207)),a,.73)
    if preset=='night':
        return mix(duotone(a,(1,6,16),(185,211,234)),a,.72)
    if preset=='cyan':
        return duotone(a,(1,31,64),(201,227,222))
    if preset=='print':
        return mix(duotone(a,(30,27,24),(238,225,201)),a,.51)
    return cv.LUT(a,lut((-14,-16,-22),(274,266,260)))


@lru_cache(3)
def stock(w,h,col):
    rng=np.random.default_rng(1202)
    a=rgb(w,h,col)
    for size,std in [(1,2.5),(8,1.5),(70,3.)]:
        g=rng.normal(0,std,(max(2,h//size),max(2,w//size))).astype('int16')
        if size>1:
            g=cv.resize(g,(w,h),interpolation=cv.INTER_CUBIC)
        a=cv.add(a,cv.merge([g]*3),dtype=0)
    return a


def mount(bg,a,x,y,angle=0,radius=0,shadow=0,circle=False):
    """Flat printed layer centered on canvas. Composite with a masked, offset shadow."""
    h,w=bg.shape[:2]
    ah,aw=a.shape[:2]
    m=np.full((ah,aw),255,np.uint8)
    if circle:
        m[:]=0
        cv.circle(m,(aw//2,ah//2),min(aw,ah)//2-1,255,-1,16)
    elif radius>0:
        m[:]=0
        r=max(1,min(round(radius),min(ah,aw)//3))
        cv.rectangle(m,(r,0),(aw-r-1,ah-1),255,-1)
        cv.rectangle(m,(0,r),(aw-1,ah-r-1),255,-1)
        for i in (r,aw-r-1):
            for j in (r,ah-r-1):
                cv.circle(m,(i,j),r,255,-1,16)
    mat=cv.getRotationMatrix2D(((aw-1)*.5,(ah-1)*.5),angle,1)
    mat[:,2]+=(x-aw*.5,y-ah*.5)
    al=cv.warpAffine(m,mat,(w,h))
    if shadow:
        s=max(1,round(shadow))
        af=cv.resize(al,(max(2,w//4),max(2,h//4)),interpolation=cv.INTER_AREA)
        af=cv.GaussianBlur(af,(0,0),max(1,shadow*.25))
        am=cv.warpAffine(af,np.float32([[4,0,s*.28],[0,4,s*.55]]),(w,h))
        bg=cv.multiply(bg,cv.cvtColor(255-am//3,cv.COLOR_GRAY2RGB),scale=1/255)
    plate=cv.warpAffine(a,mat,(w,h),borderMode=cv.BORDER_REPLICATE)
    return mask_blend(bg,plate,al.astype('float32')/255)


def visual(a,s,proj,idx,t):
    w,h=proj['size']
    unit=min(w,h)
    col=as_color(s.get('bg',proj.get('bg','#101113')))
    if a is None:
        return stock(w,h,col).copy() if s.get('paper') else rgb(w,h,col)
    pose=camera(s,t)
    layout=s.get('layout','full')
    tint=s.get('grade','clean')
    def picture(ww,hh):
        return grade(crop(a,ww,hh,pose),tint)
    if layout in ('full','fit'):
        return grade(crop(a,w,h,pose,fit=layout=='fit',matte=col),tint)
    if layout=='stack':
        # One photograph printed at three scales. The two loose prints settle
        # before the main image covers their edges, with parallax from the tilt.
        canvas=stock(w,h,col).copy()
        wide=w>=h
        for k in range(3):
            q=ease((t-.066*k)/.57,'brake')
            px,py,z,ang=((.183,.64,1.67,13),(.808,.36,1.46,-12),(.50,.502,1.,-3.4))[k]
            if not wide:px,py=py,px
            ww,hh=(round(w*(.435 if k==2 else .376)),round(h*(.694 if k==2 else .64))) if wide else (
                    round(w*(.77 if k==2 else .66)),round(h*(.46 if k==2 else .39)))
            page=round(.022*unit)+1
            board=stock(ww+2*page,hh+2*page,(239,233,217)).copy()
            sub=pose if k==2 else (z,.26+.48*k,.45+.1*k,0)
            view=crop(a,ww,hh,sub)
            board[page:page+hh,page:page+ww]=grade(view,(('silver','warm',tint) if idx%2==0 else ('warm','cyan',tint))[k])
            drift=(1.-q)*.172*unit
            canvas=mount(canvas,board,w*px+(k-1)*drift,h*py+drift,ang+(1.-q)*12*(k-1.23),shadow=unit*.022)
        return canvas
    if layout=='screenprint':
        # Treat the frame as two spot inks. The diagonal overscan bar is a graphic accent.
        from cine_poster import halftone
        image=halftone(crop(a,w,h,pose),(21,23,26),(244,236,214),max(3,unit*.0097))
        ink=as_color(proj.get('fg','#ff6636'))
        x=round(w*(-.1+1.27*ease(t/.74,'brake')))
        for offset,thick in ((0,.019),(.032,.006)):
            p0=x+round(w*offset)
            cv.line(image,(p0,0),(p0-round(h*.17),h-1),ink,max(1,round(unit*thick)),16)
        return image
    if layout=='scan':
        # Reveal real colour from a two-ink proof; all marks are graphical.
        image=picture(w,h)
        ink=as_color(proj.get('fg','#b3eada'))
        x=round(w*ease(.088+t*1.02,'smooth'))
        if x<w:
            image[:,x:]=duotone(image[:,x:],(3,9,18),ink)
            cv.line(image,(x,0),(x,h-1),ink,max(1,round(unit*.003)),16)
            for k in range(7):
                y=round(h*(k+1)/8)
                cv.line(image,(x,y),(x+round(unit*(.045 if k%2 else .022)),y),ink,max(1,round(unit*.002)),16)
        return image
    if layout=='split':
        canvas=rgb(w,h,col)
        gap=max(1,round(.007*unit))
        for j in range(3):
            if w>=h:
                x0,x1=round(j*w/3)+gap,round((j+1)*w/3)-gap
                canvas[:,x0:x1]=grade(crop(a,x1-x0,h,(pose[0],(.21,.50,.79)[j],pose[2],0)),tint)
            else:
                y0,y1=round(j*h/3)+gap,round((j+1)*h/3)-gap
                canvas[y0:y1,:]=grade(crop(a,w,y1-y0,(pose[0],pose[1],(.23,.5,.77)[j],0)),tint)
        return canvas
    if layout=='film':
        canvas=rgb(w,h,(19,21,20))
        b=round(unit*.075)
        canvas[b:h-b,b:w-b]=picture(w-2*b,h-2*b)
        for x in range(round(unit*.039),w,max(7,round(unit*.073))):
            for y in (b//2,h-b//2):
                cv.rectangle(canvas,(x-round(.017*unit),y-round(.011*unit)),
                             (x+round(.017*unit),y+round(.011*unit)),col,-1,16)
        return canvas
    if layout=='circle':
        side=round(unit*.79)
        return mount(stock(w,h,col).copy(),picture(side,side),w/2,h/2,circle=True,shadow=.016*unit)
    if layout=='window':
        scale=min(.87*w/a.shape[1],.84*h/a.shape[0])
        ww,hh=max(2,round(a.shape[1]*scale)),max(2,round(a.shape[0]*scale))
        return mount(rgb(w,h,col),picture(ww,hh),w/2,h/2,
                     radius=unit*.018,shadow=unit*.036)
    if layout=='matte':
        bg=rgb(w,h,col)
        x,y=round(.09*w),round(.105*h)
        bg[y:h-y,x:w-x]=picture(w-2*x,h-2*y)
        return bg
    if layout=='spread':
        p=round(.048*unit)
        bg=stock(w,h,col).copy()
        if w>=h:
            bg[p:h-p,w//2:w-p]=picture(w-w//2-p,h-2*p)
        else:
            bg[p:h//2,p:w-p]=picture(w-2*p,h//2-p)
        return bg
    p=round(unit*.025)
    ww,hh=(round(min(.77*w,1.1*h)),round(.70*h)) if w>=h else (round(.78*w),round(min(1.13*w,.71*h)))
    paper_color=(236,230,208) if layout=='print' else (5,44,76)
    board=stock(ww+2*p,hh+4*p,paper_color).copy()
    board[p:p+hh,p:p+ww]=picture(ww,hh) if layout=='print' else duotone(
        crop(a,ww,hh,pose),(0,39,71),(205,230,218))
    if s.get('caption'):
        draw_type(board,dict(value=s['caption'],font='book',size=p*1.19/min(board.shape[:2]),
            at=[p/(ww+2*p),(hh+2.45*p)/(hh+4*p)],anchor='left',max_width=.90,
            color='#203035' if layout=='print' else '#cfdfd9'),0,1,proj,[],idx)
    return mount(stock(w,h,col).copy(),board,w/2,h/2,s.get('angle',(-2.6,1.3,-.7,2.2)[idx%4]),
                 shadow=unit*.019)


@lru_cache(128)
def font_path(key,cjk):
    system_root=os.getenv('WINDIR') or os.getenv('SystemRoot')
    win=Path(system_root)/'Fonts' if system_root else None
    zh={'serif':['NotoSerifSC-VF.ttf','simsun.ttc'],'brush':['STXINGKA.TTF','simkai.ttf'],
        'book':['simfang.ttf','simsun.ttc'],'heavy':['Source Han Serif SC Heavy (TrueType).ttf','msyhbd.ttc'],
        'bold':['msyhbd.ttc','sourcehansansb.ttf'],'mono':['simfang.ttf']}
    en={'serif':['georgia.ttf','times.ttf','DejaVuSerif.ttf'],'italic':['georgiai.ttf','timesi.ttf','DejaVuSerif-Italic.ttf'],
        'mono':['consola.ttf','cour.ttf','DejaVuSansMono.ttf'],'narrow':['ARIALNB.TTF','DejaVuSansCondensed-Bold.ttf'],
        'heavy':['ariblk.ttf','arialbd.ttf','DejaVuSans-Bold.ttf'],'bold':['arialbd.ttf','DejaVuSans-Bold.ttf'],
        'book':['times.ttf','DejaVuSerif.ttf'],'brush':['georgiai.ttf','DejaVuSerif-Italic.ttf']}
    if cjk:
        candidates=[win/f for f in zh.get(key,[])+['msyh.ttc','simhei.ttf','simsun.ttc']] if win else []
        candidates.extend(map(Path,['/System/Library/Fonts/PingFang.ttc','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
                                     '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc','/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc']))
    else:
        names=en.get(key,['arial.ttf','DejaVuSans.ttf'])
        candidates=[directory/f for f in names for directory in
                    [win,Path('/usr/share/fonts/truetype/dejavu'),Path('/System/Library/Fonts/Supplemental')] if directory is not None]
    for p in candidates:
        if p.exists():
            return str(p)
    if cjk:
        raise ValueError('No CJK font found. Set project font_file to a licensed .ttf/.otf/.ttc')
    return 'DejaVuSans.ttf'


@lru_cache(80)
def font(name,size):
    return ImageFont.truetype(name,size)


@lru_cache(64)
def type_mask(value,path,size,track,stroke,align):
    ft=font(path,size)
    lines=value.split('\n')
    gap=max(1,round(size*.24))
    pieces=[]
    for s in lines:
        s=s or ' '
        if not track:
            l,t,r,b=ft.getbbox(s,stroke_width=stroke)
            im=Image.new('L',(max(1,r-l+4),max(1,b-t+4)))
            ImageDraw.Draw(im).text((2-l,2-t),s,font=ft,fill=255,stroke_width=stroke)
        else:
            widths=[ft.getlength(c)+track for c in s]
            im=Image.new('L',(int(sum(widths)+2*size+2*stroke),3*size+stroke*2))
            dr=ImageDraw.Draw(im)
            x=size
            for char,w in zip(s,widths):
                dr.text((x,size),char,font=ft,fill=255,stroke_width=stroke,anchor='lm')
                x+=w
            im=im.crop(im.getbbox() or (0,0,1,1))
        pieces.append(im)
    w=max(im.width for im in pieces)
    h=sum(im.height for im in pieces)+gap*(len(pieces)-1)
    alltext=Image.new('L',(w,h))
    y=0
    for im in pieces:
        x=round((w-im.width)*{'left':0,'right':1,'center':.5}[align])
        alltext.paste(im,(x,y))
        y+=im.height+gap
    return np.asarray(alltext)


def stamp(dst,m,x,y,col,opacity=1.):
    x,y=round(x),round(y)
    l,u=max(0,x),max(0,y)
    r,d=min(dst.shape[1],x+m.shape[1]),min(dst.shape[0],y+m.shape[0])
    if l>=r or u>=d:
        return
    a=m[u-y:d-y,l-x:r-x,None].astype('float32')*(opacity/255)
    dst[u:d,l:r]=dst[u:d,l:r]*(1-a)+np.float32(col)*a


def draw_type(a,s,f,count,proj,warnings,idx):
    start=s.get('start',0)
    end=s.get('end',count)
    if not start<=f<end:
        return
    h,w=a.shape[:2]
    unit=min(w,h)
    value=s['value']
    auto='font_file' not in proj
    path=font_path(s.get('font','sans'),bool(re.search(r'[^\x00-\u02ff\u2010-\u2027]',value))) if auto else proj['font_file']
    anchor=s.get('anchor','center')
    x,y=s.get('at',[.5,.5])
    size=max(5,round(s.get('size',.07)*unit))
    anim=s.get('anim','none')
    duration=min(s.get('anim_frames',max(3,round(proj.get('fps',24)*.32))),max(1,(end-start)//2))
    t=ease((f-start+1)/duration,'out')
    exit_n=s.get('fade_out',0)
    alpha=min(1,(end-f)/exit_n) if exit_n else 1.
    track=round(unit*s.get('spacing',0))
    stroke=round(unit*s.get('stroke',0))
    if anim=='track':
        track+=round((1-t)*size*.21)
    ft=font(path,size)
    width_estimate=max(ft.getlength(line)+track*len(line) for line in value.split('\n'))
    cap=min(w*s.get('max_width',.88),w*((1-x) if anchor=='left' else x if anchor=='right' else min(x,1-x)*2))
    k=min(1,(cap-4)/max(1,width_estimate), (h*.86)/max(1,size*1.25*(1+value.count('\n'))))
    ensure(k>0,'Text anchor has no room')
    size=max(5,round(size*k))
    mask=type_mask(value,path,size,round(track*k),stroke,anchor)
    if mask.shape[1]>cap:
        ratio=cap/mask.shape[1]
        mask=cv.resize(mask,(max(1,int(cap)),max(1,round(ratio*len(mask)))),interpolation=cv.INTER_AREA)
    if anim=='snap' and t<1:
        r=1+.26*(1-t)
        mask=cv.resize(mask,None,fx=r,fy=r,interpolation=cv.INTER_LINEAR)
    if anim in ('rise','fade','track'):
        alpha*=t
    if anim=='rise':
        y+=.048*(1-t)
    left=x*w-mask.shape[1]*{'left':0,'center':.5,'right':1}[anchor]
    top=y*h-mask.shape[0]*.5
    if f in (start,start+duration-1,end-1):
        if min(left,top,w-left-mask.shape[1],h-top-mask.shape[0])<-.5:
            warnings.append(f'Shot {idx+1}: type clips frame — {value[:40]}')
        if mask.shape[0]<unit*.024 and s.get('size',.07)>=.047:
            warnings.append(f'Shot {idx+1}: type auto-fit too small — {value[:40]}')
    if anim in ('wipe','type') and t<1:
        ratio=t if anim=='wipe' else math.ceil((f-start+1)*len(value)/duration)/len(value)
        mask=mask[:,:round(mask.shape[1]*ratio)]
    if s.get('shadow') and mask.size:
        r=max(1,round(unit*.0022))
        halo=cv.copyMakeBorder(mask,r*4,r*4,r*4,r*4,cv.BORDER_CONSTANT,value=0)
        halo=cv.GaussianBlur(cv.dilate(halo,cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*r+1,2*r+1))),(0,0),max(.55,r*.9))
        stamp(a,halo,left-4*r,top-3*r,(3,3,5),.88*alpha*s.get('opacity',1))
    col=s.get('color',proj.get('fg'))
    if not col:
        sample=a[max(0,int(top)):max(0,int(top)+mask.shape[0]),max(0,int(left)):max(0,int(left)+mask.shape[1])]
        col='#141414' if sample.size and float(np.mean(sample))>152 else '#f8f8f5'
    stamp(a,mask,left,top,as_color(col),alpha*s.get('opacity',1))



def transition(a,b,kind,t,bg):
    h,w=b.shape[:2]
    u=ease(t,'smooth')
    if kind=='dissolve':
        return mix(a,b,u)
    if kind in ('dip','light'):
        plate=rgb(w,h,bg if kind=='dip' else (255,248,226))
        return mix(a,plate,u*2) if u<.5 else mix(plate,b,(u-.5)*2)
    if kind in ('slide','whip'):
        x=round(u*w)
        r=np.concatenate([a[:,x:],b[:,:x]],axis=1)
        if kind=='whip':
            r=cv.blur(r,(max(1,round(.090*w*math.sin(u*math.pi))),1))
        return r
    if kind=='zoom':
        return mix(crop(a,w,h,[1+.22*u,.5,.5,0]),crop(b,w,h,[1.22-.22*u,.5,.5,0]),u)
    if kind=='iris':
        mask=np.zeros((h,w),np.uint8)
        cv.circle(mask,(w//2,h//2),round(math.hypot(w,h)*.51*u),255,-1,16)
        return mask_blend(a,b,mask/np.float32(255))
    if kind=='reveal':
        y,x=np.ogrid[0:h,0:w]
        mask=np.clip((u*1.15-x/w-.14*y/h)*200,0,1).astype('float32')
        return mask_blend(a,b,mask)
    return b


def expose(a,s,proj,i,j,warnings):
    count=s['frames']
    t=i/max(1,count-1)
    pic=visual(a,s,proj,j,t)
    grade_strength=s.get('shade',0)
    if grade_strength:
        pic=cv.convertScaleAbs(pic,alpha=1-grade_strength)
    for field in s.get('text',[]):
        draw_type(pic,field,i,count,proj,warnings,j)
    fi,fo=s.get('fade_in',0),s.get('fade_out',0)
    if (fi and i<fi) or (fo and i>=count-fo):
        alpha=min(ease(i/fi) if fi else 1,ease((count-i-1)/fo) if fo else 1)
        pic=mix(rgb(pic.shape[1],len(pic),as_color(s.get('fade_color','#000000'))),pic,alpha)
    return pic


class Finish:
    def __init__(self,p):
        self.w,self.h=p['size']
        self.grain=p.get('grain',0)
        self.seed=p.get('seed',42)
        self.vig=p.get('vignette',0)
        if self.grain:
            self.pool=np.random.default_rng(self.seed).normal(0,self.grain,(self.h+112,self.w+144)).round().astype('int16')
        if self.vig:
            yy,xx=np.ogrid[-1:1:complex(self.h),-1:1:complex(self.w)]
            self.mask=cv.merge([np.uint8(255*(1-self.vig*np.minimum(1,(xx**2+yy**2)**1.5/2.4)))]*3)
    def __call__(self,a,index):
        if self.vig:
            a=cv.multiply(a,self.mask,scale=1/255)
        if self.grain:
            g=self.pool
            x,y=(index*53)%144,(index*37)%112
            n=g[y:y+self.h,x:x+self.w]
            a=cv.add(a,cv.merge([n,n,n]),dtype=0)
        return a
