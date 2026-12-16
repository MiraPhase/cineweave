"""Sub-shot activity and motion. Event peaks remain separate from edit boundaries."""
from pathlib import Path
import csv
import math
import tempfile

import cv2 as cv
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

from cine_analyze import decode, track, motion_summary
from cine_base import (MOVIES, digest, ensure, media_info, numeric, read_json, save_json, sheet)


def activity(a, b):
    """Adjacent decoded proxy frames. Ignore small changes from compression noise."""
    diff=cv.absdiff(a,b)
    delta=np.max(diff,axis=2).astype(np.float32)
    area=float(np.mean(delta>=19))
    power=float(np.maximum(delta-9.,0.).mean()/246.)
    mass=cv.moments(np.maximum(delta-15.,0.))
    h,w=delta.shape
    if mass['m00']>0:
        center=[round(mass['m10']/mass['m00']/w,4),round(mass['m01']/mass['m00']/h,4)]
    else:
        center=None
    g0=cv.cvtColor(a,cv.COLOR_BGR2GRAY)
    g1=cv.cvtColor(b,cv.COLOR_BGR2GRAY)
    v=track(g0,g1) if area>.0003 else None
    motion=None
    if v is not None and v[3]>=.13 and abs(v[2])<.33 and math.hypot(*v[:2])<.40:
        motion=[round(float(z),7) for z in v]
    return dict(strength=round(.66*math.sqrt(area)+.34*math.sqrt(power),6),
                area=round(area,6),change=round(power,6),center=center,fit=motion)


def detect(samples, rate, duration, gap=.6, threshold=.049):
    """Locate peaks, island boundaries and measurable drifts without inferring camera intent."""
    if len(samples)<3:return []
    x=np.array([r['strength'] for r in samples])
    x=gaussian_filter1d(x,max(.52,rate*.088),mode='nearest')
    # Padding lets the start/end participate in a sustained movement.
    peaks,_=find_peaks(np.r_[0,x,0],height=threshold,distance=max(1,round(rate*gap)),
                         prominence=max(.015,threshold*.59))
    peaks=peaks-1
    events=[]
    for i,j in enumerate(peaks):
        bar=max(.016,min(.12,x[j]*.24))
        prev=peaks[i-1] if i else 0
        aft=peaks[i+1] if i+1<len(peaks) else len(x)-1
        lower=int(prev+np.argmin(x[prev:j+1])) if i else 0
        upper=int(j+np.argmin(x[j:aft+1])) if i+1<len(peaks) else len(x)-1
        a=int(j)
        while a>lower and x[a-1]>bar:a-=1
        b=int(j)
        while b<upper and x[b+1]>bar:b+=1
        a=max(1,a)
        if b<a or j<a:continue
        vectors=[np.array(r['fit']) for r in samples[a:b+1] if r['fit'] is not None]
        for v in vectors:v[:3]*=rate
        est=motion_summary(vectors,b-a+1)
        support=est.get('confidence',0.)
        if support<.19:
            est['direction']=est['scale']='unknown'
        # Inspect a little beyond the moving interval to see the two resting states.
        before=max(0,a-1-round(.15*rate))
        after=min(len(x)-1,b+round(.18*rate))
        events.append(dict(id=len(events)+1,start=round((a-1)/rate,6),peak=round(int(j)/rate,6),
           end=round(min(duration,(b+1)/rate),6),frames=[before,int(j),after],
           strength=round(float(x[j]),4),coverage=round(samples[j]['area'],4),center=samples[j]['center'],
           motion=est))
    return events


def flow(source,out,*,max_seconds=180,sample_fps=12,gap=.6,threshold=.049):
    f=Path(source).resolve(strict=True)
    dst=Path(out).resolve()
    ensure(f.is_file() and f.suffix.lower() in MOVIES,
           'Use a local video file')
    ensure(not dst.exists() or (dst.is_dir() and not any(dst.iterdir())),'Use a new or empty output directory')
    info=media_info(f)
    ensure(info['kind']=='video','Use a video')
    rate=min(numeric(sample_fps,4,30,'sample fps'),max(1,info['fps']))
    numeric(gap,.14,20,'min gap')
    numeric(threshold,.002,1.,'threshold')
    duration=min(numeric(max_seconds,.1,600,'max seconds'),info['duration'])
    scale=min(1.,384/max(info['width'],info['height']))
    w,h=[max(4,round(info[k]*scale)) for k in ('width','height')]
    dst.mkdir(parents=True,exist_ok=True)
    args=['-map',f"0:{info['stream']}",'-vf',f"setpts=PTS-STARTPTS,fps={rate:.8f}:round=up:eof_action=pass,scale={w}:{h}:flags=area",
          '-t',str(duration+1/rate),'-f','rawvideo','-pix_fmt','bgr24']
    records=[]
    n=0
    last=None
    with tempfile.TemporaryDirectory(prefix='.frames-',dir=dst) as scratch:
        cache=Path(scratch)
        # One source pass. The work folder stores small JPEGs until the contact sheets are complete.
        with decode(f,args,cache) as pipe,(cache/'frames.bin').open('wb') as store:
            offsets=[]
            while raw:=pipe.read(w*h*3):
                ensure(len(raw)==w*h*3,'Incomplete frame')
                if n/rate>=duration:continue
                frame=np.frombuffer(raw,dtype=np.uint8).reshape(h,w,3)
                row=activity(last,frame) if last is not None else dict(strength=0.,area=0.,change=0.,center=None,fit=None)
                row['time']=round(n/rate,6)
                records.append(row)
                ok,jpg=cv.imencode('.jpg',frame,[cv.IMWRITE_JPEG_QUALITY,88])
                ensure(ok,'Cannot create preview')
                offsets.append((store.tell(),jpg.nbytes))
                store.write(jpg.tobytes())
                last=frame
                n+=1
        ensure(n>0,'No frames')
        duration=round(min(n/rate,duration),6)
        events=detect(records,rate,duration,gap,threshold)
        for e in events:
            e['sample_seconds']=[records[k]['time'] for k in e['frames']]
        timeline=set(range(0,n,max(1,round(rate*max(1.25,duration/60)))))
        timeline.add(n-1)
        with (cache/'frames.bin').open('rb') as buf:
            def fetch(k):
                pos,count=offsets[k]
                buf.seek(pos)
                bgr=cv.imdecode(np.frombuffer(buf.read(count),dtype=np.uint8),cv.IMREAD_COLOR)
                return cv.cvtColor(bgr,cv.COLOR_BGR2RGB)
            def sequence():
                for e in events:
                    for name,k in zip(('BEFORE','PEAK','AFTER'),e['frames']):
                        yield fetch(k),f"{e['id']:03d}  {name}  {records[k]['time']:.3f} s"
            def story():
                for k in sorted(timeline):yield fetch(k),f"{records[k]['time']:.3f} s"
            pages=sheet(sequence(),dst/'moves.jpg',cols=3,size=(344,196))
            overview=sheet(story(),dst/'overview.jpg')
    summary=dict(format='cineweave.flow.1',source_sha256=digest(f),duration=duration,
        fps=info['fps'],sample_fps=rate,frames=n,events=events,threshold=threshold,min_gap=gap,
        sheets=pages,overview=overview,curve='curve.csv',notes=[
        'Events measure proxy image changes. An event may be a cut, a reveal, a moving subject, typing or a dissolve.',
        'Review the three sample frames and the original. Overlapping spans and low-confidence motion are normal.',
        'Coverage is the fraction of changed pixels at the peak on the sampled frame. Center is normalized x,y of change.',
        'Motion uses tracked features. Direction is image motion, not camera motion. The sample grid limits timing resolution.'])
    with (dst/'curve.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        wr=csv.writer(handle)
        wr.writerow(['time_s','strength','fraction_changed','change','center_x','center_y','dx','dy','dscale','confidence'])
        for r in records:
            wr.writerow([r['time'],r['strength'],r['area'],r['change'],*(r['center'] or ['','']),*(r['fit'] or ['']*4)])
    summary['curve_sha256']=digest(dst/'curve.csv')
    save_json(dst/'motion.json',summary)
    return dict(report=str(dst/'motion.json'),duration=duration,samples=n,events=len(events),
                previews=pages,overview=overview,summary='Review BEFORE / PEAK / AFTER. Use guide to keep deliberate marks only.')


def guide(source,dest,marks):
    """Project only manually reviewed cue times into a separate plan-compatible profile."""
    p=read_json(source)
    ensure(p.get('format')=='cineweave.flow.1','Expected a motion.json')
    ensure(not Path(dest).exists(),'Choose a new output file')
    duration=numeric(p['duration'],.001,86400,'duration')
    lookup={int(e['id']):e for e in p['events']}
    times=[0.]
    ids=[]
    for spec in marks.split(','):
        key,dot,mode=spec.strip().partition('.')
        ensure(key.isdigit() and int(key) in lookup,'Select an event by its one-based ID')
        num=int(key)
        ensure(num not in ids,'Choose at most one anchor per event')
        mode=mode if dot else 'peak'
        ensure(mode in ('start','peak','end'),'Use ID or ID.start, ID.peak, ID.end')
        time=numeric(lookup[num][mode],0,duration,'time')
        ensure(times[-1]<time<duration,'Use increasing interior times')
        ids.append(num)
        times.append(time)
    times.append(duration)
    segments=[dict(start=a,end=b,duration=round(b-a,6),cut_score=.45 if i else 0.)
              for i,(a,b) in enumerate(zip(times,times[1:]))]
    doc=dict(format='cineweave.guide.1',basis='reviewed_visual_events',source_sha256=p['source_sha256'],
             duration=duration,fps=p['fps'],anchors=marks,shots=segments,onsets=[],beats=[],
             notes=['Editorial anchors reviewed by the operator. These are not hard-cut measurements.'])
    save_json(dest,doc)
    return dict(profile=str(dest),anchors=len(ids),segments=len(segments),marks_s=times[1:-1])
