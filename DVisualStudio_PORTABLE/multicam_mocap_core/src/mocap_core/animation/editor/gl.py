"""OpenGL de compatibilidad: WGL nativo (Windows) o EGL pbuffer (Linux).
Sin DLL redistribuidas, sin PyOpenGL, sin PNG ni procesos por cuadro.
"""
from __future__ import annotations

import ctypes as C
import ctypes.util
import math
import sys
import threading

import numpy as np


class GLError(RuntimeError):
    pass


P=C.c_void_p; I=C.c_int; U=C.c_uint; F=C.c_float; D=C.c_double


def fn(lib,name,restype,args):
    f=getattr(lib,name)
    f.restype=restype;f.argtypes=args
    return f


class EGL:
    direct=False
    def __init__(self):
        name=ctypes.util.find_library("EGL")
        if not name:raise GLError("libEGL no disponible")
        self.egl=C.CDLL(name);e=self.egl
        self.display=self.context=self.surface=None;self.size=(0,0)
        init=fn(e,"eglInitialize",U,[P,C.POINTER(I),C.POINTER(I)])
        get_platform=getattr(e,"eglGetPlatformDisplay",None)
        display=None
        if get_platform:
            get_platform.restype=P;get_platform.argtypes=[U,P,P]
            # Mesa surfaceless, no servidor gráfico requerido.
            display=get_platform(0x31DD,None,None)
        if not display:display=fn(e,"eglGetDisplay",P,[P])(None)
        if not display or not init(display,None,None):raise GLError("EGL no inicializa un display OpenGL")
        self.display=display
        try:
            if not fn(e,"eglBindAPI",U,[U])(0x30A2):raise GLError("EGL no admite OpenGL de escritorio")
            choose=fn(e,"eglChooseConfig",U,[P,C.POINTER(I),C.POINTER(P),I,C.POINTER(I)])
            attrs=(I*17)(0x3033,1,0x3040,8,0x3024,8,0x3023,8,0x3022,8,0x3025,24,0x3021,0,0x3038,0x3038,0x3038)
            config=P();count=I()
            if not choose(display,attrs,C.byref(config),1,C.byref(count)) or count.value<1:raise GLError("No hay configuración EGL con profundidad")
            self.config=config
            ctx=fn(e,"eglCreateContext",P,[P,P,P,C.POINTER(I)])(display,config,None,(I*1)(0x3038))
            if not ctx:raise GLError("No se pudo crear contexto EGL")
            self.context=ctx
            self.bind(16,16)
            self.lib=C.CDLL(ctypes.util.find_library("GL") or "libGL.so.1")
        except Exception:
            self.close();raise

    def bind(self,w,h):
        e=self.egl; w=int(w);h=int(h)
        make=fn(e,"eglMakeCurrent",U,[P,P,P,P])
        if (w,h)!=self.size or not self.surface:
            make(self.display,None,None,None)
            if self.surface:fn(e,"eglDestroySurface",U,[P,P])(self.display,self.surface);self.surface=None
            attrs=(I*5)(0x3057,w,0x3056,h,0x3038)
            self.surface=fn(e,"eglCreatePbufferSurface",P,[P,P,C.POINTER(I)])(self.display,self.config,attrs)
            if not self.surface:raise GLError("No se pudo reservar superficie EGL")
            self.size=(w,h)
        if not make(self.display,self.surface,self.surface,self.context):raise GLError("No se pudo activar contexto EGL")

    def present(self):pass

    def close(self):
        if not getattr(self,"display",None):return
        e=self.egl;d=self.display
        fn(e,"eglMakeCurrent",U,[P,P,P,P])(d,None,None,None)
        if self.surface:fn(e,"eglDestroySurface",U,[P,P])(d,self.surface)
        if self.context:fn(e,"eglDestroyContext",U,[P,P])(d,self.context)
        fn(e,"eglTerminate",U,[P])(d)
        self.display=self.context=self.surface=None


class WGL:
    direct=True
    def __init__(self,hwnd):
        from ctypes import wintypes as W
        if not hwnd:raise GLError("Se requiere una ventana Tk visible")
        self.hwnd=P(hwnd);self.dc=None;self.context=None
        self.user=C.WinDLL("user32",use_last_error=True)
        self.gdi=C.WinDLL("gdi32",use_last_error=True)
        self.lib=C.WinDLL("opengl32",use_last_error=True)
        class PFD(C.Structure):
            _fields_=[("nSize",W.WORD),("nVersion",W.WORD),("dwFlags",W.DWORD),
              ("iPixelType",C.c_ubyte),("cColorBits",C.c_ubyte),("cRedBits",C.c_ubyte),("cRedShift",C.c_ubyte),
              ("cGreenBits",C.c_ubyte),("cGreenShift",C.c_ubyte),("cBlueBits",C.c_ubyte),("cBlueShift",C.c_ubyte),
              ("cAlphaBits",C.c_ubyte),("cAlphaShift",C.c_ubyte),("cAccumBits",C.c_ubyte),("cAccumRedBits",C.c_ubyte),
              ("cAccumGreenBits",C.c_ubyte),("cAccumBlueBits",C.c_ubyte),("cAccumAlphaBits",C.c_ubyte),("cDepthBits",C.c_ubyte),
              ("cStencilBits",C.c_ubyte),("cAuxBuffers",C.c_ubyte),("iLayerType",C.c_ubyte),("bReserved",C.c_ubyte),
              ("dwLayerMask",W.DWORD),("dwVisibleMask",W.DWORD),("dwDamageMask",W.DWORD)]
        self.dc=fn(self.user,"GetDC",P,[P])(self.hwnd)
        if not self.dc:raise GLError("GetDC falló")
        try:
            pfd=PFD();pfd.nSize=C.sizeof(PFD);pfd.nVersion=1
            pfd.dwFlags=0x4|0x20|0x1  # draw window, support GL, double buffer
            pfd.iPixelType=0;pfd.cColorBits=24;pfd.cDepthBits=24;pfd.iLayerType=0
            current=fn(self.gdi,"GetPixelFormat",I,[P])(self.dc)
            if not current:
                current=fn(self.gdi,"ChoosePixelFormat",I,[P,C.POINTER(PFD)])(self.dc,C.byref(pfd))
                if not current or not fn(self.gdi,"SetPixelFormat",I,[P,I,C.POINTER(PFD)])(self.dc,current,C.byref(pfd)):
                    raise GLError("No se pudo configurar el formato WGL")
            actual=PFD()
            if not fn(self.gdi,"DescribePixelFormat",I,[P,I,U,C.POINTER(PFD)])(self.dc,current,C.sizeof(PFD),C.byref(actual)) or actual.dwFlags&0x25!=0x25 or actual.cDepthBits<16:
                raise GLError("Formato WGL sin profundidad/doble buffer")
            self.context=fn(self.lib,"wglCreateContext",P,[P])(self.dc)
            if not self.context:raise GLError("wglCreateContext falló")
            self.bind(1,1)
        except Exception:
            self.close();raise

    def bind(self,w,h):
        if not fn(self.lib,"wglMakeCurrent",I,[P,P])(self.dc,self.context):raise GLError("No se pudo activar WGL")

    def present(self):
        if not fn(self.gdi,"SwapBuffers",I,[P])(self.dc):raise GLError("SwapBuffers falló")

    def close(self):
        if self.context:
            fn(self.lib,"wglMakeCurrent",I,[P,P])(None,None)
            fn(self.lib,"wglDeleteContext",I,[P])(self.context);self.context=None
        if self.dc:
            fn(self.user,"ReleaseDC",I,[P,P])(self.hwnd,self.dc);self.dc=None


def unit(v):
    return v/max(float(np.linalg.norm(v)),1e-9)


from pathlib import Path
_suite = Path(__file__).resolve().parents[5]
if (_suite/"visual_core").is_dir() and str(_suite) not in sys.path:
    sys.path.insert(0,str(_suite))
from visual_core.buffers import Buffers
from visual_core.camera import Camera
from visual_core.rendering import Pipeline,drawable

def ray_mesh(origin,direction,vertices,triangles):
    """Möller–Trumbore vectorizado, triángulos reales; retorna intersección más cercana."""
    best=None
    for start in range(0,len(triangles),24000):
        v=vertices[triangles[start:start+24000]]
        a=v[:,1]-v[:,0]; b=v[:,2]-v[:,0]
        p=np.cross(np.broadcast_to(direction,a.shape),b);det=np.sum(a*p,axis=1)
        good=abs(det)>1e-10*np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1); inv=np.divide(1,det,out=np.zeros_like(det),where=good)
        tvec=origin-v[:,0];u=np.sum(tvec*p,axis=1)*inv
        q=np.cross(tvec,a);vv=(q@direction)*inv;dist=np.sum(b*q,axis=1)*inv
        valid=good&(u>=0)&(vv>=0)&(u+vv<=1)&(dist>0)
        if valid.any():
            d=float(dist[valid].min())
            if best is None or d<best:best=d
    return best


class Renderer:
    """Una instancia y un hilo propietario. Compatibilidad GL 1.1 con arrays cliente."""
    def __init__(self,hwnd=None):
        self.owner=threading.get_ident()
        self.ctx=WGL(hwnd) if sys.platform=="win32" else EGL() if sys.platform.startswith("linux") else None
        if self.ctx is None:raise GLError("Backend OpenGL no disponible en esta plataforma")
        lib=self.ctx.lib;self.g={}
        specs={
          "glGetString":(C.c_char_p,[U]),"glGetError":(U,[]),"glViewport":(None,[I,I,I,I]),
          "glClearColor":(None,[F,F,F,F]),"glClear":(None,[U]),"glEnable":(None,[U]),"glDisable":(None,[U]),
          "glMatrixMode":(None,[U]),"glLoadIdentity":(None,[]),"glLoadMatrixd":(None,[P]),"glLightfv":(None,[U,U,P]),
          "glColorMaterial":(None,[U,U]),"glShadeModel":(None,[U]),"glDepthFunc":(None,[U]),
          "glEnableClientState":(None,[U]),"glDisableClientState":(None,[U]),"glVertexPointer":(None,[I,U,I,P]),
          "glNormalPointer":(None,[U,I,P]),"glColorPointer":(None,[I,U,I,P]),"glDrawElements":(None,[U,I,U,P]),
          "glDrawArrays":(None,[U,I,I]),"glColor3f":(None,[F,F,F]),"glLineWidth":(None,[F]),"glPointSize":(None,[F]),
          "glPixelStorei":(None,[U,I]),"glReadPixels":(None,[I,I,I,I,U,U,P]),"glFlush":(None,[])}
        try:
            for name,(ret,args) in specs.items():self.g[name]=fn(lib,name,ret,args)
            self.version=self.string(0x1F02);self.vendor=self.string(0x1F00);self.device=self.string(0x1F01)
            self.pipeline=Pipeline(lib,adaptive=True)
            self.buffers=Buffers(self.pipeline)
            self.checked={}
            if not self.version:raise GLError("No se obtuvo versión OpenGL")
        except Exception:
            self.ctx.close();raise

    def check_thread(self):
        if threading.get_ident()!=self.owner:raise GLError("Contexto GL usado desde un hilo ajeno")

    def string(self,key):
        v=self.g["glGetString"](key);return v.decode("utf-8","replace") if v else ""

    def close(self):
        self.check_thread()
        if self.ctx:
            try:
                self.ctx.bind(*getattr(self.ctx,"size",(1,1)))
                self.buffers.retain(set())
                self.pipeline.close()
                self.checked.clear()
            finally:
                self.ctx.close();self.ctx=None

    @staticmethod
    def ptr(a):return P(a.ctypes.data)

    def _line(self,points,color,mode,width=1):
        if not len(points):return
        g=self.g;a=np.ascontiguousarray(points,np.float32).reshape(-1,3)
        g["glColor3f"](*color);g["glLineWidth"](width);g["glPointSize"](width)
        g["glVertexPointer"](3,0x1406,0,self.ptr(a));g["glDrawArrays"](mode,0,len(a))

    def _mesh(self,mesh,slot=0):
        g=self.g;v=np.ascontiguousarray(mesh.vertices,np.float32);n=np.ascontiguousarray(mesh.normals,np.float32)
        c=np.ascontiguousarray(mesh.colors,np.float32);tri=np.ascontiguousarray(mesh.triangles,np.uint32)
        if self.checked.get(id(mesh)) is not mesh:
            if v.ndim!=2 or v.shape[1]!=3 or v.shape!=n.shape or v.shape!=c.shape or tri.size%3 or (tri.size and tri.max()>=len(v)):
                raise ValueError("Geometría fuera de rango")
            if not all(np.isfinite(a).all() for a in (v,n,c)):raise ValueError("Malla no finita")
            self.checked[id(mesh)]=mesh
        pointer=self.buffers.pointer
        g["glVertexPointer"](3,0x1406,0,pointer((slot,0),v,dynamic=True))
        g["glNormalPointer"](0x1406,0,pointer((slot,1),n,dynamic=True))
        g["glColorPointer"](3,0x1406,0,pointer((slot,2),c))
        g["glDrawElements"](4,int(tri.size),0x1405,pointer((slot,3),tri,element=True))

    def draw(self,scene,index,camera,w,h,*,bones=True,selected=None,read=False):
        self.check_thread();g=self.g
        w=max(1,int(w));h=max(1,int(h));self.ctx.bind(w,h)
        if self.ctx.direct:w,h=drawable(self.ctx,w,h)
        pipe=self.pipeline
        pipe.begin(camera,w,h)
        try:
            pipe.surface()
            for state in (0x8074,0x8075):g["glEnableClientState"](state)
            if pipe.program or camera.mode=="Material":g["glEnableClientState"](0x8076)
            geometry=scene.geometry(index)
            self.buffers.retain({(k,t) for k in range(len(geometry)) for t in range(4)})
            for k,(_,mesh) in enumerate(geometry):self._mesh(mesh,k)
            self.checked={id(m):m for _,m in geometry}
        finally:
            self.buffers.reset()
            pipe.finish()
        g["glEnableClientState"](0x8074)
        if camera.xray:g["glDisable"](0x0B71)
        points=scene.joint_positions(index)
        from ...reconstruction.skeleton import NAMES,PARENTS,INDEX
        if len(points)==len(NAMES):
            if bones or scene.rig_mesh is None:
                lines=[points[k] for j,p in enumerate(PARENTS) if p>=0 for k in (p,j)]
                self._line(lines,(.25,.75,.94),1,1.6);self._line(points,(.73,.89,1),0,3.5)
            if selected in INDEX:self._line([points[INDEX[selected]]],(1,.74,.26),0,9)
        for name,p in scene.prop_markers(index).items():
            size=.045;cross=[]
            for axis in np.eye(3)*size:cross.extend([p-axis,p+axis])
            self._line(cross,(.35,.92,.68),1,2)
        for eff,p in scene.anchors(index):
            self._line([p],(1,.56,.24),0,8)
            if eff in INDEX and len(points)==len(NAMES):self._line([points[INDEX[eff]],p],(1,.56,.24),1,1.8)
        g["glDisableClientState"](0x8074);pipe.axes();g["glFlush"]()
        error=g["glGetError"]()
        if error:raise GLError("OpenGL error 0x%04x"%error)
        image=None
        if read or not self.ctx.direct:
            a=np.empty((h,w,3),np.uint8)
            g["glPixelStorei"](0x0D05,1);g["glReadPixels"](0,0,w,h,0x1907,0x1401,self.ptr(a))
            image=np.ascontiguousarray(a[::-1])
        self.ctx.present()
        return image
