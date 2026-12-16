"""Make a portable frame-pair viewer from a rendered cut. No reference images are read."""
from pathlib import Path
from urllib.parse import quote
import base64
import json
import re
import subprocess as sp
import tempfile

from cine_base import DECODER, digest, ensure, numeric, read_json, rel
from cine_analyze import number, probe


def integer(x, a, b, label):
    ensure(type(x) is int and a <= x <= b, f'Invalid {label}: {x!r}')
    return x


def note(s):
    t=s.get('note') or ''
    if not isinstance(t, str):
        return ''
    if re.fullmatch(r'(?:f|v)\d+(?:-\d+)?',t.strip()):
        return ''
    return re.sub(r'\s+\[v\d+-\d+\]$', '', t.strip())[:400]


def measure(p, profile=None, span=None):
    ensure(p.get('format')=='cineweave.1', 'Need a Cineweave edit')
    fps=integer(p['fps'],12,60,'fps')
    shots=p['shots']
    ensure(isinstance(shots,list) and len(shots)>1, 'At least two shots needed')
    starts=[0]
    for s in shots:
        starts.append(starts[-1]+integer(s['frames'],1,180*fps,'shot length'))
    total=starts[-1]
    left,right=span if span is not None else (0,total)
    integer(left,0,total-1,'span start')
    integer(right,left+1,total,'span stop')
    ensure(left in starts and right in starts, 'Use timeline shot boundaries for the span (exclusive stop)')
    notes=p.get('notes',{})
    rows=[dict(at=n,previous=note(shots[i-1]),next=note(shots[i]),
               before=shots[i-1]['frames'],after=shots[i]['frames'],index=i,ref=None)
          for i,n in enumerate(starts[:-1]) if left<n<right]
    ensure(0<len(rows)<=240,'Choose a shorter or wider --span-frames with 1 to 240 internal boundaries')
    links={v['at']:v for v in rows}
    marks=[]
    duration=0
    if profile is not None:
        ensure(isinstance(profile,dict),'Invalid profile')
        if 'basis' in notes or 'basis' in profile:
            ensure(notes.get('basis')==profile.get('basis'),'Source basis changed. Keep the original guide or cut profile.')
        duration=numeric(profile['duration'],.001,86400,'profile duration')
        expected=notes.get('reference_duration')
        ensure(expected is not None and abs(duration-expected)<.00001,
               'Need the profile used in this project. Omit --profile to see only the edit.')
        if notes.get('reference_sha256'):
            ensure(notes['reference_sha256']==profile.get('source_sha256'),'Reference source has changed')
        ensure(isinstance(profile['shots'],list) and 1<=len(profile['shots'])<=12000,'Invalid profile')
        last=-1.
        for i,s in enumerate(profile['shots']):
            t=numeric(s['start'],0,duration,'reference cut')
            ensure(last<t<duration and (i or t==0),'Invalid sequence in reference profile')
            if i:
                marks.append(t)
            last=t
        ensure(notes.get('reference_cuts',len(marks))==len(marks),'Reference cut count changed')
        valid={round(t,6) for t in marks}
        previous=-1
        for e in notes.get('matched',[]):
            f=integer(e['frame'],1,total-1,'matched frame')
            if not left<f<right:
                continue
            t=numeric(e['reference_s'],0,duration,'reference time')
            ensure(f in links and links[f]['ref'] is None,'A recorded cut was moved or repeated. Update notes.matched.')
            ensure(round(t,6) in valid and t>previous, 'Reference match missing or out of order')
            delta=f-(left+t/duration*(right-left))
            ensure(abs(delta)<=.50001,'Cut differs by more than half a frame. Verify the profile, edits and --span-frames.')
            links[f].update(ref=t,delta=round(delta,5))
            previous=t
    return dict(title=str(p.get('name') or '剪辑对照')[:120],left=left,right=right,total=total,fps=fps,
                rows=rows,duration=duration,marks=marks,visual=notes.get('basis')=='reviewed_visual_events')


def pairs(src, stream, data, w, h):
    """Decode chronologically. A select filter identifies decoded indices, not approximate timestamps."""
    indices=sorted({r['at']-k for r in data['rows'] for k in (0,1)})
    expr='+'.join('eq(n,'+str(i)+')' for i in indices)
    scale=min(1.,848/max(w,h))
    width,height=[max(2,round(v*scale/2)*2) for v in (w,h)]
    data['width'],data['height']=width,height
    with tempfile.TemporaryDirectory(prefix='cw-pairs-') as tmp:
        base=Path(tmp)
        vf=f"select='{expr}',scale={width}:{height}:flags=lanczos,setsar=1"
        cmd=DECODER+['-i',str(src),'-map','0:'+str(stream),'-vf',vf,'-an','-sn','-fps_mode','passthrough',
                     '-frames:v',str(len(indices)),'-threads','1','-q:v','3','-start_number','0','%05d.jpg']
        sp.run(cmd,check=True,timeout=1200,cwd=base,capture_output=True)
        files=sorted(base.glob('*.jpg'))
        ensure(len(files)==len(indices),'Could not decode both sides of every cut')
        data['images']={n:base64.b64encode(f.read_bytes()).decode('ascii') for n,f in zip(indices,files)}


def html(data):
    template=Path(__file__).resolve().parent.parent/'assets/rhythm.html'
    raw=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    raw=raw.replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    return template.read_text(encoding='utf-8-sig').replace('/*DATA*/',raw)


def rhythm(file, edit, dest, *, profile=None, span=None, link=False):
    """Use the delivered film and edit. Intentionally do not open paths embedded in the JSON."""
    src=Path(file).resolve(strict=True)
    dest=Path(dest).absolute()
    ensure(src.is_file() and src.suffix.lower()=='.mp4','Use a local constant-rate MP4 export')
    ensure(dest.suffix.lower()=='.html' and not dest.exists(),'Choose a new .html path')
    p=read_json(edit)
    data=measure(p,read_json(profile) if profile else None,span)
    v,a,fmt=probe(src)
    n=number(v.get('nb_frames'))
    ensure(n==data['total'] and abs(number(v.get('avg_frame_rate'))-data['fps'])<.0001
           and abs(number(v.get('r_frame_rate'))-data['fps'])<.0001,
           'Film frame count or fps does not match the edit. Use a CFR MP4 from render.')
    qc=src.with_suffix('.review')/'qc.json'
    if qc.is_file():
        ensure(read_json(qc)['sha256']==digest(src),'Film changed after its last review')
    data['movie']=None
    if link:
        name=rel(src,dest.parent)
        ensure(not Path(name).is_absolute(),'Keep the film and viewer on the same drive or omit --link-video')
        data['movie']='./'+quote(name,safe='/')
    pairs(src,v['index'],data,int(v['width']),int(v['height']))
    result=html(data)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open('x',encoding='utf-8',newline='\n') as f:
        f.write(result)
    return dict(viewer=str(dest),boundaries=len(data['rows']),candidates=len(data['marks']),
                mapped=sum(r['ref'] is not None for r in data['rows']),frames=len(data['images']),
                linked=bool(link),bytes=dest.stat().st_size)
