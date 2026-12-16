"""A portable, real-clip audition desk. Collect only declared audition outputs.
It never modifies the ranking or the edit. Rendering missing clips is opt-in."""
from pathlib import Path
from urllib.parse import quote,urlsplit
import json

from cine_base import digest,ensure,media_info,numeric,read_json,rel
from cine_rhythm import integer
from cine_trace import thumbnails
from cine_render import render


def public_url(value):
    try:
        u=urlsplit(value)
        if u.scheme=='https' and u.hostname and not u.username and not u.password:
            return value
    except (ValueError,TypeError):
        pass
    return None


def compare(folder,dest,*,slot=None,labels=None,render_missing=False,title=None):
    folder=Path(folder).resolve(strict=True)
    out=Path(dest).absolute()
    ensure(out.suffix.lower()=='.html' and not out.exists(),'Use a new local .html file')
    def url(p):
        txt=rel(p,out.parent)
        ensure(not Path(txt).is_absolute(),'Keep the viewer and clips on the same drive')
        return './'+quote(txt,safe='/')
    ensure(folder.is_dir(),'Choose the audition folder with ranking.json and option-N.json')
    ranking=folder/'ranking.json'
    report=read_json(ranking)
    ensure(report.get('format')=='cineweave.audition.1','Need the original audition ranking')
    fps=integer(report['fps'],12,60,'fps')
    n=integer(report['frames'],1,180*fps,'frames')
    cuts=report['cuts']
    ensure(type(cuts) is list and 2<=len(cuts)<=49 and cuts[0]==0 and cuts[-1]==n,'Invalid cut list')
    for index in cuts:integer(index,0,n,'cut index')
    ensure(all(a<b for a,b in zip(cuts,cuts[1:])),'Every shot needs at least one frame')
    timing=[b-a for a,b in zip(cuts,cuts[1:])]
    mids=[(a+b-1)//2 for a,b in zip(cuts,cuts[1:])]
    columns=report['versions']
    ensure(type(columns) is list and 1<=len(columns)<=5,'Use 1–5 versions')
    if labels is None:labels=['方案 '+k for k in 'ABCDE'[:len(columns)]]
    ensure(len(labels)==len(columns) and all(0<len(s.strip())<=24 for s in labels),
           'Use one short name per ranked version, in order')
    if slot is not None:integer(slot,1,len(timing),'slot (one-based)')
    work=[]
    for i,c in enumerate(columns,1):
        name=f'option-{i}.json'
        ensure(c['edit']==name,'Keep the original audition file names')
        path=folder/name
        ensure(path.is_file() and not path.is_symlink(),'Missing audition edit '+name)
        p=read_json(path)
        ensure(p.get('format')=='cineweave.1' and p['fps']==fps and
            [s['frames'] for s in p['shots']]==timing and [s['asset'] for s in p['shots']]==c['ids'],
            'Ranking no longer matches edit '+name+'. Re-run audition in a new folder.')
        if work:ensure(p['size']==work[0][1]['size'],'Frame sizes must agree')
        movie=path.with_suffix('.mp4')
        check=movie.with_suffix('.review')/'qc.json'
        ensure(movie.exists() or render_missing,'Render '+name+' or add --render-missing')
        ensure(not movie.is_symlink() and not check.parent.is_symlink(),'Use local review files')
        if movie.exists():
            qc=read_json(check)
            ensure(digest(movie)==qc['sha256'] and digest(path)==qc['edit_sha256'] and qc['decoded']==n,
                   'Edited or stale review and movie pair. Render again in a fresh audition directory.')
        work.append((path,p,movie,check))
    changes=[j+1 for j in range(len(timing)) if len({c['ids'][j] for c in columns})>1]
    first=slot or (changes[0] if changes else 1)
    data=dict(title=str(title or work[0][1].get('name') or '试剪')[:80],cuts=cuts,fps=fps,n=n,
        changes=changes,at=first-1,alts=[],ranking=url(ranking),rejected=[])
    for item in report.get('rejected',[]):
        data['rejected'].append(dict(slot=integer(item['slot'],1,len(timing),'slot'),id=str(item['id'])[:64],
            need=numeric(item['need_s'],0,86400,'need'),have=numeric(item['available_s'],0,86400,'available')))
    # Render one edit at a time. A failed or cancelled pass leaves its completed,
    # reviewed renders intact. Never invoke code recorded in notes or project media.
    made=[]
    for i,(f,p,movie,qc) in enumerate(work):
        if not movie.exists():
            render(f,movie)
            made.append(movie.name)
        m=media_info(movie)
        ensure(m['kind']=='video' and abs(m['fps']-fps)<.001 and abs(m['duration']-n/fps)<.5/fps,'Movie time base changed')
        item=read_json(qc)
        ensure(item['sha256']==digest(movie) and item['decoded']==n and item['edit_sha256']==digest(f),'Stale preview')
        frames=thumbnails(movie,m,[{'ids':mids}],fps,True,bound=960 if len(mids)<=9 else 620 if len(mids)<=18 else 456)
        choices=[]
        for k,(s,frame) in enumerate(zip(p['shots'],mids)):
            uid=s['asset']
            asset=p['assets'][uid]
            who=asset.get('origin') or ''
            choices.append(dict(id=uid,role=str(s.get('note') or '镜头 '+str(k+1))[:100],
               image=frames[frame],time=s.get('in'),speed=s.get('speed',1),source=public_url(who),rights=str(asset.get('rights') or '')[:210]))
        if not i:data['aspect']=round(m['width']/m['height'],6)
        ensure(abs(data['aspect']-m['width']/m['height'])<.01,'Versions use inconsistent canvas ratios')
        data['alts'].append(dict(name=labels[i],video=url(movie),edit=url(f),shots=choices,
                       cost=numeric(columns[i]['cost'],-1e6,1e6,'cost'),audio=bool(m['audio'])))
    template=Path(__file__).resolve().parents[1]/'assets/compare.html'
    raw=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    raw=raw.replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    s=template.read_text('utf-8-sig').replace('/*DATA*/',raw)
    out.parent.mkdir(exist_ok=True,parents=True)
    with out.open('x',encoding='utf-8',newline='\n') as f:f.write(s)
    return dict(viewer=str(out),options=len(columns),shots=len(timing),different=changes,
                selected=first,rendered=made,rejected=len(data['rejected']),bytes=out.stat().st_size)
