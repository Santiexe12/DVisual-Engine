"""Theme gallery shared by the Qt and classic presentation backends."""
import tkinter as tk
from tkinter import ttk, messagebox, colorchooser
from pathlib import Path
from .model import THEMES, PROFILES, style, fluid
from .editor import TITLES
from .palette import contrast

class Gallery:
    def __init__(self,app):
        self.app=app
        self.store=app.store
        self.drafts={k:self.store.for_theme(k) for k in THEMES}
        self.options=self.store.state["fluid"].copy()
        self.win=w=tk.Toplevel(app.root)
        w.title("D’Visual   /   Temas")
        w.geometry("720x550")
        w.minsize(710,540)
        w.transient(app.root)
        self.banners={}
        self.cards={}
        left=tk.Frame(w,bg="#101829")
        left.pack(side="left",fill="y")
        tk.Label(left,text="GALERÍA    /    05",font=("Segoe UI",10,"bold"),bg="#101829",fg="#bdd5fa").pack(anchor="w",padx=16,pady=10)
        for key in ("liquid","deep_ocean","graphite","nebula","light_studio"):
            image=tk.PhotoImage(file=str(Path(__file__).parent/"art"/(key+".png")))
            b=tk.Button(left,image=image,bd=0,padx=0,pady=0,command=lambda k=key:self.choose(k))
            self.banners[key]=b
            b.image=image
            if getattr(tk,"_DV_QT",False):
                from qtui.binding import C
                b.q.setIconSize(C.QSize(304,80))
                b.q.setAccessibleName(TITLES[key])
                b.q.setFixedSize(304,80)
            b.pack(padx=12,pady=0)
            label=tk.Label(left,text=TITLES[key],font=("Segoe UI",9,"bold"),bg="#101829",fg="#ecf4ff")
            label.bind("<Button-1>",lambda e,k=key:self.choose(k))
            label.pack(fill="x",padx=12)
            self.cards[key]=label
        self.right=tk.Frame(w)
        self.right.pack(fill="both",expand=True)
        self.key=None
        self.choose(self.store.state["theme"])
        if getattr(tk,"_DV_QT",False):w.q.hide()
        w.grab_set()
        if getattr(tk,"_DV_QT",False):w.q.show()

    def collect(self):
        if not self.key:return
        for key,var,cast,target in self.fields:
            target[key]=cast(var.get())

    def choose(self,key):
        self.collect()
        self.key=key
        self.fields=[]
        for k,label in self.cards.items():
            label.configure(bg="#28517b" if k==key else "#101829",text=TITLES[k]+("   ·   Activo" if k==self.store.state["theme"] else ""))
        for w in self.right.winfo_children():w.destroy()
        c=THEMES[key]
        d=self.drafts[key]
        bg=c["bg"]
        self.right.configure(bg=bg)
        def text(s,n=10):
            l=tk.Label(self.right,text=s,font=("Segoe UI",n,"bold" if n>10 else "normal"),fg=c["text"],bg=bg)
            l.pack(anchor="w",padx=20,pady=3)
            return l
        text(TITLES[key],17)
        text("Ajustes independientes de este tema")
        def row():
            f=tk.Frame(self.right,bg=bg)
            f.pack(fill="x",padx=20,pady=3)
            return f
        def field(title,name,values,target=d):
            f=row()
            tk.Label(f,text=title,bg=bg,fg=c["text"],font=("Segoe UI",10)).pack(side="left")
            v=tk.StringVar(value=str(target[name]))
            self.fields.append((name,v,type(target[name]),target))
            cb=ttk.Combobox(f,textvariable=v,values=list(map(str,values)),state="readonly",width=15)
            cb.pack(side="right")
            return v
        f=row()
        def tint():
            color=colorchooser.askcolor(color=d["accent"] or c["accent"],parent=self.win)[1]
            if color:
                d["accent"]=color
                swatch.configure(bg=color,fg=contrast(color))
        color=d["accent"] or c["accent"]
        swatch=tk.Button(f,text="Color de acento",bg=color,fg=contrast(color),command=tint)
        swatch.pack(fill="x")
        field("Tipografía","font",("Segoe UI","Arial","Calibri","Verdana","Tahoma"))
        field("Texto (%)","font_scale",sorted({85,90,95,100,105,110,115,120,125,d["font_scale"]}))
        field("Columnas máximas","columns",(1,2,3))
        field("Opacidad del panel (%)","panel_opacity",sorted({55,65,76,85,95,100,d["panel_opacity"]}))
        if key=="liquid":
            v=field("Rendimiento","profile",PROFILES,self.options)
            note=text("",9)
            def update(*args):
                note.configure(text=dict(Ligero="4 GB · intervalo de 34 ms · reflejo fijo",Equilibrado="Intervalo de 17 ms · luz y refracción",Ultra="Intervalo de 9 ms · lente dinámica")[v.get()])
            v.trace_add("write",update)
            update()
            for title,name in (("Animaciones","motion"),("Vista compacta","compact"),("Iconos grandes","large_icons")):
                var=tk.BooleanVar(value=self.options[name])
                self.fields.append((name,var,bool,self.options))
                ttk.Checkbutton(self.right,text=title,variable=var).pack(anchor="w",padx=18)
            if not getattr(tk,"_DV_QT",False):text("Activa Qt para ver los efectos de cristal.",9)
        else:
            text("La opacidad se aprecia sobre un fondo.",9)
            text("Cambia el fondo en Ajustes › Personalizar.",9)
        f=row()
        for title,fn in [("Aplicar",self.apply),("Cancelar",self.win.destroy),("Restablecer",self.reset)]:
            ttk.Button(f,text=title,command=fn,style="Accent.TButton" if title=="Aplicar" else "TButton").pack(side="left",padx=2,pady=4)

    def reset(self):
        self.fields=[]
        self.drafts[self.key].update(style({}))
        if self.key=="liquid":self.options=fluid({})
        self.win.after(0,lambda:self.choose(self.key))

    def apply(self):
        self.collect()
        try:self.store.set_appearance(self.key,self.drafts[self.key],self.options if self.key=="liquid" else None)
        except OSError as exc:
            messagebox.showerror("Temas",str(exc),parent=self.win)
            return
        self.win.destroy()
        if self.key=='liquid' and self.app.page=='projects':
            self.app.page='home'
        self.app.root.after(0,self.app.render_shell)
