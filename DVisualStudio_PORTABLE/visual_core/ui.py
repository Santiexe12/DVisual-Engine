"""Controles locales compartidos. Las preferencias no pertenecen al proyecto."""
import json
import math
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
from .camera import Camera

OPTIONS={
    "mode":("Material","Sólido","Aristas","Normales"),
    "preset":("Estudio neutro","Estudio suave","Contraste técnico"),
    "quality":("Económico","Equilibrado","Alto"),
    "background":("Grafito","Pizarra","Claro"),
    "exposure":(-2,-1,0,1,2),
    "grid":(True,False),"axes":(True,False),"ortho":(True,False),"xray":(True,False)}
ANGLES={"Frente":(0,0),"Atrás":(math.pi,0),"Izquierda":(-math.pi/2,0),
        "Derecha":(math.pi/2,0),"Superior":(0,math.pi/2)}

def load(path,cam,keys):
    try:
        if path.stat().st_size>2048:return
        data=json.loads(path.read_text("utf8"))
        if not isinstance(data,dict):return
        for key in keys:
            v=data.get(key)
            if type(v) is type(OPTIONS[key][0]) and v in OPTIONS[key]:setattr(cam,key,v)
    except (OSError,ValueError,RecursionError):pass

def save(path,cam,keys):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,mode="w",encoding="utf8",delete=False) as f:
            tmp=f.name
            json.dump({k:getattr(cam,k) for k in keys},f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp:Path(tmp).unlink(missing_ok=True)

def aspect(c):
    return max(1,c.winfo_width())/max(1,c.winfo_height())

class Controls:
    def __init__(self,parent,canvas,cam,studio,fit,draw,cancel,focus=None):
        self.cam,self.fit,self.draw,self.cancel=cam,fit,draw,cancel
        self.canvas,self.studio,self.focus=canvas,studio,focus
        self.path=Path(os.getenv("LOCALAPPDATA") or Path.home()/".local"/"state")/"DVisualDesktop"/"visual"/(studio+".json")
        self.keys=[k for k in OPTIONS if k!="xray" or studio=="animation"]
        if studio=="motion":self.keys=["grid","ortho"]
        if studio=="optimization":self.keys.remove("mode")
        load(self.path,cam,self.keys)
        self.box=None
        self.bar=ttk.Frame(parent)
        self.bar.pack(fill="x")
        self.tier=""
        self.detail=""
        self.active=False
        self.restore=None
        self.scale=self.cam.scale=1.
        self.slow=0
        self.last=0.
        self.rev=0
        ttk.Button(self.bar,text="Encuadrar",command=fit).pack(side="left")
        ttk.Button(self.bar,text="Vista…",command=self.open).pack(side="left",padx=2)
        self.tag=ttk.Label(self.bar)
        self.tag.pack(side="left")
        self.update()
        for key,fn in (("<f>",fit),("<F>",fit),("<Home>",self.home),("<Escape>",cancel)):
            canvas.bind(key,lambda e,f=fn:(f(),"break")[1])

    def update(self,tier=None):
        if tier is not None:self.tier=tier
        if self.tier=="Compatible" and self.cam.mode=="Normales":self.cam.mode="Sólido"
        text="Orto" if self.cam.ortho else "Persp."
        if "mode" in self.keys and self.tier not in ("Datos","Sin GL"):text+=" · "+self.cam.mode
        if self.tier:text+=" · "+self.tier
        if self.tag.cget("text")!=text:self.tag.configure(text=text)

    def home(self):
        self.cam.yaw,self.cam.pitch=self.cam.home
        self.fit()

    @property
    def delay(self):
        return max(1,math.ceil(1000*((.034 if self.cam.quality=="Económico" else .017)-(time.monotonic()-self.last))))

    def start(self):
        self.last=time.monotonic()

    def sample(self):
        if self.active:
            self.slow=max(0,self.slow+(1 if time.monotonic()-self.last>.025 else -1))
            if self.slow>=3:
                self.scale=self.cam.scale=max(.55,self.scale*.8)
                self.slow=0

    def moving(self):
        self.active=True
        if self.cam.quality=="Económico":self.scale=self.cam.scale=min(.75,self.scale)
        if self.restore is not None:self.canvas.after_cancel(self.restore)
        self.restore=self.canvas.after(225,self.settle)

    def settle(self):
        self.active=False
        self.restore=None
        if self.scale!=1.:
            self.scale=self.cam.scale=1.
            self.rev+=1
            self.draw()

    def target(self,w,h,direct):
        if direct:return w,h
        limit={"Económico":640,"Equilibrado":960,"Alto":1440}[self.cam.quality]
        scale=min(1.,limit/w,limit*.75/h)
        return max(1,round(w*scale)),max(1,round(h*scale))

    def change(self,key,value):
        setattr(self.cam,key,value)
        self.rev+=1
        self.update()
        try:save(self.path,self.cam,self.keys)
        except OSError:self.tag.configure(text="Solo esta sesión")
        self.draw()

    def reset(self):
        default=Camera(self.cam.up)
        for k in self.keys:setattr(self.cam,k,getattr(default,k))
        self.change("ortho",False)
        self.home()
        self.dismiss()

    def dismiss(self):
        if self.box is not None:
            self.box.destroy()
            self.box=None

    def close(self):
        self.dismiss()
        if self.restore is not None:
            self.canvas.after_cancel(self.restore)
            self.restore=None
        self.active=False
        self.scale=self.cam.scale=1.

    def open(self):
        if self.box is not None:
            self.box.lift()
            return
        win=self.box=tk.Toplevel(self.bar)
        win.title("Vista · D’Visual")
        win.protocol("WM_DELETE_WINDOW",self.dismiss)
        outer=ttk.Frame(win,padding=10)
        outer.pack(fill="both",expand=True)
        for row in (list(ANGLES)[:3],list(ANGLES)[3:]+["Inicio"]):
            frame=ttk.Frame(outer)
            frame.pack(fill="x")
            for label in row:
                def view(name=label):
                    self.cam.yaw,self.cam.pitch=ANGLES.get(name,self.cam.home)
                    self.fit()
                ttk.Button(frame,text=label,command=view).pack(side="left",fill="x",expand=True)
        if self.detail:ttk.Label(outer,text=self.detail,wraplength=310).pack(anchor="w",pady=4)
        if self.focus:ttk.Button(outer,text=self.focus[0],command=self.focus[1]).pack(fill="x")
        for k,title in (("mode","Superficie"),("preset","Iluminación"),("exposure","Exposición · ½ EV"),("background","Fondo"),("quality","Calidad")):
            if k not in self.keys or self.tier in ("Datos","Sin GL"):continue
            vals=OPTIONS[k]
            if k=="mode" and self.tier!="Estándar":vals=vals[:-1]
            row=ttk.Frame(outer)
            row.pack(fill="x",pady=2)
            ttk.Label(row,text=title).pack(side="left")
            combo=ttk.Combobox(row,values=list(map(str,vals)),state="readonly",width=18)
            combo.set(str(getattr(self.cam,k)))
            combo.pack(side="right")
            combo.bind("<<ComboboxSelected>>",lambda e,c=combo,key=k:self.change(key,int(c.get()) if key=="exposure" else c.get()))
        for k,title in (("ortho","Proyección ortográfica"),("grid","Cuadrícula"),("axes","Ejes XYZ · rojo, verde, azul"),("xray","Esqueleto a través de la malla")):
            if k not in self.keys:continue
            if self.tier in ("Datos","Sin GL") and k!="ortho" and self.studio!="motion":continue
            var=tk.BooleanVar(master=win,value=getattr(self.cam,k))
            ttk.Checkbutton(outer,text=title,variable=var,command=lambda key=k,v=var:self.change(key,v.get())).pack(anchor="w")
        ttk.Label(outer,text="F encuadra · Inicio restablece · Esc cancela").pack(pady=5)
        ttk.Button(outer,text="Restablecer preferencias",command=self.reset).pack(fill="x")
        ttk.Button(outer,text="Cerrar",command=self.dismiss).pack(fill="x")
