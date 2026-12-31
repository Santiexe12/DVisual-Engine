"""D'Visual Animation — editor de escritorio integrado con AnimationProject.
Todas las mutaciones llaman a la API de A; sin lógica de animación paralela.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import uuid
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog, messagebox
from tkinter.scrolledtext import ScrolledText

import numpy as np

from .controller import EditorBackend,FrameClock,JobRunner
from .timeline_view import TimelineView
from .viewport import Viewport
from .. import timeline
from ..project import default_profile
from ...reconstruction.skeleton import NAMES,INDEX
from ...paths import session_lock
from ...reconstruction.orientation import to_matrix,to_quat,axis_angle

BG="#111922"; PANEL="#192532"; FG="#e8eef7"; MUTED="#9aafc3"; ACCENT="#68cce8"; FIELD="#253446"
# W3: load the shared visual contract from the installed suite (also for direct entry).
for _suite_parent in Path(__file__).resolve().parents:
    if (_suite_parent / "workspace" / "studio.py").is_file():
        sys.path.insert(0,str(_suite_parent));break
from workspace.studio import StudioLook
LOOK=StudioLook('animation')
BG=LOOK.c['bg']; PANEL=LOOK.c['panel']; FG=LOOK.c['text']; MUTED=LOOK.c['muted']; ACCENT=LOOK.c['accent']; FIELD=LOOK.c['panel_hover']

STAGES={"prepare":"Preparando","inspect":"Inspeccionando rig","inspect_source":"Inspeccionando toma",
        "import_source":"Importando toma","mesh":"Cargando geometría","timeline":"Evaluando clips","retarget":"Transferencia",
        "cache":"Cargando evaluación","evaluate":"Evaluando pose","preview":"Preparando vista","blender_export":"Exportando con Blender",
        "export":"Exportado"}
ROOT_MODES={"Con desplazamiento":"root_motion","En sitio":"in_place"}
ROOT_LABEL={v:k for k,v in ROOT_MODES.items()}


def safe_id(name):
    s=re.sub("[^A-Za-z0-9_-]","_",name).strip("_-")[:42] or "clip"
    if s.lower() in ("con","prn","aux","nul") or re.fullmatch(r"(com|lpt)[0-9]",s,re.I):s="clip_"+s
    return s


def uid(prefix):
    return safe_id(prefix)+"_"+uuid.uuid4().hex[:8]


def euler_matrix(values):
    x,y,z=np.radians(np.asarray(values,float))
    if not np.isfinite([x,y,z]).all():raise ValueError("Rotación no finita")
    return axis_angle(np.array([0.,0.,1.]),z)@axis_angle(np.array([0.,1.,0.]),y)@axis_angle(np.array([1.,0.,0.]),x)


def style_window(window):
    s=ttk.Style(window);s.theme_use("clam")
    s.configure(".",background=PANEL,foreground=FG,fieldbackground=FIELD,font=LOOK.font(10),bordercolor="#304354",
                lightcolor="#304354",darkcolor="#18212c",troughcolor="#15202b",selectbackground="#315d76",selectforeground=FG)
    s.configure("TFrame",background=BG);s.configure("Panel.TFrame",background=PANEL)
    s.configure("TLabel",background=BG,foreground=FG)
    s.configure("Muted.TLabel",background=BG,foreground=MUTED,font=LOOK.font(9))
    s.configure("Title.TLabel",foreground=FG,background=BG,font=LOOK.font(18,"bold"))
    s.configure("Section.TLabel",foreground=ACCENT,background=BG,font=LOOK.font(10,"bold"))
    s.configure("TButton",padding=(6,4),relief="flat",background="#2d3c4d")
    s.map("TButton",background=[("active","#39556c"),("disabled","#202935")],foreground=[("disabled","#647585"),("!disabled",FG)])
    s.configure("Accent.TButton",background="#206684",foreground="#f1fbff")
    s.map("Accent.TButton",background=[("active","#29809e"),("disabled","#202935")])
    s.configure("TEntry",padding=4);s.configure("TCombobox",padding=4)
    s.map("TCombobox",fieldbackground=[("readonly",FIELD)],foreground=[("readonly",FG)])
    s.configure("TNotebook",background=BG,borderwidth=0)
    s.configure("TNotebook.Tab",padding=(9,6),background=PANEL)
    s.map("TNotebook.Tab",background=[("selected","#30526b")],foreground=[("selected",FG)])
    s.configure("Treeview",background="#182432",fieldbackground="#182432",foreground=FG,rowheight=26,borderwidth=0)
    s.configure("Treeview.Heading",background="#243447",foreground=MUTED)
    s.map("Treeview",background=[("selected","#2d5773")])
    s.configure("Horizontal.TProgressbar",background=ACCENT)
    window.configure(bg=BG)


class Form(tk.Toplevel):
    """Dialogo de campos etiquetados; cada valor afecta a una operación real."""
    def __init__(self,parent,title,fields):
        super().__init__(parent)
        self.transient(parent);self.title(title);self.configure(bg=BG);self.resizable(True,False)
        self.result=None;self.vars={}
        body=ttk.Frame(self,padding=14);body.pack(fill="both",expand=True)
        ttk.Label(body,text=title,style="Title.TLabel").grid(row=0,column=0,columnspan=3,sticky="w",pady=(0,10))
        first=None
        for row,field in enumerate(fields,1):
            key,label,initial,*opts=field
            opt=opts[0] if opts else {}
            ttk.Label(body,text=label).grid(row=row,column=0,sticky="w",padx=(0,8),pady=4)
            v=tk.StringVar(master=self,value=str(initial));self.vars[key]=v
            if "choices" in opt:
                widget=ttk.Combobox(body,textvariable=v,values=opt["choices"],state="readonly",width=34)
            else:widget=ttk.Entry(body,textvariable=v,width=34)
            widget.grid(row=row,column=1,sticky="ew",pady=4)
            if first is None:first=widget
            if "types" in opt:
                def select(var=v,types=opt["types"]):
                    path=filedialog.askopenfilename(parent=self,filetypes=types)
                    if path:var.set(path)
                ttk.Button(body,text="Examinar",command=select).grid(row=row,column=2,padx=(6,0))
        body.columnconfigure(1,weight=1)
        buttons=ttk.Frame(body);buttons.grid(row=len(fields)+1,column=0,columnspan=3,sticky="e",pady=(12,0))
        ttk.Button(buttons,text="Cancelar",command=self.destroy).pack(side="left",padx=3)
        ttk.Button(buttons,text="Aplicar",style="Accent.TButton",command=self.accept).pack(side="left",padx=3)
        self.bind("<Escape>",lambda e:self.destroy());self.bind("<Return>",lambda e:self.accept())
        self.grab_set();self.protocol("WM_DELETE_WINDOW",self.destroy)
        if first:first.focus_set()

    def accept(self):
        self.result={k:v.get() for k,v in self.vars.items()};self.destroy()


def form(parent,title,fields):
    dialog=Form(parent,title,fields);parent.wait_window(dialog);return dialog.result


def report_window(parent,title,data):
    w=tk.Toplevel(parent);w.title(title);w.geometry("850x580");w.configure(bg=BG)
    text=ScrolledText(w,bg=PANEL,fg=FG,insertbackground=FG,wrap="word",font=("Consolas",10),padx=16,pady=14,relief="flat")
    text.pack(fill="both",expand=True,padx=8,pady=8)
    text.insert("1.0",json.dumps(data,indent=2,ensure_ascii=False,default=str) if not isinstance(data,str) else data)
    text.configure(state="disabled")
    ttk.Button(w,text="Cerrar",command=w.destroy).pack(pady=(0,8))


class Editor:
    def __init__(self,window,*,core=None,session_ref=None,on_close=None,initial_project=None):
        self.w=window;self.core=core;self.session_ref=session_ref;self.on_close=on_close
        self.instance_lock=session_lock(Path.home()/"DVisual"/"animation-ui")
        self.instance_lock.__enter__()
        self.backend=EditorBackend();self.runner=JobRunner();self.clock=FrameClock()
        self.state=None;self.pending_callback=None;self.closing=False;self.closed=False;self.blender=""
        self.edit_buttons=[];self.project_buttons=[];self.clip_buttons=[];self._fill_library=False;self._suppress_select=False
        self.job_title="";self.force_fit=False
        self.w.title("D’Visual Engine · Animation");LOOK.size(self.w,1340,820,1160,700)
        style_window(window);LOOK.style(window)
        self.v={k:tk.StringVar(master=window,value=v) for k,v in {
            "project":"Sin proyecto","status":"Crea o abre un proyecto de animación.","time":"00:00.000  ·  0 f",
            "search":"","range":"Rango 0.000 – 0.000 s","rig_summary":"Sin personaje","joint":"hips",
            "mode":"Con desplazamiento","strength":"0.35","delta_x":"0","delta_y":"0","delta_z":"0",
            "prop":"","anchor_x":"0","anchor_y":"0","anchor_z":"0","effector":"left_hand","weight":"1",
            "blend":"0.08","op":"","coverage":"","quality":"","guitar":"C"}.items()}
        self.show_bones=tk.BooleanVar(master=window,value=True);self.selected_only=tk.BooleanVar(master=window,value=False);self.contact_orientation=tk.BooleanVar(master=window,value=False)
        self.build()
        self.w.protocol("WM_DELETE_WINDOW",self.close)
        self.w.bind("<Control-z>",lambda e:self.shortcut(self.undo))
        self.w.bind("<Control-y>",lambda e:self.shortcut(self.redo))
        self.w.bind("<space>",self.space)
        self.w.bind("<Left>",lambda e:self.key_step(e,-1));self.w.bind("<Right>",lambda e:self.key_step(e,1))
        self.refresh_buttons()
        self.tick_id=self.w.after(16,self.tick)
        if initial_project:self.open_project(initial_project)

    def shortcut(self,fn):
        if not self.runner.active:fn()
        return "break"

    def space(self,e):
        if isinstance(e.widget,(tk.Entry,ttk.Entry,ttk.Combobox,tk.Text)):return
        self.toggle();return "break"

    def key_step(self,e,delta):
        if isinstance(e.widget,(tk.Entry,ttk.Entry,ttk.Combobox,tk.Text)):return
        self.seek(self.clock.frame+delta);return "break"

    def btn(self,parent,text,command,group=None,accent=False,side="left",pad=3):
        b=ttk.Button(parent,text=text,width=0,command=lambda:self.invoke(command),style="Accent.TButton" if accent else "TButton")
        b.pack(side=side,padx=pad,pady=2)
        if group is not None:group.append(b)
        return b

    def invoke(self,fn):
        if self.closed:return
        try:fn()
        except Exception as exc:
            self.v["status"].set(str(exc));messagebox.showerror("Animation",str(exc),parent=self.w)

    def label(self,parent,text,style="Section.TLabel"):
        ttk.Label(parent,text=text,style=style,wraplength=205,justify="left").pack(anchor="w",pady=(10,4))

    def field(self,parent,label,key,choices=None,width=14,state="normal"):
        row=ttk.Frame(parent);row.pack(fill="x",pady=2)
        ttk.Label(row,text=label,width=11).pack(side="left")
        widget=ttk.Combobox(row,textvariable=self.v[key],values=choices,state="readonly",width=width) if choices is not None else ttk.Entry(row,textvariable=self.v[key],width=width,state=state)
        widget.pack(side="left",fill="x",expand=True)
        return widget

    def triple(self,parent,label,keys):
        ttk.Label(parent,text=label,style="Muted.TLabel").pack(anchor="w",pady=(5,2))
        r=ttk.Frame(parent);r.pack(fill="x")
        for axis,key in zip("XYZ",keys):
            ttk.Label(r,text=axis,style="Muted.TLabel").pack(side="left")
            e=ttk.Entry(r,textvariable=self.v[key],width=5)
            if getattr(tk,"_DV_QT",False):e.q.setMaximumWidth(60);e.q.setMinimumWidth(39)
            e.pack(side="left",fill="x",expand=True,padx=(1,4))

    def build(self):
        mast=LOOK.masthead(self.w,self)
        ttk.Label(mast,textvariable=self.v["project"],style="Muted.TLabel",padding=(8,0)).pack(side="left")
        header=LOOK.commands(self.w)
        self.btn(header,"Diagnóstico",self.diagnostics,side="right")
        self.btn(header,"Blender…",self.choose_blender,side="right")
        self.btn(header,"Abrir",self.open_project,side="right")
        self.btn(header,"Nuevo",self.new_project,accent=True,side="right")
        toolbar=LOOK.commands(self.w)
        self.btn(toolbar,"Importar toma",self.import_take,self.project_buttons)
        if self.core is not None and self.session_ref:
            self.btn(toolbar,"Toma de Motion",self.import_session,self.project_buttons)
        self.btn(toolbar,"Importar personaje",self.import_target,self.project_buttons)
        self.btn(toolbar,"Transferir movimiento",self.refresh,self.clip_buttons,accent=True)
        self.btn(toolbar,"↶ Deshacer",self.undo,self.project_buttons);self.undo_button=self.project_buttons[-1]
        self.btn(toolbar,"↷ Rehacer",self.redo,self.project_buttons);self.redo_button=self.project_buttons[-1]
        self.btn(toolbar,"Actualizar",self.refresh,self.project_buttons)
        self.btn(toolbar,"Exportar",self.export,self.clip_buttons,accent=True,side="right")
        self.btn(toolbar,"Informe",self.show_current_report,self.project_buttons,side="right")
        pane=ttk.Panedwindow(self.w,orient="horizontal");pane.pack(fill="both",expand=True,padx=10,pady=(4,6))
        left=ttk.Frame(pane,padding=(7,7),width=210,style="Panel.TFrame")
        center=ttk.Frame(pane,padding=(5,4),width=550)
        right=ttk.Frame(pane,padding=(5,5),width=288,style="Panel.TFrame")
        pane.add(left,weight=0);pane.add(center,weight=1);pane.add(right,weight=0); LOOK.panels(pane,default_ratios=(.18,.70))
        # Left: real clips, searchable and tagged.
        ttk.Label(left,text="Biblioteca",style="Title.TLabel").pack(anchor="w")
        ttk.Label(left,text="Buscar por nombre o etiqueta",style="Muted.TLabel").pack(anchor="w",pady=(6,0))
        search=ttk.Entry(left,textvariable=self.v["search"]);search.pack(fill="x",pady=(8,4));self.v["search"].trace_add("write",lambda *a:self.fill_library())
        library=ttk.Frame(left);library.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(library,columns=("duration","tag"),show="tree headings",selectmode="browse",height=10)
        self.tree.heading("#0",text="Clip");self.tree.column("#0",width=83,minwidth=65,stretch=True)
        self.tree.heading("duration",text="s");self.tree.column("duration",width=37,stretch=False)
        self.tree.heading("tag",text="Etiqueta");self.tree.column("tag",width=62,minwidth=40,stretch=True)
        ts=ttk.Scrollbar(library,orient="vertical",command=self.tree.yview);self.tree.configure(yscrollcommand=ts.set)
        ts.pack(side="right",fill="y");self.tree.pack(fill="both",expand=True)
        self.tree.bind("<<TreeviewSelect>>",self.select_clip)
        self.tree.bind("<Double-1>",lambda e:self.edit_clip() if self.clip() and not self.runner.active else None)
        self.label(left,"Clip seleccionado")
        row=ttk.Frame(left);row.pack(fill="x")
        self.btn(row,"Ajustes",self.edit_clip,self.clip_buttons);self.btn(row,"Duplicar",self.duplicate,self.clip_buttons)
        self.label(left,"Personaje")
        ttk.Label(left,textvariable=self.v["rig_summary"],wraplength=196,justify="left").pack(anchor="w")
        ttk.Label(left,textvariable=self.v["quality"],style="Muted.TLabel",wraplength=196,justify="left").pack(anchor="w",pady=5)
        # Center: real viewport and transport.
        from workspace.hud import command_strip
        split=ttk.Panedwindow(center,orient="vertical");split.pack(fill="both",expand=True)
        view_region=ttk.Frame(split);timeline_region=ttk.Frame(split)
        split.add(view_region,weight=3);split.add(timeline_region,weight=2)
        if getattr(tk,"_DV_QT",False):
            view_region.q.setMinimumHeight(110);timeline_region.q.setMinimumHeight(110)
        def initial_split():
            if not split.winfo_exists():return
            h=split.winfo_height()
            if getattr(tk,"_DV_QT",False):split.q.setSizes([round(h*.57),round(h*.43)])
            else:split.sashpos(0,round(h*.57))
        self.w.after(180,initial_split)
        viewbar=command_strip(view_region,LOOK.c,height=32,padx=0)
        self.btn(viewbar,"Cuerpo",lambda:self.viewport.fit("body"))
        self.btn(viewbar,"Rostro",lambda:self.viewport.fit("face"))
        self.btn(viewbar,"Mano I",lambda:self.viewport.fit("left_hand"))
        self.btn(viewbar,"Mano D",lambda:self.viewport.fit("right_hand"))
        ttk.Checkbutton(viewbar,text="Huesos",variable=self.show_bones,command=self.toggle_bones).pack(side="right",padx=5)
        self.viewport=Viewport(view_region,self.select_joint,self.anchor_picked);self.viewport.canvas.configure(width=320,height=160);self.viewport.pack(fill="both",expand=True,pady=(4,3))
        transport=command_strip(timeline_region,LOOK.c,height=32,padx=0)
        def control(text,fn,edit=True,accent=False,side="left"):
            button=tk.Button(transport,text=text,command=lambda:self.invoke(fn),bg=LOOK.c["button"] if accent else LOOK.c["panel_hover"],
                fg=LOOK.c["on_button"] if accent else FG,activebackground=LOOK.c["button_hover"] if accent else LOOK.c["active"],activeforeground=LOOK.c["on_button"] if accent else FG,disabledforeground=MUTED,
                bd=0,highlightthickness=0,padx=9,pady=5,font=LOOK.font(10),cursor="hand2")
            button.pack(side=side,padx=2,pady=2)
            if edit:self.clip_buttons.append(button)
            return button
        control("Inicio",lambda:self.seek(0));control("Ant.",lambda:self.seek(self.clock.frame-1))
        self.play_button=control("Reproducir",self.toggle,accent=True)
        control("Sig.",lambda:self.seek(self.clock.frame+1));control("Fin",lambda:self.seek(len(self.clock.times)-1))
        tk.Label(transport,textvariable=self.v["time"],font=("Consolas",10),bg=BG,fg=FG).pack(side="left",padx=8)
        control("+",lambda:self.timeline.zoom_by(1.5),edit=False,side="right")
        control("−",lambda:self.timeline.zoom_by(1/1.5),edit=False,side="right")
        timeline_actions=transport
        self.btn(timeline_actions,"IN",lambda:self.range_edge(0),self.clip_buttons)
        self.btn(timeline_actions,"OUT",lambda:self.range_edge(1),self.clip_buttons)
        self.btn(timeline_actions,"Recortar",self.trim_selected,self.clip_buttons)
        self.btn(timeline_actions,"Dividir",self.split,self.clip_buttons)
        self.btn(timeline_actions,"Velocidad",self.speed,self.clip_buttons)
        timeline_actions2=timeline_actions
        self.btn(timeline_actions2,"Repetir",self.repeat,self.clip_buttons)
        self.btn(timeline_actions2,"Invertir",self.reverse,self.clip_buttons)
        self.btn(timeline_actions2,"Unir",self.join,self.clip_buttons)
        self.btn(timeline_actions2,"+ Marca",self.marker,self.clip_buttons)
        ttk.Label(timeline_region,textvariable=self.v["range"],style="Muted.TLabel").pack(anchor="w")
        self.timeline=TimelineView(timeline_region,self.seek,self.range_changed,self.trim,self.select_track)
        self.timeline.pack(fill="both",expand=True)
        # Right inspector.
        self.tabs=ttk.Notebook(right);self.tabs.pack(fill="both",expand=True)
        adjustments=self.scrolling_tab("Ajustes");objects=self.scrolling_tab("Objetos");rig=self.scrolling_tab("Rig")
        self.build_adjustments(adjustments);self.build_objects(objects);self.build_rig(rig)
        footer=ttk.Frame(self.w,padding=(12,4));footer.pack(side="bottom",fill="x",before=pane)
        ttk.Label(footer,textvariable=self.v["status"],style="Muted.TLabel",wraplength=900).pack(side="left",fill="x",expand=True)
        self.progress=ttk.Progressbar(footer,mode="determinate",length=140,maximum=100);self.progress.pack(side="left",padx=8)
        self.cancel_button=self.btn(footer,"Cancelar trabajo",self.cancel);self.cancel_button.configure(state="disabled")

    def scrolling_tab(self,title):
        tab=ttk.Frame(self.tabs);self.tabs.add(tab,text=title)
        canvas=tk.Canvas(tab,bg=BG,highlightthickness=0,width=250,height=320)
        bar=ttk.Scrollbar(tab,orient="vertical",command=canvas.yview)
        bar.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True)
        canvas.configure(yscrollcommand=bar.set)
        body=ttk.Frame(canvas,padding=7);item=canvas.create_window(0,0,window=body,anchor="nw")
        body.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(item,width=e.width))
        return body

    def build_adjustments(self,p):
        self.label(p,"Articulación")
        self.joint_box=self.field(p,"Hueso","joint",NAMES)
        self.joint_box.bind("<<ComboboxSelected>>",lambda e:self.select_joint(self.v["joint"].get()))
        self.triple(p,"Rotación local relativa · grados",("delta_x","delta_y","delta_z"))
        r=ttk.Frame(p);r.pack(fill="x",pady=3)
        self.btn(r,"Key actual",lambda:self.add_key(False),self.clip_buttons,accent=True)
        self.btn(r,"Transición",lambda:self.add_key(True),self.clip_buttons)
        self.btn(p,"Mover raíz (m)…",self.root_key,self.clip_buttons,side="top")
        self.label(p,"Desplazamiento del personaje")
        mode=self.field(p,"Raíz","mode",list(ROOT_MODES))
        mode.bind("<<ComboboxSelected>>",lambda e:self.change_root())
        self.label(p,"Corrección")
        self.field(p,"Intensidad","strength")
        ttk.Checkbutton(p,text="Solo articulación seleccionada",variable=self.selected_only).pack(anchor="w",pady=2)
        self.btn(p,"Suavizar movimiento",self.smooth,self.clip_buttons,side="top")
        self.btn(p,"Fijar pie al suelo",self.feet,self.clip_buttons,side="top")
        self.label(p,"Ajustes guardados")
        self.op_box=self.field(p,"Operación","op",[])
        self.btn(p,"Quitar ajuste",self.remove_operation,self.clip_buttons,side="top")
        ttk.Label(p,text="Shift + arrastre en timeline: rango. Arrastra los bordes del clip para recortar.",style="Muted.TLabel",wraplength=242).pack(anchor="w",pady=(10,0))

    def build_objects(self,p):
        self.label(p,"Objeto y pista")
        self.prop_box=self.field(p,"Objeto","prop",[])
        self.btn(p,"Nuevo / clave de objeto…",self.prop_key,self.clip_buttons,side="top")
        self.btn(p,"Sustituir malla…",self.prop_mesh,self.clip_buttons,side="top")
        self.label(p,"Contacto sobre objeto")
        self.eff_box=self.field(p,"Efector","effector",["left_hand","right_hand","left_foot","right_foot"])
        self.triple(p,"Ancla local · metros sin escala",("anchor_x","anchor_y","anchor_z"))
        self.btn(p,"Elegir ancla en vista",self.pick_anchor,self.clip_buttons,side="top")
        self.field(p,"Peso","weight");self.field(p,"Fundido (s)","blend")
        ttk.Checkbutton(p,text="Orientación de ancla",variable=self.contact_orientation).pack(anchor="w")
        self.btn(p,"Mantener mano / pie",self.contact,self.clip_buttons,accent=True,side="top")
        self.label(p,"Guitarra · digitación")
        self.field(p,"Acorde","guitar",["C","G","Am","Em","Dm","F"])
        self.btn(p,"Aplicar acorde al rango…",self.guitar,self.clip_buttons,side="top")
        ttk.Label(p,text="La exportación guarda las pistas de los objetos en el NPZ separado.",style="Muted.TLabel",wraplength=242).pack(anchor="w",pady=(9,0))

    def build_rig(self,p):
        self.label(p,"Cobertura y mapeo")
        ttk.Label(p,textvariable=self.v["coverage"],wraplength=235,justify="left").pack(anchor="w",pady=5)
        tree_frame=ttk.Frame(p);tree_frame.pack(fill="both",expand=True)
        self.rig_tree=ttk.Treeview(tree_frame,columns=("bone","state"),show="tree headings",height=13,selectmode="browse")
        self.rig_tree.heading("#0",text="Semántica");self.rig_tree.column("#0",width=96,stretch=True)
        self.rig_tree.heading("bone",text="Hueso");self.rig_tree.column("bone",width=92,stretch=True)
        self.rig_tree.heading("state",text="Estado");self.rig_tree.column("state",width=60,stretch=False)
        sc=ttk.Scrollbar(tree_frame,orient="vertical",command=self.rig_tree.yview);self.rig_tree.configure(yscrollcommand=sc.set)
        sc.pack(side="right",fill="y");self.rig_tree.pack(fill="both",expand=True)
        self.btn(p,"Corregir asignación…",self.override,self.project_buttons,side="top")
        self.btn(p,"Ver evidencia",self.rig_report,self.project_buttons,side="top")

    def refresh_buttons(self):
        busy=self.runner.active
        for b in self.project_buttons:b.configure(state="normal" if self.state and not busy else "disabled")
        for b in self.clip_buttons:b.configure(state="normal" if self.clip() and not busy else "disabled")
        self.undo_button.configure(state="normal" if self.state and self.state.snapshot["can_undo"] and not busy else "disabled")
        self.redo_button.configure(state="normal" if self.state and self.state.snapshot["can_redo"] and not busy else "disabled")
        self.cancel_button.configure(state="normal" if busy else "disabled")
        self.timeline.busy=busy

    def clip(self):
        return self.state.snapshot["clips"].get(self.state.clip_id) if self.state and self.state.clip_id else None

    def ensure(self,clip=False,pose=False):
        if self.runner.active:raise ValueError("Espera o cancela el trabajo activo.")
        if not self.state:raise ValueError("Abre un proyecto.")
        if clip and not self.clip():raise ValueError("Selecciona un clip.")
        if pose and self.state.scene.pose is None:raise ValueError("La pose no está evaluada. Revisa el informe y actualiza.")

    def start_job(self,title,work,callback=None,fit=False):
        if self.runner.active:raise ValueError("Ya hay un trabajo activo.")
        self.clock.pause();self.play_button.configure(text="Reproducir")
        self.job_title=title;self.v["status"].set(title+"…");self.progress["value"]=0
        self.pending_callback=callback;self.force_fit=fit
        self.runner.start(work);self.refresh_buttons()

    def run(self,title,mutation=None,clip_id=None,fit=False,preserve=True):
        self.ensure()
        root=self.state.root;rev=self.state.snapshot["revision"]
        selected=self.state.clip_id if clip_id is None else clip_id
        before=float(self.clock.times[self.clock.frame]) if preserve and selected==self.state.clip_id else None
        blender=self.blender
        self.start_job(title,lambda c,p:self.backend.run(root,selected,expected=rev,mutation=mutation,blender=blender,cancelled=c,progress=p),
                       lambda st:self.install_state(st,before,fit),fit=fit)

    def cancel(self):
        self.runner.cancel();self.v["status"].set("Cancelando; esperando cierre seguro del trabajo…")

    def tick(self):
        if self.closed:return
        if self.runner.active:
            stage,f=self.runner.get_progress();self.progress["value"]=f*100
            if not self.runner.event.is_set():self.v["status"].set(self.job_title+" · "+STAGES.get(stage,stage))
            done=self.runner.poll()
            if done is not None:
                ok,data=done;cb=self.pending_callback;self.pending_callback=None;self.progress["value"]=100 if ok else 0
                if ok:
                    try:
                        if cb:cb(data)
                    except Exception as exc:self.v["status"].set(str(exc));messagebox.showerror("Animation",str(exc),parent=self.w)
                else:
                    msg,trace=data;self.v["status"].set(msg)
                    if not self.closing:messagebox.showerror("Animation",msg,parent=self.w)
                self.refresh_buttons()
                if self.closing:self.finish_close();return
        if self.clock.running:
            prev=self.clock.frame;i=self.clock.tick()
            if i!=prev:self.display_frame(i,True)
            if not self.clock.running:self.play_button.configure(text="Reproducir")
        self.tick_id=self.w.after(16,self.tick)

    def install_state(self,st,preserve=None,fit=False):
        previous=self.state;self.state=st;clip=self.clip()
        old_id=previous.clip_id if previous else None
        same=old_id==st.clip_id and previous is not None and previous.root==st.root
        self.clock.load(st.scene.times,clip["loop"] if clip else False,st.scene.report.get("fps",clip["fps"] if clip else 30),preserve if same else None)
        self.viewport.set_scene(st.scene,fit or not same or (previous.scene.rig_mesh is None and st.scene.rig_mesh is not None))
        self.timeline.set_clip(clip,st.snapshot["takes"],self.clock.times,keep=same)
        self.range_changed(*self.timeline.range)
        self.v["project"].set(f"{st.snapshot['project_id']} · revisión {st.snapshot['revision']} · guardado")
        self.fill_library();self.fill_rig()
        self.v["mode"].set(ROOT_LABEL[clip["root_mode"]] if clip else "Con desplazamiento")
        names=list(clip["props"]) if clip else []
        self.prop_box.configure(values=names)
        if self.v["prop"].get() not in names:self.v["prop"].set(names[0] if names else "")
        ops=[o["id"] for o in clip["operations"]] if clip else []
        self.op_box.configure(values=ops)
        if self.v["op"].get() not in ops:self.v["op"].set(ops[-1] if ops else "")
        self.v["quality"].set(f"{len(st.scene.times)} cuadros · {st.scene.report.get('fps',0):g} FPS" if st.scene.pose is not None else "Sin clip evaluado")
        self.display_frame(self.clock.frame)
        warnings=len(st.scene.warnings)+len(st.scene.report.get("warnings",[]))
        self.v["status"].set(st.error or (f"Listo · {warnings} avisos; consulte informe." if warnings else "Listo · cambios guardados en proyecto."))
        self.refresh_buttons()
        if st.error and not self.closing and not self.runner.event.is_set():messagebox.showwarning("Animation",st.error,parent=self.w)

    def fill_library(self):
        if not hasattr(self,"tree"):return
        self._suppress_select=True
        try:
            self.tree.delete(*self.tree.get_children())
            if not self.state:return
            q=self.v["search"].get().casefold().strip()
            for k,c in self.state.snapshot["clips"].items():
                if q not in (" ".join([k,c["name"],c["category"],*c["tags"]])).casefold():continue
                d=timeline.duration(c["timeline"],self.state.snapshot["takes"])
                self.tree.insert("","end",iid=k,text=c["name"],values=(f"{d:.2f}",", ".join(c["tags"]) or c["category"]))
            if self.state.clip_id and self.tree.exists(self.state.clip_id):
                self.tree.selection_set(self.state.clip_id);self.tree.see(self.state.clip_id)
        finally:self._suppress_select=False

    def fill_rig(self):
        self.rig_tree.delete(*self.rig_tree.get_children())
        target=self.state.snapshot["target"]
        if not target:self.v["rig_summary"].set("Sin personaje");self.v["coverage"].set("Importa un GLB/FBX con rig.");return
        proposal=target["proposal"]
        lines=[f"{k}: {v['mapped']}/{v['total']}" for k,v in proposal["coverage"].items()]
        blocked=proposal["blocked"]
        self.v["coverage"].set(" · ".join(lines)+("\nBloqueado: "+", ".join(map(str,blocked[:4])) if blocked else "\nListo para transferir"))
        self.v["rig_summary"].set(target["rig"]["armature"]+f" · {len(target['rig']['bones'])} huesos\n"+("Mapeo pendiente" if blocked else "Mapeo válido"))
        for r in proposal["rows"]:
            self.rig_tree.insert("","end",iid=r["semantic_id"],text=r["semantic_id"],values=(r["candidate"] or "—",r["status"]))

    def select_clip(self,e=None):
        if self._suppress_select or self.runner.active or not self.state:return
        selection=self.tree.selection()
        if selection and selection[0]!=self.state.clip_id:self.invoke(lambda:self.run("Cargando clip",clip_id=selection[0],preserve=False))

    def display_frame(self,i,follow=False):
        self.viewport.set_index(i);self.timeline.set_frame(i,follow)
        t=float(self.clock.times[i]);mins=int(t//60);sec=t-mins*60
        self.v["time"].set(f"{mins:02d}:{sec:06.3f} · {i+1}/{len(self.clock.times)} f")

    def seek(self,i):
        if self.runner.active:return
        self.clock.seek(i);self.play_button.configure(text="Reproducir");self.display_frame(self.clock.frame)

    def toggle(self):
        if self.runner.active or not self.state or self.state.scene.pose is None:return
        if self.clock.running:self.clock.pause()
        else:self.clock.play();self.display_frame(self.clock.frame)
        self.play_button.configure(text="Pausa" if self.clock.running else "Reproducir")

    def toggle_bones(self):
        self.viewport.bones=self.show_bones.get();self.viewport.request()

    def range_changed(self,a,b):
        self.v["range"].set(f"Rango {a:.3f} – {b:.3f} s")

    def range_edge(self,side):
        self.ensure(True,True);t=float(self.clock.times[self.clock.frame]);a,b=self.timeline.range
        self.timeline.set_range(t,b) if side==0 else self.timeline.set_range(a,t)
        self.range_changed(*self.timeline.range)

    def select_joint(self,joint):
        self.v["joint"].set(joint);self.viewport.set_selected(joint)
        for axis in "xyz":self.v["delta_"+axis].set("0")

    def select_track(self,tag):
        kind,name=tag.split(":",1)
        if kind=="op":self.v["op"].set(name);self.tabs.select(0)
        elif kind=="prop":self.v["prop"].set(name);self.tabs.select(1)

    def new_project(self):
        if self.runner.active:return
        folder=filedialog.askdirectory(parent=self.w,title="Carpeta que contendrá el nuevo proyecto")
        if not folder:return
        name=simpledialog.askstring("Nuevo proyecto","Identificador (letras, números, guion)",initialvalue="animation",parent=self.w)
        if not name:return
        root=Path(folder)/safe_id(name);identifier=safe_id(name);blender=self.blender
        self.start_job("Creando proyecto",lambda c,p:self.backend.run(root,None,create_id=identifier,blender=blender,cancelled=c,progress=p),
                       lambda st:self.install_state(st,fit=True))

    def open_project(self,path=None):
        if self.runner.active:return
        folder=path or filedialog.askdirectory(parent=self.w,title="Abrir carpeta que contiene animation.json")
        if not folder:return
        blender=self.blender
        self.start_job("Abriendo proyecto",lambda c,p:self.backend.run(folder,None,blender=blender,cancelled=c,progress=p),
                       lambda st:self.install_state(st,fit=True))

    def choose_blender(self):
        if self.runner.active:return
        path=filedialog.askopenfilename(parent=self.w,title="Ejecutable Blender")
        if path:self.blender=path;self.v["status"].set("Blender configurado para esta sesión.")

    def import_take(self):
        self.ensure()
        path=filedialog.askopenfilename(parent=self.w,title="Movimiento canónico o acción de rig",filetypes=[("Movimiento","*.npz *.fbx *.glb")])
        if not path:return
        rigged=Path(path).suffix.lower()!=".npz"
        fields=[("name","Nombre",Path(path).stem),("fps","FPS",30)]
        if rigged:fields.extend([("action","Acción (opcional)",""),("armature","Armature (opcional)",""),
                                 ("contract","rig.json (opcional)","",{"types":[("JSON","*.json")]}),
                                 ("profile","Perfil (opcional)","",{"types":[("JSON","*.json")]})])
        inp=form(self.w,"Importar toma",fields)
        if not inp:return
        take_id=uid("take");clip_id=uid(inp["name"]);fps=float(inp["fps"]);blender=self.blender
        profile=json.loads(Path(inp["profile"]).read_text(encoding="utf8")) if rigged and inp.get("profile") else None
        def mutate(p,c,pr):
            if rigged:p.import_rigged_animation(take_id,path,profile=profile,contract=inp["contract"] or None,
                                action=inp["action"] or None,armature=inp["armature"] or None,blender=blender,cancelled=c,progress=pr)
            else:p.import_take(take_id,path)
            p.create_clip(clip_id,take_id,name=inp["name"],fps=fps)
            return {"select_clip":clip_id}
        self.run("Importando movimiento",mutate,fit=True,preserve=False)

    def import_session(self):
        self.ensure()
        name=simpledialog.askstring("Toma Motion","Nombre del clip",initialvalue="captura",parent=self.w)
        if not name:return
        corrected=messagebox.askyesno("Movimiento","¿Importar correcciones de instrumento ya guardadas?\nNo si vas a recalcular la guitarra aquí.",parent=self.w)
        take_id=uid("take");clip_id=uid(name);core=self.core;session=self.session_ref
        def mutate(p,c,pr):
            p.import_take(take_id,core=core,session_ref=session,corrected=corrected);p.create_clip(clip_id,take_id,name=name)
            return {"select_clip":clip_id}
        self.run("Importando reconstrucción Motion",mutate,fit=True,preserve=False)

    def import_target(self):
        self.ensure()
        path=filedialog.askopenfilename(parent=self.w,title="Personaje rigged",filetypes=[("Personaje","*.glb *.fbx *.blend")])
        if not path:return
        folder=Path(path).parent; default_contract=folder/"rig.json"
        inp=form(self.w,"Importar personaje",[("contract","rig.json (opcional)",str(default_contract) if default_contract.is_file() else "",{"types":[("JSON","*.json")]}),
                 ("profile","Perfil (opcional)","",{"types":[("JSON","*.json")]}),("armature","Armature (opcional)","")])
        if not inp:return
        profile=json.loads(Path(inp["profile"]).read_text(encoding="utf8")) if inp["profile"] else None
        blender=self.blender
        self.run("Inspeccionando personaje",lambda p,c,pr:p.inspect_target(path,contract=inp["contract"] or None,profile=profile,
                 armature=inp["armature"] or None,blender=blender,cancelled=c,progress=pr),fit=True)

    def refresh(self):
        self.ensure()
        # Explicit refresh adopts external revision after user action; mutations remain guarded.
        root=self.state.root;clip_id=self.state.clip_id;blender=self.blender;t=float(self.clock.times[self.clock.frame])
        self.start_job("Actualizando evaluación",lambda c,p:self.backend.run(root,clip_id,blender=blender,cancelled=c,progress=p),
                       lambda st:self.install_state(st,t))

    def undo(self):
        self.ensure();self.run("Deshaciendo",lambda p,c,pr:p.undo())

    def redo(self):
        self.ensure();self.run("Rehaciendo",lambda p,c,pr:p.redo())

    def edit_clip(self):
        self.ensure(True);c=self.clip()
        inp=form(self.w,"Ajustes del clip",[("name","Nombre",c["name"]),("tags","Etiquetas separadas por coma",", ".join(c["tags"])),
          ("category","Categoría",c["category"]),("fps","FPS",c["fps"]),("root","Raíz",ROOT_LABEL[c["root_mode"]],{"choices":list(ROOT_MODES)}),
          ("loop","Bucle","Sí" if c["loop"] else "No",{"choices":["No","Sí"]}),("blend","Fundido de bucle (s)",c["loop_blend_s"])])
        if not inp:return
        cid=c["id"];kwargs=dict(name=inp["name"],tags=[x.strip() for x in inp["tags"].split(",") if x.strip()],
           category=inp["category"],fps=float(inp["fps"]),root_mode=ROOT_MODES[inp["root"]],loop=inp["loop"]=="Sí",loop_blend_s=float(inp["blend"]))
        self.run("Guardando clip",lambda p,ca,pr:p.edit_clip(cid,**kwargs))

    def duplicate(self):
        self.ensure(True);cid=self.clip()["id"];new=uid(cid+"_copy")
        self.run("Duplicando clip",lambda p,c,pr:(p.duplicate(cid,new),{"select_clip":new})[1],preserve=False)

    def trim(self,a,b):
        self.ensure(True);cid=self.clip()["id"]
        self.run("Recortando clip",lambda p,c,pr:p.transform(cid,"trim",start_s=float(a),end_s=float(b)),preserve=False)

    def trim_selected(self):
        a,b=self.timeline.range
        self.trim(a,b)

    def split(self):
        self.ensure(True,True);cid=self.clip()["id"];t=float(self.clock.times[self.clock.frame]);left=uid(cid+"_a");right=uid(cid+"_b")
        self.run("Dividiendo clip",lambda p,c,pr:(p.split(cid,t,left,right),{"select_clip":left})[1],preserve=False)

    def speed(self):
        self.ensure(True);factor=simpledialog.askfloat("Velocidad","Factor (1.0 = original)",initialvalue=1.0,minvalue=.05,maxvalue=20,parent=self.w)
        if factor is not None:
            cid=self.clip()["id"];self.run("Cambiando velocidad",lambda p,c,pr:p.transform(cid,"speed",factor=factor),preserve=False)

    def repeat(self):
        self.ensure(True);count=simpledialog.askinteger("Repetir","Número de repeticiones",initialvalue=2,minvalue=1,maxvalue=100,parent=self.w)
        if count is not None:
            cid=self.clip()["id"];self.run("Repitiendo clip",lambda p,c,pr:p.transform(cid,"repeat",count=count),preserve=False)

    def reverse(self):
        self.ensure(True);cid=self.clip()["id"];self.run("Invirtiendo clip",lambda p,c,pr:p.transform(cid,"reverse"),preserve=False)

    def join(self):
        self.ensure(True);cid=self.clip()["id"]
        options=list(self.state.snapshot["clips"])
        inp=form(self.w,"Unir movimientos",[("other","Segundo clip",options[0],{"choices":options}),("name","ID de nuevo clip",uid("join")),("fade","Transición (s)",.15)])
        if not inp:return
        new=safe_id(inp["name"])
        self.run("Uniendo clips",lambda p,c,pr:(p.join(cid,inp["other"],new,fade_s=float(inp["fade"])),{"select_clip":new})[1],preserve=False)

    def marker(self):
        self.ensure(True,True);name=simpledialog.askstring("Marcador","Nombre",parent=self.w)
        if name:
            cid=self.clip()["id"];t=float(self.clock.times[self.clock.frame]);self.run("Agregando marca",lambda p,c,pr:p.add_marker(cid,name,t))

    def change_root(self):
        if self.runner.active or not self.clip():return
        cid=self.clip()["id"];mode=ROOT_MODES[self.v["mode"].get()]
        self.run("Ajustando desplazamiento",lambda p,c,pr:p.edit_clip(cid,root_mode=mode))

    def operation(self,title,op):
        self.ensure(True,True);cid=self.clip()["id"];op={**op,"id":uid(op["kind"])}
        self.run(title,lambda p,c,pr:p.add_operation(cid,op))

    def smooth(self):
        a,b=self.timeline.range;strength=float(self.v["strength"].get())
        if not 0<=strength<=1:raise ValueError("Intensidad debe estar entre 0 y 1.")
        op={"kind":"smooth","start_s":a,"end_s":b,"strength":strength}
        if self.selected_only.get():op["joints"]=[self.v["joint"].get()]
        self.operation("Suavizando movimiento",op)

    def feet(self):
        a,b=self.timeline.range
        inp=form(self.w,"Fijar pie al suelo",[("ground","Altura suelo (vacío = estimar)",""),("clearance","Altura tobillo (m)","0.0"),
                 ("blend","Fundido (s)","0.08"),("min","Apoyo mínimo (s)","0.14")])
        if not inp:return
        op={"kind":"feet","start_s":a,"end_s":b,"ankle_clearance_m":float(inp["clearance"]),"blend_s":float(inp["blend"]),"min_contact_s":float(inp["min"])}
        if inp["ground"]:op["ground_y_m"]=float(inp["ground"])
        self.operation("Corrigiendo apoyo",op)

    def add_key(self,ranged):
        self.ensure(True,True);pose=self.state.scene.pose;joint=self.v["joint"].get()
        j=INDEX[joint];delta=euler_matrix([float(self.v["delta_"+axis].get()) for axis in "xyz"])
        q=pose["editor_local_quat_xyzw"];i=self.clock.frame;t=float(self.clock.times[i])
        if ranged:
            a,b=self.timeline.range;ia=self.clock.nearest(a);ib=self.clock.nearest(b)
            if ia==ib:raise ValueError("Marca un rango de al menos dos fotogramas.")
            start,end=map(float,self.clock.times[[ia,ib]])
            keys=[{"time_s":start,"quat_xyzw":q[ia,j].tolist()},{"time_s":end,"quat_xyzw":to_quat(to_matrix(q[ib,j])@delta).tolist()}]
        else:
            start=end=t;keys=[{"time_s":t,"quat_xyzw":to_quat(to_matrix(q[i,j])@delta).tolist()}]
        self.operation("Guardando rotación",{"kind":"keyframes","joint":joint,"start_s":start,"end_s":end,"keys":keys})
        for axis in "xyz":self.v["delta_"+axis].set("0")

    def root_key(self):
        self.ensure(True,True);pose=self.state.scene.pose;report=self.state.scene.report;i=self.clock.frame;t=float(self.clock.times[i])
        inp=form(self.w,"Mover raíz (desplazamiento relativo)",[(a,"Delta "+a+" (m destino)",0) for a in "XYZ"])
        if not inp:return
        delta=np.array([float(inp[a]) for a in "XYZ"])/float(report.get("body_ratio",1))
        value=pose["editor_root_position_m"][i]+delta
        self.operation("Editando raíz",{"kind":"keyframes","channel":"root","start_s":t,"end_s":t,"keys":[{"time_s":t,"position_m":value.tolist()}]})

    def remove_operation(self):
        self.ensure(True);oid=self.v["op"].get();cid=self.clip()["id"]
        if not oid:raise ValueError("Selecciona una operación guardada.")
        self.run("Quitando ajuste",lambda p,c,pr:p.reset_operation(cid,oid))

    def prop_key(self):
        self.ensure(True,True);clip=self.clip();cid=clip["id"];selected=self.v["prop"].get()
        t=float(self.clock.times[self.clock.frame]);old=clip["props"].get(selected)
        p0=self.state.scene.prop_markers(self.clock.frame).get(selected,self.state.scene.joint_positions(self.clock.frame)[INDEX["left_hand"]])
        fields=[("id","ID (nuevo o existente)",selected or uid("obj")),("mesh","Malla (opcional)","",{"types":[("Malla","*.glb *.fbx *.obj")]}),
                ("scale","Escala",old["scale"] if old else 1)]
        fields.extend((a,"Posición "+a+" (m)",round(float(v),4)) for a,v in zip("XYZ",p0))
        fields.extend((a,"Rotación "+a[-1]+" (°)",0) for a in ("rX","rY","rZ"))
        inp=form(self.w,"Clave de objeto en fotograma actual",fields)
        if not inp:return
        obj=safe_id(inp["id"]);old=clip["props"].get(obj)
        # Rotación introducida como delta sobre orientación evaluada, identidad en objeto nuevo.
        matrix=self.state.scene.pose.get("prop_"+obj+"_matrix")
        base=matrix[self.clock.frame,:3,:3] if matrix is not None else np.eye(3)
        rot=to_quat(base@euler_matrix([float(inp[a]) for a in ("rX","rY","rZ")])).tolist()
        keys=[k for k in old["keys"] if abs(k["time_s"]-t)>1e-7] if old else []
        keys.append({"time_s":t,"position_m":[float(inp[a]) for a in "XYZ"],"quat_xyzw":rot})
        keys.sort(key=lambda k:k["time_s"])
        self.v["prop"].set(obj);self.run("Guardando pista del objeto",lambda p,c,pr:p.set_prop(cid,obj,keys,mesh=inp["mesh"] or None,scale=float(inp["scale"])))

    def prop_mesh(self):
        self.ensure(True);obj=self.v["prop"].get();cid=self.clip()["id"]
        if obj not in self.clip()["props"]:raise ValueError("Selecciona un objeto.")
        path=filedialog.askopenfilename(parent=self.w,filetypes=[("Malla","*.glb *.fbx *.obj")])
        if path:self.run("Sustituyendo malla",lambda p,c,pr:p.replace_prop_mesh(cid,obj,path))

    def pick_anchor(self):
        self.ensure(True,True)
        if not self.viewport.renderer or not self.state.scene.prop_meshes:raise ValueError("Se requiere OpenGL y una malla de objeto. También puedes escribir coordenadas locales.")
        self.viewport.pick_anchor=True;self.v["status"].set("Haz clic sobre la superficie visible del objeto.")

    def anchor_picked(self,name,anchor):
        self.v["prop"].set(name)
        for axis,value in zip("xyz",anchor):self.v["anchor_"+axis].set(f"{value:.6f}")
        self.v["status"].set(f"Ancla capturada sobre {name}. Pulsa Mantener mano / pie para guardar.")

    def contact(self):
        self.ensure(True,True);obj=self.v["prop"].get();a,b=self.timeline.range
        if obj not in self.clip()["props"]:raise ValueError("Crea o selecciona un objeto.")
        if b<=a:raise ValueError("El contacto necesita un intervalo.")
        weight=float(self.v["weight"].get());blend=float(self.v["blend"].get())
        if not 0<=weight<=1 or not 0<=blend<=1:raise ValueError("Peso y fundido deben estar entre 0 y 1.")
        op={"kind":"contact","object_id":obj,"effector":self.v["effector"].get(),"anchor_m":[float(self.v["anchor_"+axis].get()) for axis in "xyz"],
            "start_s":a,"end_s":b,"weight":weight,"blend_s":blend,"priority":10}
        if self.contact_orientation.get():
            inp=form(self.w,"Orientación local del contacto",[(a,"Giro "+a+" (grados)",0) for a in "XYZ"])
            if not inp:return
            op["anchor_quat_xyzw"]=to_quat(euler_matrix([float(inp[a]) for a in "XYZ"])).tolist()
        self.operation("Corrigiendo contacto",op)

    def guitar(self):
        self.ensure(True,True);obj=self.v["prop"].get();a,b=self.timeline.range
        if obj not in self.clip()["props"]:raise ValueError("Crea o selecciona la guitarra.")
        if b<=a:raise ValueError("Marca un rango para el acorde.")
        example=Path(__file__).resolve().parents[4]/"configs"/"instrument_example.json"
        inp=form(self.w,"Digitación manual",[("profile","Perfil medido JSON",str(example),{"types":[("JSON","*.json")]}),("move","Corrección máxima (m)",.20)])
        if not inp:return
        profile=json.loads(Path(inp["profile"]).read_text(encoding="utf8"))
        self.operation("Corrigiendo digitación",{"kind":"guitar","object_id":obj,"profile":profile,"events":[{"type":"chord_hold","start_s":a,"end_s":b,
            "chord":self.v["guitar"].get(),"use_reference":True}],"settings":{"max_correction_m":float(inp["move"])}})

    def override(self):
        self.ensure();target=self.state.snapshot["target"]
        if not target:raise ValueError("Importa un personaje.")
        selected=self.rig_tree.selection();joint=selected[0] if selected else self.v["joint"].get()
        names=["(sin asignar)"]+[b["name"] for b in target["rig"]["bones"]]
        cur=target["proposal"]["mapping"].get(joint,"(sin asignar)")
        inp=form(self.w,"Corregir mapeo",[("joint","Semántica",joint,{"choices":NAMES}),("bone","Hueso destino",cur,{"choices":names})])
        if not inp:return
        override={inp["joint"]:None if inp["bone"]=="(sin asignar)" else inp["bone"]};fp=target["fingerprint"]
        self.run("Guardando mapeo",lambda p,c,pr:p.set_mapping(override,fingerprint=fp),fit=True)

    def rig_report(self):
        self.ensure();target=self.state.snapshot["target"]
        if not target:raise ValueError("Sin personaje.")
        report_window(self.w,"Evidencia de mapeo",target["proposal"])

    def show_current_report(self):
        self.ensure();s=self.state.scene
        report_window(self.w,"Evaluación",{"clip":self.state.clip_id,"evaluation":s.report,"preview_warnings":s.warnings,"last_error":self.state.error})

    def diagnostics(self):
        report_window(self.w,"Diagnóstico de Animation",self.viewport.diagnostic())

    def export(self):
        self.ensure(True,True);st=self.state;report=st.scene.report
        if st.snapshot["target"] and st.snapshot["target"]["proposal"]["blocked"]:
            raise ValueError("Corrige el mapeo del personaje antes de exportar.")
        formats=["glb","fbx","canonical"] if st.snapshot["target"] else ["canonical"]
        inp=form(self.w,"Exportar clip evaluado",[("fmt","Formato",formats[0],{"choices":formats})])
        if not inp:return
        output=filedialog.askdirectory(parent=self.w,title="Carpeta de exportación")
        if not output:return
        root=st.root;revision=st.snapshot["revision"];cid=st.clip_id;fp=report["fingerprint"];blender=self.blender
        def done(result):
            self.v["status"].set("Exportación terminada. "+str(len(result["files"]))+" archivos.")
            if not self.closing:report_window(self.w,"Informe de exportación",result)
        self.start_job("Exportando clip",lambda c,p:self.backend.export(root,revision,cid,fp,output,inp["fmt"],blender=blender,cancelled=c,progress=p),done)

    def close(self):
        if self.closed:return
        if self.runner.active:
            if not messagebox.askyesno("Trabajo activo","¿Cancelar el trabajo y cerrar cuando se liberen los archivos?",parent=self.w):return
            self.closing=True;self.cancel();return
        self.finish_close()

    def finish_close(self):
        if self.closed:return
        self.closed=True;self.clock.pause()
        try:self.w.after_cancel(self.tick_id)
        except tk.TclError:pass
        try:self.viewport.close()
        finally:self.instance_lock.__exit__(None,None,None)
        self.w.destroy()
        if self.on_close:self.on_close()


def main(argv=None):
    # Optional when this core is distributed independently of DVisual Engine.
    from pathlib import Path as _LocalePath
    import sys as _locale_sys
    _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
    if _locale_root is not None:
        if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
        from dvisual_i18n import install_ui
        install_ui()
    parser=argparse.ArgumentParser(description="D’Visual Animation Studio")
    parser.add_argument("project",nargs="?")
    args=parser.parse_args(argv)
    root=tk.Tk()
    try:Editor(root,initial_project=args.project)
    except Exception as exc:messagebox.showerror("Animation",str(exc),parent=root);root.destroy();return
    root.mainloop()


if __name__=="__main__":main()
