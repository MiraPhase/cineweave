"""Initial cut assembly. Authority over the story stays with the director."""
from pathlib import Path
import math
import numpy as np

from cine_base import ensure, full, media_info, paths_from, read_json, rel, save_json, numeric, digest

# Sound bed, frames/second independent shot weights, physical presentations, grade,
# page color, foreground, cut vocabulary, movement. These are starting points.
LOOKS = {
    'archive': ('paper',[4,2,1,1,3,1,1,2,4],['print','full','film','cyan','print','full','cyan'],'silver',
                '#d8dfd3','#132e3b',['cut','cut','slide','cut','iris'],['hold','push','left','pull']),
    'launch': ('glass',[3,2,3,1,1,4,2,4],['window','full','window','full'],'clean',
               '#f2f1ec','#15191e',['cut','zoom','cut','reveal'],['hold','push','pull']),
    'memoir': ('memory',[3,4,2,2,4,3,6],['full','print','full'],'warm',
               '#efeadf','#37271b',['dissolve','cut','cut','dissolve'],['push','right','pull','hold']),
    'trailer': ('glass',[5,3,3,1,1,2,1,5],['full'],'night',
               '#080c13','#faf7ec',['cut','dip','cut','cut'],['push','hold','left','pull']),
    'rush': ('rush',[2,1,1,2,1,1,1,1,4],['full','full','split'],'punch',
             '#151615','#daff43',['cut','cut','whip','cut','cut'],['punch','hold','right','pull']),
    'collage': ('paper',[3,1,1,2,2,1,4],['stack','split','film','full','stack','print','film'],'warm',
                '#e8ddc5','#312724',['slide','cut','cut','reveal'],['hold','left','pull']),
    'ink': ('memory',[5,4,6,3,5,7],['matte','full','circle','full','matte'],'silver',
            '#eee9db','#292826',['dissolve','cut','reveal'],['right','hold','push']),
    'signal': ('glass',[2,2,3,1,1,2,4],['scan','matte','split','full','circle'],'night',
               '#07101c','#b3eada',['cut','iris','cut','reveal'],['push','hold','punch']),
    'editorial': ('paper',[3,1,3,2,1,3],['matte','full','split','full','matte'],'clean',
                  '#f5f0e6','#221d1b',['cut','cut','slide'],['pull','hold','right']),
    'diary': ('memory',[5,3,4,1,1,5],['print','film','full','print','print'],'warm',
              '#eee5cf','#493b31',['cut','dissolve','cut','slide'],['push','hold','left']),
    'sport': ('rush',[3,2,1,1,2,1,1,4],['full','screenprint','full','split','full','screenprint','full'],'punch',
              '#18191d','#ff6636',['cut','whip','cut','cut'],['right','hold','punch','left','pull']),
    'nature': ('memory',[6,4,3,5,7],['full'],'clean',
               '#0c1c20','#f3f2e9',['dissolve','cut','cut'],['hold','push','left']),
}


TEMPO={'archive':92,'launch':108,'memoir':76,'trailer':86,'rush':144,'collage':114,
       'ink':64,'signal':122,'editorial':100,'diary':84,'sport':125,'nature':68}


def closing_card(title,look,frames,fg,bg,fps,size,stills):
    """Keep closing typography editable. Do not invent a caption or a client logo."""
    wide=size[0]>=size[1]
    shot=dict(frames=frames,bg=bg)
    text=dict(value=title,color=fg,at=[.5,.5],size=.147,font='serif',anim='rise')
    if look=='archive':
        shot.update(paper=True)
        text.update(font='book',spacing=.032,anim='wipe',color='#1c4452')
    elif look=='launch':
        text.update(font='bold',anim='rise',size=.163,spacing=.005)
    elif look=='memoir':
        text.update(font='brush',anim='fade',size=.155)
        if stills:
            shot.update(asset=stills[0],grade='warm',move='push',shade=.46)
            text.update(color='#fff3da',shadow=True)
    elif look=='trailer':
        text.update(font='heavy',size=.14,spacing=.057,anim='track')
    elif look=='rush':
        shot.update(bg=fg)
        text.update(font='bold',size=.271,anim='snap',stroke=.009,color=bg,max_width=.77)
    elif look=='collage':
        shot.update(paper=True)
        if stills:
            shot.update(asset=stills[-1],layout='film',grade='print',move='hold',shade=.42)
            text.update(color='#fff0bd',shadow=True)
        text.update(font='heavy',anim='wipe',size=.173,at=[.5,.55])
    elif look=='ink':
        shot.update(paper=True)
        # Stack short CJK titles. Keep long/Latin titles in their original order.
        if 1<len(title)<=6 and all('\u3400'<=c<='\u9fff' for c in title):
            text.update(value='\n'.join(title),size=min(.15,.655/len(title)))
        text.update(font='brush',anim='fade')
    elif look=='signal':
        text.update(font='mono',spacing=.007,at=[.09,.5],anchor='left',anim='type',size=.161,max_width=.8)
    elif look=='editorial':
        shot.update(paper=True)
        if stills:
            shot.update(asset=stills[0],grade='clean',layout='spread',move='pull')
            text.update(at=[.247,.5] if wide else [.5,.738],max_width=.395 if wide else .83)
        text.update(font='heavy',anim='wipe',size=.173)
    elif look=='diary':
        shot.update(paper=True)
        text.update(font='brush',anim='type',size=.117,at=[.105,.68],anchor='left',max_width=.78)
    elif look=='sport':
        text.update(font='bold',anim='snap',stroke=.005,size=.205,spacing=.01,max_width=.79)
    elif look=='nature':
        text.update(font='book',anim='track',size=.123,spacing=.032)
        if stills:
            shot.update(asset=stills[-1],move='hold',shade=.56)
            text.update(shadow=True)
    if frames<fps*.8:
        text['anim']='none'
    shot['text']=[text]
    return shot


def motion_hint(m):
    if m.get('confidence',0) < .48:
        return None
    if m['scale']=='expanding':
        return 'push'
    if m['scale']=='contracting':
        return 'pull'
    # Positive texture flow means the crop moves toward the opposite side.
    axis = 'x' if abs(m.get('dx_per_s',0)) > abs(m.get('dy_per_s',0)) else 'y'
    speed = m.get('d'+axis+'_per_s',0)
    if abs(speed)<.032:
        return 'hold'
    return ('left' if speed>0 else 'right') if axis=='x' else ('up' if speed>0 else 'down')


def choose_cuts(target, total, gap, count, profile=None, beats=None):
    """Path of exact frame boundaries. Preserve clusters, avoid slivers and fall back
    to authored cadence when there is no cut evidence. O(shots × candidates)."""
    ensure(count*gap <= total and count>0, 'Too little time. Reduce shot count or min_frames.')
    if count == 1:
        return [0,total], []
    divisor = max(sum(target),.00001)
    ideal = np.cumsum(np.array(target,dtype=float))[:-1]/divisor*total
    candidates = set(range(gap,total-gap+1, max(1,total//1800)))
    evidence = {}
    if profile:
        src_duration = float(profile['duration'])
        obs = profile['shots']
        ensure(obs and src_duration > 0, 'Empty reference')
        onsets = np.asarray(profile.get('onsets') or [])
        for i, shot in enumerate(obs[1:], 1):
            t = shot['start']
            score = min(1.,shot.get('cut_score',.22)/.55)
            emph = float(bool(len(onsets)) and np.any(np.abs(onsets-t)<.066))
            evidence[round(t/src_duration*total)] = (.43+.29*score+.28*emph, t)
        # Quantiles follow reference cut density, tempered by time so that short
        # flurries don't consume all the assets. End holds are never subdivided blindly.
        if evidence:
            stamps = [0] + sorted(evidence) + [total]
            durations = np.diff(stamps)
            mass = (np.maximum(durations,1)**.38)
            cum = np.r_[0,np.cumsum(mass)]/sum(mass)
            ideal = np.interp(np.arange(1,count)/count,cum,stamps)
    candidates.update(evidence)
    candidates.update(round(x) for x in ideal)
    candidates.update(gap*j for j in range(1,count))
    candidates.update(total-gap*j for j in range(1,count))
    beatset = set(beats or [])
    candidates.update(beatset)
    c = np.array(sorted(i for i in candidates if gap<=i<=total-gap),dtype=int)
    bonus = np.array([evidence.get(i,(0,None))[0] for i in c])*1.6
    bonus += np.array([i in beatset for i in c])*(.20 if evidence else .38)
    parents = []
    distance = max(1,total/count)
    valid_before = np.searchsorted(c,c-gap,side='right')-1
    for i, t in enumerate(ideal, 1):
        step = ((c-t)/distance)**2 * (1.6 if evidence else 4.) - bonus
        step[(c<i*gap)|(c>total-(count-i)*gap)] = np.inf
        if i>1:
            minima = np.minimum.accumulate(prev)
            best = np.maximum.accumulate(np.where(prev==minima,np.arange(len(c)),0))
            parent = best[np.maximum(valid_before,0)]
            parents.append(parent)
            step += np.where(valid_before<0,np.inf,prev[parent])
        prev = step
    k = int(np.argmin(prev))
    ensure(np.isfinite(prev[k]), 'Unable to allocate cuts')
    found = [int(c[k])]
    for par in reversed(parents):
        k = par[k]
        found.append(int(c[k]))
    cuts = [0]+found[::-1]+[total]
    links = [{'frame':f,'reference_s':evidence[f][1]} for f in cuts[1:-1] if f in evidence]
    return cuts, links


def plan(inputs, dst, *, look='archive', title='', seconds=None, fps=24, size=(1920,1080),
         profile=None, catalog_file=None, min_frames=None, music=None, voice=None, silent=False,
         seed=42, beats=None, pick=None, lock_cuts=False):
    dst=Path(dst)
    ensure(look in LOOKS, f'Unknown look {look}')
    mood,weights,layouts,grade,bg,fg,entries,moves=LOOKS[look]
    ensure(not (silent and (music or voice)), 'Silent project cannot include music or voice')
    ref=read_json(profile) if profile else None
    ensure(not lock_cuts or ref,'--lock-cuts needs a reference or profile')
    if ref is not None:
        ensure(isinstance(ref,dict) and isinstance(ref.get('shots'),list) and ref['shots'],'Invalid or empty reference profile')
        length_ref=numeric(ref.get('duration'),.001,86400,'reference duration')
        a=-1.
        for i,row in enumerate(ref['shots']):
            t=numeric(row.get('start'),0,length_ref,'reference start')
            ensure(a<t<length_ref and (i or t==0.),'Reference shots must start at zero, with increasing boundaries')
            a=t
    audio_records={}
    for role,file in (('music',music),('voice',voice)):
        if file:
            audio_file=full('.',file)
            h=digest(audio_file)
            ensure(not ref or h!=ref.get('source_sha256'),'Reference found in audio inputs. Supply a separate track.')
            audio_records[role]={'file':rel(audio_file,dst.parent),'sha256':h,'db':-3 if role=='music' else 0}
    numeric(fps,12,60,'fps')
    ensure(type(fps) is int, 'Use integer fps')
    ensure(len(size)==2 and all(type(x) is int and 96<=x<=4096 and x%2==0 for x in size) and size[0]*size[1]<=4096*2160,'Use even dimensions 96-4096 within 4K')
    sources={}
    records=[]
    ensure(not pick or catalog_file,'--pick requires --catalog')
    if catalog_file:
        ensure(not inputs, 'Choose files or --catalog, not both')
        index=read_json(catalog_file)['items']
        if pick:
            by_id={r['id']:r for r in index}
            keys=[k.strip() for k in pick.split(',')]
            ensure(all(k in by_id for k in keys),f'Missing: {[k for k in keys if k not in by_id]}')
            index=[by_id[k] for k in keys]
        for item in index:
            if pick or item.get('use',True):
                records.append((full(Path(catalog_file).parent,item['file']),item))
    else:
        records=[(p,{}) for p in paths_from(inputs)]
    digests={}
    for j,(p,item) in enumerate(records):
        meta=media_info(p)
        if meta.get('hdr'):
            raise ValueError(f'{p.name}: tone-map a separate SDR proxy first')
        key=f'm{j+1:03}'
        src=dict(file=rel(p,dst.parent),origin=item.get('origin',''),rights=item.get('rights','review'))
        if p not in digests:digests[p]=digest(p)
        actual=digests[p]
        ensure(not item.get('sha256') or actual==item['sha256'],f'{p.name} has changed. Refresh the catalog.')
        if ref and actual==ref.get('source_sha256'):
            raise ValueError('Reference found in the media bin. Select original sources separately. To reuse a licensed clip, insert it deliberately after planning.')
        src['sha256']=actual
        if item.get('direct_url'):src['note']=item['direct_url']
        sources[key]=src
    n=len(records)+int(bool(title))
    ensure(1<=n<=240 and records, 'Use 1–240 shots including end title. For multiple scenes, use separate timelines.')
    if seconds is None:
        seconds=ref['duration'] if ref else min(120,max(4,n*(1 if mood=='rush' else 2.3)))
    numeric(seconds,.25,180,'duration')
    numeric(fps,12,60,'fps')
    total=round(seconds*fps)
    gap=min_frames if min_frames is not None else max(3,round(fps*(.22 if mood=='rush' else .32)))
    ensure(isinstance(gap,int) and gap>=1, 'Minimum frames must be a positive integer')
    target=[weights[j%len(weights)] for j in range(n)]
    if title:
        target[-1]=max(3.5, target[-1])
    grid_source='none'
    pulse=None
    if music and beats is None:
        from cine_analyze import pulse_track
        pulse=pulse_track(music,seconds)
        beats=pulse['beats'] or pulse['onsets']
        if beats:
            grid_source='music_beats' if pulse['beats'] else 'music_onsets'
    elif beats is not None:
        grid_source='manual'
    if ref:
        auto_beats=[]
    else:
        auto_beats=[] if music or silent else [round(t) for t in np.arange(0,total,60*fps/TEMPO[look])]
    if beats is None and auto_beats:
        grid_source='synth_bpm'
    grid=[round(t*fps) for t in beats] if beats is not None else auto_beats
    if lock_cuts:
        ensure(n==len(ref['shots']),f'Locked shot count is {len(ref["shots"])}. Supply that many selections including title, or omit --lock-cuts.')
        cuts=[round(s['start']/ref['duration']*total) for s in ref['shots']]+[total]
        gap=1 if min_frames is None else gap
        ensure(min(np.diff(cuts))>=gap,'Two locked boundaries collide or violate --min-frames. Increase length or fps.')
        links=[dict(frame=f,reference_s=s['start']) for f,s in zip(cuts[1:-1],ref['shots'][1:])]
    else:
        cuts,links=choose_cuts(target,total,gap,n,ref,grid)
    if title and not lock_cuts:
        # Guarantee a readable title. Keep other cuts intact where possible.
        hold=min(max(gap,round(fps*1.35)),total-(n-1)*gap)
        # For long closing gestures stay on the subject, then introduce the title.
        title_max=max(hold,round(2.25*fps))
        cuts[-2]=max(total-title_max,min(cuts[-2],total-hold))
        for index in range(n-2,0,-1):
            cuts[index]=min(cuts[index],cuts[index+1]-gap)
        links=[link for link in links if link['frame'] in cuts[1:-1]]
    warnings=[]
    shots=[]
    events=[]
    for j,(p,item) in enumerate(records):
        meta=media_info(p)
        length=cuts[j+1]-cuts[j]
        layout=layouts[j%len(layouts)]
        move=moves[j%len(moves)]
        if ref:
            sampled=(cuts[j]+.25*length)/total*ref['duration']
            obs=next((s for s in ref['shots'] if s['start']<=sampled<s['end']),ref['shots'][-1])
            move=motion_hint(obs.get('motion',{})) or move
        if meta['kind']=='video':
            move='hold'
        sh=dict(asset=f'm{j+1:03}',frames=length,layout=layout,move=move,grade=grade)
        if meta['kind']=='video':
            sh['in']=item.get('in',0)
            sh['speed']=item.get('speed',1)
            if meta['duration']-sh['in']+1e-6 < length/fps*sh['speed']:
                sh['tail']='freeze'
                warnings.append(f'Shot {j+1} ends on a still. Trim the shot, slow the source or replace it.')
            if 'available' in item:
                limit=numeric(item['available'],.000001,86400,'available')
                sh['source_out']=min(meta['duration'],sh['in']+limit)
            if 'source_out' in item:
                sh['source_out']=min(sh.get('source_out',meta['duration']),item['source_out'])
            if 'source_out' in sh and length/fps*sh['speed']>sh['source_out']-sh['in']+.0001:
                safe=(sh['source_out']-sh['in'])*fps/length
                if safe>=.6 and 'speed' not in item and 'source_db' not in item:
                    sh['speed']=math.floor(safe*10000)/10000
                    sh.pop('tail',None)
                    warnings=[w for w in warnings if not w.startswith(f'Shot {j+1} ends on')]
                    warnings.append(f'Shot {j+1} retimed to fit the chosen scene. Inspect motion smoothness.')
                else:
                    sh['tail']='freeze'
                    warnings.append(f'Shot {j+1} holds at its selected boundary. Shorten it or pick a longer take.')
        if item.get('note') or item.get('role'):
            sh['note']=' '.join(filter(None,[item.get('role'),item.get('note')]))
        for attr in ('focus','keys','ease','angle','layout','grade','move','pose','caption','text','source_db','entry'):
            if attr in item:
                sh[attr]=item[attr]
        entry=entries[(j-1)%len(entries)]
        if j and not lock_cuts and entry!='cut' and length>=gap+2 and 'entry' not in sh:
            d=min(length//3,round(fps*(.45 if entry=='dissolve' else .22)))
            last=shots[-1]
            if 'source_out' in last and last.get('in',0)+(last['frames']+d)/fps*last.get('speed',1)>last['source_out']+.0001:
                d=0  # Do not expose a different scene solely to add a default transition.
            if d>=3:
                sh['entry']={'type':entry,'frames':d}
        if j and (j==1 or sh.get('entry',{}).get('type') in ('slide','whip','zoom') or j%4==0):
            fx={'archive':'page','memoir':'shutter','launch':'click','signal':'click','rush':'hit',
                'sport':'whoosh','diary':'page','collage':'page'}.get(look)
            if fx:
                events.append(dict(time=round(max(0,cuts[j]/fps-(.17 if fx=='whoosh' else 0)),6),
                                   kind=fx, gain=.48))
        shots.append(sh)
    if title:
        duration=total-cuts[-2]
        stills=[f'm{i+1:03}' for i,(p,item) in enumerate(records) if media_info(p)['kind']=='image']
        shots.append(closing_card(title,look,duration,fg,bg,fps,size,stills))
        if duration < fps*1.2:
            warnings.append('Short end title. Increase duration or reduce shot count.')
    notes={'mode':'reference' if ref else 'director','style':look,'warnings':warnings,
           'locked':bool(lock_cuts),'grid':grid_source,'grid_matches':sum(c in set(grid) for c in cuts[1:-1])}
    if pulse:
        notes['music_pulse']=pulse['audio']
        if not pulse['beats']:
            warnings.append('No stable beat in the backing track. Listen to check the cut rhythm.')
    if ref:
        if ref.get('basis'):notes['basis']=ref['basis']
        notes.update(reference_duration=ref['duration'],reference_cuts=len(ref['shots'])-1, matched=links,
                     reference_sha256=ref.get('source_sha256'))
    audio={'mood':mood,'seed':seed,'events':events,'bpm':TEMPO[look],'target_lufs':-16}
    if music:
        audio.pop('bpm')
        audio.update(mood='foley', music=audio_records['music'])
    if voice:
        audio.update(voice=audio_records['voice'])
    out={'format':'cineweave.1','size':list(size),'fps':fps,'bg':bg,'fg':fg,'seed':seed,'grain':1.4 if mood=='paper' else .6,
         'assets':sources,'shots':shots,'audio':None if silent else audio,'notes':notes}
    save_json(dst,out)
    return dict(project=str(dst),duration=total/fps,shots=n,**notes)
