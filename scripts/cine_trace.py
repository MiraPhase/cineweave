"""Local, self-contained gesture viewer. Playback is optional. Only the named
source can supply pictures. A guide export consists of time data and the file hash."""
from pathlib import Path
from urllib.parse import quote
import base64
import csv
import json
import subprocess as sp
import tempfile

from cine_base import DECODER, digest, ensure, numeric, media_info, read_json, rel, MOVIES
from cine_rhythm import integer
from cine_analyze import probe,number

GLOSS={
    'select':('选中关键词','让下一次变化先有一个位置。橙色选区刚好圈住要替换的词。'),
    'open':('词语里有风景','先把一小段实拍放进词语的位置，等观众认出它，再把画面推近。'),
    'reveal':('拉远，看整段','让刚才的画面留在原位。其他镜头向两侧展开，交代它在整段中的位置。'),
    'inspect':('靠近这一镜','保留前后两镜作参照。取景框把视线带回被选中的一格。'),
    'offer':('展开备选','前后两镜退出。下面出现三个选择，当前镜头留在中间。'),
    'first':('换个角度','选中的词和画面一起滑动。观察黑色选框移动时，字的颜色怎么变化。'),
    'again':('回到原镜','沿原路回去。先看过两个选择，再判断第三个选择改变了什么。'),
    'choose':('选定新镜头','新的画面继续运动。过一会儿再回放，给眼睛一点辨认细节的时间。'),
    'play':('放回整段里','让备选词退场，接着显示回放进度。观察刚才选中的画面出现在什么位置。'),
    'close':('把画面收进句子','最后一个镜头结束，选中的风景回到开头的文字位置。'),
    'read':('再读一遍','原句只换了一个词。让视线回到句号，等观众读完再离开。'),
    'sign':('句号变成标志','让句号移向中心，分成五道声音刻线。文字稍晚出现，给标志留下落定的时间。')
}
DIRECTIONS={'steady':'整体较稳','mixed':'多向运动','unknown':'方向不确定',
    'left':'向左','right':'向右','up':'向上','down':'向下','up-left':'左上',
    'up-right':'右上','down-left':'左下','down-right':'右下'}
SCALES={'expanding':'扩张','contracting':'收缩'}


def curve(report,path):
    """Read only curve.csv beside motion.json, never a path embedded in the input."""
    src=path.parent/'curve.csv'
    ensure(src.is_file() and not src.is_symlink() and src.stat().st_size<=5_000_000,
           'Keep the original local curve.csv beside motion.json')
    if report.get('curve_sha256'):
        ensure(digest(src)==report['curve_sha256'],'Analysis curve changed. Run flow again.')
    rate=numeric(report['sample_fps'],1,30,'sample rate')
    n=integer(report['frames'],3,18001,'sample count')
    result=[]
    with src.open('r',newline='',encoding='utf-8-sig') as f:
        for i,row in enumerate(csv.DictReader(f)):
            ensure(i<n and abs(float(row['time_s'])-i/rate)<.00001,'Unexpected sample times in curve.csv')
            result.append(round(10000*numeric(float(row['fraction_changed']),0,1,'coverage')))
    ensure(len(result)==n,'Sample count changed. Run flow again.')
    return result


def details(report,edit=None):
    seconds=numeric(report['duration'],.01,600,'duration')
    rate=numeric(report['sample_fps'],1,30,'sample rate')
    n=integer(report['frames'],3,18001,'sample count')
    ensure(abs(n/rate-seconds)<1.001/rate,'Time base mismatch')
    names=[]
    total=n
    authored=edit is not None
    if authored:
        ensure(edit.get('format')=='cineweave.1','Expected a Cineweave edit')
        rate=integer(edit['fps'],12,60,'fps')
        total=sum(integer(s['frames'],1,180*rate,'shot length') for s in edit['shots'])
        ensure(abs(total/rate-seconds)<.001 and abs(report['fps']-rate)<.001,
               'For camera marks, analyze the whole exported film at its original length')
        notes=edit.get('notes',{})
        cues=notes.get('camera')
        ensure(isinstance(cues,list) and 0<len(cues)<=160,'No camera cues in notes.camera. Omit --edit to inspect flow events.')
        history=notes.get('reference_duration') if notes.get('basis')=='reviewed_visual_events' else None
        if history is not None:numeric(history,.01,86400,'guide duration')
        positions=[integer(e['frame'],1,total-1,'gesture frame') for e in cues]
        ensure(all(a<b for a,b in zip(positions,positions[1:])),'Camera marks must be strictly increasing')
        for i,(c,t) in enumerate(zip(cues,positions)):
            key=c.get('gesture','')
            entry=GLOSS.get(key) if notes.get('style')=='window' else None
            name,copy=entry or (str(c.get('label') or key or '动作 '+str(i+1))[:64],
                     str(c.get('note','观察主体开始移动和停下来的位置，再回看中间的动作。'))[:320])
            r=None
            if history is not None:
                q=numeric(c['position'],0,1,'relative position')
                ensure(abs(t-q*total)<=.50001,'Gesture was retimed. Review the reference link.')
                r=round(history*q,6)
            left=0 if i==0 else (positions[i-1]+t)//2
            right=total-1 if i==len(positions)-1 else (positions[i+1]+t+1)//2
            frames=[max(left,t-round(rate*.8)),t,min(right,t+round(rate*.72))]
            names.append(dict(idx=i+1,at=round(t/rate,6),ids=frames,ref=r,name=name,copy=copy))
    else:
        events=report['events']
        ensure(isinstance(events,list) and 0<len(events)<=160,
               'Expected 1–160 motion events. Review the gap and threshold, or process a shorter section.')
        previous=0.
        for i,e in enumerate(events):
            frames=e['frames']
            ensure(isinstance(frames,list) and len(frames)==3 and frames==sorted(frames),'Expected three preview indices in order')
            for k in frames:integer(k,0,n-1,'preview index')
            mark=numeric(e['peak'],0,seconds,'peak')
            ensure(previous<mark<seconds and abs(mark-frames[1]/rate)<.00001,'Check peak times')
            previous=mark
            ensure(e['id']==i+1,'Unexpected event index')
            motion=e.get('motion') or {}
            name=DIRECTIONS.get(motion.get('direction'),'方向不确定')
            if motion.get('scale') in SCALES:name+=' · '+SCALES[motion['scale']]
            copy='方向来自画面中的特征点。物体运动、剪切、文字变化和镜头移动都可能出现峰值。回看后决定是否保留。'
            names.append(dict(idx=i+1,at=mark,ids=frames,ref=None,name=name,copy=copy))
    return names,rate,total


def thumbnails(source,meta,events,rate,authored,bound=None):
    """Match the flow sampling grid, or use native frame indices for an authored CFR edit."""
    indices=sorted({k for e in events for k in e['ids']})
    select='+'.join(f'eq(n,{i})' for i in indices)
    scale=min(1.,(bound or (900 if len(indices)<130 else 640))/max(meta['width'],meta['height']))
    w,h=[max(2,round(meta[k]*scale/2)*2) for k in ('width','height')]
    grid='' if authored else f'setpts=PTS-STARTPTS,fps={rate:.8f}:round=up:eof_action=pass,'
    vf=grid+f"select='{select}',scale={w}:{h}:flags=lanczos,setsar=1"
    with tempfile.TemporaryDirectory(prefix='cw-trace-') as tmp:
        args=DECODER+['-i',str(source),'-an','-map','0:'+str(meta['stream']),'-sn','-vf',vf,'-fps_mode','passthrough',
            '-q:v','3','-threads','1','-start_number','0','-frames:v',str(len(indices)),'%04d.jpg']
        sp.run(args,cwd=tmp,check=True,capture_output=True,timeout=1200)
        files=sorted(Path(tmp).glob('*.jpg'))
        ensure(len(files)==len(indices),'Not every marked frame could be decoded')
        return {k:base64.b64encode(path.read_bytes()).decode('ascii') for k,path in zip(indices,files)}


def trace(source,report,dest,*,edit=None,link=False,title=None):
    src=Path(source).resolve(strict=True)
    survey=Path(report).resolve(strict=True)
    path=Path(dest).absolute()
    ensure(src.suffix.lower() in MOVIES and src.is_file(),'Choose a local video')
    ensure(path.suffix.lower()=='.html' and not path.exists(),'Choose a new .html file')
    p=read_json(survey)
    ensure(p.get('format')=='cineweave.flow.1' and p['source_sha256']==digest(src),
           'Use the motion.json from flow on this exact film')
    meta=media_info(src)
    ensure(meta['kind']=='video' and not meta.get('hdr'),'Use an SDR movie')
    coverage=curve(p,survey)
    schedule=read_json(edit) if edit else None
    names,rate,n=details(p,schedule)
    if edit:
        v,_,_=probe(src)
        ensure(number(v.get('nb_frames'))==n and abs(number(v.get('r_frame_rate'))-rate)<.0001,
               'Need the CFR film from this edit')
        q=src.with_suffix('.review')/'qc.json'
        if q.is_file():
            info=read_json(q)
            ensure(info['sha256']==p['source_sha256'] and info.get('edit_sha256',digest(edit))==digest(edit),
                   'Export does not match this edit. Inspect the film or run render again.')
    else:
        ensure(abs(p['fps']-meta['fps'])<.00001 and p['duration']<=meta['duration']+.0001,
               'Mismatched analysis time base')
    if title is None:title=(schedule or {}).get('name') or src.stem
    data=dict(title=str(title)[:110],duration=p['duration'],rate=rate,fps=p['fps'],
              sample=p['sample_fps'],authored=bool(edit),digest=p['source_sha256'],movie=None,curve=coverage,events=names)
    data['peaks']=[numeric(e['peak'],0,p['duration'],'flow peak') for e in p['events']]
    if link:
        q=rel(src,path.parent)
        ensure(not Path(q).is_absolute(),'Keep video on the same drive or omit --link-video')
        data['movie']='./'+quote(q,safe='/')
    data['images']=thumbnails(src,meta,names,rate,bool(edit))
    payload=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    payload=payload.replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    template=Path(__file__).resolve().parents[1]/'assets/trace.html'
    html=template.read_text('utf-8-sig').replace('/*DATA*/',payload)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8',newline='\n') as f:f.write(html)
    return dict(viewer=str(path),cues=len(names),frames=len(data['images']),samples=len(coverage),
                basis='camera' if edit else 'events',linked=link,bytes=path.stat().st_size)
