"""Procedural motion plates. All media are local and all drawing is frame addressed."""
import json
import math
from pathlib import Path
import shutil
import tempfile
import subprocess as sp
from functools import lru_cache
from PIL import Image,ImageOps
import cv2 as cv
import numpy as np
from cine_analyze import thread_limit
from cine_base import (read_json,save_json,media_info,ensure,full,digest,as_color,check_keys,
                       numeric,open_photo)
from cine_picture import (ease,mix,mask_blend,rgb,crop,stock,Finish,draw_type,visual,grade,
                          LOOK,EASES,MOVES)
from cine_project import integer,check_text,pair
from cine_render import Reader,verify


def grid(p,base,tmp,ledger,warnings):
    """One source at a time. Small temporary uncompressed cells, not N open decoders."""
    w,h=p['size']
    n=p['frames']
    strip=integer(p.get('gap',0),0,min(w,h)//10,'gap')
    cols,rows=p['grid']
    for d in (rows,cols):integer(d,1,6,'columns and rows')
    ensure(cols*rows==len(p['tiles']) and len(p['tiles'])<=24,'Place one tile per cell (up to 24)')
    cw,ch=round(w/cols)-strip,round(h/rows)-strip
    ensure(min(cw,ch)>=28,'Cell too small')
    needed=n*cw*ch*3*len(p['tiles'])
    ensure(needed<=3_500_000_000 and needed+300_000_000<shutil.disk_usage(tmp).free,
           'Shorten the grid plate or reduce dimensions to bound temporary space.')
    bg=as_color(p.get('bg','#111315'))
    sheets=[]
    for i,spec in enumerate(p['tiles']):
        check_keys(spec,'file in speed focus move grade shade pose ease start origin rights angle tail note',f'tile {i+1}')
        src=full(base,spec['file'])
        meta=media_info(src)
        ensure(not meta.get('hdr'),'Use an SDR source')
        start=integer(spec.get('start',0),0,n-1,'tile start')
        speed=numeric(spec.get('speed',1),.125,48,'tile speed')
        cue=numeric(spec.get('in',0),0,86400,'tile in')
        if meta['kind']=='video':
            ensure(cue<meta['duration'],'Tile starts after source end')
            if cue+(n-start)*speed/p['fps']>meta['duration']+.001:
                ensure(spec.get('tail')=='freeze','Trim this tile, slow it or set tail=freeze')
                warnings.append(f'Tile {i+1} has a hold.')
        pair(spec.get('focus',[.5,.5]),'tile focus')
        if 'pose' in spec:
            ensure(len(spec['pose'])==2,'Need two tile poses')
            for z,x,y,a in spec['pose']:
                numeric(z,1,20,'scale')
                pair([x,y],'tile center')
                numeric(a,-360,360,'tile rotation')
        ensure(spec.get('move','hold') in MOVES and spec.get('grade','clean') in LOOK and spec.get('ease','smooth') in EASES,'Unknown camera/grade')
        shade=numeric(spec.get('shade',0),0,1,'shade')
        obj={'asset':'tile',**spec,'frames':n-start}
        mini=dict(size=[cw,ch],fps=p['fps'])
        rd=Reader(mini,obj,{'tile':(src,meta)},n-start,tmp,warnings,i)
        ledger.append((src,spec))
        raw=tmp/f'cell-{i}.raw'
        try:
            with raw.open('wb') as out:
                for j in range(n-start):
                    a=visual(rd.read(),obj,mini,i,j/max(1,n-start-1))
                    if shade:a=cv.convertScaleAbs(a,alpha=1-shade)
                    out.write(np.ascontiguousarray(a).data)
        finally:
            rd.close()
        sheets.append((raw,start))
    mode=p.get('zoom','none')
    ensure(mode in ('none','in','out'),'Use zoom=in, out, or none')
    k=integer(p.get('zoom_frames',min(n,max(1,n//3))),1,n,'zoom frames')
    focus=integer(p.get('featured',(rows//2)*cols+cols//2),0,rows*cols-1,'featured')
    cx,cy=(focus%cols+.5)/cols,(focus//cols+.5)/rows
    r=integer(p.get('reveal_frames',0),0,n,'reveal')
    files=[]
    try:
        for path,t in sheets:
            files.append(path.open('rb'))
        for f in range(n):
            canvas=rgb(w,h,bg)
            for j,(_,start) in enumerate(sheets):
                i=f-start
                if i<0:continue
                x,y=round(w*((j%cols)+.5)/cols-cw/2),round(h*((j//cols)+.5)/rows-ch/2)
                cell=np.frombuffer(files[j].read(cw*ch*3),dtype=np.uint8).reshape(ch,cw,3)
                a=canvas[y:y+ch,x:x+cw]
                if i<r:
                    a[:]=mix(a,cell,ease((i+1)/r,'out'))
                else:
                    a[:]=cell
            if mode!='none':
                q=ease(1-f/k,'smooth') if mode=='out' else ease((f-(n-1-k))/k,'cubic')
                if q:
                    canvas=crop(canvas,w,h,(1+q*(max(w/cw,h/ch)-1),cx,cy,0))
            yield canvas
    finally:
        for stream in files:stream.close()


def ink(p,base,tmp,ledger,warnings):
    """Advect real particle positions to a typographic or graphic stencil."""
    w,h=p['size']
    n=p['frames']
    seed=p.get('seed',42)
    rng=np.random.default_rng(seed)
    bg=as_color(p.get('bg','#e6e4d6'))
    col=as_color(p.get('fg','#15314b'))
    canvas=stock(w,h,bg) if p.get('paper',True) else rgb(w,h,bg)
    if 'mask' in p:
        src=full(base,p['mask'])
        ledger.append((src,p))
        with Image.open(src) as im:
            ensure(im.width*im.height<=90_000_000,'Make a smaller stencil.')
            im=ImageOps.exif_transpose(im).convert('RGBA')
            im.thumbnail((w,h),Image.Resampling.LANCZOS)
            # Opaque black on white or a silhouette with alpha.
            m=np.asarray(im.getchannel('A'))
            if m.min()==255:m=255-np.asarray(im.convert('L'))
        scale=numeric(p.get('coverage',.62),.02,1.,'coverage')
        k=min(w*scale/im.width,h*scale/im.height)
        m=cv.resize(m,(max(1,round(im.width*k)),max(1,round(im.height*k))),interpolation=cv.INTER_LANCZOS4)
        mask=np.zeros((h,w),np.uint8)
        x,y=p.get('at',[.5,.5])
        l,t=round(w*x-m.shape[1]/2),round(h*y-m.shape[0]/2)
        ensure(l>=0 and t>=0 and l+m.shape[1]<=w and t+m.shape[0]<=h,'Stencil out of frame')
        mask[t:t+m.shape[0],l:l+m.shape[1]]=m
    else:
        clean=rgb(w,h,(0,0,0))
        ensure(p.get('target'),'Ink requires mask or target')
        for field in p['target']:
            s={**field,'color':'#ffffff','anim':'none','start':0,'end':1,'fade_out':0,'anim_frames':1}
            check_text(s,1,'ink text')
            draw_type(clean,s,0,1,p,warnings,0)
        mask=clean[:,:,0]
    ys,xs=np.nonzero(mask>65)
    ensure(len(xs)>12,'No visible stencil')
    count=integer(p.get('count',42000),400,250000,'count')
    ids=rng.choice(len(xs),count,replace=len(xs)<count)
    x=xs[ids].astype('f')
    y=ys[ids].astype('f')
    del xs,ys,ids
    u=(x-w/2)/w
    v=(y-h/2)/h
    phase=rng.uniform(0,TAU,count).astype('f')
    delay=rng.uniform(0,.25,count).astype('f')
    theta=np.arctan2(v,u)+phase*.32
    pattern=p.get("pattern","vortex")
    ensure(pattern in ("vortex","ribbon"),"Use vortex or ribbon")
    mag=rng.uniform(.14,.66,count).astype('f')
    scatterx=rng.normal(0,.11,count).astype('f')
    scattery=rng.normal(0,.07,count).astype('f')
    bias=rng.uniform(.68,1.35,count).astype('f')
    span=numeric(p.get('settle',.78),.10,1,'settle')
    center=rgb(w,h,col)
    profile=mask.astype('f')/255
    direction=p.get('direction','gather')
    ensure(direction in ('gather','scatter'),'Bad direction')
    amount=numeric(p.get('swirl',1.0),-4,4,'swirl')
    if pattern=='ribbon':
        # Nine currents carry flecks across the paper. Points within a current have
        # similar velocities. More diffuse particles form a broken edge.
        stream=rng.choice(9,count,p=[.22,.10,.14,.15,.12,.07,.06,.08,.06])
        path_phase=np.float32([.3,.52,1.35,3.1,3.25,3.85,4.0,5.32,6.03])[stream]
        scale=np.float32([.49,.56,.61,.60,.5,.43,.78,.37,.69])[stream]
        radius=rng.random(count).astype('f')**.58
        noise=rng.standard_t(3,count).astype('f')*.036
        delay=.06+.21*radius+.055*np.sin(phase)
        drift=np.sin(phase)
    for i in range(n):
        t=i/max(1,n-1)
        t=(1-t if direction=='scatter' else t)/span
        f=np.clip((t-delay)/(.99-delay),0,1)
        q=1-f*f*(3-2*f)
        r=mag*(.89+.11*np.cos(12*t+phase))
        ang=theta+q*bias*amount*4.65
        px=x+w*q*(r*np.cos(ang)+scatterx-u)
        py=y+h*q*(r*np.sin(ang)+scattery-v)
        if pattern=='ribbon':
            a=path_phase+amount*(q*3.28-1.74*radius)+noise*(1+.22*np.sin(3*t+phase))
            r=(radius*scale+noise*.13)
            d=q**1.32
            px=x+w*d*(r*np.cos(a)+.04*np.sin(radius*8+2*t)+.007*drift-u)
            py=y+h*d*(r*1.36*np.sin(a)+.04*np.sin(radius*11+3*t)+.016*np.cos(phase)-v)
        dots=np.zeros((h,w),np.float32)
        # Subpixel bilinear splats avoid stair-stepping on slow final motion.
        xx=np.floor(px).astype('i')
        yy=np.floor(py).astype('i')
        frac=px-xx
        frac2=py-yy
        for dx in (0,1):
            for dy in (0,1):
                sx=xx+dx
                sy=yy+dy
                a=(frac if dx else 1-frac)*(frac2 if dy else 1-frac2)
                valid=(sx>=0)&(sy>=0)&(sx<w)&(sy<h)
                np.add.at(dots,(sy[valid],sx[valid]),a[valid])
        sigma=max(.57,min(w,h)*.00084)
        alpha=np.minimum(1,cv.GaussianBlur(dots,(0,0),sigma)*(7.8*sigma**2))
        m=ease((t-.76)/.24) if pattern=='vortex' else ease((t-.61)/.39)
        if m:alpha=cv.addWeighted(alpha,1-m,profile,m,0)
        yield mask_blend(canvas,center,alpha)


TAU=math.tau


def plate(file,dest,replace=False):
    src=Path(file).resolve(strict=True)
    p=read_json(src)
    dest=Path(dest).resolve()
    ensure(dest.suffix.lower()=='.mp4','Use .mp4')
    review=dest.with_suffix('.review')
    ensure(replace or not (dest.exists() or review.exists()),'Output exists')
    kind=p['kind']
    ensure(kind in ('ink','grid','needle','strip','poster','filament','window'),'Choose ink, grid, needle, strip, poster, window or filament')
    fields='grid tiles gap zoom zoom_frames featured reveal_frames' if kind=='grid' else 'mask target at paper count direction swirl coverage settle rights origin pattern'
    if kind=='filament':fields='speed variant lines accent target unravel settle swirl'
    if kind=='poster':fields='mode words photo tone accent at focus scale width tilt land'
    if kind=='window':fields='tiles words accent cuts slot lead choice markers'
    if kind=='strip':fields='mode words tiles head accent markers'
    if kind=='needle':fields='samples supersample reverse'
    check_keys(p,'format kind size fps frames text bg fg grain vignette seed '+fields,'plate')
    ensure(p.get('format')=='cineweave.plate.1','Expected cineweave.plate.1')
    w,h=p['size']
    for v in (w,h):
        integer(v,96,4096,'plate size')
        ensure(v%2==0,'Even dimensions required')
    ensure(w*h<=4096*2160,'Maximum is DCI 4K')
    fps=integer(p['fps'],12,60,'fps')
    n=integer(p['frames'],2,fps*30,'Plate duration (frames, <=30s)')
    numeric(p.get('grain',0),0,20,'grain')
    numeric(p.get('vignette',0),0,1,'vignette')
    for field in p.get('text',[]):check_text(field,n,'plate title')
    dest.parent.mkdir(exist_ok=True,parents=True)
    finish=Finish(p)
    warnings=[]
    ledger=[]
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.plate-') as tmp:
        root=Path(tmp)
        cand=root/dest.name
        if kind=='needle':
            from cine_needle import needle
            frames=needle(p)
        elif kind=='filament':
            from cine_filament import filament
            frames=filament(p,src.parent,root,ledger,warnings)
        elif kind=='poster':
            from cine_poster import poster
            frames=poster(p,src.parent,root,ledger,warnings)
        elif kind=='window':
            from cine_window import window
            frames=window(p,src.parent,root,ledger,warnings)
        elif kind=='strip':
            from cine_strip import strip
            frames=strip(p,src.parent,root,ledger,warnings)
        else:
            frames=(grid if kind=='grid' else ink)(p,src.parent,root,ledger,warnings)
        cmd=['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}',
             '-r',str(fps),'-i','-','-an','-vf','scale=out_color_matrix=bt709,format=yuv420p,setsar=1',
             '-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-c:v','libx264',
             '-threads',str(thread_limit(3)),'-filter_threads','1','-preset','veryfast','-crf','13',str(cand)]
        with sp.Popen(cmd,stdin=sp.PIPE) as proc:
            try:
                for j,img in enumerate(frames):
                    for field in p.get('text',[]):
                        draw_type(img,field,j,n,p,warnings,0)
                    proc.stdin.write(np.ascontiguousarray(finish(img,j)).data)
                proc.stdin.close()
                ensure(proc.wait(timeout=120)==0,'Plate encode failed')
            finally:
                frames.close()
                if proc.poll() is None:proc.kill();proc.wait()
        ensure(all(q!=dest and review not in q.parents for q in [src]+[s for s,d in ledger]),'Output would replace input')
        report=root/'check'
        result=verify(cand,report,expected=n,expect_size=[w,h],expect_audio=False,expect_fps=fps)
        hashes={}
        items=[]
        for path,d in ledger:
            if path not in hashes:hashes[path]=digest(path)
            items.append(dict(source=path.name,sha256=hashes[path],origin=d.get('origin',''),rights=d.get('rights','review')))
        save_json(report/'sources.json',items)
        result.update(plate=kind,warnings=list(dict.fromkeys(warnings+result['warnings'])))
        save_json(report/'qc.json',result)
        review.mkdir(exist_ok=True)
        for q in report.iterdir():q.replace(review/q.name)
        cand.replace(dest)
        return result
