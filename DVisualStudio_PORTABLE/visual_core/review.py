"""Proyección 2D de la reconstrucción existente. No lee ni activa dispositivos."""
import numpy as np
from .camera import Camera
from .ui import Controls,aspect

class Review:
    def __init__(self,app):
        self.app=app
        c=self.canvas=app.canvas
        self.cam=Camera()
        self.cam.home=(0.,.18)
        self.cam.yaw,self.cam.pitch=self.cam.home
        self.drag=None
        self.pending=None
        self.previous=None
        self.tools=Controls(app.review,c,self.cam,"motion",self.fit,self.request,lambda:setattr(self,"drag",None))
        self.tools.update("Datos")
        for button in (1,2,3):
            c.bind(f"<ButtonPress-{button}>",lambda e,b=button:self.press(e,b))
            c.bind(f"<B{button}-Motion>",self.move)
        c.bind("<Configure>",lambda e:self.request())
        c.bind("<MouseWheel>",lambda e:self.zoom(e.delta/120))
        c.bind("<Button-4>",lambda e:self.zoom(1))
        c.bind("<Button-5>",lambda e:self.zoom(-1))

    def press(self,e,b):
        self.canvas.focus_set()
        self.drag=(e.x,e.y,b)

    def move(self,e):
        if self.drag is None:return
        x,y,b=self.drag
        if b==1:self.cam.orbit(e.x-x,e.y-y)
        else:self.cam.pan(e.x-x,e.y-y,self.canvas.winfo_height())
        self.drag=(e.x,e.y,b)
        self.request()

    def zoom(self,steps):
        self.cam.zoom(steps)
        self.request()

    def request(self):
        if self.pending is None:self.pending=self.canvas.after(self.tools.delay,self.paint)

    def fit(self):
        self.previous=None
        self.request()

    def close(self):
        if self.pending is not None:self.canvas.after_cancel(self.pending);self.pending=None
        self.tools.close()

    def paint(self):
        self.pending=None
        self.tools.start()
        c=self.canvas
        c.delete("all")
        w,h=c.winfo_width(),c.winfo_height()
        if min(w,h)<8:return
        data=self.app.skeleton
        if data is None or not len(data["positions_m"]):
            self.previous=None
            c.create_text(w/2,h/2,text="Sin movimiento cargado",fill="#bdcddd")
            return
        i=max(0,min(int(self.app.frame.get()),len(data["positions_m"])-1))
        p=data["positions_m"][i]
        if self.previous is not data:
            valid=p[np.isfinite(p).all(1)]
            if not len(valid):return
            self.cam.fit((valid.min(0),valid.max(0)),aspect=aspect(c))
            self.previous=data
        if self.cam.grid:
            points=np.array(list(self.cam.ground())).reshape(-1,3)
            # Recortar los segmentos al semiespacio de la cámara antes de proyectar.
            eye,_,_,forward=self.cam.basis()
            depth=(points-eye)@forward
            near=self.cam.distance*.11
            for a,b in zip(range(0,len(points),2),range(1,len(points),2)):
                if depth[a]<near and depth[b]<near:continue
                if depth[a]<near:a,b=b,a
                if depth[b]<near:points[b]=points[a]+(points[b]-points[a])*(depth[a]-near)/(depth[a]-depth[b])
                q,_=self.cam.project(points[[a,b]],w,h)
                c.create_line(*q[0,:2],*q[1,:2],fill="#25394d")
        q,visible=self.cam.project(p,w,h)
        flags=(data["joint_state"][i].astype(int)&24)!=0
        for j,parent in enumerate(data["parents"]):
            if parent>=0 and visible[parent] and visible[j]:
                c.create_line(*q[parent,:2],*q[j,:2],fill="#efad54" if flags[j] else "#5ac7ee",width=2)
        for j in np.argsort(-q[:,2]):
            if visible[j]:
                x,y=q[j,:2]
                c.create_oval(x-3,y-3,x+3,y+3,fill="#ffc072" if flags[j] else "#def4ff",outline="#173347")
        t=(int(data["times_ns"][i])-int(data["times_ns"][0]))/1e9
        self.app.time_label.configure(text=f"{t:.3f} s · {i+1}/{len(data['positions_m'])} · Proyección 2D · Ámbar · posición retenida o predeterminada ({flags.sum()})")
