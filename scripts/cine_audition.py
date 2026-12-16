"""Choose shots for reviewed story beats using actual in/out samples and a bounded search."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import numpy as np

from cine_base import (check_keys,digest,ensure,full,media_info,numeric,read_json,rel,
                       save_json,sheet,thumb)
from cine_picture import camera,crop,grade,LOOK,MOVES
from cine_plan import LOOKS,TEMPO,choose_cuts
from cine_project import integer,load_project,pair
from cine_select import near,signature

def bands(images):
    """Conservative review hint for persistent dark strips on opposite edges."""
    cuts=[]
    for im in images:
        y=np.mean(im,axis=2)
        row=[]
        for a in (y,y.T):
            dark=((a<31).mean(axis=1)>.80)&(np.median(a,axis=1)<22)
            edges=[]
            for scan in (dark,dark[::-1]):
                n=int(np.argmax(~scan))
                edges.append(n/len(scan))
            row.append(min(edges) if max(edges)<.33 and max(edges)-min(edges)<.068 else 0.)
        cuts.append(row)
    return [round(float(x),3) if x>.034 else 0. for x in np.min(cuts,axis=0)]


def varied(beam,limit):
    # Keep the lowest cost edit, then avoid near-identical alternatives.
    selected=[]
    pool=list(beam)
    while pool and len(selected)<limit:
        def penalty(x):
            v=max((sum(a==b for a,b in zip(x[1],prev[1])) for prev in selected),default=0)
            return x[0]+v*.125,x[1]
        best=min(pool,key=penalty)
        selected.append(best)
        pool.remove(best)
    return selected


def layout(board,profile):
    check_keys(board,'format name size fps slots look seconds lock_cuts seed silent','board')
    ensure(board.get('format')=='cineweave.board.1','Expected cineweave.board.1')
    slots=board.get('slots')
    ensure(isinstance(slots,list) and 1<=len(slots)<=48,'Use 1–48 story slots')
    fps=integer(board.get('fps',24),12,60,'fps')
    w,h=board.get('size',[1920,1080])
    for v in (w,h):
        integer(v,96,4096,'size')
        ensure(v%2==0,'Use even dimensions')
    ensure(w*h<=4096*2160,'Canvas too large')
    ensure(board.get('look','nature') in LOOKS,'Unknown look')
    for b in ('silent','lock_cuts'):
        ensure(type(board.get(b,False)) is bool,'Use true or false for '+b)
    for j,s in enumerate(slots):
        check_keys(s,'role choices frames by','slot '+str(j+1))
        ensure(isinstance(s.get('role'),str) and s['role'].strip(),'Describe each role')
        ensure(isinstance(s.get('choices'),list) and 1<=len(s['choices'])<=24,'Each role needs 1–24 reviewed choices')
        ensure(s.get('by','shape') in ('color','shape','motion','contrast'),'Unknown match method')
    ensure(sum(len(s['choices']) for s in slots)<=180,'Keep a board to 180 choices or fewer')
    if profile:
        ensure(isinstance(profile.get('shots'),list) and profile['shots'],'Missing profile shots')
        length=numeric(profile['duration'],.001,86400,'source duration')
        a=-1
        for i,obs in enumerate(profile['shots']):
            t=numeric(obs['start'],0,length,'source boundary')
            ensure(a<t<length and (i or t==0.),'Reference must start at zero and increase')
            a=t
    lock=board.get('lock_cuts',False)
    matched=[]
    if any('frames' in s for s in slots):
        ensure('seconds' not in board and not lock,'Choose explicit frames or a timing rule')
        lens=[integer(s.get('frames'),1,180*fps,'slot frames') for s in slots]
        cuts=[0,*np.cumsum(lens).tolist()]
    else:
        secs=board.get('seconds',profile['duration'] if profile else None)
        total=round(fps*numeric(secs,.25,180,'board seconds'))
        if lock:
            ensure(profile and len(profile['shots'])==len(slots),'Locked board needs one role per reference shot')
            cuts=[round(s['start']/length*total) for s in profile['shots']]+[total]
            ensure(min(np.diff(cuts))>=1,'Colliding locked cuts; increase duration or fps')
            matched=[dict(frame=f,reference_s=s['start']) for f,s in zip(cuts[1:-1],profile['shots'][1:])]
        else:
            weights=LOOKS[board.get('look','nature')][1]
            target=[weights[i%len(weights)] for i in range(len(slots))]
            cuts,matched=choose_cuts(target,total,max(2,round(.18*fps)),len(slots),profile)
    ensure(.05<=cuts[-1]/fps<=180,'Keep the cut under 180 seconds')
    return (w,h),fps,cuts,matched


def audition(catalog,board_file,out,*,profile=None,limit=3):
    integer(limit,1,5,'versions')
    book=read_json(catalog)['items']
    bank={r['id']:r for r in book}
    ensure(len(bank)==len(book),'Duplicate IDs in source catalog')
    board=read_json(board_file)
    ref=read_json(profile) if profile else None
    size,fps,cuts,mapped=layout(board,ref)
    w,h=size
    factor=350/max(w,h)
    vw,vh=max(2,round(w*factor)),max(2,round(h*factor))
    slots=board['slots']
    dst=Path(out).resolve()
    ensure(not dst.exists() or (dst.is_dir() and not any(dst.iterdir())),'Choose an empty folder')
    look=board.get('look','nature')
    mood,_,_,tint,bg,fg,_,_=LOOKS[look]
    base=Path(catalog).resolve().parent
    cache={}
    media={}
    rejected=[]
    groups=[]
    for j,s in enumerate(slots):
        n=cuts[j+1]-cuts[j]
        candidates=[]
        for c in s['choices']:
            opts={'id':c} if isinstance(c,str) else c
            check_keys(opts,'id offset speed focus move grade preference pose','choice')
            k=opts['id']
            ensure(k in bank,'Missing candidate ID: '+k)
            row=bank[k]
            path=full(base,row['file'])
            if path not in cache:cache[path]=digest(path)
            sha=cache[path]
            ensure(not row.get('sha256') or row['sha256']==sha,'Source changed: '+k)
            ensure(not ref or ref.get('source_sha256')!=sha,'Reference found among choices: '+k)
            meta=media_info(path)
            ensure(not meta.get('hdr'),'Choose SDR candidates only')
            video=meta['kind']=='video'
            offset=numeric(opts.get('offset',0),0,86400,'offset')
            speed=numeric(opts.get('speed',1),.125,48,'speed')
            ensure(video or (speed==1 and offset==0),'A still has no offset or speed')
            cue=row.get('in',0)+offset if video else 0.
            end=cue+n*speed/fps if video else 0.
            if video:
                bound=min(meta['duration'],row.get('in',0)+row.get('available',meta['duration']))
                if cue<0 or end>bound+.00001:
                    rejected.append(dict(slot=j+1,id=k,reason='too short',need_s=round(n*speed/fps,4),
                                         available_s=round(max(0,bound-cue),4)))
                    continue
            focus=opts.get('focus',row.get('focus',[.5,.5]))
            pair(focus,'focus')
            move=opts.get('move','hold' if video else 'push')
            tone=opts.get('grade',tint)
            ensure(tone in LOOK and move in MOVES,'Unknown grade or move')
            pref=numeric(opts.get('preference',0),0,1,'preference')
            shot=dict(asset=k,frames=n,focus=focus,move=move,grade=tone,note=s['role'])
            if video:shot.update({'in':cue,'speed':speed,'source_out':bound})
            if 'pose' in opts:
                ensure('move' not in opts and 'focus' not in opts and len(opts['pose'])==2,'Use two poses without move or focus')
                for z,x,y,angle in opts['pose']:
                    numeric(z,1,20,'pose zoom')
                    pair([x,y],'pose center')
                    numeric(angle,-360,360,'pose angle')
                shot.pop('move')
                shot.pop('focus')
                shot['pose']=opts['pose']
            image={}
            motion=dict(row.get('motion',{}))
            for key in ['dx_per_s','dy_per_s','scale_change_per_s']:
                if key in motion:motion[key]*=speed
            for side,x in [('enter',0),('exit',1)]:
                at=cue+x*(n-1)*speed/fps if video else 0.
                # Request a real frame near the authored cut. Never fall back to the first frame.
                a=thumb(path,at,480,strict=True)
                image[side]=grade(crop(a,vw,vh,camera(shot,x if n>1 else 0)),tone)
            sig=dict(motion=motion,**{k:signature(a) for k,a in image.items()})
            bias=-pref*.42
            if ref:
                t=((cuts[j]+cuts[j+1])/2)/cuts[-1]*ref['duration']
                obs=next(r for r in reversed(ref['shots']) if r['start']<=t)
                if 'mean_rgb' in obs:
                    rgb=(np.float32(sig['enter']['rgb'])+sig['exit']['rgb'])/2
                    # Small tiebreaker, never a semantic decision.
                    bias+=min(1.,float(np.linalg.norm(rgb-obs['mean_rgb']))/255)*.12
                goal=obs.get('motion',{})
                if min(goal.get('confidence',0),motion.get('confidence',0))>.45:
                    bias+=.11*(goal.get('direction')!=motion.get('direction'))
            info=dict(file=rel(path,dst),sha256=sha,origin=row.get('origin',''),rights=row.get('rights','review'))
            if row.get('direct_url') or row.get('note'):info['note']=row.get('direct_url') or row.get('note')
            media[k]=info
            candidates.append(dict(sig=sig,id=k,images=image,shot=shot,span=(sha,cue,end),
                                   bias=round(float(bias),5),bars=bands(image.values())))
        ensure(candidates,f'Slot {j+1}: no take covers {n} frames. Adjust offsets, speed or length.')
        groups.append(candidates)
    def overlaps(a,b):
        sha,u,v=a['span']
        other,x,y=b['span']
        return sha==other and (v==0 or y==0 or min(v,y)-max(u,x)>.00001)
    @lru_cache(None)
    def link(j,prev,cur):
        return near(groups[j-1][prev]['sig'],groups[j][cur]['sig'],slots[j].get('by','shape'))
    beam=[(0.,())]
    for j,group in enumerate(groups):
        nxt=[]
        for score,choices in beam:
            for ix,c in enumerate(group):
                if any(overlaps(groups[i][choice],c) for i,choice in enumerate(choices)):continue
                cost=link(j,choices[-1],ix)['cost'] if j else 0.
                nxt.append((score+cost+c['bias'],choices+(ix,)))
        ensure(nxt,f'Slot {j+1}: no non-overlapping path in beam. Add other takes or split the board.')
        # Bounded search; a plausible shortlist, not a proof of global optimum.
        beam=sorted(nxt)[:128]
    versions=[]
    report=dict(format='cineweave.audition.1',frames=cuts[-1],fps=fps,cuts=cuts,rejected=rejected,versions=versions,
                method='128-path beam. Lowest visual cost first; next options favor different takes. Review the story, motion and sound.')
    dst.mkdir(parents=True,exist_ok=True)
    for ix,(cost,path) in enumerate(varied(beam,limit),1):
        seq=[groups[i][k] for i,k in enumerate(path)]
        ids=[x['id'] for x in seq]
        edges=[]
        for j in range(1,len(path)):
            edges.append(dict(frame=cuts[j],before=ids[j-1],after=ids[j],by=slots[j].get('by','shape'),
                              **link(j,path[j-1],path[j])))
        def board_images():
            for i,c in enumerate(seq):
                for side,label in (('enter','IN'),('exit','OUT')):
                    yield c['images'][side],f"{i+1:02d} {c['id']} {label}"
        pages=sheet(board_images(),dst/f'option-{ix}.jpg',cols=4 if w>=h else 6,
                    size=(302,172) if w>=h else (159,246))
        name=f'option-{ix}.json'
        notes=dict(mode='audition',style=look,visual_cost=round(cost,5),option=ix)
        notes['warnings']=[f"Shot {j+1} ({c['id']}): possible dark border. Check framing." for j,c in enumerate(seq) if any(c['bars'])]
        if ref and ref.get('basis'):notes['basis']=ref['basis']
        if ref:notes.update(reference_duration=ref['duration'],reference_cuts=len(ref['shots'])-1,
                            reference_sha256=ref.get('source_sha256'),matched=mapped)
        p=dict(format='cineweave.1',size=list(size),fps=fps,name=board.get('name','Cineweave'),bg=bg,fg=fg,
               assets={key:media[key] for key in ids},shots=[c['shot'] for c in seq],notes=notes,
               seed=board.get('seed',42),audio=None if board.get('silent') else dict(mood=mood,bpm=TEMPO[look],target_lufs=-16))
        save_json(dst/name,p)
        load_project(dst/name,verify=False)
        versions.append(dict(edit=name,cost=round(cost,5),ids=ids,edges=edges,sheets=pages,
                             choices=[dict(role=slots[i]['role'],id=c['id'],bias=c['bias'],dark_bands=c['bars']) for i,c in enumerate(seq)]))
    save_json(dst/'ranking.json',report)
    return dict(report=str(dst/'ranking.json'),frames=cuts[-1],rejected=len(rejected),
                edits=[v['edit'] for v in versions],best=versions[0]['ids'])
