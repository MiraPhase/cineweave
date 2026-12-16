#version 330 core
// A die-cut glass playhead above an etched transport. Film plane is XY.
// World units in projection. The second trace inside the silica handles
// internal reflection before applying wavelength-dependent extinction.
uniform vec2 sizePx;

uniform float pulse;
uniform vec3 eye;
uniform vec3 target;
uniform vec3 tint;
uniform vec3 slate;
uniform float roll;
uniform float field;
uniform float shine;
uniform float sweep;
uniform float opened;
uniform float drift;
uniform float room;
out vec4 outColor;
float sat(float x){return clamp(x,0.,1.);}
float sq(float a){return a*a;}
float bell(float a){return exp(-a*a);}
float noise(vec2 p){
    vec3 q=fract(p.xyx*.1031);
    q+=dot(q,q.yzx+33.33);
    return fract((q.x+q.y)*q.z);
}
float bevel(vec2 p,float r){
    return min(max(p.x,p.y),0.)+length(max(p,0.))-r;
}
float marker(vec3 p){
    p.x=abs(p.x);
    p.z-=.215;
    float a=bevel(vec2(p.x-.103,p.y-.896),.031);
    a=bevel(vec2(a,dot(vec2(p.x,.534-p.y),vec2(.7071)))+.021,.021);
    return bevel(vec2(a,abs(p.z)-.049),.024);
}
float stem(vec3 p) {
    float b=max(abs(p.x)-.006,abs(p.y+.175)-.723);
    return bevel(vec2(b,abs(p.z-.216)-.026),.005);
}
float mapD(vec3 p){
    return min(marker(p),stem(p));
}
vec3 normal(vec3 p){
    vec2 o=vec2(.0004,0.);
    return normalize(vec3(mapD(p+o.xyy)-mapD(p-o.xyy),mapD(p+o.yxy)-mapD(p-o.yxy),
                          mapD(p+o.yyx)-mapD(p-o.yyx))+vec3(1e-8));
}
vec3 env(vec3 r){
    // Aluminium reflectors with frosted diffusers, warm backing and cold rim.
    vec3 q=normalize(vec3(r.xy,r.z+0.07));
    float a=sweep;
    float l=q.x+.26*q.y+.09*q.z;
    vec3 c=vec3(.004,.007,.013);
    c+=vec3(.48,.54,.69)*bell((l-.50-.16*a)*3.65)*(.58+.32*q.y);
    c+=vec3(3.8,4.2,4.9)*bell((l-.36-.42*a)*36.)*(.65+.35*q.y);
    c+=vec3(1.4,1.55,1.8)*bell((l-.44-.42*a)*89.);
    c+=vec3(.9,.77,.67)*bell((l+.61+a*.12)*9.);
    c+=vec3(3.3,3.3,3.3)*bell((q.y-.52+q.x*.30-a*.45)*43.);
    c+=vec3(.9,1.,1.2)*bell((q.y+.87-.27*a)*12.);
    c+=vec3(1.,.1,.02)*2.4*bell((q.y+.01-a*.34)*5.)*sat(-r.z);
    c+=vec3(7.,6.,5.)*bell((q.y-.04-a*.64)*19.)*bell((l+.43)*6.);
    return c*shine;
}
float lane(float x,float units,float dy,float thickness,float aa){
    float d=abs(fract(x/units+.5)-.5)*units;
    return (1.-smoothstep(max(0.,thickness-aa),thickness+aa,d))*sat(thickness/aa)*dy;
}
vec3 floorLight(vec3 pos,vec3 dir){
    if(dir.z>-.0005)return env(dir)*.24;
    float z=-pos.z/dir.z;
    vec2 p=pos.xy+dir.xy*z;
    float a=sweep*.18;
    float d=length(p-vec2(-.72+a,.53));
    float b=dot(p,vec2(.28,1.));
    float k=abs(dir.z);
    float sc=1.2*field*length(vec3(p,0.)-eye)/sizePx.y;
    float dis=length(vec3(target.xy-p,target.z));
    float blur=.00034+min(.12,dis*dis*.016)*room;
    float aa=blur+sc;
    float x=p.x+drift;
    float u=p.y-.447;
    float t=lane(x,.056,1.-smoothstep(.024-aa,.024+aa,abs(u)),.0012,aa)*.36
           +lane(x,.28,1.-smoothstep(.043-aa,.043+aa,abs(u-.019)),.0019,aa)*.73
           +lane(x,1.12,1.-smoothstep(.086-aa,.086+aa,abs(u-.060)),.0028,aa);
    float sub=lane(x,.056,1.-smoothstep(.04-aa,.04+aa,abs(p.y+.692)),.001,aa)*.31;
    t+=sub+(.22+sub)*(1.-smoothstep(.0005,.002+aa,abs(u+.06)))*sat(.002/aa);
    float width=.055+.10*abs(p.y-.5);
    float r=abs(p.x);
    float h=(.4+.6*bell((p.y-.66)*3.))*bell(r/.145);
    float fade=bell(length(p)*.71);
    vec3 c=slate;
    float brush=(noise(vec2(floor(p.y*5400.),floor(p.x*42.)))-.5);
    float g=room*shine;
    vec3 steel=vec3(.076,.107,.162)*(.05+2.1*bell(d*1.38)+.43*bell((b+.61+a)*9.))*fade;
    steel+=vec3(.009,.012,.019)*bell(1.6*p.y);
    steel*=1.+brush*.10;
    c+=steel*g*.34;
    c+=vec3(.40,.49,.65)*t*(.13+.81*bell(1.8*(p.x-a)))*opened;
    float narrow=bell((p.y-.68)/.26);
    vec3 spill=tint*(h*.45+1.4*narrow*bell((r-.125)/.083)+.064*bell(r/.9)*narrow);
    spill+=tint*(.9*bell(r/.030)+.26*bell(r/width))*smoothstep(-.98,-.87,p.y)*(1.-smoothstep(.51,.62,p.y));
    c+=spill*pulse*room*shine*.46;
    return c;
}
float march(vec3 p,vec3 d,float signD,float bound){
    float t=0.;
    for(int i=0;i<75;i++){
        float x=signD*mapD(p+d*t);
        if(x<.000055) return t;
        t+=x;
        if(t>bound)break;
    }
    return 30.;
}
float fresnel(vec3 d,vec3 n){
    float x=1.-sat(dot(-d,n));
    return .055+.945*x*x*x*x*x;
}
vec3 trace(vec3 ro,vec3 rd){
    float t0=max(0.,(.296-ro.z)/rd.z);
    vec3 start=ro+rd*t0;
    float t=march(start,rd,1.,.22/abs(rd.z));
    if(t>22.)return floorLight(ro,rd);
    vec3 p=start+t*rd;
    vec3 n=normal(p);
    float focus=fresnel(rd,n);
    vec3 reflection=env(reflect(rd,n))*.87;
    float tip=step(stem(p),marker(p));
    float energy=shine*(.70+.30*bell(4.*(p.x-.2*sweep)));
    float key=bell((p.x+p.y*.285-sweep*.52-.14)*18.);
    float hot=bell((p.y-.67+.086*sweep)*43.);
    vec3 color=tint;
    vec3 absorption=mix(vec3(.54),vec3(34.),pow(max(vec3(0.),1.-color),vec3(5.4)));
    vec3 light=reflection*focus;
    vec3 throughput=vec3(1.-focus);
    vec3 q=p;
    vec3 ray=refract(rd,n,1./1.493);
    for(int bounce=0;bounce<4;bounce++){
        q+=ray*.00035;
        float travel=march(q,ray,-1.,1.8);
        if(travel>22.)break;
        q+=travel*ray;
        vec3 nn=-normal(q);
        float fr=fresnel(ray,nn);
        vec3 path=refract(ray,nn,1.493);
        float t=travel+.008;
        vec3 pass=exp(-absorption*t);
        vec3 internal=tint*(.66+key*.32)*shine*pulse
                      +tint*(1.-abs(dot(nn,ray)))*(.85+hot*.84)*shine;
        light+=throughput*(1.-pass)*internal;
        throughput*=pass;
        if(dot(path,path)>.3){
            vec3 transmitted=floorLight(q,path);
            transmitted=transmitted*.57 + color*(.17+.09*hot)*energy;
            light+=throughput*transmitted*(1.-fr);
            throughput*=fr;
        }
        ray=reflect(ray,nn);
        if(throughput.r+throughput.g+throughput.b<.022)break;
    }
    light+=throughput*tint*(.85+.7*pulse)*shine;
    float edge=1.-abs(n.z);
    light+=color*(1.34*edge+.14+.43*key+1.25*tip)*pulse*energy;
    light+=(tint*.70+vec3(.3))*bell((p.x+.004)*595.)*tip*pulse*shine*1.7;
    light+=(vec3(1.,.83,.70)*edge*key*5.8+vec3(.025,.023,.018))*shine;
    // A pulse, sandblasted into the front facet.
    if(p.z>.286 && p.y>.592){
        vec2 v=p.xy-vec2(0,.763);
        v.x-=v.y*.235;
        float f=floor(v.x/.032+.5);
        float h=(f==0.)?.054:abs(f)==1.?.045:.021;
        if(f==-1.)h=.065;
        if(f==0.)h=.038;
        if(f==1.)h=.055;
        v.y+=.003*f;
        float bar=length(vec2(v.x-f*.032,max(0.,abs(v.y)-h)))-.0079;
        float ax=clamp(.94*field*length(p-eye)/sizePx.y,.00009,.006);
        float pulseShape=(1.-smoothstep(-ax,ax,bar))*step(abs(f),2.5);
        light*=1.+.038*(noise(floor(p.xy*2187.))-.5);
        vec3 glint=vec3(1.,.88,.73)*(shine*.52+1.3*key+.31*hot);
        light=mix(light,glint+.31*light,.81*pulseShape);
        light+=vec3(.91,.71,.58)*bell((abs(v.x-.113)-.009)/.001)*key*.55;
    }
    light+=vec3(.57,.55,.51)*bell((abs(p.x)-.133)/.0019)*step(.745,n.z)*smoothstep(.687,.735,p.y)*shine;
    // Keep colour on the lit face, even when the swept softbox crosses it.
    float hotFace=smoothstep(.85,1.,abs(n.x))*(1.-tip);
    light=mix(light,light*min(1.,2.22/max(.01,light.r))*(.48+.59*tint),hotFace*.87);
    return light;
}
void main(){
    vec2 pix=(2.*gl_FragCoord.xy-sizePx)/sizePx.y;
    vec3 dir=normalize(target-eye);
    vec3 side=normalize(cross(dir,vec3(0.,1.,0.)));
    vec3 lift=normalize(cross(side,dir));
    mat2 rot=mat2(cos(roll),sin(roll),-sin(roll),cos(roll));
    pix=rot*pix;
    vec3 rd=normalize(dir+field*(pix.x*side+pix.y*lift));
    vec3 c=rd.z<-.0002?trace(eye,rd):env(rd)*.05;
    outColor=vec4(c,1.);
}
