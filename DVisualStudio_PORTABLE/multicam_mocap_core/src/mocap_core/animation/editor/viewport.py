"""Viewport Tk con OpenGL real; diagnóstico visible y degradación explícita."""
import tkinter as tk
from tkinter import ttk
import numpy as np
import sys,time

from .gl import Renderer,Camera,ray_mesh
from .mesh import Scene
from visual_core.ui import Controls,aspect
from ...reconstruction.skeleton import NAMES,INDEX,PARENTS


class Viewport(ttk.Frame):
    def __init__(self,parent,on_joint,on_anchor):
        super().__init__(parent)
        self.canvas=tk.Canvas(self,bg="#0e121a",highlightthickness=0,takefocus=True)

        self.status=tk.StringVar(master=self,value="Inicializando visor…")
        ttk.Label(self,textvariable=self.status,style="Muted.TLabel",padding=(7,3)).pack(fill="x")
        self.camera=Camera();self.scene=Scene();self.index=0;self.bones=True;self.selected="hips"
        self.renderer=None;self.tried=False;self.failure="";self.photo=None;self.rect=(0,0,1,1)
        self.drag=None;self.pick_anchor=False;self.on_joint=on_joint;self.on_anchor=on_anchor
        self.pending=None;self.closed=False;self.render_samples=[]
        c=self.canvas
        self.tools=Controls(self,c,self.camera,"animation",self.fit,self.request,self.cancel,("Encuadrar articulación",self.focus_joint))
        c.pack(fill="both",expand=True)
        c.bind("<Configure>",self.configure);c.bind("<Expose>",lambda e:self.request())
        for button in (1,2,3):
            c.bind(f"<ButtonPress-{button}>",lambda e,b=button:self.press(e,b))
            c.bind(f"<B{button}-Motion>",self.motion)
            c.bind(f"<ButtonRelease-{button}>",self.release)
        c.bind("<MouseWheel>",lambda e:self.zoom(e.delta/120))
        c.bind("<Button-4>",lambda e:self.zoom(1));c.bind("<Button-5>",lambda e:self.zoom(-1))

    def cancel(self):
        self.drag=None
        self.pick_anchor=False

    def focus_joint(self):
        p=self.scene.joint_positions(self.index)
        if self.selected in INDEX and len(p)==len(NAMES):
            j=INDEX[self.selected]
            points=p[[i for i,parent in enumerate(PARENTS) if parent==j or i==j or i==PARENTS[j]]]
            self.camera.fit((points.min(0),points.max(0)),"joint",aspect(self.canvas))
            self.request()

    def configure(self,event):
        self.request()

    def init_gl(self):
        if self.tried:return
        self.tried=True
        try:
            if getattr(tk,"_DV_QT",False):self.canvas.native_gl(True)
            self.renderer=Renderer(self.canvas.winfo_id() if sys.platform=="win32" else None)
        except Exception as e:
            if getattr(tk,"_DV_QT",False):self.canvas.native_gl(False)
            self.failure=str(e);self.renderer=None

    def request(self):
        if not self.closed and self.pending is None:self.pending=self.after(self.tools.delay,self.draw)

    def set_scene(self,scene,fit=False):
        self.scene=scene;self.index=0
        if fit:self.fit()
        self.request()

    def set_index(self,index):
        self.index=int(np.clip(index,0,len(self.scene.times)-1));self.request()

    def set_selected(self,joint):
        self.selected=joint;self.request()

    def fit(self,region="body"):
        bounds=self.scene.bounds(self.index,region)
        if region=="body":
            groups=[mesh.vertices for _,mesh in self.scene.geometry(self.index) if len(mesh.vertices)]
            if groups:
                lo,hi=bounds
                if self.scene.rig_mesh is None and not len(self.scene.joint_positions(self.index)):
                    lo,hi=groups[0].min(0),groups[0].max(0)
                bounds=np.minimum.reduce([lo]+[v.min(0) for v in groups]),np.maximum.reduce([hi]+[v.max(0) for v in groups])
        self.camera.fit(bounds,region,aspect(self.canvas))
        self.request()

    def zoom(self,steps):
        self.camera.zoom(float(np.clip(steps,-5,5)));self.request();return "break"

    def size(self):
        w=max(1,self.canvas.winfo_width());h=max(1,self.canvas.winfo_height())
        if self.renderer and self.renderer.ctx.direct:return (0,0,w,h)
        rw,rh=self.tools.target(w,h,False)
        return ((w-rw)//2,(h-rh)//2,rw,rh)

    def draw(self):
        self.pending=None
        if self.closed or not self.canvas.winfo_ismapped():return
        w,h=self.canvas.winfo_width(),self.canvas.winfo_height()
        if w<10 or h<10:return
        self.init_gl();self.rect=self.size();ox,oy,rw,rh=self.rect
        started=time.perf_counter();self.tools.start()
        if self.renderer:
            try:
                if self.renderer.ctx.direct and self.photo is not None:
                    self.canvas.delete("all");self.photo=None
                pixels=self.renderer.draw(self.scene,self.index,self.camera,rw,rh,bones=self.bones,selected=self.selected)
                if pixels is not None:
                    # Raw RGB from actual GL rasterizer, no file or PNG encode.
                    self.photo=tk.PhotoImage(master=self.canvas,data=f"P6\n{rw} {rh}\n255\n".encode()+pixels.tobytes(),format="PPM")
                    self.canvas.delete("all");self.canvas.create_image(ox,oy,anchor="nw",image=self.photo)
                    if self.scene.pose is None and self.scene.rig_mesh is None:
                        self.canvas.create_text(w/2,h/2,text="Importa una toma o un personaje",fill="#a1b1c4",font=("Segoe UI",12))
                has_mesh=bool(self.renderer.checked)
                self.tools.detail="Color base por vértice · sin mapas" if has_mesh else "Sin malla evaluada"
                self.tools.update(self.renderer.pipeline.tier if has_mesh else "Datos")
                status=f"GL · {self.scene.mode} · {self.renderer.device[:44]}" + (" · avisos en informe" if self.scene.warnings else "")
                if self.status.get()!=status:self.status.set(status)
            except Exception as e:
                self.failure=str(e)
                try:self.renderer.close()
                except Exception:pass
                self.renderer=None
                if getattr(tk,"_DV_QT",False):self.canvas.native_gl(False)
        if not self.renderer:
            self.tools.update("Datos");self.fallback()
            self.status.set("FALLBACK ESQUELETO · OpenGL no disponible: "+self.failure[:100])
        self.tools.sample()
        self.render_samples.append(time.perf_counter()-started)
        if len(self.render_samples)>120:self.render_samples=self.render_samples[-120:]

    def fallback(self):
        c=self.canvas;c.delete("all")
        ox,oy,w,h=self.rect; p=self.scene.joint_positions(self.index)
        if not len(p):c.create_text(ox+w/2,oy+h/2,text="Sin esqueleto evaluado",fill="#9aafc2");return
        xy,vis=self.camera.project(p,w,h);xy[:,:2]+=[ox,oy]
        if len(p)==len(NAMES):
            for j,par in enumerate(PARENTS):
                if par>=0 and vis[j] and vis[par]:c.create_line(*xy[j,:2],*xy[par,:2],fill="#62badc",width=2)
            for j,(x,y,_) in enumerate(xy):
                if not vis[j]:continue
                sz=5 if NAMES[j]==self.selected else 2
                c.create_oval(x-sz,y-sz,x+sz,y+sz,fill="#f5c46b" if sz==5 else "#d6e6f4",outline="")
        for name,point in self.scene.prop_markers(self.index).items():
            pts,ok=self.camera.project([point],w,h);x,y=pts[0,:2]+[ox,oy]
            if ok[0]:c.create_rectangle(x-5,y-5,x+5,y+5,outline="#5bdbb3",width=2);c.create_text(x+8,y,text=name,anchor="w",fill="#a8dec9")
        for eff,point in self.scene.anchors(self.index):
            pts,ok=self.camera.project([point],w,h);x,y=pts[0,:2]+[ox,oy]
            if ok[0]:c.create_oval(x-4,y-4,x+4,y+4,fill="#f0a456",outline="")

    def press(self,e,button):
        self.canvas.focus_set();self.drag=[e.x,e.y,e.x,e.y,button,bool(e.state&1)]

    def motion(self,e):
        if not self.drag:return
        x,y,sx,sy,button,shift=self.drag;dx=e.x-x;dy=e.y-y
        if button==2 or shift:self.camera.pan(dx,dy,self.rect[3])
        elif button in (1,3):self.camera.orbit(dx,dy)
        self.tools.moving();self.drag[0:2]=[e.x,e.y];self.request()

    def release(self,e):
        if not self.drag:return
        _,_,sx,sy,button,_=self.drag;self.drag=None
        if button!=1 or abs(e.x-sx)+abs(e.y-sy)>5:return
        ox,oy,w,h=self.rect;x=e.x-ox;y=e.y-oy
        if not (0<=x<w and 0<=y<h):return
        if self.pick_anchor:
            if not self.renderer:return
            ray_o,ray_d=self.camera.ray(x,y,w,h);hit=None
            for name,mesh in self.scene.geometry(self.index):
                if name=="rig" and self.camera.xray:continue
                d=ray_mesh(ray_o,ray_d,mesh.vertices,mesh.triangles)
                if d is not None and (hit is None or d<hit[0]):hit=(d,name)
            if hit and hit[1]!="rig":
                d,name=hit;world=ray_o+d*ray_d
                matrix=self.scene.pose["prop_"+name+"_matrix"][self.index]
                anchor=matrix[:3,:3].T@(world-matrix[:3,3])/self.scene.clip["props"][name]["scale"]
                self.pick_anchor=False;self.on_anchor(name,anchor)
            return
        p=self.scene.joint_positions(self.index)
        if len(p)!=len(NAMES):return
        xy,visible=self.camera.project(p,w,h)
        dist=np.linalg.norm(xy[:,:2]-[x,y],axis=1);dist[~visible]=np.inf
        for j in np.lexsort((xy[:,2],dist)):
            if dist[j]>20:break
            if self.renderer and not self.camera.xray:
                o,d=self.camera.ray(*xy[j,:2],w,h)
                limit=np.dot(p[j]-o,d)-self.camera.radius*1e-6
                if any((t:=ray_mesh(o,d,m.vertices,m.triangles)) is not None and t<limit for _,m in self.scene.geometry(self.index)):continue
            self.on_joint(NAMES[j])
            break

    def diagnostic(self):
        return {"tier":self.tools.tier,"buffers_bytes":self.renderer.buffers.bytes if self.renderer else 0,
                "backend":self.renderer.version if self.renderer else None,"device":self.renderer.device if self.renderer else None,
                "failure":self.failure,"mode":self.scene.mode,"resolution":self.rect[2:],
                "mean_draw_ms":round(float(np.mean(self.render_samples))*1000,2) if self.render_samples else None,
                "meshes":[{"name":n,"vertices":len(m.vertices),"triangles":len(m.triangles)} for n,m in self.scene.geometry(self.index)],
                "warnings":self.scene.warnings}

    def close(self):
        self.closed=True;self.tools.close()
        if self.pending is not None:
            self.after_cancel(self.pending);self.pending=None
        if self.renderer:
            self.renderer.close();self.renderer=None
