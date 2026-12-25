"""Estado privado de cada contexto de compatibilidad. Sin importaciones de editores."""
import ctypes as C
import re
import sys
import threading
import numpy as np

U,I,F,P,S=C.c_uint,C.c_int,C.c_float,C.c_void_p,C.c_char_p
VERTEX=b"""#version 120
varying vec3 normal;
varying vec4 base;
void main(){
 gl_Position=ftransform();
 normal=gl_NormalMatrix*gl_Normal;
 base=gl_Color;
 gl_TexCoord[0]=gl_MultiTexCoord0;
}"""
FRAGMENT=b"""#version 120
uniform int mode;
uniform int mapped;
uniform int linearBase;
uniform float gain;
uniform vec3 lamps;
uniform sampler2D diffuse;
varying vec3 normal;
varying vec4 base;
vec3 linear(vec3 c){
 return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(.04045,c));
}
vec3 encode(vec3 c){
 return mix(c*12.92,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));
}
void main(){
 vec4 t=vec4(1.);
 if(mapped!=0) t=texture2D(diffuse,gl_TexCoord[0].st);
 vec3 n=normalize(normal);
 float a=base.a*t.a;
 if(mode==2){ gl_FragColor=vec4(.25,.84,.98,a);return; }
 if(mode==3){ gl_FragColor=vec4(.5+.5*n,a);return; }
 vec3 pigment=linearBase!=0 ? base.rgb : pow(max(base.rgb,vec3(0.)),vec3(2.2));
 vec3 albedo=mode==1 ? vec3(.47,.53,.61) : pigment;
 if(mode==0 && mapped==1) albedo*=linear(t.rgb);
 vec3 l=normalize(vec3(-.62,.88,.74));
 float key=max(0.,dot(n,l));
 float fill=max(0.,dot(n,normalize(vec3(.92,.12,.45))));
 float rim=pow(max(0.,dot(n,normalize(vec3(.55,.65,-.58)))),2.);
 float spec=pow(max(0.,dot(n,normalize(l+vec3(0.,0.,1.)))),38.);
 vec3 energy=albedo*(vec3(.16+.055*n.y)+lamps.x*key*vec3(1.,.96,.91)
      +lamps.y*fill*vec3(.72,.86,1.))+lamps.z*rim*vec3(.65,.85,1.)+.095*spec;
 vec3 c=max(vec3(0.),energy*gain);
 gl_FragColor=vec4(encode(c/(1.+.32*c)),a);
}"""
LIGHTS={"Estudio neutro":(.98,.40,.28),"Estudio suave":(.70,.65,.13),"Contraste técnico":(1.32,.16,.48)}
BACK={"Grafito":(.092,.116,.151),"Pizarra":(.21,.26,.32),"Claro":(.74,.78,.82)}

def drawable(ctx,w,h):
    if sys.platform=="win32" and hasattr(ctx,"hwnd"):
        from ctypes.wintypes import RECT
        rect=RECT()
        if C.windll.user32.GetClientRect(P(ctx.hwnd) if isinstance(ctx.hwnd,int) else ctx.hwnd,C.byref(rect)):
            return max(1,rect.right),max(1,rect.bottom)
    return max(1,int(w)),max(1,int(h))

class Pipeline:
    def __init__(self,lib,fragment=FRAGMENT,adaptive=False):
        self.lib=lib
        self.owner=threading.get_ident()
        self.program=0
        self.target=None
        self.reason=""
        self.glsl=""
        self.draws=0
        for name,args in {
            "Enable":[U],"Disable":[U],"Viewport":[I]*4,"ClearColor":[F]*4,"Clear":[U],
            "MatrixMode":[U],"LoadIdentity":[],"LoadMatrixd":[P],"Lightfv":[U,U,P],
            "LightModelfv":[U,P],"ColorMaterial":[U,U],"Begin":[U],"End":[],
            "Vertex3d":[C.c_double]*3,"Color3f":[F]*3,"Color4f":[F]*4,"DepthMask":[C.c_ubyte],
            "DepthFunc":[U],"PolygonMode":[U,U],"BindTexture":[U,U],"LineWidth":[F],
            "PointSize":[F],"DisableClientState":[U],"ShadeModel":[U]
        }.items():self.bind(name,None,*args)
        self.bind("GetString",S,U)
        self.version=self.GetString(0x1F02).decode(errors="replace")
        self.device=self.GetString(0x1F01).decode(errors="replace")
        try:
            if self.number(self.version)<(2,1):raise ValueError("GL anterior a 2.1")
            self.glsl=(self.GetString(0x8B8C) or b"").decode(errors="replace")
            if self.number(self.glsl)<(1,20):raise ValueError("GLSL anterior a 1.20")
            self.build(fragment)
        except Exception as exc:
            self.reason=str(exc)[:200]
            self.close()
        self.tier="Estándar" if self.program else "Compatible"
        self.target=None
        if adaptive:
            from .target import Target
            self.target=Target(self)

    @staticmethod
    def number(label):
        return tuple(map(int,re.match(r"(\d+)\.(\d+)",label).groups()))

    def bind(self,name,result,*types):
        symbol="gl"+name
        try:
            fn=getattr(self.lib,symbol)
            fn.restype=result
            fn.argtypes=types
        except AttributeError:
            if sys.platform!="win32":raise
            get=self.lib.wglGetProcAddress
            get.restype=P
            get.argtypes=[S]
            ptr=get(symbol.encode())
            if ptr in (None,1,2,3,P(-1).value):raise RuntimeError(symbol)
            fn=C.WINFUNCTYPE(result,*types)(ptr)
        setattr(self,name,fn)

    def build(self,fragment):
        for name,spec in {
            "CreateShader":(U,U),"ShaderSource":(None,U,I,P,P),"CompileShader":(None,U),
            "GetShaderiv":(None,U,U,P),"DeleteShader":(None,U),"GetShaderInfoLog":(None,U,I,P,P),
            "CreateProgram":(U,),"AttachShader":(None,U,U),"LinkProgram":(None,U),
            "GetProgramiv":(None,U,U,P),"UseProgram":(None,U),"DeleteProgram":(None,U),
            "GetUniformLocation":(I,U,S),"Uniform1i":(None,I,I),"Uniform1f":(None,I,F),
            "Uniform3f":(None,I,F,F,F)
        }.items():self.bind(name,*spec)
        self.program=self.CreateProgram()
        if not self.program:raise RuntimeError("No se pudo reservar programa")
        ok=I()
        for kind,src in ((0x8B31,VERTEX),(0x8B30,fragment)):
            handle=self.CreateShader(kind)
            if not handle:raise RuntimeError("No se pudo reservar shader")
            try:
                self.ShaderSource(handle,1,C.byref(S(src)),None)
                self.CompileShader(handle)
                self.GetShaderiv(handle,0x8B81,C.byref(ok))
                if not ok.value:
                    log=C.create_string_buffer(256)
                    self.GetShaderInfoLog(handle,len(log),None,log)
                    raise RuntimeError(log.value.decode(errors="replace"))
                self.AttachShader(self.program,handle)
            finally:self.DeleteShader(handle)
        self.LinkProgram(self.program)
        self.GetProgramiv(self.program,0x8B82,C.byref(ok))
        if not ok.value:raise RuntimeError("Enlace GLSL fallido")
        self.loc={k:self.GetUniformLocation(self.program,k.encode()) for k in ("gain","lamps","mode","mapped","diffuse","linearBase")}

    def check(self):
        if threading.get_ident()!=self.owner:raise RuntimeError("Contexto de otro hilo")

    def close(self):
        self.check()
        if self.target:self.target.close()
        if self.program:
            self.UseProgram(0)
            self.DeleteProgram(self.program)
            self.program=0

    def begin(self,cam,w,h,linear_base=False):
        self.check()
        self.draws+=1
        self.cam=cam
        self.output=w,h
        if self.target:w,h=self.target.bind(w,h,getattr(cam,"scale",1.))
        self.w,self.h=w,h
        self.Viewport(0,0,w,h)
        self.ClearColor(*BACK[cam.background],1)
        self.DepthMask(1)
        self.Clear(0x4100)
        self.Enable(0xB71)
        self.DepthFunc(0x203)
        self.ShadeModel(0x1D01)
        self.Enable(0xBA1)
        v,p=cam.matrices(w,h)
        self.MatrixMode(0x1701)
        self.LoadMatrixd(np.ascontiguousarray(p.T).ctypes.data_as(P))
        self.MatrixMode(0x1700)
        self.LoadIdentity()
        lights=LIGHTS[cam.preset]
        gain=2.**(cam.exposure/2)
        if not self.program:
            self.LightModelfv(0xB53,(F*4)(.22,.23,.25,1))
            for i,(pos,k) in enumerate(zip(((-.62,.88,.74),(.92,.12,.45),(.55,.65,-.58)),lights)):
                self.Enable(0x4000+i)
                self.Lightfv(0x4000+i,0x1203,(F*4)(*pos,0))
                self.Lightfv(0x4000+i,0x1201,(F*4)(*([k*.78*gain]*3),1))
        self.LoadMatrixd(np.ascontiguousarray(v.T).ctypes.data_as(P))
        if cam.grid:
            self.DepthMask(0)
            self.Color3f(*[x+(-.09 if x>.5 else .065) for x in BACK[cam.background]])
            self.Begin(1)
            for a,b in cam.ground():
                self.Vertex3d(*a)
                self.Vertex3d(*b)
            self.End()
            self.DepthMask(1)
        if self.program:
            self.UseProgram(self.program)
            self.Uniform1i(self.loc["linearBase"],int(linear_base))
            self.Uniform1i(self.loc["diffuse"],0)
            self.Uniform1f(self.loc["gain"],gain)
            self.Uniform3f(self.loc["lamps"],*lights)
        else:
            self.Enable(0xB50)
            self.Enable(0xB57)
            self.ColorMaterial(0x408,0x1602)

    def surface(self,textured=False,wire=False,solid=False,alpha_only=False,alpha=1.):
        mode=2 if wire else 1 if solid else {"Sólido":1,"Aristas":2,"Normales":3}.get(self.cam.mode,0)
        self.PolygonMode(0x408,0x1B01 if mode==2 else 0x1B02)
        if self.program:
            self.Uniform1i(self.loc["mapped"],2 if textured and alpha_only else int(bool(textured)))
            self.Uniform1i(self.loc["mode"],mode)
        elif mode==2:
            self.Disable(0xB50)
            self.Color4f(.25,.84,.98,alpha)
        elif mode==1:self.Color4f(.69,.74,.81,alpha)

    def finish(self):
        if self.program:self.UseProgram(0)
        self.PolygonMode(0x408,0x1B02)
        self.BindTexture(0xDE1,0)
        for state in (0xB50,0xB57,0xBE2,0xBC0,0xDE1,0xBA1,0x4000,0x4001,0x4002):self.Disable(state)
        for array in (0x8074,0x8075,0x8076,0x8078):self.DisableClientState(array)
        self.DepthMask(1)
        self.Enable(0xB71)

    def axes(self):
        self.LineWidth(1)
        self.PointSize(1)
        self.Disable(0xB71)
        if self.cam.axes and min(self.w,self.h)>76:
            self.Viewport(8,8,62,62)
            self.MatrixMode(0x1701)
            self.LoadIdentity()
            self.MatrixMode(0x1700)
            self.LoadIdentity()
            _,right,up,_=self.cam.basis()
            self.LineWidth(2)
            self.Begin(1)
            for i,color in enumerate(((1,.32,.27),(.23,.84,.51),(.31,.60,1))):
                self.Color3f(*color)
                self.Vertex3d(0,0,0)
                self.Vertex3d(.84*right[i],.84*up[i],0)
            self.End()
            self.LineWidth(1)
            self.Viewport(0,0,self.w,self.h)
        if self.target and self.target.destination:
            self.target.resolve()
            self.Viewport(0,0,*self.output)
        self.Enable(0xB71)
