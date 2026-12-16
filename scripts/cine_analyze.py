"""Local-only reference measurements. Output times are relative to the first video frame."""
import argparse
import os
import hashlib
import json
import math
import subprocess
import tempfile
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw


def thread_limit(default):
    return 1 if os.getenv("CINEWEAVE_SINGLE_THREAD") == "1" else default


def number(value, fallback=0.):
    try:
        x = float(Fraction(str(value)))
        return x if math.isfinite(x) else fallback
    except (ZeroDivisionError, ValueError):
        return fallback


def probe(src):
    p = subprocess.run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe',
                        '-show_streams', '-show_format', '-of', 'json', str(src)],
                       capture_output=True, check=True, timeout=60)
    obj = json.loads(p.stdout)
    streams = obj['streams']
    video = next((s for s in streams if s['codec_type'] == 'video'
                  and not s.get('disposition', {}).get('attached_pic')), None)
    if not video:
        raise ValueError('No video stream')
    audio = next((s for s in streams if s['codec_type'] == 'audio'), None)
    return video, audio, obj['format']


@contextmanager
def decode(src, args, folder):
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-filter_threads', '1',
           '-protocol_whitelist', 'file,pipe', '-threads', str(thread_limit(2)), '-i', str(src),
           *args, '-threads', '1', 'pipe:1']
    with tempfile.TemporaryFile(dir=folder) as err:
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err) as p:
            try:
                yield p.stdout
                if p.wait(timeout=30):
                    err.seek(0)
                    raise RuntimeError(err.read(1500).decode('utf8', 'replace'))
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()


def rhythm(onsets, weights):
    # Fit a regular grid only with repeated support, allowing a missed pulse.
    if len(onsets) < 5 or onsets[-1] - onsets[0] < 1.9:
        return [], None, 0.
    t = np.asarray(onsets)
    w = np.sqrt(np.minimum(weights, np.median(weights)*4))
    w /= w.sum()
    best = (0., 0., 0.)
    for bpm in np.arange(65., 191., .25):
        period = 60/bpm
        c = np.dot(w, np.exp(2j*np.pi*t/period))
        if abs(c) < .33:
            continue
        phase = np.angle(c)*period/(2*np.pi)
        idx = np.rint((t-phase)/period)
        hits = np.abs(t-(phase+idx*period)) <= min(.065, period*.14)
        coverage = len(np.unique(idx[hits]))/(idx[-1]-idx[0]+1)
        score = float((.55*abs(c)+.45*w[hits].sum()) * np.sqrt(coverage))
        best = max(best, (score, period, phase))
    score, period, phase = best
    if score < .48:
        return [], None, round(score, 3)
    grid = np.arange(round((t[0]-phase)/period), round((t[-1]-phase)/period)+1)
    return [round(float(b), 4) for b in phase+grid*period if b >= 0], round(float(60/period), 2), round(score, 3)


def sound(src, audio, delta, duration, folder):
    info = dict(status='absent', bpm=None, beat_confidence=0., method='spectral_flux_10ms_grid_fit')
    if not audio:
        return [], [], info
    sr, hop, n = 16000, 160, 512
    win = np.hanning(n)
    last = np.zeros(n//2+1)
    tail = np.zeros(n//2, np.float32)
    flux = []
    peak = 0.
    # Align decoded samples to the first displayed video frame.
    af = f'asetpts=PTS-STARTPTS+({delta:.8f})/TB,aresample={sr}:async=1:first_pts=0'
    if delta >= duration:
        info.update(status='outside_window')
        return [], [], info
    with decode(src, ['-map', f"0:{audio['index']}", '-af', af, '-t', str(duration),
                      '-ac', '1', '-ar', str(sr), '-f', 'f32le'], folder) as pipe:
        while raw := pipe.read(sr*4):
            x = np.concatenate([tail, np.frombuffer(raw, '<f4')])
            if len(x) < n:
                break
            peak = max(peak, float(np.max(np.abs(x))))
            frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop]
            spectrum = np.log1p(10*np.abs(np.fft.rfft(frames*win)))
            flux.extend(np.maximum(np.diff(spectrum, axis=0, prepend=last[None]), 0).mean(1))
            last = spectrum[-1].copy()
            tail = x[len(frames)*hop:].copy()
    if peak < .0003 or len(flux) < 3:
        info.update(status='silent_or_too_short')
        return [], [], info
    f = np.asarray(flux)
    floor = max(.025, .06*f.max())
    peaks = []
    for i in np.where(f >= floor)[0]:
        local = f[max(0,i-25):i+26]
        if f[i] < f[max(0,i-4):i+5].max() or f[i] < 2.5*np.median(local)+.008:
            continue
        if peaks and i-peaks[-1] < 9:
            if f[i] > f[peaks[-1]]:
                peaks[-1] = i
        else:
            peaks.append(i)
    onsets = [int(i)/100 for i in peaks]
    beats, bpm, confidence = rhythm(onsets, f[peaks])
    info.update(status='ok' if peaks else 'no_transients', bpm=bpm, beat_confidence=confidence)
    return onsets, [t for t in beats if t < duration], info


def describe(bgr):
    g = cv.cvtColor(bgr, cv.COLOR_BGR2GRAY)
    thumb = cv.resize(bgr, (32, 24), interpolation=cv.INTER_AREA).astype(np.float32)
    histogram = cv.calcHist([bgr], [0,1,2], None, [6]*3, [0,256]*3).ravel()
    histogram /= histogram.sum()
    return g, thumb, histogram


def difference(a, b):
    diff = float(np.abs(a[1]-b[1]).mean()/255)
    hist = .5*float(np.abs(a[2]-b[2]).sum())
    return diff, hist


def track(a, b):
    pts = cv.goodFeaturesToTrack(a, 110, .012, 6)
    if pts is None or len(pts) < 8:
        return None
    dest, ok, err = cv.calcOpticalFlowPyrLK(a, b, pts, None, winSize=(17,17), maxLevel=2)
    valid = ((ok == 1) & (err < 20)).ravel()
    if valid.sum() < 7:
        return None
    matrix, mask = cv.estimateAffinePartial2D(pts[valid], dest[valid], ransacReprojThreshold=1.7)
    if matrix is None or mask.sum() < 7:
        return None
    h,w = a.shape
    center = np.array([w/2, h/2])
    dx,dy = (matrix @ np.r_[center,1.] - center) / [w,h]
    return np.array([dx,dy, np.linalg.norm(matrix[:,0])-1., mask.sum()/len(pts)])


def measure(frame, gray):
    edge = cv.Canny(gray, 60, 130)
    m = cv.moments(edge)
    h,w = gray.shape
    cx,cy = (m['m10']/m['m00']/w, m['m01']/m['m00']/h) if m['m00'] else (.5,.5)
    return [*frame.mean((0,1))[::-1], gray.mean(), gray.std(),
            cv.cvtColor(frame, cv.COLOR_BGR2HSV)[:,:,1].mean(), cx, cy, edge.mean()/255]


def motion_summary(tracks, count):
    if not tracks:
        return {'direction':'unknown', 'scale':'unknown', 'confidence':0.}
    arr = np.array(tracks)
    x,y,z = np.median(arr[:,:3], axis=0)
    speed = np.linalg.norm(arr[:,:2], axis=1)
    direction = 'steady'
    if np.hypot(x,y) > .035:
        direction = ['right','down-right','down','down-left','left','up-left','up','up-right'][
            round(math.atan2(y,x)*4/math.pi)%8]
    elif np.median(speed) > .05:
        direction = 'mixed'
    conf = arr[:,3].sum()/max(1,count)
    return dict(direction=direction if conf>.12 else 'unknown',
                scale=('expanding' if z>.05 else 'contracting' if z<-.05 else 'steady') if conf>.12 else 'unknown',
                dx_per_s=round(float(x),4), dy_per_s=round(float(y),4),
                scale_change_per_s=round(float(z),4), speed=round(float(np.median(speed)),4),
                confidence=round(float(conf),3))


class Shot:
    def __init__(self, t, score):
        self.start, self.score = t, score
        self.values, self.tracks = [], []
        self.anchor = None
        self.steps = 0
        self.preview = None

    def add(self, frame, gray, t):
        if self.anchor is not None:
            elapsed = t-self.time
            if elapsed < .12:
                return
            v = track(self.anchor,gray)
            self.steps += 1
            if v is not None and v[3]>.12:
                v[:3] /= elapsed
                self.tracks.append(v)
        self.anchor, self.time = gray,t
        self.values.append(measure(frame,gray))
        if self.preview is None or self.preview[0]-self.start < .22:
            self.preview = (t,frame)

    def finish(self, end):
        r,g,b,lum,std,sat,x,y,density = np.round(np.mean(self.values,axis=0),4).tolist()
        return dict(start=round(self.start,6),end=round(end,6),
                    duration=round(end-self.start,6),cut_score=round(self.score,3),
                    mean_rgb=[round(v) for v in (r,g,b)], luma=round(lum,2),
                    contrast=round(std,2), saturation=round(sat,2),
                    edge_center=[x,y] if density else None, edge_density=density,
                    motion=motion_summary(self.tracks,self.steps))


def sheet(previews, dst):
    cols = min(4,len(previews))
    canvas = Image.new('RGB',(cols*240, math.ceil(len(previews)/cols)*164),'#161616')
    draw = ImageDraw.Draw(canvas)
    for i,(index,t,buf) in enumerate(previews):
        frame = cv.imdecode(buf,cv.IMREAD_COLOR)
        im = Image.fromarray(frame[:,:,::-1])
        im.thumbnail((236,136))
        x,y = i%cols*240,i//cols*164
        canvas.paste(im,(x+(240-im.width)//2,y+(136-im.height)//2))
        ms = round(t*1000)
        draw.text((x+8,y+140),f'#{index:03d}   {ms//60000:02d}:{ms//1000%60:02d}.{ms%1000:03d}',fill='white')
    canvas.save(dst, quality=90)


def pacing(shots, duration):
    lengths = [s['duration'] for s in shots]
    cuts = np.array([s['start'] for s in shots[1:]])
    parts = []
    for a in np.arange(0,duration,10.):
        b = min(a+10,duration)
        n = int(((cuts >= a) & (cuts < b)).sum())
        parts.append(dict(start=float(a),end=float(b),cuts=n,cuts_per_s=round(n/(b-a),3)))
    return dict(median_shot_s=round(float(np.median(lengths)),3),
                mean_shot_s=round(float(np.mean(lengths)),3), windows=parts)


def analyze(source, outdir, *, max_seconds=300.0, sample_fps=30.0):
    src = Path(source).resolve(strict=True)
    folder = Path(outdir)
    if not src.is_file() or not math.isfinite(max_seconds) or max_seconds<=0 or not 1<=sample_fps<=60:
        raise ValueError('Expected a local file, positive limit and sample_fps between 1 and 60')
    folder.mkdir(parents=True,exist_ok=True)
    if src in [(folder/n).resolve() for n in ('contact.jpg','profile.json')]:
        raise ValueError('Output would overwrite the source')
    video,audio,fmt = probe(src)
    w,h = video['width'], video['height']
    rot = next((number(s['rotation']) for s in video.get('side_data_list',[]) if 'rotation' in s),
               number(video.get('tags',{}).get('rotate')))
    if round(rot/90)%2:
        w,h = h,w
    fps = number(video.get('avg_frame_rate')) or number(video.get('r_frame_rate'))
    nominal = number(video.get('r_frame_rate'))
    rate = min(sample_fps,max(1.,nominal,fps)) if fps or nominal else sample_fps
    start = number(video.get('start_time'),number(fmt.get('start_time')))
    length = number(video.get('duration'))
    limit = min(length,max_seconds) if length > 0 else max_seconds
    k = min(1.,288/max(w,h))
    sw,sh = max(2,round(w*k)), max(2,round(h*k))
    filt = f'setpts=PTS-STARTPTS,fps={rate:.9f}:round=up:eof_action=pass,scale={sw}:{sh}:flags=area'
    args = ['-map', f"0:{video['index']}", '-vf',filt,'-t', str(limit+1/rate),
            '-pix_fmt','bgr24','-f','rawvideo']
    shots, previews = [], []
    stride = 1
    def finish(end):
        nonlocal stride, previews
        shots.append(current.finish(end))
        if (len(shots)-1)%stride == 0:
            t, frame = current.preview
            previews.append((len(shots), t, cv.imencode('.jpg',frame)[1]))
            if len(previews)>32:
                previews = previews[::2]
                stride *= 2
    current = Shot(0.,0.)
    prev = pending = None
    n = 0
    history = []
    original_threads = cv.getNumThreads()
    cv.setNumThreads(1)
    try:
        with decode(src,args,folder) as pipe:
            while data := pipe.read(sw*sh*3):
                if len(data)!=sw*sh*3:
                    raise RuntimeError('Truncated raw frame')
                if n/rate >= limit:
                    continue
                frame = np.frombuffer(data,np.uint8).reshape(sh,sw,3)
                d = describe(frame)
                if pending is not None:
                    candidate,c,when = pending
                    score = 0.
                    if prev is not None:
                        mad,hist = difference(prev,c)
                        back,_ = difference(prev,d)
                        onward,_ = difference(c,d)
                        if mad > .065 and back < .38*mad and onward > .62*mad:
                            # A-B-A impulse. Skip B as both candidate and future anchor.
                            pending = frame,d,n/rate
                            n += 1
                            continue
                        baseline = float(np.median(history)) if history else 0.
                        if (mad>.065 and (hist>.32 or mad>.135)
                            and back>max(.045,.45*mad) and mad>1.65*baseline
                            and mad>1.28*onward and when-current.start >= 1.5/rate):
                            flow = track(prev[0],c[0])
                            if flow is None or flow[3]<.24:
                                score = .65*mad+.35*hist
                        history = (history+[mad])[-6:]
                    if score:
                        finish(when)
                        current = Shot(when,score)
                        history.clear()
                    current.add(candidate,c[0],when)
                    prev = c
                pending = frame,d,n/rate
                n += 1
        if pending is None:
            raise ValueError('No decodable frames')
        current.add(pending[0],pending[1][0],pending[2])
        duration = round(min(limit,n/rate),6)
        finish(duration)
        if previews[-1][0] != len(shots):
            t, frame = current.preview
            previews[:] = previews[:31] + [(len(shots),t,cv.imencode('.jpg',frame)[1])]
        sheet(previews,folder/'contact.jpg')
    finally:
        cv.setNumThreads(original_threads)
    delta = number((audio or {}).get('start_time'),start)-start
    onsets,beats,info = sound(src,audio,delta,duration,folder)
    with open(src, 'rb') as fp:
        source_sha256 = hashlib.file_digest(fp,'sha256').hexdigest()
    result = dict(source_sha256=source_sha256,duration=duration,fps=round(fps,6),width=w,height=h,analysis_fps=round(rate,6),
                  shots=shots,onsets=onsets,beats=beats,audio=info,pace=pacing(shots,duration),
                  contact_sheet='contact.jpg',contact_shots=[i for i,_,_ in previews],
                  notes=['Times from video start on a uniform PTS grid. Cuts are hypotheses, fades and very short shots can be missed.',
                         'Motion describes image features, not a physical camera. Positive x/right, y/down, units frame fractions/s. Scale expansion may suggest push-in. Confidence is tracked inlier support.',
                         'RGB, grayscale luma, contrast (gray SD) and HSV saturation use 0..255. Edge center is normalized, not a subject detector.',
                         'Beat confidence is heuristic. Empty beats mean insufficient regularity. Half and double tempo are possible.'])
    (folder/'profile.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
    return result


def pulse_track(file, duration=180.):
    p=Path(file).resolve(strict=True)
    if not math.isfinite(duration) or not 0 < duration <= 3600:
        raise ValueError('Use 0-3600 seconds of music')
    raw=subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file,pipe',
        '-select_streams','a:0','-show_entries','stream=index','-of','json',str(p)],
        capture_output=True,timeout=40,check=True)
    streams=json.loads(raw.stdout)['streams']
    if not streams:
        raise ValueError(f'No audio track: {p.name}')
    with tempfile.TemporaryDirectory() as out:
        onsets,beats,info=sound(p,streams[0],0,duration,out)
    return dict(onsets=onsets,beats=beats,audio=info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('outdir', type=Path)
    parser.add_argument('--max-seconds',type=float,default=300.)
    parser.add_argument('--sample-fps',type=float,default=30.)
    args = parser.parse_args()
    report = analyze(**vars(args))
    print(json.dumps({'duration':report['duration'],'shots':len(report['shots']),'audio':report['audio']}))
