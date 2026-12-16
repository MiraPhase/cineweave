"""Validate all cut instructions before a render. Never execute project data."""
from pathlib import Path

from cine_base import as_color, check_keys, digest, ensure, full, media_info, numeric, read_json, save_json
from cine_picture import EASES, MOVES, LAYOUTS, LOOK, ENTRIES, FONTS, TYPE_ANIMS


def integer(value, lo, hi, name):
    ensure(type(value) is int, f'{name} must be an integer')
    return numeric(value,lo,hi,name)


def pair(item, name):
    ensure(isinstance(item,list) and len(item)==2, f'{name} needs [x,y]')
    for i in item:
        numeric(i,0.,1.,name)


def check_text(s,n,name):
    check_keys(s,'value size at font color anchor spacing max_width anim anim_frames start end fade_out stroke shadow opacity',name)
    ensure(isinstance(s.get('value'),str) and 0<len(s['value'].strip())<=350 and s['value'].count('\n')<8,
           f'{name}: split long or empty titles into separate shots')
    if 'color' in s:
        as_color(s['color'])
    ensure(s.get('font','sans') in FONTS, f'{name}: invalid font')
    ensure(s.get('anchor','center') in ('left','center','right'), f'{name}: invalid anchor')
    ensure(s.get('anim','none') in TYPE_ANIMS, f'{name}: invalid animation')
    pair(s.get('at',[.5,.5]),name)
    for key,low,hi in [('spacing',0,.18),('stroke',0,.012),('opacity',0,1),('size',.008,1.7),('max_width',.04,1)]:
        if key in s:
            numeric(s[key],low,hi,f'{name} {key}')
    start=integer(s.get('start',0),0,n-1,name)
    end=integer(s.get('end',n),start+1,n,name)
    integer(s.get('fade_out',0),0,end-start,name)
    if 'anim_frames' in s:
        integer(s['anim_frames'],1,n,name)


def check_audio(s,dur,root):
    if s is None:
        return
    check_keys(s,'mood bpm seed events music voice tracks bed_db duck_db master_db target_lufs','audio')
    ensure(s.get('mood','foley') in ('paper','glass','memory','rush','foley'),'Unknown sound bed')
    if s.get('bpm') is not None:
        numeric(s['bpm'],40,220,'bpm')
    integer(s.get('seed',42),0,2**32-1,'seed')
    for k in ('bed_db','master_db','duck_db'):
        if k in s:
            numeric(s[k],-96,0 if k=='duck_db' else 12,k)
    if 'target_lufs' in s:
        numeric(s['target_lufs'],-28,-12,'target_lufs')
    for e in s.get('events',[]):
        check_keys(e,'time kind gain pan','events')
        ensure(e.get('kind') in ('page','bell','shutter','click','whoosh','hit'),'Unknown event')
        ensure(numeric(e['time'],0,dur,'event time')<dur,'Out of range event')
        numeric(e.get('gain',1),0,2,'gain')
        numeric(e.get('pan',0),-1,1,'pan')
    for k,t in tracks(s):
        check_keys(t,'file in start duration db fade_in fade_out origin rights sha256','track')
        ensure(full(root,t['file']).is_file(),f'{k}: missing file')
        numeric(t.get('db',0),-96,18,'track gain')
        start=numeric(t.get('start',0),0,dur,'track start')
        ensure(start<dur,'Track starts at project end')
        numeric(t.get('in',0),0,86400,'track input')
        numeric(t.get('duration',dur-start),.001,dur-start+.001,'track duration')
        numeric(t.get('fade_in',0),0,dur,'fade_in')
        numeric(t.get('fade_out',0),0,dur,'fade_out')


def tracks(audio):
    if audio:
        for key in ('music','voice'):
            if key in audio:
                yield key,audio[key]
        for t in audio.get('tracks',[]):
            yield 'track',t


def load_project(file, verify=True):
    file=Path(file).resolve(strict=True)
    root=file.parent
    p=read_json(file)
    check_keys(p,'format size fps bg fg font_file grain vignette seed shots assets audio notes name','project')
    ensure(p.get('format')=='cineweave.1','Expected cineweave.1')
    w,h=p['size']
    for v in (w,h):
        integer(v,96,4096,'dimensions')
        ensure(v%2==0,'Use even dimensions for YUV 4:2:0')
    ensure(w*h<=4096*2160,'Maximum canvas is DCI 4K')
    fps=integer(p['fps'],12,60,'fps')
    for k in ('bg','fg'):
        if k in p: as_color(p[k])
    if 'font_file' in p:
        p['font_file']=str(full(root,p['font_file']))
    numeric(p.get('grain',0),0,20,'grain')
    numeric(p.get('vignette',0),0,1,'vignette')
    integer(p.get('seed',42),0,2**32-1,'seed')
    ensure(isinstance(p.get('shots'),list) and p['shots'],'An edit needs shots')
    ensure(isinstance(p.get('assets',{}),dict),'Assets is an object keyed by ID')
    sources={}
    verified={}
    warnings=[]
    for name,item in p.get('assets',{}).items():
        check_keys(item,'file origin rights sha256 note recipe recipe_sha256',name)
        if 'recipe' in item:
            from cine_bundle import recipe
            plate_path=full(root,item['recipe'])
            recipe(plate_path)
            if verify and item.get('recipe_sha256'):
                ensure(digest(plate_path)==item['recipe_sha256'],f'{name}: recipe changed. Run build to regenerate it in a new folder.')
        elif 'recipe_sha256' in item:
            raise ValueError(f'{name}: missing recipe')
        path=full(root,item['file'])
        ensure(path.is_file(),f'Missing {path}')
        if verify and item.get('sha256'):
            if path not in verified:verified[path]=digest(path)
            ensure(verified[path]==item['sha256'],f'Source changed: {name}. Inspect the file and refresh its hash.')
        m=media_info(path)
        ensure(not m.get('hdr'),f'{name} is HDR. Convert to SDR first.')
        sources[name]=(path,m)
    starts=[]
    total=0
    for j,s in enumerate(p['shots']):
        starts.append(total)
        label=f'Shot {j+1}'
        check_keys(s,'asset frames in source_out speed tail layout caption angle focus pose keys ease move grade bg shade paper '
                     'text entry source_db fade_in fade_out fade_color note',label)
        count=integer(s['frames'],1,180*fps,label)
        total+=count
        for k in ('bg','fade_color'):
            if k in s:as_color(s[k])
        for k,options in [('move',MOVES),('layout',LAYOUTS),('ease',EASES),('grade',LOOK)]:
            if k in s:
                ensure(s[k] in options, f'{label}: unknown {k} {s[k]!r}')
        if 'caption' in s:
            ensure(s.get('layout') in ('print','cyan') and isinstance(s['caption'],str)
                   and 1<=len(s['caption'])<=100,f'{label}: caption is a short print or cyan margin label')
        if 'focus' in s:pair(s['focus'],label)
        if 'keys' in s:
            ensure('pose' not in s and len(s['keys'])>=2,f'{label}: use keys or pose')
            last=-1
            for frame,z,x,y,a in s['keys']:
                last=integer(frame,last+1,count-1,label+' keyframe')
                numeric(z,.05 if s.get('layout')=='fit' else 1,20,label)
                pair([x,y],label)
                numeric(a,-360,360,label)
            ensure(s['keys'][0][0]==0 and last==count-1,f'{label}: keys must include first and last frame')
        if 'pose' in s:
            ensure(len(s['pose'])==2, f'{label}: need start/end pose')
            for z,x,y,a in s['pose']:
                numeric(z,.05 if s.get('layout')=='fit' else 1,20,label)
                pair([x,y],label)
                numeric(a,-360,360,label)
        numeric(s.get('angle',0),-360,360,label)
        numeric(s.get('shade',0),0,1,label)
        if 'asset' in s:
            ident=s['asset']
            ensure(ident in sources,f'{label}: missing asset {ident!r}')
            path,meta=sources[ident]
            if meta['kind']=='video':
                speed=numeric(s.get('speed',1),.125,48,label+' speed')
                t=numeric(s.get('in',0),0,meta['duration'],label+' in')
                ensure(t<meta['duration'],f'{label}: starts after video')
                ensure(s.get('tail','error') in ('error','freeze'),f'{label}: set tail to freeze only intentionally')
                stop=numeric(s.get('source_out',meta['duration']),0,meta['duration'],label+' source_out')
                ensure(stop>t,f'{label}: source_out must be after in')
                if t+count/fps*speed>stop+.0001:
                    ensure(s.get('tail')=='freeze',f'{label}: source too short. Trim, slow down, or set tail=freeze.')
                    warnings.append(f'{label}: intentional hold at end of clip')
                elif j+1<len(p['shots']) and 'source_out' in s:
                    upcoming=p['shots'][j+1].get('entry') or {}
                    if upcoming.get('type','cut')!='cut' and t+(count+upcoming.get('frames',0))/fps*speed>stop+.0001:
                        warnings.append(f'{label}: transition exceeds source_out. Last selected frame will hold during the overlap.')
                if 'source_db' in s:
                    ensure(meta['audio'] and p.get('audio') is not None, f'{label}: original audio not available or audio disabled')
                    numeric(s['source_db'],-96,12,label)
            else:
                ensure(not set(s).intersection(('in','source_out','speed','tail','source_db')),f'{label}: video controls on a still')
        else:
            ensure(not set(s).intersection('in source_out speed tail source_db layout caption move angle focus pose keys grade'.split()),
                   f'{label}: visual asset missing')
        for txt in s.get('text',[]):
            check_text(txt,count,label)
        if 'entry' in s:
            e=s['entry']
            check_keys(e,'type frames',label+' entry')
            ensure(e['type'] in ENTRIES,f'{label}: invalid transition')
            if e['type']!='cut':
                ensure(j>0,'Use fade_in on the first shot')
                integer(e['frames'],1,count,label+' entry frames')
        for k in ('fade_in','fade_out'):
            integer(s.get(k,0),0,count,k)
    dur=total/fps
    ensure(.05<=dur<=180,'Work in reels of 0.05 to 180 seconds')
    check_audio(p.get('audio'),dur,root)
    for k,t in tracks(p.get('audio')):
        if verify and t.get('sha256'):
            ensure(digest(full(root,t['file']))==t['sha256'],f'{k} changed. Inspect and refresh the hash.')
    return p,sources,starts,total,warnings


def package(file,dest):
    from cine_bundle import transfer
    return transfer(file,dest)
