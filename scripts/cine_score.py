"""Cineweave | deterministic miniature scores and foley. Python 3.11, numpy, scipy."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io.wavfile import write

SR = 48000
RECOMMENDED_BPM = dict(paper=96, glass=108, rush=132, memory=72, foley=None)
DURATION_RANGE = (0.05, 180.0)
BPM_RANGE = (40, 220)
FOLEY = ("click", "page", "whoosh", "hit", "bell", "shutter")
BLOCK = SR * 5
TAU = 2 * np.pi

# Open voicings: bass, two inner voices, two upper voices.
HARMONY = {
    "paper": [(38,54,57,62,64),(35,54,57,61,66),(31,50,59,62,66),(33,52,55,61,64),
              (30,52,57,62,66),(35,50,57,61,66),(28,52,55,59,62),(33,52,57,61,64)],
    "glass": [(30,49,56,61,68),(26,49,54,61,66),(33,52,59,61,64),(28,47,54,59,66),
              (35,50,54,61,66),(26,49,54,57,64),(33,49,56,59,64),(28,47,54,59,64)],
    "rush": [(29,51,56,60,67),(29,51,56,60,65),(25,48,53,56,63),(27,49,55,58,65),
             (29,48,56,63,67),(32,51,55,60,67),(25,48,53,56,65),(27,49,55,58,65)],
    "memory": [(36,52,55,62,67),(31,50,55,59,62),(33,48,55,60,64),(29,48,53,57,64),
               (28,48,55,59,64),(33,52,55,60,67),(29,48,55,57,64),(31,50,55,59,62)]
}


def _time(length):
    return np.arange(max(2, round(length * SR))) / SR


def _env(t, attack, release):
    return np.minimum(t/attack, 1) * np.minimum((t[-1]-t)/release, 1)


def _noise(rng, t, lo, hi):
    band = signal.butter(2, (lo, hi), fs=SR, btype="bandpass", output="sos")
    x = signal.sosfilt(band, rng.standard_normal(len(t)))
    return x / max(0.01, x.std())


def _note(rng, voice, midi, length):
    t = _time(length)
    f = 440 * 2**((midi-69 + rng.normal(0, .013))/12)
    p = TAU*f*t
    exp, sin = np.exp, np.sin
    if voice == "felt":
        # Slight string stiffness and coupled courses, with a short felt-hammer component.
        x = np.zeros_like(t)
        for h, a in enumerate((1, .63, .44, .29, .20, .15, .105, .09, .07, .052, .047, .039, .026, .018), 1):
            q = h*p*(1 + .000065*h*h)
            x += a*(.65*sin(q)+.35*sin(q*1.00165))*exp(-t*(.47+.29*h+f/1300))
        x += .23*_noise(rng,t,340,5600)*exp(-t*59)
        return x*_env(t,.004,.16)
    if voice == "bow":
        x = np.zeros_like(t)
        for spread in (-.004, .0003, .0033):
            q = p*(1+spread)+f*.00058*sin(TAU*rng.uniform(4.6,5.4)*t+rng.uniform(0,6))
            for h, a in enumerate((1,.55,.29,.21,.13,.104,.073,.05,.031,.029),1):
                x += a*sin(h*q + rng.uniform(0,6))
        return .52*x*_env(t,.54,.58)**1.5*(.89-.11*np.cos(4.2*t))
    if voice == "reed":
        q = p + .55*exp(-43*t) + .23*sin(32*t)*np.minimum(t/.4,1)
        x = sin(q) + .12*sin(2*q) + .31*sin(3*q) + .13*sin(5*q) + .044*sin(7*q)
        x += (.029+.083*exp(-40*t))*_noise(rng,t,750,4200)
        return x*_env(t,.046,.119)*(.88+.12*sin(6*t))
    if voice == "bass":
        q = p - .31*exp(-t*38)
        x = sin(q)+.36*sin(2*q)*exp(-t*1.6)+.16*sin(3*q)*exp(-t*3)
        return x*_env(t,.009,.085)*exp(-.67*t)
    # Damped resonators with non-harmonic upper modes.
    modes = {
        "wood": [(1,1,6),(2.04,.22,15),(3.97,.36,19),(9.17,.095,42)],
        "crystal": [(1,1,2.4),(2.01,.29,4),(2.73,.17,6),(4.17,.12,8),(6.43,.07,10)],
        "pluck": [(1,1,5),(2,.58,8),(3,.35,10),(4,.16,13),(6,.095,14),(7,.06,19)],
        "bell": [(1,.77,2),(1.006,.31,2.3),(2.75,.32,3),(5.4,.13,6),(8.9,.07,7)]
    }[voice]
    x = sum(a*sin(r*p)*exp(-d*t) for r,a,d in modes)
    x += .21*exp(-85*t)*_noise(rng,t,800,5900)
    return x*_env(t,.0018,.08)


def _fx(rng, kind):
    if kind == "bell":
        return _note(rng,"bell",79,2.2)
    size = dict(kick=.46,hat=.12,snap=.27,click=.085,page=.49,whoosh=.61,hit=.83,shutter=.34)
    t = _time(size[kind])
    noise = lambda lo,hi: _noise(rng,t,lo,hi)
    e, s = np.exp, np.sin
    if kind in ("kick","hit"):
        x = s(TAU*(51*t - 2.22*e(-t*47)))*e(-t*(10 if kind=="kick" else 5.8))
        x += .25*noise(510,4500)*e(-t*119)
        if kind == "hit":
            x += .38*noise(65,340)*e(-t*5)+.12*noise(500,5300)*e(-t*17)
    elif kind == "hat":
        x = noise(6400,14600)*e(-52*t)
    elif kind == "snap":
        x = .5*s(TAU*194*t)*e(-t*26)+.58*noise(1200,8700)*e(-16*t)
        x += .42*noise(800,6000)*e(-np.abs(t-.016)*117)
    elif kind in ("click","shutter"):
        x = np.zeros_like(t)
        taps = [(0,1),(.011,.37)] if kind=="click" else [(0,1),(.013,.67),(.046,.31),(.135,.92),(.158,.41)]
        for d,a in taps:
            u = np.maximum(0,t-d)
            ring = sum(s(TAU*rng.uniform(.9,1.1)*h*u)*e(-u*82) for h in (420,995,2310))
            x += a*(.27*ring+.68*noise(1200,8730)*e(-u*222))*(t>=d)
        if kind=="shutter":
            x += .2*noise(150,1180)*e(-np.abs(t-.074)*19)
    elif kind == "page":
        folds = sum(rng.uniform(.12,.64)*e(-np.abs(t-rng.uniform(.012,.39))*rng.uniform(86,420)) for _ in range(26))
        x = (.25*noise(360,1780)+.38*noise(1450,10800))*folds
        x += .24*noise(130,640)*e(-np.abs(t-.34)*22)
    else:
        x = .55*noise(95,470)*e(-np.abs(t-.248)*11)+.19*noise(540,6300)*e(-np.abs(t-.198)*15)
    return x*_env(t,.00065,.026)


def _compose(mood, beat, seconds, rng, put):
    beats = seconds / beat
    hold = max(1.5, min(3.0, 1.45/beat))
    close = max(0, 2*math.floor((beats-hold)/2))
    if close == 0 and beats > 2.35:
        close = 1
    chords = HARMONY[mood]
    for bar, base in enumerate(range(0,close,4)):
        c = chords[bar%8]
        space = close-base
        def note(offset, v, pitch, length, gain, pan=0):
            if offset >= space-.18:
                return
            at = max(0,(base+offset)*beat + rng.normal(0,.005))
            length = min(length, space-offset+.14)*beat
            put(at,_note(rng,v,pitch,length),gain*rng.uniform(.9,1.05),pan)
        def drum(offset, name, gain, pan=0):
            if offset < space-.2:
                put((base+offset)*beat,_fx(rng,name),gain,pan)
        if mood == "memory":
            note(0,"felt",c[0],4.3,.25,-.23)
            for j,k in enumerate((1,2,3,2)):
                note((0,.54,1.04,2.55)[j],"felt",c[k],3.3,.19-j*.014,.16*j-.3)
            for off,k in (((.05,4),(1.55,3),(2,4)), ((.05,4),(2,3),(3,2)),
                          ((.52,3),(1,4),(2.54,3)), ((0,4),(2,3)))[bar%4]:
                note(off,"felt",c[k]+12,2.5,.198,.32)
            for j in (1,2,3):
                note(.35,"bow",c[j]-(12 if j==1 else 0),4.2,.054 if bar else .027,(j-2)*.69)
        if mood == "paper":
            for off,k in ((0,0),(2,0)):
                note(off,"bass",c[k]+(12 if off else 0),1.28,.24)
            for j,k in enumerate(((1,2,3,2,4),(2,3,1,4,2))[bar%2]):
                note((0,.57,1.5,2.55,3)[j],"wood",c[k]+12,1,.219 if j%2==0 else .157,(-1)**j*.39)
            for off,k,d in (((1,4,.94),(2,3,1.28)),((0,3,1.38),(1.55,4,.91),(2.55,3,.88)),
                            ((.55,2,.45),(1,3,1),(2,4,1.54)),((0,3,1.58),(2,2,.99)))[bar%4]:
                note(off,"reed",c[k],d,.15,.11)
            for off in (.56,1.57,2.57,3.56):
                drum(off,"hat",.038,-.49)
            for off in (1,3):
                drum(off,"click",.066,.48)
        if mood == "glass":
            note(0,"bass",c[0],3.3,.159)
            for k in (1,2):
                note(.03,"bow",c[k],4.2,.041,(-1)**k*.61)
            for j,k in enumerate(((2,4,3,2),(3,2,4,3),(4,3,2,3),(2,3,4,2))[bar%4]):
                note((0,.75,1.5,3)[j],"crystal",c[k]+12,2.98,.153 if j<3 else .084,(-1)**j*.42)
            for off in (0,2.5):
                drum(off,"kick",.15)
            for off in (1.5,3.25,3.5):
                drum(off,"click",.114,.3)
        if mood == "rush":
            kicks = ((0,1.75,2.5),(0,.75,2.5,3.75),(0,1.5,2.75),(0,.75,2.5))[bar%4]
            for j,off in enumerate(kicks):
                drum(off,"kick",.49)
                note(off+.089,"bass",c[0]+(12 if j==2 else 0),.66,.335)
            for off in (1,3):
                drum(off,"snap",.31)
            for j in range(8):
                drum(j*.5+.031*(j%2),"hat",.056 if j%2==0 else .119,.31)
            for off in ((.5,1.5,3.25),(.5,2,2.75))[bar%2]:
                for k in (1,2,3):
                    note(off,"pluck",c[k],.5,.119,(k-2)*.47)
            for off,k in ((0,4),(.76,3),(2.5,4),(3.5,3)):
                if bar%2==0 or off>=2:
                    note(off,"pluck",c[k]+12,.97,.141,-.18)

    # A single arpeggiated final chord leaves room for decay.
    end = close*beat
    c = chords[0]
    voice = dict(paper="wood",memory="felt",glass="crystal",rush="pluck")[mood]
    if mood in ("glass","rush"):
        put(end,_fx(rng,"hit"),.3)
    put(end,_note(rng,"bass",c[0],1.85),.23)
    for j,k in enumerate((1,2,3,4)):
        pitch = c[k]+(12 if mood in ("glass","paper") or (mood=="memory" and j==3) else 0)
        put(end+.025*j,_note(rng,voice,pitch,2.68),.138,(j-1.5)*.31)
    if mood=="paper":
        put(end+.057,_note(rng,"reed",62,1.05),.125,.1)
    if mood=="memory":
        put(end,_note(rng,"felt",48,3),.19,-.28)
    return end


def _room(bus, mood, rng):
    size = dict(paper=.59, glass=1.04, rush=.31, memory=1.42)[mood]
    t = _time(size)
    for ch in range(2):
        tail = _noise(rng,t,230,5000)*np.exp(-6.8*t/size)*np.minimum(t/.026,1)
        tail *= .215 / np.linalg.norm(tail)
        tail[:750] = 0
        for d,a in ((.021,.142),(.041,-.094),(.066,.07)):
            tail[int(SR*(d+.0067*ch))] += a
        # Reverse block order so each convolution reads only dry samples.
        for start in reversed(range(0,len(bus),BLOCK)):
            y = signal.oaconvolve(bus[start:start+BLOCK,ch],tail.astype("f"))
            count = min(len(y),len(bus)-start)
            bus[start:start+count,ch] += y[:count]


def _bounded(value, interval, name):
    v = float(value)
    if not interval[0] <= v <= interval[1]:
        raise ValueError(f"{name} must be within {interval}")
    return v


def render_score(output, duration, *, mood="paper", bpm=None, events=None, seed=42):
    """Write a WAV file. Event times are seconds from the first frame."""
    if mood not in RECOMMENDED_BPM:
        raise ValueError(f"Unknown mood {mood}")
    seconds = _bounded(duration,DURATION_RANGE,"duration")
    bpm = RECOMMENDED_BPM[mood] if bpm is None else _bounded(bpm,BPM_RANGE,"bpm")
    if mood=="foley":
        bpm = None
    parsed = []
    for event in events or ():
        kind = event["kind"]
        at = float(event["time"])
        if kind not in FOLEY or not 0 <= at < seconds:
            raise ValueError(f"Invalid event {event}")
        parsed.append((at, kind, _bounded(event.get("gain",1),(0,2),"gain"),
                       _bounded(event.get("pan",0),(-1,1),"pan")))
    rng, fx_rng, room_rng = map(np.random.default_rng,np.random.SeedSequence(seed).spawn(3))
    frames = round(seconds*SR)
    bus = np.zeros((frames,2),dtype="f")
    def put(at,x,gain=1,pan=0):
        i = min(frames-1,round(at*SR))
        x = x[:frames-i]*gain
        bus[i:i+len(x),0] += x*math.sqrt((1-pan)*.5)
        bus[i:i+len(x),1] += x*math.sqrt((1+pan)*.5)

    cadence = None
    if bpm:
        cadence = _compose(mood,60/bpm,seconds,rng,put)
        _room(bus,mood,room_rng)
        rms = np.sqrt(np.einsum("ij,ij->",bus,bus,dtype=np.float64)/(frames*2))
        bus *= min(2.2,dict(rush=.152,paper=.126,glass=.129,memory=.136)[mood]/max(rms,1e-8))
    levels = dict(click=.29,page=.29,hit=.52,whoosh=.39,bell=.28,shutter=.32)
    for at,kind,gain,pan in parsed:
        put(at,_fx(fx_rng,kind),levels[kind]*gain,pan)
    fade = min(frames//3,round(SR*(.013 if not bpm else .35)))
    bus[-fade:] *= np.cos(np.linspace(0,np.pi/2,fade))[:,None]**2
    for start in range(0,frames,BLOCK):
        b = bus[start:start+BLOCK]
        b[:] = .842*np.tanh(b/.842)
    pcm = np.empty(bus.shape,dtype="<i2")
    for start in range(0,frames,BLOCK):
        pcm[start:start+BLOCK] = np.rint(bus[start:start+BLOCK]*32767)
    output = Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    write(output, SR, pcm)
    db = lambda a: round(20*math.log10(a/32768),3) if a>0 else None
    return dict(path=str(output),duration=frames/SR,frames=frames,sample_rate=SR,channels=2,
                mood=mood,bpm=bpm,events=len(parsed),seed=int(seed),cadence_sec=cadence,
                peak_dbfs=db(max(int(pcm.max()),-int(pcm.min()))),
                rms_dbfs=db(math.sqrt(np.einsum("ij,ij->",pcm,pcm,dtype=np.float64)/(frames*2))))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output")
    cli.add_argument("duration",type=float)
    cli.add_argument("--mood",choices=RECOMMENDED_BPM,default="paper")
    cli.add_argument("--bpm",type=float)
    cli.add_argument("--seed",type=int,default=42)
    cli.add_argument("--events",type=Path,help="JSON file containing an event list")
    args = vars(cli.parse_args())
    if args["events"]:
        args["events"] = json.loads(args["events"].read_text(encoding="utf-8-sig"))
    print(json.dumps(render_score(**args),ensure_ascii=True))
