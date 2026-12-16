"""Optional GLSL camera, stage-lighting and post for a die-cut playhead."""
from pathlib import Path
import math
import cv2 as cv
import numpy as np
from cine_base import ensure, as_color, numeric
from cine_picture import ease

VS = """#version 330 core
void main(){
    vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
    gl_Position=vec4(p*2.-1.,0.,1.);
}"""

class Lens:
    def __init__(self,size,ss=1):
        try:
            import moderngl as gl
        except ImportError as exc:
            raise ValueError('Only needle needs the optional package moderngl>=5.10 and desktop OpenGL 3.3.') from exc
        w,h=size
        self.dims=(w,h)
        self.ss=ss
        self.ctx=ctx=gl.create_standalone_context(require=330)
        self.fb=ctx.simple_framebuffer((w*ss,h*ss),components=4,dtype='f2')
        self.fb.use()
        self.shader=ctx.program(vertex_shader=VS,fragment_shader=Path(__file__).with_name('needle.frag').read_text(encoding='utf-8-sig'))
        self.quad=ctx.vertex_array(self.shader,[])
        self.shader['sizePx'].value=w*ss,h*ss
    def rgb(self,eye,target,roll=0,field=.23,pulse=1,shine=1,sweep=0,opened=1,room=1,drift=0,
            tint=(1.,.072,.009),slate=(.0018,.0022,.0034),glow=1,dof=0,focus=.5):
        params=locals()
        for k in ('eye','target','roll','field','pulse','shine','sweep','opened','room','drift','tint','slate'):
            self.shader[k].value=params[k]
        self.quad.render(vertices=3)
        w,h=self.dims
        src=np.frombuffer(self.fb.read(components=3,dtype='f4',alignment=1),dtype='f').reshape(h*self.ss,w*self.ss,3)
        if self.ss!=1:src=cv.resize(src,(w,h),interpolation=cv.INTER_AREA)
        pic=cv.flip(src,0)
        if dof>0:
            y,x=np.ogrid[0:h,0:w]
            light=(.28*math.sin(roll)*(x-w*.5)/h+math.cos(roll)*(y/h-focus))
            mask=np.clip((np.abs(light)-.052)*dof,0,1).astype('float32')
            def blur(p,b):
                return cv.GaussianBlur(p,(0,0),max(.1,b*h/1080))
            soft=blur(pic,2.85)
            pic=cv.blendLinear(pic,soft,1.-mask,mask)
            z=np.clip((np.abs(light)-.15)*dof,0,1).astype('float32')
            broad=blur(cv.resize(soft,(max(1,w//3),max(1,h//3))),4.6)
            pic=cv.blendLinear(pic,cv.resize(broad,(w,h)),1.-z,z)
        if glow>0:
            down=cv.resize(pic,(max(1,w//4),max(1,h//4)),interpolation=cv.INTER_AREA)
            bright=np.maximum(down-.37,0)
            bleed=cv.GaussianBlur(bright,(0,0),max(.21,h*.0027))
            wide=cv.resize(bleed,(max(1,w//16),max(1,h//16)),interpolation=cv.INTER_AREA)
            bloom=cv.GaussianBlur(wide,(0,0),max(.3,h*.0043))
            cv.addWeighted(pic,1.,cv.resize(bleed,(w,h)),.13*glow,0.,dst=pic)
            cv.addWeighted(pic,1.,cv.resize(bloom,(w,h)),.092*glow,0.,dst=pic)
        # Filmic shoulder, followed by a display transfer.
        np.maximum(pic,0,out=pic)
        pic=(pic*(2.51*pic+.03))/(pic*(2.43*pic+.59)+.14)
        return np.rint(cv.pow(np.minimum(pic,1),1/2.2)*255).astype('uint8')
    def close(self):
        self.quad.release()
        self.shader.release()
        self.fb.release()
        self.ctx.release()

def camera(t):
    # Move from a moving bevel to the entire playhead, then align to a 2D timeline.
    a=ease((t-.00)/.79)
    b=ease((t-.33)/.64,'cubic')
    c=ease((t-.52)/.48)
    x=-.107+.128*a
    y=.835-.177*a
    aim=np.float32([x*(1.-b),y*(1.-b),.223])
    radius=.59+.45*a+4.14*b
    theta=-1.21+1.21*c+.31*math.sin(math.pi*t)
    beta=-.66*(1.-c)+.17*math.sin(math.pi*t)
    view=radius*np.float32([math.cos(beta)*math.sin(theta),math.sin(beta),math.cos(beta)*math.cos(theta)])
    return dict(eye=tuple(aim+view),target=tuple(aim),field=.267,roll=-.79*(1-b)+.3*math.sin(math.pi*t),
                pulse=.008+ease((t-.12)/.35)*.69,shine=.084+.85*ease((t-.01)/.42),sweep=-1.2+2.44*t,
                drift=-.24+.48*ease(t)+.82*ease((t-.55)/.55),opened=.9*ease((t-.31)/.25),
                room=1-ease((t-.72)/.27),glow=.86,dof=3.5*(1.-b),focus=.58-.24*a)


def needle(p):
    from cine_project import integer
    samples=integer(p.get('samples',1),1,4,'temporal samples')
    ss=integer(p.get('supersample',1),1,2,'resolution scale')
    w,h=p['size']
    ensure(w*h*ss*ss<=9400000,'Reduce supersampling, or reduce render size.')
    n=p['frames']
    style={}
    if 'fg' in p:
        style['tint']=tuple((v/255)**2.2 for v in as_color(p['fg']))
    if 'bg' in p:
        # Approximate the darkest part of the tonemapped stage with an inverse curve.
        def inv(v):
            a=(v/255)**2.2
            q,r,u=2.51-2.43*a,.03-.59*a,-.14*a
            return (math.sqrt(r*r-4*q*u)-r)/(2*q)
        style['slate']=tuple(inv(v) for v in as_color(p['bg']))
    reverse=p.get('reverse',False)
    ensure(isinstance(reverse,bool),'reverse is true or false')
    lens=Lens((w,h),ss)
    try:
        for j in range(n):
            for a in range(samples):
                t=min(1,max(0,(j+.62*((a+.5)/samples-.5))/(n-1)))
                cur=lens.rgb(**{**camera(1-t if reverse else t),**style})
                img=cur if a==0 else cv.addWeighted(img,a/(a+1.),cur,1./(a+1.),0)
            yield img
    finally:
        lens.close()
