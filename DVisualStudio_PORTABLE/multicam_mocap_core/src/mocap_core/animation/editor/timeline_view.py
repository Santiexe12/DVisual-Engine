"""Timeline real sobre el árbol de Motion. Visualiza pistas y edita por gestos confirmados."""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk
import numpy as np
from .. import timeline

BG="#0e1722"; LINE="#263548"; LABEL="#a1b1c4"; TEXT="#e6edf7"; ACCENT="#59c9e9"


def spans(node,takes):
    k=node["kind"];d=timeline.duration(node,takes)
    if k=="source":return [(0,d,node["take"])]
    if k=="join":
        a,b=node["a"],node["b"];shift=timeline.duration(a,takes)-node["fade_s"]
        return spans(a,takes)+[(x+shift,y+shift,n) for x,y,n in spans(b,takes)]
    child=node["child"];s=spans(child,takes);cd=timeline.duration(child,takes)
    if k=="trim":
        a,b=node["start_s"],node["end_s"]
        return [(max(x,a)-a,min(y,b)-a,n) for x,y,n in s if min(y,b)>max(x,a)]
    if k=="reverse":return [(cd-y,cd-x,n) for x,y,n in reversed(s)]
    if k=="speed":return [(x/node["factor"],y/node["factor"],n) for x,y,n in s]
    if k=="repeat":return [(x+i*cd,y+i*cd,n) for i in range(node["count"]) for x,y,n in s]
    return []


class TimelineView(ttk.Frame):
    LABEL=96; ROW=26; TOP=30
    def __init__(self,parent,on_seek,on_range,on_trim,on_select):
        super().__init__(parent)
        self.on_seek=on_seek;self.on_range=on_range;self.on_trim=on_trim;self.on_select=on_select
        self.canvas=tk.Canvas(self,height=162,bg=BG,highlightthickness=0,takefocus=True)
        self.canvas.pack(fill="both",expand=True)
        self.scroll=ttk.Scrollbar(self,orient="horizontal",command=self.scroll_command);self.scroll.pack(fill="x")
        self.clip=None;self.takes={};self.times=np.array([0.]);self.duration=0.;self.fps=30
        self.zoom=1.;self.start=0.;self.index=0;self.range=(0.,0.);self.drag=None;self.drawn_range=None
        self.busy=False
        c=self.canvas;c.bind("<Configure>",lambda e:self.draw())
        c.bind("<ButtonPress-1>",self.press);c.bind("<B1-Motion>",self.motion);c.bind("<ButtonRelease-1>",self.release)
        c.bind("<MouseWheel>",lambda e:self.wheel(e,1 if e.delta>0 else -1))
        c.bind("<Button-4>",lambda e:self.wheel(e,1));c.bind("<Button-5>",lambda e:self.wheel(e,-1))

    @property
    def width(self):return max(1,self.canvas.winfo_width()-self.LABEL-12)
    @property
    def window(self):return max(self.duration,.01)/self.zoom

    def set_clip(self,clip,takes,times,keep=False):
        old=self.clip["id"] if self.clip else None
        self.clip=clip;self.takes=takes;self.times=np.asarray(times,float)
        self.duration=timeline.duration(clip["timeline"],takes) if clip else 0.
        self.fps=float(clip["fps"]) if clip else 30.
        if not keep or not clip or old!=clip["id"]:
            self.range=(0,self.duration);self.zoom=1.;self.start=0.
        else:
            self.range=tuple(np.clip(self.range,0,self.duration));self.start=float(np.clip(self.start,0,max(0,self.duration-self.window)))
        self.index=0;self.draw()

    def x(self,t):return self.LABEL+(t-self.start)*self.width/self.window
    def t(self,x):return float(np.clip(self.start+(x-self.LABEL)*self.window/self.width,0,self.duration))

    def nearest(self,t):
        i=int(np.searchsorted(self.times,t))
        if i<=0:return 0
        if i>=len(self.times):return len(self.times)-1
        return i if self.times[i]-t<t-self.times[i-1] else i-1

    def set_frame(self,i,follow=False):
        self.index=int(np.clip(i,0,len(self.times)-1))
        t=float(self.times[self.index])
        if follow and t>self.start+self.window:
            self.start=min(max(self.duration-self.window,0),max(0,t-self.window*.15));self.draw()
        else:self.cursor()

    def set_range(self,a,b):
        self.range=tuple(sorted((float(np.clip(a,0,self.duration)),float(np.clip(b,0,self.duration)))))
        self.draw()

    def zoom_by(self,factor,anchor=None):
        if not self.clip:return
        if anchor is None:anchor=float(self.times[self.index])
        ratio=(anchor-self.start)/self.window
        self.zoom=float(np.clip(self.zoom*factor,1,64))
        self.start=float(np.clip(anchor-ratio*self.window,0,max(0,self.duration-self.window)))
        self.draw()

    def wheel(self,e,step):
        if e.x>=self.LABEL:self.zoom_by(1.35**step,self.t(e.x))
        return "break"

    def scroll_command(self,*args):
        if not self.clip:return
        if args[0]=="moveto":self.start=float(args[1])*self.duration
        elif args[0]=="scroll":self.start+=int(args[1])*self.window*(.85 if args[2]=="pages" else .10)
        self.start=float(np.clip(self.start,0,max(0,self.duration-self.window)));self.draw()

    def cursor(self):
        c=self.canvas;c.delete("cursor")
        if not self.clip:return
        x=self.x(self.times[self.index])
        if self.LABEL<=x<=self.LABEL+self.width:
            c.create_line(x,5,x,self.TOP+5*self.ROW,fill="#f5c46b",width=2,tags="cursor")
            c.create_polygon(x-5,4,x+5,4,x,13,fill="#f5c46b",outline="",tags="cursor")

    def draw(self):
        c=self.canvas;c.delete("all");w=c.winfo_width()
        for i,name in enumerate(("Clip","Poses","Contactos","Objetos","Marcas")):
            y=self.TOP+i*self.ROW
            c.create_rectangle(0,y,w,y+self.ROW,fill=BG if i%2 else "#131e2b",outline="")
            c.create_text(12,y+self.ROW/2,text=name,anchor="w",fill=LABEL,font=("Segoe UI",9))
        c.create_line(self.LABEL,0,self.LABEL,self.TOP+5*self.ROW,fill=LINE)
        if not self.clip:
            c.create_text(self.LABEL+14,15,text="Importa o selecciona un clip",anchor="w",fill=LABEL)
            self.scroll.set(0,1);return
        end=self.start+self.window
        raw=self.window/max(3,self.width/100);exp=10**math.floor(math.log10(max(raw,.001)))
        step=next(v*exp for v in (1,2,5,10) if v*exp>=raw)
        begin=math.floor(self.start/step)*step
        for t in np.arange(begin,end+step*.1,step):
            if t<self.start-1e-6:continue
            xx=self.x(t)
            if xx>self.LABEL+self.width:continue
            c.create_line(xx,22,xx,self.TOP+5*self.ROW,fill=LINE)
            c.create_text(xx+3,12,text=f"{t:.3g}s · {round(t*self.fps)}f",anchor="w",fill=LABEL,font=("Segoe UI",8))
        def bar(a,b,row,txt,color,tag=None,offset=0):
            x1=max(self.LABEL,self.x(a));x2=min(self.LABEL+self.width,self.x(b));y=self.TOP+row*self.ROW+4+offset
            if x2<x1:return
            x2=max(x1+2,x2)
            tags=(tag,) if tag else ()
            c.create_rectangle(x1,y,x2,y+18-offset,fill=color,outline="",tags=tags)
            if x2-x1>30:c.create_text(x1+5,y+8,text=txt[:max(3,int((x2-x1)/7))],anchor="w",fill=TEXT,font=("Segoe UI",8),tags=tags)
        for i,(a,b,name) in enumerate(spans(self.clip["timeline"],self.takes)):
            bar(a,b,0,name,("#27628b","#345c87","#365371")[i%3],offset=(i%2)*3)
        if self.range[1]>self.range[0]:
            x1=max(self.LABEL,self.x(self.range[0]));x2=min(self.LABEL+self.width,self.x(self.range[1]))
            if x2>x1:c.create_rectangle(x1,24,x2,28,fill="#f5c46b",outline="")
        for op in self.clip["operations"]:
            row=2 if op["kind"] in ("feet","contact","guitar") else 1
            tag="op:"+op["id"]
            a=op.get("start_s",0);b=op.get("end_s",self.duration)
            label=op.get("joint",op.get("effector",op["kind"]))
            bar(a,b,row,label,"#805c36" if row==2 else "#54638c",tag)
            for key in op.get("keys",[]):
                x=self.x(key["time_s"]);y=self.TOP+row*self.ROW+13
                if self.LABEL<=x<=self.LABEL+self.width:c.create_polygon(x,y-5,x+5,y,x,y+5,x-5,y,fill="#d5e6fe",outline="",tags=(tag,))
        for name,p in self.clip["props"].items():
            keys=p["keys"];bar(keys[0]["time_s"],max(keys[-1]["time_s"],self.duration),3,name,"#286f63","prop:"+name)
            for key in keys:
                x=self.x(key["time_s"]);y=self.TOP+3*self.ROW+13
                if self.LABEL<=x<=self.LABEL+self.width:c.create_polygon(x,y-4,x+4,y,x,y+4,x-4,y,fill="#93e3bf")
        for m in self.clip["markers"]:
            x=self.x(m["time_s"]);y=self.TOP+4*self.ROW
            if self.LABEL<=x<=self.LABEL+self.width:
                c.create_polygon(x,y+4,x+5,y+9,x,y+14,x-5,y+9,fill="#c1a8ff")
                c.create_text(x+7,y+13,text=m["name"][:20],anchor="w",fill=TEXT,font=("Segoe UI",8))
        for t,tag in ((0,"edge-start"),(self.duration,"edge-end")):
            x=self.x(t)
            if self.LABEL-1<=x<=self.LABEL+self.width+1:
                c.create_rectangle(x-4,self.TOP+1,x+4,self.TOP+self.ROW-1,fill="#b6d6e6",outline="",tags=(tag,))
        if self.drag and self.drag[0]=="trim" and self.drawn_range:
            a,b=self.drawn_range;x1=max(self.LABEL,self.x(a));x2=min(self.LABEL+self.width,self.x(b))
            c.create_rectangle(x1,self.TOP+1,x2,self.TOP+self.ROW-1,outline="#ffd081",width=2)
        self.cursor()
        self.scroll.set(self.start/max(self.duration,.01),min(1,(self.start+self.window)/max(self.duration,.01)))

    def press(self,e):
        if self.busy or not self.clip or e.x<self.LABEL-4:return
        if self.TOP<=e.y<self.TOP+self.ROW and (abs(e.x-self.x(0))<=9 or abs(e.x-self.x(self.duration))<=9):
            self.drag=("trim","start" if abs(e.x-self.x(0))<=9 else "end");self.drawn_range=(0.,self.duration);return
        if e.state&0x1:
            self.drag=("range",self.t(e.x));self.set_range(self.drag[1],self.drag[1]);return
        items=self.canvas.find_overlapping(e.x-1,e.y-1,e.x+1,e.y+1)
        for item in reversed(items):
            tag=next((x for x in self.canvas.gettags(item) if x.startswith(("op:","prop:"))),None)
            if tag:self.on_select(tag);break
        self.drag=("scrub",None);self.on_seek(self.nearest(self.t(e.x)))

    def motion(self,e):
        if self.busy or not self.drag:return
        typ,value=self.drag;t=self.t(e.x)
        if typ=="range":self.set_range(value,t);self.on_range(*self.range)
        elif typ=="scrub":self.on_seek(self.nearest(t))
        else:
            minimum=max(2/self.fps,.01)
            t=float(self.times[self.nearest(t)])
            self.drawn_range=(min(t,self.duration-minimum),self.duration) if value=="start" else (0,max(minimum,t))
            self.draw()

    def release(self,e):
        if self.drag is None:return
        typ,_=self.drag;self.drag=None
        if typ=="trim" and self.drawn_range:
            a,b=self.drawn_range;self.drawn_range=None;self.draw()
            if a>1e-7 or b<self.duration-1e-7:self.on_trim(a,b)
        elif typ=="range":self.on_range(*self.range)
