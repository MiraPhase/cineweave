"""48 kHz sample-aligned tracks and fades. No fallback to reference sound."""
from pathlib import Path
import subprocess as sp
import math
import json
import numpy as np
from scipy.io import wavfile
from scipy.ndimage import maximum_filter1d, uniform_filter1d

from cine_base import DECODER, ensure, full
from cine_project import tracks
from cine_score import render_score

SR=48_000

def gain(db):
    return 10**(db/20)


def samples(file, t, duration, speed=1, stop=None):
    filters=['aresample=48000']
    if stop is not None:
        filters.extend([f'atrim=end={stop-t:.9f}', 'asetpts=PTS-STARTPTS'])
    while speed>2.000001:
        filters.append('atempo=2')
        speed/=2
    while speed<.499999:
        filters.append('atempo=0.5')
        speed*=2
    if abs(speed-1)>.000001:
        filters.append(f'atempo={speed:.9f}')
    args=DECODER+['-ss',str(t),'-i',str(file),'-t',f'{duration:.9f}','-map','0:a:0','-af',','.join(filters),
                  '-ac','2','-ar',str(SR),'-f','f32le','-']
    proc=sp.run(args,capture_output=True,timeout=330)
    ensure(not proc.returncode and proc.stdout, f'No decodable audio at {file.name} +{t:.3f}s: '+proc.stderr.decode('utf8','replace')[-400:])
    return np.frombuffer(proc.stdout,dtype='<f4').reshape(-1,2)


def layer(bus, x, start, db, fi=.008, fo=.035):
    a=round(start*SR)
    n=min(len(x),len(bus)-a)
    if n<=0:
        return
    for i in range(0,n,SR):
        m=min(n-i,SR)
        t=np.arange(i,i+m,dtype=np.float32)
        env=np.full(m,gain(db),np.float32)
        if fi>0 and i<fi*SR:
            env*=np.sin(np.minimum(1,t/(fi*SR))*math.pi/2)**2
        if fo>0 and i+m>n-fo*SR:
            env*=np.sin(np.minimum(1,(n-t-1)/(fo*SR))*math.pi/2)**2
        bus[a+i:a+i+m]+=x[i:i+m]*env[:,None]


def duck(bus, voice, pos, db):
    # 10 ms look-ahead blocks; only voice-active sections duck the bed.
    hop=SR//100
    count=len(voice)//hop
    if not count:
        return
    blocks=voice[:count*hop].reshape(count,-1)
    rms=np.sqrt(np.einsum('ij,ij->i',blocks,blocks)/blocks.shape[1])
    active=rms>max(.001, np.percentile(rms,95)*.085)
    coeff=uniform_filter1d(maximum_filter1d(active.astype('f'),size=32,mode='constant'),size=12,mode='nearest')
    attenuation=1-(1-gain(db))*coeff
    for i in range(0,count,100):
        j=min(i+100,count)
        a,b=round(pos*SR)+i*hop, min(len(bus),round(pos*SR)+j*hop)
        if b>a:
            g=np.interp(np.arange(b-a)/hop,np.arange(j-i+1),attenuation[np.minimum(np.arange(i,j+1),count-1)])
            bus[a:b]*=g[:,None]


def compose(p,sources,starts,total,base,tmp,warnings):
    a=p.get('audio')
    if a is None:
        return None,{}
    fps=p['fps']
    duration=total/fps
    score=tmp/'score.wav'
    info=render_score(score,duration,mood=a.get('mood','foley'),bpm=a.get('bpm'),seed=a.get('seed',p.get('seed',42)),
                      events=a.get('events',[]))
    info.pop('path',None)
    _,arr=wavfile.read(score,mmap=False)
    bus=arr.astype('f')*(gain(a.get('bed_db',0))/32768.)
    del arr
    for j,s in enumerate(p['shots']):
        if 'source_db' in s:
            path,_=sources[s['asset']]
            d=s['frames']/fps
            x=samples(path,s.get('in',0),d,s.get('speed',1),s.get('source_out'))
            layer(bus,x,starts[j]/fps,s['source_db'])
            if len(x)/SR < d-.08:
                warnings.append(f'Shot {j+1}: original audio ends {d-len(x)/SR:.2f}s early')
            del x
    for role,t in sorted(tracks(a),key=lambda q:q[0]=='voice'):
        start=t.get('start',0)
        length=t.get('duration',duration-start)
        file=full(base,t['file'])
        x=samples(file,t.get('in',0),length)
        if len(x)/SR<length-.08 and role=='music':
            warnings.append(f'Music ends {length-len(x)/SR:.2f}s before the requested out point.')
        if role=='voice':
            duck(bus,x,start,a.get('duck_db',-9))
        layer(bus,x,start,t.get('db',0),t.get('fade_in',.008),t.get('fade_out',.26 if role=='music' else .025))
        del x
    bus*=gain(a.get('master_db',0))
    peak=max(abs(float(bus.min())),abs(float(bus.max())))
    ensure(math.isfinite(peak),'Invalid input level')
    if peak<.00003:
        warnings.append('Silent audio track. Use audio=null for intentional mute.')
    if a.get('target_lufs') is not None and peak>=.00003:
        # One static gain for the entire reel. A soft knee is used for isolated peaks.
        raw=tmp/'dry.wav'
        wavfile.write(raw,SR,bus)
        result=sp.run(DECODER+['-i',str(raw),'-af','loudnorm=print_format=json','-v','info','-f','null','-'],
                      capture_output=True,check=True,timeout=360)
        report=result.stderr.decode('utf8','replace')
        measured=float(json.JSONDecoder().raw_decode(report[report.rfind('{'):])[0]['input_i'])
        if math.isfinite(measured):
            level=min(a['target_lufs']-measured,15.)
            info.update(pre_lufs=measured,applied_db=round(level,2),target_lufs=a['target_lufs'])
            if peak*gain(level)>1.48:
                warnings.append('High crest factor. Check transient balance before raising the target level.')
            bus*=gain(level)
            for pos in range(0,len(bus),SR):
                block=bus[pos:pos+SR]
                mask=np.abs(block)>.645
                if np.any(mask):
                    v=block[mask]
                    block[mask]=np.sign(v)*(.645+.165*np.tanh((np.abs(v)-.645)/.165))
            peak=max(abs(float(bus.min())),abs(float(bus.max())))
        else:
            warnings.append('No integrated loudness measurement. Audio may be too short or quiet.')
    scale=min(1,.83/max(peak,1e-9))
    if scale<.53:
        warnings.append('Peak guard attenuated the mix by over 5.5 dB. Rebalance the layers.')
    info['mix_peak_reduction_db']=round(-20*math.log10(scale),3)
    bus*=scale
    target=tmp/'mix.wav'
    wavfile.write(target,SR,bus)
    return target,info
