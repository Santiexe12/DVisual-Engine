"""Reuse the suite OpenGL context/camera; draw evaluated mesh arrays and base color maps."""
from __future__ import annotations
import importlib,sys,math,ctypes as C
import numpy as np
from .. import runner

def load_gl():
    old=sys.dont_write_bytecode;sys.dont_write_bytecode=True
    try:
        runner.adapter()
        return importlib.import_module("_dvisual_opt_motion.animation.editor.gl")
    finally:sys.dont_write_bytecode=old

gl=load_gl()
class AssetCamera(gl.Camera):
    def __init__(self):
        super().__init__()
        self.home=(.52,.50)
        self.yaw,self.pitch=self.home

class SurfaceRenderer(gl.Renderer):
    def __init__(self,hwnd=None):
        super().__init__(hwnd);g=self.g;U,I,F,P=gl.U,gl.I,gl.F,gl.P
        for k,ret,args in [
            ("glPolygonMode",None,[U,U]),("glTexCoordPointer",None,[I,U,I,P]),("glGenTextures",None,[I,P]),
            ("glBindTexture",None,[U,U]),("glDeleteTextures",None,[I,P]),("glTexParameteri",None,[U,U,I]),
            ("glTexImage2D",None,[U,I,I,I,I,I,U,U,P]),("glColor4f",None,[F,F,F,F]),
            ("glBlendFunc",None,[U,U]),("glAlphaFunc",None,[U,F]),("glDepthMask",None,[C.c_ubyte])]:
            g[k]=gl.fn(self.ctx.lib,k,ret,args)
        self.tex={}
        self.sources=[]
        self.texture_bytes=self.uploads=0
        self.centers={}
        self.scene=None
    def release_asset(self,asset):
        token=id(asset)
        keys=[k for k in self.tex if k[0]==token]
        if keys:
            ids=np.array([self.tex.pop(k) for k in keys],np.uint32)
            self.g["glDeleteTextures"](len(ids),self.ptr(ids))
            self.texture_bytes-=sum(asset[1][k[1]].nbytes for k in keys)
        self.centers.pop(token,None)
        self.buffers.retain({k for k in self.buffers.slots if k[0]!=token})
    def clear_textures(self):
        self.check_thread()
        if self.ctx:
            self.ctx.bind(*getattr(self.ctx,"size",(1,1)))
            for asset in self.sources:self.release_asset(asset)
        self.sources.clear()
        self.scene=None
    def close(self):
        try:self.clear_textures()
        finally:super().close()
    def texture(self,key,arrays):
        token=(id(self.scene),key)
        if token in self.tex:return self.tex[token]
        a=np.ascontiguousarray(arrays[key]);h,w,_=a.shape
        if self.texture_bytes+a.nbytes>64*1024**2:raise ValueError("Límite de texturas de vista previa (64 MiB)")
        g=self.g;n=np.zeros(1,np.uint32);g["glGenTextures"](1,self.ptr(n));handle=int(n[0])
        self.tex[token]=handle
        self.texture_bytes+=a.nbytes
        self.uploads+=1
        g["glBindTexture"](0x0DE1,handle)
        for prop,val in ((0x2801,0x2601),(0x2800,0x2601),(0x2802,0x2901),(0x2803,0x2901)):g["glTexParameteri"](0x0DE1,prop,val)
        g["glPixelStorei"](0x0CF5,1);g["glTexImage2D"](0x0DE1,0,0x1908,w,h,0,0x1908,0x1401,self.ptr(a))
        return handle
    def draw_asset(self,asset,frame,camera,w,h,*,part="",wire=False,mode="texture"):
        self.check_thread();g=self.g;w=max(1,int(w));h=max(1,int(h));self.ctx.bind(w,h)
        if self.ctx.direct:w,h=gl.drawable(self.ctx,w,h)
        self.scene=asset
        if asset is not None and all(x is not asset for x in self.sources):
            if len(self.sources)>=2:self.release_asset(self.sources.pop(0))
            self.sources.append(asset)
        self.pipeline.begin(camera,w,h,linear_base=True)
        try:self.groups(asset,frame,camera,part,wire,mode)
        finally:
            self.buffers.reset()
            self.pipeline.finish()
        self.pipeline.axes()
        return self.present(w,h)
    def groups(self,asset,frame,camera,part,wire,mode):
        g=self.g
        if asset:
            meta,arrays=asset;groups=meta["frames"][min(frame,len(meta["frames"])-1)]
            token=id(asset)
            keys={q["key"] for q in groups}
            self.buffers.retain({k for k in self.buffers.slots if k[0]!=token or k[1] in keys})
            groups=[q for q in groups if not part or q["part"]==part]
            g["glEnableClientState"](0x8074)
            g["glEnableClientState"](0x8075)
            eye,_,_,forward=camera.basis()
            centers=self.centers.setdefault(id(asset),{})
            def order(q):
                if q["material"]["alpha"]!="BLEND":return (0,0)
                k=q["key"]
                if k not in centers:centers[k]=arrays[k+"_v"].mean(0)
                return (1,-float((centers[k]-eye)@forward))
            groups.sort(key=order)
            for q in groups:
                k=q["key"];m=q["material"];v=arrays[k+"_v"];n=arrays[k+"_n"]
                g["glColor4f"](*m["color"])
                g["glVertexPointer"](3,0x1406,0,self.buffers.pointer((token,k,0),v));g["glNormalPointer"](0x1406,0,self.buffers.pointer((token,k,1),n))
                has_tex=q["uv"] and m["texture"] and ((mode=="texture" and not wire) or m["alpha"]!="OPAQUE")
                self.pipeline.surface(has_tex,wire,mode=="clay",mode=="color",m["color"][3])
                if has_tex:
                    g["glEnable"](0x0DE1);g["glBindTexture"](0x0DE1,self.texture(m["texture"],arrays))
                    g["glEnableClientState"](0x8078);g["glTexCoordPointer"](2,0x1406,0,self.buffers.pointer((token,k,2),arrays[k+"_uv"]))
                if m["alpha"]=="MASK":
                    g["glEnable"](0x0BC0);g["glAlphaFunc"](0x0206,m["cutoff"])
                if m["alpha"]=="BLEND":
                    g["glEnable"](0x0BE2);g["glBlendFunc"](0x0302,0x0303);g["glDepthMask"](0)
                g["glDrawArrays"](4,0,len(v))
                g["glDepthMask"](1);g["glDisable"](0x0BE2);g["glDisable"](0x0BC0);g["glDisable"](0x0DE1);g["glDisableClientState"](0x8078)
    def present(self,w,h):
        g=self.g
        g["glFlush"]();error=g["glGetError"]()
        if error:raise gl.GLError("OpenGL error 0x%04x"%error)
        image=None
        if not self.ctx.direct:
            a=np.empty((h,w,3),np.uint8);g["glPixelStorei"](0x0D05,1);g["glReadPixels"](0,0,w,h,0x1907,0x1401,self.ptr(a));image=np.ascontiguousarray(a[::-1])
        self.ctx.present();return image

def bounds(asset,part="",frame=0):
    meta,ar=asset
    vs=[ar[q["key"]+"_v"] for q in meta["frames"][frame] if not part or q["part"]==part]
    if not vs:return bounds(asset)
    return np.min([v.min(axis=0) for v in vs],axis=0),np.max([v.max(axis=0) for v in vs],axis=0)
