"""Tk-owned OpenGL viewport and lightweight, decimated timeline."""
from __future__ import annotations
import sys, tkinter as tk
import numpy as np
from .preview import nearest
from ..edits import source_segments,output_to_source
from ...animation.editor.gl import Renderer,Camera

from visual_core.ui import Controls,aspect

BG="#111922"; PANEL="#192633"; TEXT="#dbe6ed"; MUTED="#90a6b8"; ACCENT="#43c7b0"; GRID="#304354"
def photo(rgb):
    h,w=rgb.shape[:2];return tk.PhotoImage(data=f"P6\n{w} {h}\n255\n".encode()+rgb.tobytes(),format="PPM")

class Viewport(tk.Canvas):
    def __init__(self,parent,status):
        super().__init__(parent,background=BG,highlightthickness=0)
        self.renderer=None;self.failed=False;self.camera=Camera();self.scene=None;self.raw=None;self.track=None
        self.image=None;self.item=None;self.t=0;self.key=None;self.status=status;self.drag=None
        self.pending=None;self.closed=False;self.force=False
        self.tools=Controls(parent,self,self.camera,"facial",lambda:self.fit("face"),lambda:self.draw(True),lambda:setattr(self,"drag",None))
        self.tools.update("Datos")
        self.tools.detail="Landmarks y curvas sin malla"
        self.bind("<Configure>",lambda e:self.draw(True))
        self.bind("<Expose>",lambda e:self.draw(True) if self.renderer and self.renderer.ctx.direct else None)
        self.bind("<ButtonPress-1>",lambda e:self.start(e,False));self.bind("<B1-Motion>",self.move)
        self.bind("<ButtonPress-3>",lambda e:self.start(e,True));self.bind("<B3-Motion>",self.move)
        self.bind("<MouseWheel>",lambda e:self.zoom(e.delta/120));self.bind("<Button-4>",lambda e:self.zoom(1));self.bind("<Button-5>",lambda e:self.zoom(-1))
    def start(self,e,pan):self.focus_set();self.drag=(e.x,e.y,pan)
    def move(self,e):
        if not self.drag:return
        self.tools.moving()
        x,y,pan=self.drag;self.drag=(e.x,e.y,pan)
        if pan:self.camera.pan(e.x-x,e.y-y,getattr(self,"render_height",max(1,self.winfo_height())))
        else:self.camera.orbit(e.x-x,e.y-y)
        self.draw(True)
    def zoom(self,steps):self.camera.zoom(steps);self.draw(True)
    def set_snapshot(self,s,original=False):
        changed=self.scene is not s.scene
        self.scene=s.scene;self.raw=s.raw;self.track=s.track if s.track is not None else s.raw;self.settings=s.state["settings"]
        if self.scene:
            try:self.scene.configure(s.track,s.rig,s.mapping,original,prepared=s.targets)
            except Exception as exc:
                self.scene.configure(s.track,original=True);self.status("Transferencia no disponible: "+str(exc))
            if changed:
                self.camera.floor=float(self.scene.bounds(nearest(self.scene.times,self.t),"body")[0][1])
                self.fit("face")
        self.draw(True)
    def fit(self,region):
        if self.scene:
            i=nearest(self.scene.times,self.t);self.camera.fit(self.scene.bounds(i,region),region,aspect(self));self.draw(True)
    def original(self,value):
        if self.scene:self.scene.set_original(value);self.draw(True)
    def seek(self,t):self.t=t;self.draw()
    def draw(self,force=False):
        if self.closed:return
        self.force|=force
        if self.pending is None:self.pending=self.after(self.tools.delay,self.paint)
    def paint(self):
        self.pending=None
        force,self.force=self.force,False
        if self.closed or not self.winfo_ismapped():return
        self.tools.start()
        w,h=self.winfo_width(),self.winfo_height()
        if min(w,h)<5:return
        i=nearest(self.scene.times,self.t) if self.scene else (nearest(self.track.times_ns,self.t*1e9) if self.track is not None else 0)
        key=(i,w,h,self.tools.rev,self.tools.scale,self.scene.original if self.scene else None)
        if key==self.key and not force:return
        self.key=key
        if self.scene and not self.failed:
            try:
                if self.renderer is None:
                    self.delete("all")
                    if getattr(tk,"_DV_QT",False):self.native_gl(True)
                    self.renderer=Renderer(self.winfo_id() if sys.platform=="win32" else None)
                rw,rh=self.tools.target(w,h,self.renderer.ctx.direct)
                self.render_height=rh
                self.tools.detail="Color base por vértice · sin mapas"
                self.tools.update(self.renderer.pipeline.tier)
                img=self.renderer.draw(self.scene,i,self.camera,rw,rh,bones=False)
                self.tools.sample()
                if img is not None:
                    self.image=photo(img);self.delete("all");self.create_image(w/2,h/2,image=self.image)
                return
            except Exception as exc:
                self.failed=True
                try:self.release_gl()
                except Exception:pass
                if getattr(tk,"_DV_QT",False):self.native_gl(False)
                self.status("OpenGL no disponible — vista de curvas: "+str(exc))
        if self.renderer:
            self.release_gl()
            if getattr(tk,"_DV_QT",False):self.native_gl(False)
        self.tools.detail="Landmarks y curvas sin malla"
        self.tools.update("Datos")
        self.delete("all")
        self.create_text(w/2,24,text="VISTA DE DATOS · SIN RENDER 3D",fill=MUTED,font=("Segoe UI",10,"bold"))
        if self.raw is not None and self.raw.landmarks is not None and len(self.raw.times_ns):
            j=nearest(self.raw.times_ns,(output_to_source(self.t,self.settings["cuts"])-self.settings["face_offset_s"])*1e9);lm=self.raw.landmarks[j]
            if np.any(lm):
                d=min(w,h)*.62
                for x,y,_ in lm:self.create_oval(w/2+x*d-1,h/2+y*d-1,w/2+x*d+1,h/2+y*d+1,fill=ACCENT,outline="")
                self.create_text(w/2,h-22,text="Landmarks normalizados (no malla)",fill=MUTED);return
        if self.track is not None and len(self.track.channels):
            cs=[j for j,c in enumerate(self.track.channels) if not c.startswith("_")][:12]
            for k,j in enumerate(cs):
                y=50+k*max(14,(h-80)/max(1,len(cs)));v=float(self.track.weights[i,j])
                self.create_text(12,y,text=self.track.channels[j],anchor="w",fill=TEXT,font=("Segoe UI",9))
                self.create_rectangle(w*.48,y-4,w*.48+(w*.48-12)*v,y+4,fill=ACCENT,outline="")
        else:self.create_text(w/2,h/2,text="Importa un Character o una animación GLB / FBX",fill=TEXT,width=w-30)
    def close(self):
        self.closed=True
        if self.pending is not None:self.after_cancel(self.pending);self.pending=None
        self.tools.close()
        self.release_gl()
    def release_gl(self):
        if self.renderer:
            try:self.renderer.close()
            finally:self.renderer=None

class Timeline(tk.Canvas):
    def __init__(self,parent,seek):
        super().__init__(parent,height=218,bg=BG,highlightthickness=0)
        self.s=None;self.seek=seek;self.channel="jawOpen";self.t=0;self.zoom=1.;self.offset=0.;self.pad=104
        self.bind("<Configure>",lambda e:self.redraw())
        for ev in ("<Button-1>","<B1-Motion>"):self.bind(ev,self.click)
    def set_data(self,s,channel):
        self.s=s;self.channel=channel;self.offset=min(self.offset,self.maximum());self.redraw()
    def maximum(self):return max(0.,self.duration()-self.span())
    def duration(self):return max(.001,self.s.duration if self.s else 1.)
    def span(self):return self.duration()/self.zoom
    def set_zoom(self,z):self.zoom=max(1.,float(z));self.offset=min(self.maximum(),max(0.,self.t-self.span()/2));self.redraw()
    def scroll(self,pct):self.offset=self.maximum()*float(pct);self.redraw()
    def x(self,t):return self.pad+(t-self.offset)/self.span()*max(1,self.winfo_width()-self.pad-8)
    def click(self,e):self.seek(max(0.,min(self.duration(),self.offset+(e.x-self.pad)/max(1,self.winfo_width()-self.pad-8)*self.span())))
    def marker(self,t):
        self.t=t;self.delete("marker")
        if self.offset<=t<=self.offset+self.span():
            x=self.x(t);self.create_line(x,0,x,self.winfo_height(),fill="#f1bf6a",width=2,tags="marker")
    def redraw(self):
        self.delete("all");w=self.winfo_width();h=self.winfo_height()
        if w<=self.pad+10:return
        for y,label in [(18,"Tiempo"),(50,"PCM"),(91,"Ojos / cejas"),(124,"Boca / gesto"),(157,"Visemas"),(190,"Claves")]:
            self.create_text(7,y,text=label,anchor="w",fill=MUTED,font=("Segoe UI",9));self.create_line(self.pad,y+15,w,y+15,fill=GRID)
        for t in np.linspace(self.offset,self.offset+self.span(),9):
            x=self.x(t);self.create_line(x,22,x,h,fill=GRID);self.create_text(x,9,text=f"{t:.2f}",fill=MUTED,font=("Segoe UI",8))
        s=self.s
        if not s:self.marker(self.t);return
        if s.waveform is not None and len(s.waveform):
            lo=max(0,int(self.offset*50));hi=min(len(s.waveform),int((self.offset+self.span())*50)+1)
            n=max(1,int(np.ceil((hi-lo)/max(1,w-self.pad))))
            for i in range(lo,hi,n):
                a=s.waveform[i:min(i+n,hi)];x=self.x(i/50)
                self.create_line(x,49-14*float(a[:,1].max()),x,49-14*float(a[:,0].min()),fill=ACCENT)
        for a,b in s.state.get("editor_silence",[]):
            for x,y in source_segments(a,b,s.state["settings"]["cuts"]):
                x=max(x,self.offset);y=min(y,self.offset+self.span())
                if y>x:self.create_rectangle(self.x(x),35,self.x(y),64,outline="#ec8181",dash=(3,2))
        if s.track is not None:
            tr=s.track;ts=tr.times_ns/1e9;lo=np.searchsorted(ts,self.offset);hi=np.searchsorted(ts,self.offset+self.span(),side="right")
            ix=np.arange(lo,hi,max(1,int(np.ceil((hi-lo)/max(1,w-self.pad)))));ix=np.unique(np.r_[ix,hi-1]) if hi>lo else ix
            for j,c in enumerate(tr.channels):
                if c==self.channel or c in ("eyeBlinkLeft","browInnerUp","jawOpen","mouthSmileLeft"):
                    y=91 if c.startswith(("eye","brow")) else 124
                    a=[v for k in ix for v in (self.x(ts[k]),y+10-23*tr.weights[k,j])]
                    if len(a)>=4:self.create_line(*a,fill=("#f1bf6a" if c==self.channel else "#6599b7"),width=2 if c==self.channel else 1)
            lost=np.all(tr.state==0,axis=1)
            for k in ix[lost[ix]]:self.create_line(self.x(ts[k]),102,self.x(ts[k]),106,fill="#ec8181")
        offset=s.state["settings"]["audio_offset_s"];cuts=s.state["settings"]["cuts"]
        for c in s.cues.get("cues",[]):
            for a,b in source_segments(c["start"]+offset,c["end"]+offset,cuts):
                a=max(a,self.offset);b=min(b,self.offset+self.span())
                if b<=a:continue
                x1,x2=self.x(a),self.x(b);self.create_rectangle(x1,144,x2,169,fill="#315c71",outline="")
                if x2-x1>15:self.create_text((x1+x2)/2,156,text=c["label"],fill=TEXT,font=("Segoe UI",8))
        for t,value in s.keys.get("keys",{}).get(self.channel,[]):
            for a,b in source_segments(t,t+1e-7,cuts):
                if self.offset<=a<=self.offset+self.span():
                    x=self.x(a);y=200-20*value;self.create_polygon(x,y-5,x+5,y,x,y+5,x-5,y,fill="#f1bf6a")
        self.marker(self.t)
