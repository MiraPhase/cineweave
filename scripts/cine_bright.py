"""The original 24-second score for the variable two-take product spot."""
import math
import numpy as np
from scipy.io import wavfile
from cine_score import SR,_note,_room,_fx,_noise,_time,TAU,_env

class Score:
    def __init__(self,dur,seed):
        self.bus=np.zeros((round(dur*SR),2),'f')
        self.rng=np.random.default_rng(seed)
        self.dur=dur
    def add(self,t,x,level=1,pan=0):
        i=round(t*SR)
        if i>=len(self.bus):return
        x=x[:len(self.bus)-i]*level
        self.bus[i:i+len(x),0]+=x*math.sqrt((1-pan)*.5)
        self.bus[i:i+len(x),1]+=x*math.sqrt((1+pan)*.5)
    def tone(self,t,v,pitch,dur,level,pan=0):
        self.add(t,_note(self.rng,v,pitch,dur),level,pan)
    def fx(self,t,v,level,pan=0):
        self.add(t,_fx(self.rng,v),level,pan)
    def pad(self,t,chord,dur,level,lo=.3,hi=.65):
        x=_time(dur)
        env=np.interp(x/dur,[0,lo,hi,1],[0,1,.92,0])
        env=np.sin(env*np.pi*.5)**2
        for j,p in enumerate(chord):
            hz=440*2**((p-69)/12)
            p=TAU*hz*x
            for i,drift in enumerate([-.0018,0,.0016]):
                ph=p*(1+drift)+self.rng.uniform(0,6)+np.cos(x*self.rng.uniform(2,3.6))*.11
                v=np.sin(ph)+.23*np.sin(2*ph)+.12*np.sin(3*ph)+.055*np.sin(4*ph)
                self.add(t,v*env,level*.63/(1+.19*j),((-1)**j)*.71*(i-1))
    def sweep(self,t,d,level,lo,hi,peak=.83,pan=0):
        x=_time(d)
        env=np.interp(x/d,[0,peak,1],[0,1,0])**2
        self.add(t,_noise(self.rng,x,lo,hi)*env,level,pan)
    def room(self,mood):
        _room(self.bus,mood,self.rng)
    def save(self,f,scale=1,fade=1.1):
        self.bus[:100]*=np.linspace(0,1,100)[:,None]
        self.bus[-round(fade*SR):]*=np.cos(np.linspace(0,np.pi/2,round(fade*SR)))[:,None]**2
        a=.87*np.tanh(self.bus*scale/.87)
        wavfile.write(f,SR,np.rint(a*32767).astype('int16'))


def bright_score(output,marks):
    s=Score(24,308)
    def ch(f,chord,d=.82,level=.10,v='crystal',gap=1.4):
        for j,p in enumerate(chord):
            s.tone((f+j*gap)/30,v,p,d,level*(.95**j),-.4+.18*j)
    def tap(f,k='click',g=.10,lr=0):
        s.fx(f/30,k,g,lr)
    def glide(f,seconds,lo,hi,gain=.135,lr=0):
        t=_time(seconds)
        z=lo*(hi/lo)**(t/seconds)
        ph=np.cumsum(z*TAU/SR)
        y=(np.sin(ph)+.26*np.sin(2*ph)+.12*np.cos(3*ph))*(np.sin(t*math.pi/seconds)**1.85)
        s.add(f/30,y,gain,lr)
    def key(f,idx):
        lr=(-1)**idx*.28
        tap(f,'click',.139,lr)
        t=_time(.17)
        z=118+idx*8
        y=(_noise(s.rng,t,102,1800)*.4+np.sin(TAU*(z*t-.45*np.exp(-t*104))))*_env(t,.001,.15)*np.exp(-42*t)
        s.add(f/30,y,.213,lr)
    def longtail(f,chord,d,gain):
        s.pad(f/30,chord,d,gain,.33,.66)
    # On the glass. A reflected high chord arrives before the bass resolves.
    s.sweep(.01,1.53,.053,88,490,.68,-.23)
    s.sweep(.06,1.39,.022,700,7400,.65,.42)
    glide(.1,1.78,123,46.25,.18)
    longtail(0,[30,42,49,54,61],3.75,.036)
    for j,k in enumerate([73,80,78]):
        z=_time(.88)
        x=np.sin(TAU*440*2**((k-69)/12)*z)*(np.power(z/.88,3)*_env(z,.091,.15))
        s.add((3+j*3)/30,x,.077,.48*(-1)**j)
    tap(31,'kick',.32)
    ch(31,[66,73,80],2.8,.144)
    s.sweep(1.03,1.33,.038,130,1500,.59,.56)
    s.sweep(1.38,1.02,.073,101,510,.61,-.38)
    glide(42,1.04,64,155,.123)
    ch(54,[30],1.4,.284,'bass')
    # Every cut point of the moving strip has its own gate and pitch.
    for j,f in enumerate([68,72,77,83,91,103,116,124]):
        tap(f,'hat',.078,.3)
        tap(f,'click',.12,-.43+j*.13)
        if j%2:tap(f,'kick',.184)
        ch(f,[[54,66,68,73,78,80,78,73][j]],1.18,.105,'wood')
    longtail(67,[35,47,54,61,66],2.82,.038)
    s.sweep(3.91,.57,.044,151,2160,.54)
    longtail(115,[26,38,54,61,64],2.97,.043)
    for j,f in enumerate([131,137,145,150,155,160]):key(f,j%4)
    for j,f in enumerate([137,155,172]):
        ch(f,[(66,69,73)[j]],1.53,.087,'crystal')
    s.sweep(5.77,.80,.055,106,2230,.95)
    glide(167,1.1,110,338,.056,-.54)
    glide(174,.8,94,390,.069,.44)
    tap(186,'shutter',.198)
    # Re-cut around the nine anchors of the reference. Deep, short gated pulses.
    for j,(f,n,k) in enumerate(zip([198+t for t in marks[:-1]],
               [b-a for a,b in zip(marks,marks[1:])],[30,30,42,33,45,28,40,35,37,30])):
        tap(f,'kick',.348 if n>10 else .235)
        if j in [1,4,6,8]:
            tap(f,'snap',.14,-.24)
        elif j in [0,3,5,7,9]:
            tap(f,'hit',.194)
        ch(f+1.4,[k],min(.84,n/30),.29,'bass')
        ch(f+.3,[k+24,k+31],.73,.124,'pluck',.1)
        t=_time(n/30*.92)
        ph=t*TAU*440*2**((k-57)/12)
        y=(np.sin(ph+.8*np.sin(2*ph))+.37*np.sin(ph*1.005)+.2*np.cos(ph*1.996))+ .27*np.sin(ph*3.996)
        s.add(f/30,y*(_env(t,.06,min(.23,n/45))**2),.11,(-1)**j*.23)
    longtail(191,[30,42,54,61],2.92,.053)
    longtail(243,[28,47,52,56,59,64],1.9,.039)
    s.sweep(6.63,1.65,.037,60,790,.52,.46)
    s.sweep(7.82,1.80,.050,227,1230,.17,-.4)
    s.sweep(8.85,1.12,.032,2200,11240,.57,-.05)
    for j,f in enumerate(np.arange(198,288,4.56)):tap(f,'hat',.040+j*.001,(-1)**j*.37)
    ch(288,[49,54,61,68,73],2.3,.124,'crystal')
    glide(284,.98,86,38,.214)
    # Deck: small relays, then a breath of silence.
    s.sweep(10.32,.97,.057,260,1800,.37,-.22)
    for j,f in enumerate([318,320,322,324,328,332,336]):
        tap(f,'click',.122-j*.004,-.64+j*.205)
        ch(f,[73-j*2+(1 if j==6 else 0)],.31,.046,'wood')
    for j,f in enumerate([339,343,347,351,355,359]):key(f,j%3)
    longtail(315,[35,54,61,66],2.60,.037)
    ch(366,[66,73],1.74,.073,'bell')
    s.sweep(12.4,1.08,.031,262,3224,.67,.1)
    glide(385,.85,220,110,.041)
    # The fast arpeggio turns into a long, resolved chord.
    longtail(391,[30,42,49,56,61],4.32,.068)
    longtail(435,[26,45,54,61,64],4.39,.060)
    longtail(492,[33,49,54,59,61,64],4.17,.064)
    for j,(f,k) in enumerate([(405,66),(444,73),(470,78),(512,76),(542,73)]):
        ch(f,[k-12,k],3.85,.123,'felt',.52)
        ch(f+2,[k+12],2.69,.044,'crystal')
        if j in [0,1,3]:s.tone(f/30,'bass',[30,26,26,33,33][j],2.6,.185)
    s.sweep(13.4,3.06,.027,76,343,.55,-.19)
    s.sweep(15.34,3.37,.021,950,5050,.68,.4)
    s.sweep(16.72,2.43,.034,83,455,.48,-.29)
    # Five marks — five tones. Short descending flutter in the aperture.
    for j in range(21):
        f=570+31*(j/21)**.73
        tap(f,'hat',.032 if j<13 else .052,.52*(-1)**j)
        if j%4==0:tap(f,'click',.063,(-1)**(j//4)*.38)
    s.sweep(18.80,1.68,.050,133,3940,.73)
    glide(582,.86,110,440,.052)
    tap(609,'kick',.27)
    longtail(597,[30,42,54,61,66,68],3.92,.045)
    for j,(f,k) in enumerate([(608,66),(612,73),(617,80),(623,78),(637,73)]):
        ch(f,[k-12],2.03,.144,'felt')
        ch(f,[k],2.82,.141,'crystal')
    ch(637,[30,42,54,61,68],2.58,.112,'felt',.43)
    tap(644,'click',.105)
    s.room('glass')
    # Pull all tails into the gap as the moving waveform becomes a real frame.
    x=np.arange(len(s.bus))/SR
    s.bus*=np.interp(x,[0,6.19,6.26,6.465,6.58,24],[1,1,.031,.031,1,1])[:,None]
    s.save(output,1.18,1.42)
