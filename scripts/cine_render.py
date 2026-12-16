"""Bounded-memory video compositor for Cineweave timelines."""
from contextlib import contextmanager
import csv
import json
import math
from pathlib import Path
import shutil
import tempfile
import subprocess as sp

import cv2 as cv
import numpy as np

from cine_analyze import thread_limit
from cine_base import (DECODER, as_color, digest, ensure, full, media_info, open_photo,
                       probe, number, read_json, save_json, sheet)
from cine_mix import compose
from cine_picture import Finish, expose, transition
from cine_project import load_project, tracks


class Reader:
    """Decoder lifetime is one shot plus its handle, never a whole edit."""
    def __init__(self,p,s,sources,count,tmp,warnings,j):
        self.p,self.s,self.count=p,s,count
        self.warnings=warnings
        self.label=f'Shot {j+1}'
        self.position=0
        self.static=True
        self.proc=None
        self.err=None
        self.arr=None
        if 'asset' not in s:
            return
        path,meta=sources[s['asset']]
        w,h=p['size']
        if meta['kind']=='image':
            self.arr=open_photo(path,as_color(s.get('bg',p.get('bg','#101113'))),min(5000,max(w,h)*3))
            return
        self.static=False
        z=s.get('speed',1)
        fps=p['fps']
        # Keep enough pixels for digital moves while bounding very large inputs.
        vw,vh=meta['width'],meta['height']
        ratio=min(1.,max(w,h)*1.55/max(vw,vh),3900/max(vw,vh))
        self.sw,self.sh=max(2,round(vw*ratio)),max(2,round(vh*ratio))
        self.size=self.sh*self.sw*3
        trim=''
        if 'source_out' in s:
            # Trim before the speed change. A following dissolve may ask for more
            # pictures than the reviewed select owns; hold instead of leaking them.
            span=s['source_out']-s.get('in',0)
            trim=f'trim=end={span:.9f},'
            count=min(count,max(1,math.floor((span+.0001)*fps/z)))
        filters=(f'settb=AVTB,{trim}setpts=(PTS-STARTPTS)/{z:.9f},fps={fps}:round=near:eof_action=pass,'
                 f'scale={self.sw}:{self.sh}:flags=lanczos,setsar=1')
        args=DECODER+['-ss',str(s.get('in',0)),'-i',str(path),'-map',f"0:{meta['stream']}",
            '-vf',filters,'-frames:v',str(count),'-threads','1','-pix_fmt','rgb24','-f','rawvideo','pipe:1']
        self.err=tempfile.TemporaryFile(dir=tmp)
        self.proc=sp.Popen(args,stdout=sp.PIPE,stderr=self.err)

    def read(self):
        if self.static:
            return self.arr
        data=self.proc.stdout.read(self.size)
        if len(data)!=self.size:
            code=self.proc.wait(timeout=25)
            if code or data or self.arr is None:
                self.err.seek(0)
                raise RuntimeError(self.label+' decoder error: '+self.err.read(1100).decode('utf8','replace'))
            if self.position<self.s['frames']-1 and self.s.get('tail')!='freeze':
                raise RuntimeError(f'{self.label}: no frame at {self.position}. Short input or inaccurate duration.')
            self.static=True
            self.warnings.append(self.label+f': last frame held from frame {self.position} for {self.count-self.position} frame(s) including transition handle')
            return self.arr
        self.position+=1
        self.arr=np.frombuffer(data,dtype=np.uint8).reshape(self.sh,self.sw,3)
        return self.arr

    def close(self):
        if self.proc is not None:
            try:
                self.proc.stdout.close()
                if self.proc.poll() is None:
                    try:
                        self.proc.wait(timeout=2)
                    except sp.TimeoutExpired:
                        self.proc.kill()
                        self.proc.wait()
            finally:
                self.err.close()
                self.proc=None
        self.arr=None


def incoming(s):
    e=s.get('entry',{})
    return 0 if e.get('type','cut')=='cut' else e['frames']


def sequence(p,sources,starts,tmp,warnings):
    finish=Finish(p)
    shots=p['shots']
    prev=reader=None
    try:
        for j,s in enumerate(shots):
            n=s['frames']
            handle=incoming(shots[j+1]) if j+1<len(shots) else 0
            reader=Reader(p,s,sources,n+handle,tmp,warnings,j)
            length=incoming(s)
            for i in range(n):
                pic=expose(reader.read(),s,p,i,j,warnings)
                if i<length:
                    last=shots[j-1]
                    a=expose(prev.read(),last,p,last['frames']-1,j-1,warnings)
                    pic=transition(a,pic,s['entry']['type'],(i+1)/(length+1),
                                   as_color(p.get('bg','#000000')))
                    if i==length-1:
                        prev.close()
                        prev=None
                yield finish(pic,starts[j]+i),j,i
            if handle:
                prev=reader
            else:
                reader.close()
            reader=None
    finally:
        if reader is not None:
            reader.close()
        if prev is not None:
            prev.close()


def encode(p,sources,starts,tempdir,music,out,quality,warnings):
    w,h=p['size']
    args=['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24',
          '-s',f'{w}x{h}','-r',str(p['fps']),'-i','-']
    if music:
        args+=['-i',str(music),'-map','0:v:0','-map','1:a:0','-c:a','aac','-b:a','224k','-ar','48000']
    else:
        args+=['-an']
    args+=['-vf','scale=out_color_matrix=bt709,format=yuv420p,setsar=1','-colorspace','bt709','-color_primaries','bt709',
           '-color_trc','bt709','-c:v','libx264','-threads',str(thread_limit(4)),'-filter_threads','1','-preset','veryfast' if quality>=23 else 'fast',
           '-crf',str(quality),'-movflags','+faststart','-metadata','title='+str(p.get('name','Cineweave')),str(out)]
    frames=sequence(p,sources,starts,tempdir,warnings)
    with tempfile.TemporaryFile(dir=tempdir) as log, sp.Popen(args,stdin=sp.PIPE,stderr=log) as enc:
        try:
            for im,j,i in frames:
                enc.stdin.write(np.ascontiguousarray(im).data)
            enc.stdin.close()
            if enc.wait(timeout=180):
                raise BrokenPipeError()
        except BrokenPipeError as ex:
            log.seek(0)
            raise RuntimeError('Encoder failure: '+log.read(1100).decode('utf8','replace')) from ex
        finally:
            frames.close()
            if enc.poll() is None:
                enc.kill()
                enc.wait()


def audio_measure(file):
    proc=sp.run(DECODER+['-i',str(file),'-map','0:a:0','-af',
                'loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-v','info','-f','null','-'],
                capture_output=True,timeout=400)
    tail=proc.stderr.decode('utf8','replace')
    if proc.returncode or '{' not in tail:
        raise RuntimeError('Cannot meter audio: '+tail[-500:])
    obj=json.JSONDecoder().raw_decode(tail[tail.rfind('{'):])[0]
    def read(key):
        value=float(obj[key])
        return value if np.isfinite(value) else None
    return {'LUFS':read('input_i'),'dBTP':read('input_tp'),'LRA':read('input_lra')}


def verify(file, folder, cuts=None, expected=None, expect_audio=None, expect_size=None, expect_fps=None):
    file=Path(file).resolve(strict=True)
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    v,a,fmt=probe(file)
    fps=number(v.get('avg_frame_rate')) or number(v.get('r_frame_rate'))
    duration=number(v.get('duration')) or number(fmt['duration'])
    media_info.cache_clear()
    meta=media_info(file)
    ensure(fps>0 and duration>0,'No measurable timeline')
    ensure(duration<1800,'For long films, inspect a short reel at a time')
    w,h=meta['width'],meta['height']
    k=min(1.,372/max(w,h))
    sw,sh=max(4,round(w*k)),max(4,round(h*k))
    n=sw*sh*3
    issues=[]
    if expected is not None:
        ensure(abs(duration-expected/fps)<=.5/fps+.001,'Video duration mismatch')
    if expect_audio is not None:
        ensure(bool(a)==expect_audio,'Audio stream mismatch')
    if expect_fps is not None:
        ensure(abs(fps-expect_fps)<.01,'Frame rate mismatch')
    if expect_size:
        ensure([w,h]==list(expect_size),'Output size mismatch')
    authored=bool(cuts)
    if not cuts:
        cuts=[round(t*fps) for t in np.linspace(0,duration,min(25,max(2,math.ceil(duration)+1)))[:-1]]
    ends=cuts[1:]+[expected or round(duration*fps)]
    grab={round((u+v-1)/2):i+1 for i,(u,v) in enumerate(zip(cuts,ends))}
    # A continuous composition still needs a visual review across its whole span.
    if authored and len(cuts)==1 and duration>=3.5:
        count=min(24,math.ceil(duration))
        grab={min(ends[0]-1,int((i+.5)*ends[0]/count)):1 for i in range(count)}
    # A mid-shot contact can hide a one-frame title or a bad exit. Save the
    # incoming and outgoing frames for every authored shot in the same decode.
    boundary={}
    pages=[]
    frames_per_sheet=24
    if authored:
        for j,(start,end) in enumerate(zip(cuts,ends)):
            for f,tag in [(start,'IN'),(end-1,'OUT')]:
                boundary.setdefault(f,[]).append(f'{j+1:03d} {tag}    f{f:05d}   {f/fps:.3f}s')
    def flush():
        if not pages:return
        i=len(info['edge_sheets'])+1
        f='edges.jpg' if i==1 else f'edges-{i:02d}.jpg'
        rect=(286,165) if w>=h else (143,240)
        info['edge_sheets'].extend(sheet(pages,folder/f,cols=4 if w>=h else 6,size=rect))
        pages.clear()
    info=dict(file=file.name,edge_sheets=[],sha256=digest(file),bytes=file.stat().st_size,codec=v['codec_name'],
              width=w,height=h,fps=fps,duration=duration,audio=None,warnings=issues)
    if a:
        audio_duration=number(a.get('duration')) or number(fmt.get('duration'))
        meters=audio_measure(file)
        info['audio']=dict(codec=a['codec_name'],rate=a['sample_rate'],channels=a['channels'],
                           duration=audio_duration,**meters)
        if audio_duration and abs(audio_duration-duration)>.05:
            issues.append('Audio and video stream durations differ by more than 50 ms.')
        if meters['LUFS'] is None or meters['LUFS'] < -27:
            issues.append('Quiet or silent track. Verify whether intentional.')
        if meters['dBTP'] is not None and meters['dBTP']>-.9:
            issues.append('Peak above -0.9 dBTP. Check limiter and AAC transients.')
    args=DECODER+['-i',str(file),'-map',f"0:{meta['stream']}",'-vf',f'scale={sw}:{sh}:flags=area',
                  '-fps_mode','passthrough','-threads','1','-pix_fmt','rgb24','-f','rawvideo','-']
    def frames():
        total=0
        prev=None
        streak={'black':0,'still':0}
        events=[]
        with tempfile.TemporaryFile(dir=folder) as log,sp.Popen(args,stdout=sp.PIPE,stderr=log) as proc:
            try:
                while buf:=proc.stdout.read(n):
                    ensure(len(buf)==n,'Truncated video')
                    im=np.frombuffer(buf,dtype=np.uint8).reshape(sh,sw,3)
                    if total in boundary:
                        for label in boundary[total]:
                            pages.append((im,label))
                            if len(pages)==frames_per_sheet:flush()
                    if total in grab:
                        yield im,f"{grab[total]:03d}   {total/fps:06.2f}s    f{total:05}"
                    y=cv.cvtColor(im,cv.COLOR_RGB2GRAY)
                    testing={'black':np.mean(y)<4 and y.max()<28,
                             'still':prev is not None and cv.mean(cv.absdiff(y,prev))[0]<.34}
                    for key,active in testing.items():
                        if not active:
                            if streak[key]>=fps*(.42 if key=='black' else 1.8):
                                events.append([key,round((total-streak[key])/fps,3),round(total/fps,3)])
                            streak[key]=0
                        else:
                            streak[key]+=1
                    prev=y
                    total+=1
                if proc.wait(timeout=60):
                    log.seek(0)
                    raise RuntimeError('Decode failed: '+log.read(600).decode('utf8','replace'))
                for key,value in streak.items():
                    if value>=fps*(.42 if key=='black' else 1.8):
                        events.append([key,round((total-value)/fps,3),round(total/fps,3)])
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        ensure(total>0 and (expected is None or total==expected), f'Decoded {total} frames, expected {expected}')
        info.update(decoded=total,review_ranges=events)
    info['sheets']=sheet(frames(),folder/'frames.jpg')
    flush()
    save_json(folder/'qc.json',info)
    return info


def render(file,dest,short_side=None,quality=18,replace=False):
    file=Path(file).resolve(strict=True)
    dest=Path(dest).resolve()
    ensure(dest.suffix.lower()=='.mp4','Use an .mp4 target')
    report=dest.with_name(dest.stem+'.review')
    ensure(replace or (not dest.exists() and not report.exists()),'Target exists. Choose a new name or pass --replace.')
    p,sources,starts,total,warnings=load_project(file)
    originals=[q for q,m in sources.values()]+[full(file.parent,t['file']) for k,t in tracks(p.get('audio'))]
    ensure(dest!=file and dest not in originals and not any(report in q.parents for q in [file]+originals),'Output conflicts with your project inputs')
    if short_side:
        ensure(96<=short_side<=2160,'Use 96–2160 for --short-side')
        k=min(1,short_side/min(p['size']))
        p['size']=[round(k*x/2)*2 for x in p['size']]
    ensure(12<=quality<=32,'CRF range 12–32')
    dest.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.cw-') as tmp:
        tmp=Path(tmp)
        av,score=compose(p,sources,starts,total,file.parent,tmp,warnings)
        candidate=tmp/dest.name
        staging=tmp/'review'
        encode(p,sources,starts,tmp,av,candidate,quality,warnings)
        info=verify(candidate,staging,starts,total,p.get('audio') is not None,p['size'],p['fps'])
        info.update(score=score,edit_sha256=digest(file))
        notes=p.get('notes',{})
        if notes.get('mode')=='reference' or 'matched' in notes:
            anchors=notes.get('matched',[])
            info.update(reference=dict(seconds=notes.get('reference_duration'),
                mapped=len(anchors),still_aligned=sum(e['frame'] in starts[1:] for e in anchors),
                total_boundaries=len(starts)-1))
            if notes.get('basis'):info['reference']['basis']=notes['basis']
        info['warnings']=list(dict.fromkeys(warnings+info['warnings']+p.get('notes',{}).get('warnings',[])))
        if av:
            if 'target_lufs' in score and info['audio']['LUFS'] is not None:
                if abs(info['audio']['LUFS']-score['target_lufs'])>1:
                    info['warnings'].append('Loudness more than 1 LU from target. Review the mix.')
            ensure(abs(info['audio']['duration']-total/p['fps'])<.05,'Rendered audio duration mismatch')
        ledger=[]
        hashes={}
        def credit(name,f,d):
            if f not in hashes: hashes[f]=digest(f)
            item=dict(id=name,source=f.name,sha256=hashes[f],origin=d.get('origin',''),rights=d.get('rights','review'))
            if d.get('note'):item['note']=d['note']
            ledger.append(item)
        for ident,(f,m) in sources.items():
            credit(ident,f,p['assets'][ident])
        for role,t in tracks(p.get('audio')):
            credit(role,full(file.parent,t['file']),t)
        info['crf']=quality
        save_json(staging/'sources.json',ledger)
        save_json(staging/'qc.json',info)
        with (staging/'cuts.csv').open('w',encoding='utf-8-sig',newline='') as fp:
            writer=csv.writer(fp)
            writer.writerow(['shot','frame_in','frame_out_exclusive','start_s','asset','in_s','speed','layout','move','entry','note'])
            for j,(s,start) in enumerate(zip(p['shots'],starts)):
                row=[j+1,start,start+s['frames'],round(start/p['fps'],6),s.get('asset',''),s.get('in',0),
                     s.get('speed',1),s.get('layout','full'),s.get('move','hold'),s.get('entry',{}).get('type','cut'),s.get('note','')]
                writer.writerow([("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for v in row])
        report.mkdir(exist_ok=True)
        for artifact in staging.iterdir():
            artifact.replace(report/artifact.name)
        candidate.replace(dest)
    return info
