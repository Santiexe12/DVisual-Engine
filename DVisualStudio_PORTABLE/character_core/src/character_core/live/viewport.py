# SPDX-License-Identifier: GPL-3.0-or-later
"""Visor embebido OpenGL clásico: WGL (Windows) / GLX (X11).
Sin dependencias pip: usa las bibliotecas del sistema y NumPy.
Todas las llamadas de contexto y GPU deben ocurrir en el hilo Tk.
"""
import ctypes as C
import math
import os
import sys
import time
import tkinter as tk
import numpy as np

from pathlib import Path
_suite = Path(__file__).resolve().parents[4]
if (_suite/"visual_core").is_dir() and str(_suite) not in sys.path:
    sys.path.insert(0,str(_suite))
from visual_core.camera import Camera
from visual_core.rendering import Pipeline,drawable

from visual_core.ui import Controls,aspect
import threading

I, U, F, D, P = C.c_int, C.c_uint, C.c_float, C.c_double, C.c_void_p
GL_ARRAY_BUFFER, GL_ELEMENT_ARRAY_BUFFER = 0x8892, 0x8893
GL_FLOAT, GL_UNSIGNED_INT, GL_UNSIGNED_BYTE = 0x1406, 0x1405, 0x1401
GL_TEXTURE_2D, GL_RGBA = 0x0DE1, 0x1908

def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, list(args)
    return fn

class WGL:
    def __init__(self, widget):
        from ctypes import wintypes as W
        self.gl = C.WinDLL("opengl32.dll")
        self.user, self.gdi = C.WinDLL("user32.dll"), C.WinDLL("gdi32.dll")
        self.hwnd, self.dc, self.ctx = P(widget.winfo_id()), None, None
        class PFD(C.Structure):
            _fields_ = [("nSize",W.WORD),("nVersion",W.WORD),("dwFlags",W.DWORD)] + \
                       [(k,C.c_ubyte) for k in ("iPixelType","cColorBits","cRedBits","cRedShift",
                         "cGreenBits","cGreenShift","cBlueBits","cBlueShift","cAlphaBits","cAlphaShift",
                         "cAccumBits","cAccumRedBits","cAccumGreenBits","cAccumBlueBits","cAccumAlphaBits",
                         "cDepthBits","cStencilBits","cAuxBuffers","iLayerType","bReserved")] + \
                       [(k,W.DWORD) for k in ("dwLayerMask","dwVisibleMask","dwDamageMask")]
        try:
            self.dc = bind(self.user,"GetDC",P,P)(self.hwnd)
            if not self.dc:
                raise RuntimeError("GetDC")
            pf = PFD()
            pf.nSize,pf.nVersion,pf.dwFlags,pf.cColorBits,pf.cDepthBits = C.sizeof(PFD),1,0x25,32,24
            fmt = bind(self.gdi,"GetPixelFormat",I,P)(self.dc)
            if not fmt:
                fmt = bind(self.gdi,"ChoosePixelFormat",I,P,C.POINTER(PFD))(self.dc,C.byref(pf))
                if not fmt or not bind(self.gdi,"SetPixelFormat",I,P,I,C.POINTER(PFD))(self.dc,fmt,C.byref(pf)):
                    raise RuntimeError("Pixel format OpenGL no disponible")
            self.ctx = bind(self.gl,"wglCreateContext",P,P)(self.dc)
            if not self.ctx:
                raise RuntimeError("wglCreateContext")
            self.current()
        except Exception:
            self.close()
            raise

    def current(self):
        if not bind(self.gl,"wglMakeCurrent",I,P,P)(self.dc,self.ctx):
            raise RuntimeError("wglMakeCurrent")

    def extension(self,name,ret,*args):
        ptr = bind(self.gl,"wglGetProcAddress",P,C.c_char_p)(name.encode())
        if ptr in (None,0,1,2,3,C.c_void_p(-1).value):
            raise RuntimeError("Driver sin "+name)
        return C.WINFUNCTYPE(ret,*args)(ptr)

    def swap(self):
        bind(self.gdi,"SwapBuffers",I,P)(self.dc)

    def close(self):
        if self.ctx:
            bind(self.gl,"wglMakeCurrent",I,P,P)(None,None)
            bind(self.gl,"wglDeleteContext",I,P)(self.ctx)
            self.ctx = None
        if self.dc:
            bind(self.user,"ReleaseDC",I,P,P)(self.hwnd,self.dc)
            self.dc = None

class GLX:
    def __init__(self, widget):
        self.gl = C.CDLL("libGL.so.1")
        self.x = C.CDLL("libX11.so.6")
        self.dpy = bind(self.x,"XOpenDisplay",P,C.c_char_p)(None)
        self.ctx = None
        if not self.dpy:
            raise RuntimeError("No hay servidor X11")
        class VisualInfo(C.Structure):
            _fields_ = [("visual",P),("visualid",C.c_ulong),("screen",I),("depth",I),("class_",I),
                        ("red_mask",C.c_ulong),("green_mask",C.c_ulong),("blue_mask",C.c_ulong),
                        ("colormap_size",I),("bits_per_rgb",I)]
        self.window = C.c_ulong(widget.winfo_id())
        try:
            info = VisualInfo()
            info.visualid = int(widget.winfo_visualid(),16)
            count = I()
            vi = bind(self.x,"XGetVisualInfo",C.POINTER(VisualInfo),P,C.c_long,C.POINTER(VisualInfo),
                      C.POINTER(I))(self.dpy,1,C.byref(info),C.byref(count))
            if not vi:
                raise RuntimeError("Visual Tk sin GLX")
            try:
                value = I()
                getconfig = bind(self.gl,"glXGetConfig",I,P,P,I,C.POINTER(I))
                if getconfig(self.dpy,vi,4,C.byref(value)) or not value.value:
                    raise RuntimeError("Visual Tk sin RGBA GLX")
                if getconfig(self.dpy,vi,12,C.byref(value)) or value.value < 16:
                    raise RuntimeError("Visual Tk sin profundidad GLX")
                getconfig(self.dpy,vi,5,C.byref(value))
                self.double = bool(value.value)
                self.ctx = bind(self.gl,"glXCreateContext",P,P,P,P,I)(self.dpy,vi,None,1)
            finally:
                bind(self.x,"XFree",I,P)(vi)
            if not self.ctx:
                raise RuntimeError("glXCreateContext")
            self.current()
        except Exception:
            self.close()
            raise

    def current(self):
        if not bind(self.gl,"glXMakeCurrent",I,P,C.c_ulong,P)(self.dpy,self.window,self.ctx):
            raise RuntimeError("glXMakeCurrent")

    def extension(self,name,ret,*args):
        return bind(self.gl,name,ret,*args)

    def swap(self):
        if self.double:
            bind(self.gl,"glXSwapBuffers",None,P,C.c_ulong)(self.dpy,self.window)
        else:
            bind(self.gl,"glFlush",None)()

    def close(self):
        if self.ctx:
            bind(self.gl,"glXMakeCurrent",I,P,C.c_ulong,P)(self.dpy,0,None)
            bind(self.gl,"glXDestroyContext",None,P,P)(self.dpy,self.ctx)
            self.ctx = None
        if self.dpy:
            bind(self.x,"XCloseDisplay",I,P)(self.dpy)
            self.dpy = None

class Viewport(tk.Frame):
    def __init__(self, parent, on_error):
        super().__init__(parent,bg="#17212d",highlightthickness=0,width=320,height=420)
        self.on_error = on_error
        self.context = None
        self.key = None
        self.buffers = []
        self.textures = {}
        self.frame = self.topology = None
        self.after_id = None
        self.owner=threading.get_ident()
        self.camera=Camera("Z")
        self.pipeline=None
        self.tools=Controls(parent,self,self.camera,"character",lambda:self.fit("body"),self.schedule,lambda:setattr(self,"last",None),("Encuadrar cabeza",lambda:self.fit("head")))
        self.tools.bar.pack_forget()
        self.last = None
        self.ready = False
        self.scale=1.;self.slow=0;self.last_activity=0.;self.settle_id=None
        self.fbo=None;self.fbo_size=None;self.fbo_api=None
        self.bind("<Configure>",lambda e:self.schedule())
        self.bind("<Expose>",lambda e:self.schedule())
        self.bind("<ButtonPress-1>",self.press)
        self.bind("<ButtonPress-2>",self.press)
        self.bind("<ButtonPress-3>",self.press)
        self.bind("<B1-Motion>",lambda e:self.drag(e,False))
        self.bind("<B2-Motion>",lambda e:self.drag(e,True))
        self.bind("<B3-Motion>",lambda e:self.drag(e,True))
        self.bind("<MouseWheel>",lambda e:self.zoom(1 if e.delta>0 else -1))
        self.bind("<Button-4>",lambda e:self.zoom(1))
        self.bind("<Button-5>",lambda e:self.zoom(-1))

    @property
    def yaw(self):return -math.degrees(self.camera.yaw)
    @yaw.setter
    def yaw(self,v):self.camera.yaw=-math.radians(v)
    @property
    def pitch(self):return math.degrees(self.camera.pitch)
    @pitch.setter
    def pitch(self,v):self.camera.pitch=math.radians(v)
    @property
    def center(self):return self.camera.center
    @property
    def distance(self):return self.camera.distance
    def check(self):
        if self.owner!=threading.get_ident():raise RuntimeError("Visor fuera de su hilo")
    def initialize(self):
        self.check()
        if self.ready:return
        if sys.platform not in ("win32","linux"):
            raise RuntimeError("Visor nativo disponible en Windows/X11")
        self.context = WGL(self) if os.name=="nt" else GLX(self)
        try:
            gl = self.context.gl
            specs = {
                "glGetString":(C.c_char_p,U),"glViewport":(None,I,I,I,I),"glClearColor":(None,F,F,F,F),
                "glClear":(None,U),"glEnable":(None,U),"glDisable":(None,U),"glMatrixMode":(None,U),
                "glLoadIdentity":(None,),"glFrustum":(None,D,D,D,D,D,D),"glTranslatef":(None,F,F,F),
                "glRotatef":(None,F,F,F,F),"glLightfv":(None,U,U,P),"glLightModelfv":(None,U,P),
                "glColorMaterial":(None,U,U),"glColor4f":(None,F,F,F,F),"glMaterialf":(None,U,U,F),
                "glMaterialfv":(None,U,U,P),"glEnableClientState":(None,U),"glDisableClientState":(None,U),
                "glVertexPointer":(None,I,U,I,P),"glNormalPointer":(None,U,I,P),"glTexCoordPointer":(None,I,U,I,P),
                "glDrawElements":(None,U,I,U,P),"glGenTextures":(None,I,P),"glDeleteTextures":(None,I,P),
                "glBindTexture":(None,U,U),"glTexParameteri":(None,U,U,I),
                "glTexImage2D":(None,U,I,I,I,I,I,U,U,P),"glBlendFunc":(None,U,U),
                "glDepthMask":(None,C.c_ubyte),"glAlphaFunc":(None,U,F),"glGetError":(U,)
            }
            self.g = {name[2:]:bind(gl,name,*spec) for name,spec in specs.items()}
            for name,spec in {"GenBuffers":(None,I,P),"DeleteBuffers":(None,I,P),"BindBuffer":(None,U,U),
                              "BufferData":(None,U,C.c_ssize_t,P,U),"BufferSubData":(None,U,C.c_ssize_t,C.c_ssize_t,P)}.items():
                self.g[name] = self.context.extension("gl"+name,*spec)
            version = self.g["GetString"](0x1F02)
            if not version:raise RuntimeError("Contexto GL no válido")
            # FBO opcional para resolución adaptativa durante movimiento.
            try:
                self.fbo_api={name:self.context.extension("gl"+name,*args) for name,args in {
                    "GenFramebuffers":(None,I,P),"DeleteFramebuffers":(None,I,P),
                    "BindFramebuffer":(None,U,U),"CheckFramebufferStatus":(U,U),
                    "GenRenderbuffers":(None,I,P),"DeleteRenderbuffers":(None,I,P),
                    "BindRenderbuffer":(None,U,U),"RenderbufferStorage":(None,U,U,I,I),
                    "FramebufferRenderbuffer":(None,U,U,U,U),
                    "BlitFramebuffer":(None,I,I,I,I,I,I,I,I,U,U)}.items()}
            except Exception:self.fbo_api=None
            self.pipeline=Pipeline(gl)
            self.tools.update(self.pipeline.tier)
            self.ready = True
        except Exception:
            self.context.close()
            self.context = None
            raise

    def schedule(self):
        if not self.ready:return
        self.last_activity=time.monotonic()
        if self.after_id is None:self.after_id=self.after(34 if self.camera.quality=="Económico" else 17,self.draw)
        if self.settle_id is not None:self.after_cancel(self.settle_id)
        self.settle_id=self.after(240,self.settle)

    def settle(self):
        self.settle_id=None
        if self.ready and self.scale!=1.:
            self.scale=1.
            if self.after_id is None:self.after_id=self.after(1,self.draw)

    def _drop_fbo(self):
        if self.fbo and self.fbo_api:
            f,c,d=self.fbo
            a=self.fbo_api
            a["DeleteFramebuffers"](1,(U*1)(f))
            a["DeleteRenderbuffers"](2,(U*2)(c,d))
        self.fbo=self.fbo_size=None

    def _target(self,w,h):
        if self.scale>=1 or not self.fbo_api:return w,h
        a=self.fbo_api
        scale=min(self.scale,(2073600/(w*h))**.5)
        size=(max(1,int(w*scale)),max(1,int(h*scale)))
        if self.fbo_size!=size:
            self._drop_fbo()
            f=U();r=(U*2)()
            a["GenFramebuffers"](1,C.byref(f));a["GenRenderbuffers"](2,r)
            self.fbo=(f.value,r[0],r[1])
            a["BindFramebuffer"](0x8D40,f)
            for rb,fmt,att in ((r[0],0x8058,0x8CE0),(r[1],0x81A6,0x8D00)):
                a["BindRenderbuffer"](0x8D41,rb)
                a["RenderbufferStorage"](0x8D41,fmt,*size)
                a["FramebufferRenderbuffer"](0x8D40,att,0x8D41,rb)
            if a["CheckFramebufferStatus"](0x8D40)!=0x8CD5:
                a["BindFramebuffer"](0x8D40,0);self._drop_fbo();self.fbo_api=None;self.scale=1.
                return w,h
            self.fbo_size=size
        else:a["BindFramebuffer"](0x8D40,self.fbo[0])
        return size

    def _present(self,w,h,rw,rh):
        if self.fbo and (rw,rh)!=(w,h):
            a=self.fbo_api
            a["BindFramebuffer"](0x8CA8,self.fbo[0]);a["BindFramebuffer"](0x8CA9,0)
            a["BlitFramebuffer"](0,0,rw,rh,0,0,w,h,0x4000,0x2601)
            a["BindFramebuffer"](0x8D40,0)
        self.context.swap()

    def clear(self):
        self.check()
        self.tools.bar.pack_forget()
        if self.ready:
            self.context.current()
            self._delete(self.buffers,self.textures)
        self.buffers,self.textures = [],{}
        self.frame = self.topology = self.key = None
        self.schedule()

    def _delete(self,buffers,textures):
        if buffers:
            self.g["DeleteBuffers"](len(buffers),(U*len(buffers))(*buffers))
        if textures:
            vals=list(textures.values())
            self.g["DeleteTextures"](len(vals),(U*len(vals))(*vals))

    def upload(self,key,frame,topology):
        self.initialize()
        self.context.current()
        g=self.g
        first=self.frame is None
        if key!=self.key or not self.buffers:
            if sum(a.nbytes for k,a in topology.items() if k.startswith("tex"))>256*1024**2:
                raise RuntimeError("Texturas fuera del presupuesto de vista previa")
            ids=(U*4)()
            g["GenBuffers"](4,ids)
            ids=list(ids)
            tex={}
            try:
                for i,a in enumerate((frame["positions"],frame["normals"],topology["uv"],topology["indices"])):
                    target=GL_ELEMENT_ARRAY_BUFFER if i==3 else GL_ARRAY_BUFFER
                    g["BindBuffer"](target,ids[i])
                    g["BufferData"](target,a.nbytes,P(a.ctypes.data),0x88E8 if i<2 else 0x88E4)
                for k,a in topology.items():
                    if not k.startswith("tex"):continue
                    t=U()
                    g["GenTextures"](1,C.byref(t))
                    tex[int(k[3:])]=t.value
                    g["BindTexture"](GL_TEXTURE_2D,t)
                    for param,val in ((0x2800,0x2601),(0x2801,0x2601),(0x2802,0x2901),(0x2803,0x2901)):
                        g["TexParameteri"](GL_TEXTURE_2D,param,val)
                    g["TexImage2D"](GL_TEXTURE_2D,0,GL_RGBA,a.shape[1],a.shape[0],0,GL_RGBA,GL_UNSIGNED_BYTE,P(a.ctypes.data))
                if g["GetError"]():raise RuntimeError("No se pudieron reservar buffers GPU")
            except Exception:
                self._delete(ids,tex)
                raise
            self._delete(self.buffers,self.textures)
            self.buffers,self.textures,self.key=ids,tex,key
        else:
            for i,a in enumerate((frame["positions"],frame["normals"])):
                g["BindBuffer"](GL_ARRAY_BUFFER,self.buffers[i])
                g["BufferSubData"](GL_ARRAY_BUFFER,0,a.nbytes,P(a.ctypes.data))
            if g["GetError"]():raise RuntimeError("No se pudo actualizar GPU")
        self.frame,self.topology=frame,topology
        self.centroids={}
        for i,(start,count) in enumerate(topology["groups"]):
            if frame["modes"][i]==2 and count:
                ids=topology["indices"][int(start):int(start)+int(count)]
                self.centroids[i]=frame["positions"][ids].mean(axis=0)
        if first:self.tools.bar.pack(fill="x",side="bottom")
        self.tools.detail=f"{len(frame['positions']):,} vértices · {len(topology['indices'])//3:,} triángulos · {len(self.textures)} texturas base"
        low,high=frame["positions"].min(axis=0),frame["positions"].max(axis=0)
        self.radius=max(float(np.linalg.norm(high-low))/2,0.001)
        if first:self.fit("body")
        self.schedule()

    def fit(self,view):
        if self.frame is None:return
        positions=self.frame["positions"]
        if view=="head":
            z=positions[:,2]
            positions=positions[z>=z.max()-.25*np.ptp(z)]
        self.camera.fit((positions.min(0),positions.max(0)),view,aspect(self))
        self.schedule()

    def press(self,e):self.focus_set();self.last=(e.x,e.y)
    def drag(self,e,pan):
        if self.last is None:return
        dx,dy=e.x-self.last[0],e.y-self.last[1]
        self.last=e.x,e.y
        if pan:self.camera.pan(dx,dy,self.winfo_height())
        else:self.camera.orbit(dx,dy)
        if self.camera.quality=="Económico":self.scale=min(self.scale,.75)
        self.schedule()

    def zoom(self,sign):
        self.camera.zoom(sign)
        self.schedule()

    def draw(self):
        self.after_id=None
        try:
            start=time.perf_counter()
            self._draw()
            if self.fbo_api and time.monotonic()-self.last_activity<.20:
                self.slow=self.slow+1 if time.perf_counter()-start>(.034 if self.camera.quality=="Económico" else .022) else max(0,self.slow-1)
                if self.slow>=3:self.scale=max(.55,self.scale*.75);self.slow=0
        except Exception as e:
            self.on_error(str(e))
    def _draw(self):
        self.check()
        if not self.ready or not self.winfo_ismapped():return
        self.context.current()
        g=self.g
        w,h=drawable(self.context,self.winfo_width(),self.winfo_height())
        rw,rh=self._target(w,h)
        self.pipeline.begin(self.camera,rw,rh)
        try:
            if self.frame is not None:self._groups(g)
        finally:
            g["BindBuffer"](GL_ARRAY_BUFFER,0)
            g["BindBuffer"](GL_ELEMENT_ARRAY_BUFFER,0)
            self.pipeline.finish()
        self.pipeline.axes()
        if g["GetError"]():raise RuntimeError("Error de dibujo OpenGL")
        self._present(w,h,rw,rh)

    def _groups(self,g):
        for i,(state,ptr) in enumerate(((0x8074,"VertexPointer"),(0x8075,"NormalPointer"),(0x8078,"TexCoordPointer"))):
            g["BindBuffer"](GL_ARRAY_BUFFER,self.buffers[i]);g["EnableClientState"](state)
            if i==1:g[ptr](GL_FLOAT,0,None)
            else:g[ptr](3 if i==0 else 2,GL_FLOAT,0,None)
        g["BindBuffer"](GL_ELEMENT_ARRAY_BUFFER,self.buffers[3])
        # Opacos primero; recorte alfa de texturas, luego piezas translúcidas.
        eye,_,_,forward=self.camera.basis()
        order=sorted(range(len(self.topology["groups"])),key=lambda i:(self.frame["modes"][i]==2,-float((self.centroids.get(i,eye)-eye)@forward)))
        for i in order:
            start,count=self.topology["groups"][i]
            color=self.frame["colors"][i];mode=self.frame["modes"][i]
            g["Color4f"](*color);g["Materialf"](0x0408,0x1601,float(self.frame["shine"][i]))
            mapped=i in self.textures and (self.camera.mode=="Material" or mode!=0)
            self.pipeline.surface(mapped,alpha=color[3])
            if mapped:
                g["Enable"](GL_TEXTURE_2D);g["BindTexture"](GL_TEXTURE_2D,self.textures[i])
            else:g["Disable"](GL_TEXTURE_2D)
            if mode==1:
                g["Enable"](0x0BC0);g["AlphaFunc"](0x0206,.5)
            else:g["Disable"](0x0BC0)
            if mode==2:
                g["Enable"](0x0BE2);g["BlendFunc"](0x0302,0x0303);g["DepthMask"](0)
            else:
                g["Disable"](0x0BE2);g["DepthMask"](1)
            g["DrawElements"](0x0004,int(count),GL_UNSIGNED_INT,P(int(start)*4))

    def suspend(self):
        self.check()
        self.tools.close()
        self.tools.bar.pack_forget()
        for attr in ("after_id","settle_id"):
            timer=getattr(self,attr)
            if timer is not None:self.after_cancel(timer);setattr(self,attr,None)
        try:
            if self.context:
                try:
                    self.context.current()
                    self._delete(self.buffers,self.textures)
                    self._drop_fbo()
                    if self.pipeline:self.pipeline.close()
                finally:self.context.close()
        finally:
            self.context=None;self.ready=False;self.pipeline=None
            self.buffers,self.textures=[],{}
            self.frame=self.topology=self.key=None
            self.scale=1.;self.fbo_api=None;self.fbo=None;self.fbo_size=None

    def destroy(self):
        self.suspend()
        self.tools.bar.destroy()
        super().destroy()
