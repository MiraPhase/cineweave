"""Index timed selects and rank candidate cuts by appearance and feature flow."""
from pathlib import Path
import math
import cv2 as cv
import numpy as np
from cine_base import ensure,read_json,save_json,media_info,rel,full,sheet,thumb,digest
from cine_analyze import analyze,decode
from cine_picture import crop


def signature(image):
    # Low frequency structure, colour, gradient energy. Used for suggestions only.
    a=cv.resize(image,(54,36),interpolation=cv.INTER_AREA)
    gray=cv.cvtColor(a,cv.COLOR_RGB2GRAY).astype('f')
    y=cv.resize(gray,(9,6),interpolation=cv.INTER_AREA)
    grad=cv.magnitude(cv.Sobel(gray,cv.CV_32F,1,0),cv.Sobel(gray,cv.CV_32F,0,1))
    g=cv.resize(grad,(9,6),interpolation=cv.INTER_AREA)
    def z(x):
        return list(np.rint(32*np.clip((x-x.mean())/max(12,x.std()),-3,3)).astype(int).ravel().tolist())
    return dict(rgb=np.rint(a.mean((0,1))).astype(int).tolist(),luma=round(float(gray.mean()),1),
                detail=round(float(grad.mean()),1),light=z(y),edge=z(g))


def near(a,b,strategy='shape'):
    x,y=a['exit'],b['enter']
    def delta(k):
        return float(np.sqrt(np.mean((np.float32(x[k])-np.float32(y[k]))**2)))
    col=delta('rgb')/90
    shape=.58*delta('light')/50+.42*delta('edge')/50
    flow=.45
    m,n=a['motion'],b['motion']
    if min(m.get('confidence',0),n.get('confidence',0))>.22:
        flow=min(1.5,math.sqrt(sum((m.get(k,0)-n.get(k,0))**2 for k in ['dx_per_s','dy_per_s','scale_change_per_s']))/.16)
    values=dict(shape=shape,color=col,flow=flow)
    w={'shape':(.72,.18,.10),'color':(.15,.78,.07),'motion':(.27,.15,.58),'contrast':(.23,-.69,.08)}[strategy]
    return dict(cost=round(sum(v*weight for v,weight in zip(values.values(),w)),4),
                **{k:round(v,3) for k,v in values.items()})


def match(file,after,dst,method='shape',limit=8):
    doc=read_json(file)
    by={r['id']:r for r in doc['items']}
    ensure(after in by and 'exit' in by[after],'Choose an ID from a selects catalog')
    ensure(1<=limit<=32,'Choose up to 32 matches')
    a=by[after]
    scores=sorted((dict(id=k,**near(a,v,method)) for k,v in by.items() if k!=after),
                  key=lambda d:(d['cost'],d['id']))[:limit]
    ensure(scores,'Need two or more subjects')
    out=Path(dst)
    def still(k,side):
        row=by[k]
        t=row.get('sample_at',[0,0,0])[side]
        return thumb(full(Path(file).parent,row['file']),t,512)
    def frames():
        yield still(after,-1), after+'    OUT'
        for s in scores:
            yield still(s['id'],0),f"{s['id']}    IN   {s['cost']:.3f}"
    names=sheet(frames(),out/'matches.jpg',cols=3,size=(358,202))
    report=dict(after=after,method=method,candidates=scores,sheets=names)
    save_json(out/'matches.json',report)
    return report


def samples(f,meta,points,rate,folder):
    # One sequential scale pass, bounded by the current scene. No source seeks per cut.
    w,h=meta['width'],meta['height']
    k=min(1.,384/max(w,h))
    sw,sh=max(2,round(w*k)),max(2,round(h*k))
    step=sw*sh*3
    last=max(points)
    args=['-map',f"0:{meta['stream']}",'-vf',f'setpts=PTS-STARTPTS,fps={rate:.9f}:round=up:eof_action=pass,scale={sw}:{sh}:flags=area',
        '-frames:v',str(last+1),'-pix_fmt','rgb24','-f','rawvideo']
    with decode(f,args,folder) as stream:
        prev=None
        for i in range(last+1):
            buf=stream.read(step)
            if not buf:
                ensure(prev is not None and last-i<=1,'Unexpected end during scene sampling.')
                buf=prev
            ensure(len(buf)==step,'Incomplete decode')
            prev=buf
            if i in points:
                yield i,np.frombuffer(buf,dtype='uint8').reshape(sh,sw,3)


def selects(catalog,out,*,seconds=300.,sample_fps=12,min_sec=.57,window=8.,size=(1920,1080)):
    folder=Path(out)
    folder.mkdir(parents=True,exist_ok=True)
    ensure(.1<=min_sec<=window and .5<=window<=180 and .25<=seconds<=3600,'Check time window')
    ensure(1<=sample_fps<=60 and all(0<x<=8192 for x in size),'Invalid analysis dimensions or sample rate')
    doc={'format':'cineweave.catalog.1','items':[],'excluded':[],'size':list(size)}
    def rows():
        for j,item in enumerate(read_json(catalog)['items']):
            if not item.get('use',True):
                continue
            f=full(Path(catalog).parent,item['file'])
            meta=media_info(f)
            group=f'v{j+1:02d}'
            rate=1
            if meta['kind']=='video':
                prof=analyze(f,folder/group,max_seconds=seconds,sample_fps=sample_fps)
                scenes=prof['shots']
                rate=prof['analysis_fps']
                sha=prof['source_sha256']
            else:
                scenes=[dict(start=0,end=0,duration=0,motion={'direction':'still','confidence':0})]
                sha=digest(f)
            ensure(not item.get('sha256') or item['sha256']==sha,'Changed source. Refresh catalog.')
            chunks=[]
            for sc in scenes:
                d=sc['duration']
                if d and d<min_sec:
                    doc['excluded'].append(dict(group=group,time=sc['start'],reason='brief'))
                    continue
                parts=max(1,math.ceil(d/window))
                for z in range(parts):
                    t=sc['start']+d*z/parts
                    n=d/parts
                    margin=min(.15*n,max(.084,1.15/rate))
                    idx=[int(round((t+shift)*rate)) for shift in [margin,n/2,max(margin,n-margin-1/rate)]]
                    idx=[min(max(0,int(math.ceil((t+n)*rate))-1),k) for k in idx]
                    chunks.append((round(t+margin,5),round(n-2*margin,5),sorted(idx),sc['motion']))
            if not chunks:continue
            wanted={i for _,_,points,_ in chunks for i in points}
            stream=samples(f,meta,wanted,rate,folder) if meta['kind']=='video' else iter([(0,thumb(f,0))])
            w,h=size
            bound=224
            v=round(bound*h/max(w,h))
            u=round(bound*w/max(w,h))
            last=-1
            try:
                for i,(at,duration,points,motion) in enumerate(chunks):
                    views=[]
                    for number in points:
                        if number!=last:
                            last,im=next(stream)
                            ensure(last==number,'Select frame mismatch')
                        views.append(im)
                    ident=f'{group}-{i+1:03d}'
                    props={k:item[k] for k in ('role','rights','origin','note','direct_url') if item.get(k)}
                    row=dict(id=ident,file=rel(f,folder),sha256=sha,**meta,**props,motion=motion,
                             use=False,sample_at=[round(q/rate,5) for q in points])
                    if duration:
                        row.update({'in':at,'available':duration})
                    row['enter'],row['exit']=[signature(crop(a,max(2,u),max(2,v),(1,.5,.5,0))) for a in (views[0],views[2])]
                    doc['items'].append(row)
                    label=f"{ident}  {at:06.2f}+{duration:04.2f}  {motion.get('direction','')}"
                    yield views[1],label
            finally:
                stream.close() if hasattr(stream,'close') else None
    doc['sheets']=sheet(rows(),folder/'index.jpg',size=(290,171))
    ensure(doc['items'],'No selects. Lower --min-sec or include source files.')
    save_json(folder/'selects.json',doc)
    return dict(catalog=str(folder/'selects.json'),count=len(doc['items']),excluded=len(doc['excluded']),sheets=doc['sheets'])
