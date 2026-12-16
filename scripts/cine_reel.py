"""Two takes on one subject. A complete local 24-second product spot recipe."""
from pathlib import Path

from cine_base import full, rel, ensure, save_json, read_json, media_info, digest
from cine_plan import choose_cuts
from cine_plate import plate
from cine_bright import bright_score
from cine_render import render
from cine_project import load_project

def etudes(folder,width):
    """Produce the source set locally. No online footage or personal files."""
    folder.mkdir(parents=True,exist_ok=True)
    rows=[]
    for i,n in enumerate([43,33,38,32,26,32,98,46,72,96],1):
        f=folder/f'form-{i:02d}.json'
        dest=f.with_suffix('.mp4')
        props=dict(format='cineweave.plate.1',kind='filament',size=[width,round(width*9/16)],fps=30,
                   frames=n,variant=i,seed=i,speed=.92 if i in (7,9,10) else 1.27)
        save_json(f,props)
        result=plate(f,dest)
        rows.append(dict(file=dest.name,id=f'f{i}',sha256=result['sha256'],
                         origin='Cineweave / '+f.name, rights='Original procedural animation'))
    save_json(folder/'catalog.json',dict(format='cineweave.catalog.1',items=rows))
    return folder/'catalog.json'


def reel(folder,*,catalog=None,pick=None,profile=None,height=720,brand=('映序','Cineweave'),
         command=None,reply='换个节奏，慢一点',opener='auto',draft=False):
    out=Path(folder).resolve()
    ensure(height in (360,540,720,1080),'Choose height 360, 540, 720 or 1080')
    ensure(len(brand)==2 and all(1<=len(s.strip())<=18 for s in brand) and 1<=len(reply.strip())<=18,'Use short brand labels and reply')
    ensure(not pick or catalog,'--pick needs a catalog or selects file')
    ensure(not out.exists() or (out.is_dir() and not any(out.iterdir())),'Choose a new work folder')
    out.mkdir(parents=True,exist_ok=True)
    W,H=height*16//9,height
    log=[]
    synthetic=not catalog
    if synthetic:
        catalog=etudes(out/'studies',W)
    doc=read_json(catalog)['items']
    if pick:
        index={i['id']:i for i in doc}
        keys=[p.strip() for p in pick.split(',')]
        ensure(all(k in index for k in keys),'Unknown catalog IDs')
        doc=[index[k] for k in keys]
    else:
        doc=[i for i in doc if i.get('use',True)]
    ensure(3<=len(doc)<=10,'Choose 3 to 10 entries. Use --pick for an explicit order.')
    if len(doc)<10:log.append('Ordered selections repeated to fill 10 quick cuts. Inspect for repetition.')
    x=read_json(profile) if profile else None
    if x:
        marks,links=choose_cuts([1]*10,120,5,10,x)
    else:
        marks,links=[0,17,25,34,44,50,61,72,84,92,120],[]
    assets={}
    hashes={}
    inputs={}
    media_folder=Path(catalog).resolve().parent
    for i,row in enumerate(doc):
        path=full(media_folder,row['file'])
        if path not in hashes:hashes[path]=digest(path)
        key=f'take{i+1}'
        check=hashes[path]
        ensure(not row.get('sha256') or row['sha256']==check,'Source changed, refresh the catalog')
        ensure(not x or x.get('source_sha256')!=check,'Reference found in media')
        base={k:row[k] for k in ('note','rights','origin') if k in row}
        if row.get('direct_url'):base['note']=row['direct_url']
        assets[key]=dict(file=rel(path,out),sha256=check,**base)
        if synthetic:
            recipe=path.with_suffix('.json')
            assets[key].update(recipe=rel(recipe,out),recipe_sha256=digest(recipe))
        meta=media_info(path)
        ensure(not meta.get('hdr'),'Use only SDR on this timeline')
        inputs[key]=(row,meta)
    take=list(inputs)
    take=[take[i%len(take)] for i in range(10)]
    if take[-1]==take[0] and len(doc)>3:take[-1]=take[1]
    def tile(id,cue=None):
        opts={k:v for k,v in assets[id].items() if k!='sha256'}
        row,meta=inputs[id]
        if meta['kind']=='video':opts['in']=cue if cue is not None else row.get('in',0)
        return opts
    # Fast and calm versions share a visible hinge frame. Reserve transition handles.
    def take_shot(k,num,start=None,hold=0,extra=0,section=1,last=False):
        row,m=inputs[k]
        a=dict(asset=k,frames=num,note=row.get('role') or row.get('id',k),grade=row.get('grade','clean'))
        pos=None
        if m['kind']=='video':
            t=row.get('in',0) if start is None else start
            limit=min(m['duration'],row.get('in',0)+row.get('available',m['duration']))
            speed=min(2.2 if section==1 else 1.,(limit-t)*29.92/(num+hold+extra))
            if speed<.33:log.append(k+': short take, check motion cadence or increase source length.')
            if speed<.125:
                a['tail']='freeze'
                speed=.125
                log.append(k+': tail held. Choose a longer take before client delivery.')
            a.update({'in':t,'speed':speed})
            if 'available' in row:a['source_out']=limit
            pos=max(t,min(limit-1/max(m.get('fps',30),1),t+(num-1)/30*speed))
        else:
            if start is None and not last:
                a['move']='push' if section==1 else 'float'
            if last:a['move']='pull' if section==2 else 'hold'
        if 'focus' in row:a['focus']=row['focus']
        return a,pos
    rush=[]
    for j,k in enumerate(take):
        e,pos=take_shot(k,marks[j+1]-marks[j],hold=54 if j==9 else 0,last=j==9)
        rush.append(e)
    bridge=tile(take[-1],pos)
    one,_=take_shot(take[-1],38,start=pos,section=2,extra=13)
    two,_=take_shot(take[-4],69,section=2,extra=14)
    three,exitpos=take_shot(take[-2],58,section=2,last=True)
    two['entry']=dict(type='dissolve',frames=13)
    three['entry']=dict(type='dissolve',frames=14)
    plate_base=dict(format='cineweave.plate.1',size=[W,H],fps=30,grain=.68,bg='#09090c')
    def bake(name,props):
        f=out/(name+'.json')
        dest=out/(name+'.mp4')
        save_json(f,dict(**plate_base,**props))
        qc=plate(f,dest)
        log.extend(qc['warnings'])
        assets[name]=dict(file=dest.name,recipe=f.name,recipe_sha256=digest(f),origin='Cineweave / '+f.name,sha256=qc['sha256'],
                          rights='Template by Cineweave. See the plate recipe and source list for embedded footage.')
        return dict(asset=name,frames=props['frames'])
    head=False
    if opener in ('auto','needle'):
        try:
            from cine_needle import Lens
            lens=Lens((128,96))
            lens.close()
            head=True
        except Exception as exc:
            if opener=='needle':raise
            log.append('OpenGL 3.3/ModernGL unavailable. Using ink opener. '+str(exc)[:90])
    if head:
        first=bake('intro',dict(kind='needle',frames=72,samples=2 if H>=720 else 1,supersample=2 if H>=720 else 1))
    else:
        first=bake('intro',dict(kind='ink',frames=72,paper=False,fg='#ff692e',settle=.81,pattern='ribbon',
             count=min(37000,max(4000,W*H//28)),target=[dict(value=brand[0],at=[.5,.5],size=.23,font='bold')]))
    prompt=command or ['按','参考片' if x else '鼓点','的节奏剪']
    cut_args=dict(kind='strip',mode='transport',frames=126,tiles=[tile(k) for k in take],
                  words=list(prompt),markers=[i/120 for i in marks])
    if head:cut_args['head']=dict(file='intro.mp4',origin='Cineweave',rights='Original opener',**{'in':71/30})
    promote=bake('transport',cut_args)
    stage=bake('deck',dict(kind='strip',mode='deck',frames=87,words=[reply],
                          tiles=[bridge]+[tile(k) for k in take[1:7]]))
    close=bake('signature',dict(kind='strip',mode='signature',frames=150,words=list(brand),tiles=[tile(take[-2],exitpos)]))
    track=out/'score.wav'
    bright_score(track,marks)
    notes=dict(mode='director + reference' if x else 'director',style='launch',warnings=log,
               motion_demo=True,ref_section=[198,318],fast=marks,opener='needle' if head else 'ink')
    if x:
        if x.get('basis'):notes['basis']=x['basis']
        notes.update(reference_duration=x['duration'],reference_cuts=len(x['shots'])-1,
                     reference_sha256=x.get('source_sha256'),matched=[dict(frame=i['frame']+198,reference_s=i['reference_s']) for i in links])
    edit=dict(format='cineweave.1',size=[W,H],name=' / '.join(brand),fps=30,grain=.4,seed=120,assets=assets,
              shots=[first,promote,*rush,stage,one,two,three,close],notes=notes,
              audio=dict(mood='foley',music=dict(file=track.name,origin='Cineweave / bright_score',
                         sha256=digest(track),rights='Original synthesized score'),target_lufs=-15.5))
    f=out/'edit.json'
    save_json(f,edit)
    load_project(f)
    r=dict(project=str(f),duration=24,**notes)
    if not draft:
        dest=out/'spot.mp4'
        review=render(f,dest,quality=16 if H>=720 else 20)
        r.update(movie=str(dest),warnings=review['warnings'],decoded=review['decoded'])
    return r
