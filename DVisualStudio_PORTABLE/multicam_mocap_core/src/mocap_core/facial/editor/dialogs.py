"""Modal editors with explicit apply, validation and no hidden project mutation."""
from __future__ import annotations
import copy, tkinter as tk
from tkinter import ttk,messagebox as mb
from .. import audio,rig,edits
from ..contracts import require
from .views import BG,TEXT

class Dialog:
    def __init__(self,app,title,size):
        self.app=app;self.win=tk.Toplevel(app.root);self.win.title(title);self.win.geometry(size)
        self.win.transient(app.root);self.win.configure(bg=BG);self.win.grab_set()
        self.body=ttk.Frame(self.win,padding=10);self.body.pack(fill="both",expand=True)
    def button(self,p,text,fn):
        def go():
            try:fn()
            except Exception as exc:mb.showerror("Facial",str(exc),parent=self.win)
        b=ttk.Button(p,text=text,command=go);b.pack(side="left",padx=3,pady=3);return b
    def form(self,p,fields):
        for k,var in fields:
            f=ttk.Frame(p);f.pack(fill="x",pady=2);ttk.Label(f,text=k).pack(side="left")
            ttk.Entry(f,textvariable=var,width=20).pack(side="right",fill="x",expand=True,padx=5)

class CueDialog(Dialog):
    def __init__(self,app,doc):
        super().__init__(app,"Cues de voz · tiempo del audio fuente","760x520")
        self.cues=copy.deepcopy(doc["cues"]);self.selected=None
        self.tree=ttk.Treeview(self.body,columns=("start","end","label","confidence","origin"),show="headings",height=8)
        for c in self.tree["columns"]:self.tree.heading(c,text=c);self.tree.column(c,width=100)
        self.tree.pack(fill="both",expand=True);self.tree.bind("<<TreeviewSelect>>",self.select)
        f=ttk.Frame(self.body);f.pack(fill="x")
        self.start=tk.StringVar(value="0");self.end=tk.StringVar(value=".2");self.label=tk.StringVar(value="A");self.conf=tk.StringVar(value="1")
        self.form(f,[("Inicio (s)",self.start),("Fin (s)",self.end),("Confianza",self.conf)])
        ttk.Combobox(f,textvariable=self.label,values=sorted(audio.LABELS),state="readonly").pack(fill="x")
        f=ttk.Frame(self.body);f.pack(fill="x");self.button(f,"Añadir",lambda:self.modify(False));self.button(f,"Reemplazar",lambda:self.modify(True));self.button(f,"Borrar",self.delete)
        ttk.Label(self.body,text="Transcripción (manual; no se infieren fonemas)").pack(anchor="w")
        self.transcript=tk.Text(self.body,height=4,background=BG,foreground=TEXT,insertbackground=TEXT,wrap="word");self.transcript.pack(fill="x");self.transcript.insert("1.0",doc.get("transcript",""))
        f=ttk.Frame(self.body);f.pack(fill="x");self.button(f,"Guardar revisión",self.save);self.button(f,"Cancelar",self.win.destroy);self.refresh()
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i,c in enumerate(self.cues):self.tree.insert("","end",iid=str(i),values=[c[k] for k in self.tree["columns"]])
        self.selected=None
    def select(self,e=None):
        sel=self.tree.selection()
        if sel:
            self.selected=int(sel[0]);c=self.cues[self.selected]
            for var,k in ((self.start,"start"),(self.end,"end"),(self.label,"label"),(self.conf,"confidence")):var.set(str(c[k]))
    def modify(self,replace):
        c={"start":float(self.start.get()),"end":float(self.end.get()),"label":self.label.get(),"confidence":float(self.conf.get()),"origin":"manual"}
        rows=copy.deepcopy(self.cues)
        if replace:require(self.selected is not None,"Seleccione cue");rows[self.selected]=c
        else:rows.append(c)
        self.cues=audio.validate_cues({"schema":1,"cues":sorted(rows,key=lambda x:x["start"])})["cues"];self.refresh()
    def delete(self):
        require(self.selected is not None,"Seleccione cue");del self.cues[self.selected];self.refresh()
    def save(self):
        self.app.save_cues({"schema":1,"cues":self.cues,"transcript":self.transcript.get("1.0","end-1c")});self.win.destroy()

class MappingDialog(Dialog):
    def __init__(self,app,s):
        super().__init__(app,"Mapeo facial · destinos inspeccionados","850x680")
        self.profile=copy.deepcopy(s.mapping);self.info=s.rig;self.entries=self.profile["entries"];self.selected=None
        self.channels=tuple(dict.fromkeys((*(s.raw.channels if s.raw is not None else ()),*edits.CHANNELS)))
        self.targets={}
        for m in self.info["meshes"]:
            for x in m["shapes"]:
                if x["max_delta"]>1e-8:self.targets[f"Morph | {m['name']} | {x['name']}"]=("shape",m["name"],x)
        for a in self.info["armatures"]:
            for x in a["bones"]:self.targets[f"Hueso | {a['name']} | {x['name']}"]=("bone",a["name"],x)
        self.tree=ttk.Treeview(self.body,columns=("target","channels","combine","range"),show="headings",height=8)
        for c in self.tree["columns"]:self.tree.heading(c,text=c);self.tree.column(c,width=170)
        self.tree.pack(fill="both",expand=True);self.tree.bind("<<TreeviewSelect>>",self.select)
        self.target=tk.StringVar();self.ch=tk.StringVar(value="jawOpen");self.combine=tk.StringVar(value="max")
        self.scale=tk.StringVar(value="1");self.sign=tk.StringVar(value="1");self.offset=tk.StringVar(value="0")
        self.minimum=tk.StringVar(value="0");self.maximum=tk.StringVar(value="1");self.axis=tk.StringVar(value="X")
        self.verified=tk.BooleanVar(value=False);self.head=tk.BooleanVar(value=self.profile.get("head_enabled",False));self.origin=tk.StringVar()
        ttk.Label(self.body,text="Destino real (morph no inerte o hueso)").pack(anchor="w")
        c=ttk.Combobox(self.body,textvariable=self.target,values=list(self.targets),state="readonly");c.pack(fill="x");c.bind("<<ComboboxSelected>>",self.target_changed)
        f=ttk.Frame(self.body);f.pack(fill="x");ttk.Label(f,text="Canales (separados por comas)").pack(side="left")
        ttk.Combobox(f,textvariable=self.ch,values=self.channels).pack(side="left",fill="x",expand=True)
        ttk.Combobox(f,textvariable=self.combine,values=("max","mean","sum"),state="readonly",width=8).pack(side="right")
        self.form(self.body,[("Escala",self.scale),("Signo ±1",self.sign),("Offset",self.offset),("Mínimo",self.minimum),("Máximo",self.maximum),("Evidencia eje (hueso)",self.origin)])
        f=ttk.Frame(self.body);f.pack(fill="x")
        ttk.Label(f,text="Eje local").pack(side="left");ttk.Combobox(f,textvariable=self.axis,values=("X","Y","Z"),state="readonly",width=5).pack(side="left")
        ttk.Checkbutton(f,text="Eje verificado manualmente",variable=self.verified).pack(side="left")
        ttk.Checkbutton(f,text="Consentir cabeza/cuello",variable=self.head).pack(side="right")
        ttk.Label(self.body,text="Ángulos en radianes. Los huesos corporales están prohibidos; la cabeza no copia el cuaternión automáticamente.").pack(anchor="w")
        f=ttk.Frame(self.body);f.pack(fill="x")
        self.button(f,"Añadir",lambda:self.modify(False));self.button(f,"Reemplazar",lambda:self.modify(True));self.button(f,"Borrar",self.delete);self.button(f,"Validar y guardar",self.save);self.button(f,"Cancelar",self.win.destroy)
        self.refresh()
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i,e in enumerate(self.entries):
            target=(e["mesh"]+" / "+e["shape"]) if e["kind"]=="shape" else (e["armature"]+" / "+e["bone"]+" "+e["axis"])
            self.tree.insert("","end",iid=str(i),values=(target,", ".join(e["channels"]),e["combine"],f'{e["min"]}..{e["max"]}'))
        self.selected=None
    def target_changed(self,e=None):
        kind,owner,x=self.targets[self.target.get()]
        self.minimum.set(str(max(0.,x["min"]) if kind=="shape" else -1.));self.maximum.set(str(min(1.,x["max"]) if kind=="shape" else 1.))
        self.verified.set(False);self.origin.set("")
    def select(self,e=None):
        sel=self.tree.selection()
        if not sel:return
        self.selected=int(sel[0]);r=self.entries[self.selected]
        self.target.set(f"Morph | {r['mesh']} | {r['shape']}" if r["kind"]=="shape" else f"Hueso | {r['armature']} | {r['bone']}")
        self.ch.set(",".join(r["channels"]));self.combine.set(r["combine"])
        for v,k in ((self.scale,"scale"),(self.sign,"sign"),(self.offset,"offset"),(self.minimum,"min"),(self.maximum,"max")):v.set(str(r[k]))
        self.verified.set(r.get("verified_axis",False));self.axis.set(r.get("axis","X"));self.origin.set(r.get("origin",""))
    def modify(self,replace):
        require(self.target.get() in self.targets,"Seleccione destino")
        kind,owner,x=self.targets[self.target.get()]
        e={"kind":kind,"channels":[c.strip() for c in self.ch.get().split(",") if c.strip()],"combine":self.combine.get(),
           "scale":float(self.scale.get()),"sign":float(self.sign.get()),"offset":float(self.offset.get()),"min":float(self.minimum.get()),"max":float(self.maximum.get()),"origin":"manual"}
        if kind=="shape":e.update(mesh=owner,shape=x["name"])
        else:e.update(armature=owner,bone=x["name"],axis=self.axis.get(),verified_axis=self.verified.get(),origin=self.origin.get(),head=rig.normalized(x["name"]).startswith(("head","neck")))
        entries=copy.deepcopy(self.entries)
        if replace:require(self.selected is not None,"Seleccione fila");entries[self.selected]=e
        else:entries.append(e)
        test=copy.deepcopy(self.profile);test.update(entries=entries,confirmed=True,head_enabled=self.head.get())
        rig.validate_profile(test,self.info,self.channels);self.entries=entries;self.refresh()
    def delete(self):
        require(self.selected is not None,"Seleccione fila");del self.entries[self.selected];self.refresh()
    def save(self):
        p=copy.deepcopy(self.profile);p.update(entries=self.entries,confirmed=True,head_enabled=self.head.get())
        rig.validate_profile(p,self.info,self.channels);self.app.save_mapping(p);self.win.destroy()
