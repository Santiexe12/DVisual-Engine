"""Optimization Studio O2, standalone native Tk editor (Spanish)."""
from __future__ import annotations
import copy,os,sys,time
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from .. import profiles,preview
from ..studio import Studio,Jobs,EXT

BG="#101823"; PANEL="#192635"; DARK="#0c141e"; LINE="#304558"; TXT="#e5edf4"; MUTED="#9aafc2"; BLUE="#59bfe5"; GREEN="#72d8a6"; RED="#ff8587"; AMBER="#efbf76"
# W3: load the shared visual contract from the installed suite (also for direct entry).
for _suite_parent in Path(__file__).resolve().parents:
    if (_suite_parent / "workspace" / "studio.py").is_file():
        sys.path.insert(0,str(_suite_parent));break
from workspace.studio import StudioLook
LOOK=StudioLook('optimization')
BG=LOOK.c['bg']; PANEL=LOOK.c['panel']; DARK=LOOK.c['bg']; LINE=LOOK.c['border']; TXT=LOOK.c['text']; MUTED=LOOK.c['muted']; BLUE=LOOK.c['accent']; GREEN=LOOK.c['green']; RED=LOOK.c['danger']

LABELS={v["label"]:k for k,v in profiles.PROFILES.items()}
STATUS={"pending":"Pendiente","inspected":"Inspeccionado","processing":"Procesando","ready":"Listo","dirty":"Plan pendiente","failed":"Falló","cancelled":"Cancelado","interrupted":"Interrumpido"}
CATS={"Automática":"auto","Personaje":"character","Objeto":"prop","Vehículo":"vehicle","Edificio":"building","Vegetación":"vegetation","Escena":"scene"}
def fmt(n):return f"{int(n):,}".replace(",",".")
def mb(n):return f"{n/1024**2:.2f} MiB"

class App:
    def __init__(self,root,project=None):
        self.root=root;self.s=None;self.jobs=Jobs();self.active=None;self.r=None;self.result=None;self.plan=None;self.loading=False;self.dirty=False;self.closing=False;self.preview_pending=False
        self.render_after=None;self.plan_after=None;self.views={};self.loaded_signature=None;self.loaded_label="";self.preview_errors={};self.renderer=None;self.camera=None;self.editor_lock=None;self.frozen=[];self.job_selection=[];self.drag=None;self.frame=0;self.playing=False;self.last_play=0;self.photo=None;self.advanced_open=False
        root.title("D'Visual | Optimization Studio · O2");root.configure(bg=BG);LOOK.size(root,1440,860,1040,620)
        if sys.platform=="win32":
            try:
                # Use native DPI setting without modifying any machine settings.
                root.tk.call("tk","scaling",root.winfo_fpixels("1i")/72)
            except tk.TclError:pass
        self.style();LOOK.style(root,"panel");self.build();root.protocol("WM_DELETE_WINDOW",self.close);root.bind("<Control-s>",lambda e:self.save());root.bind("<Control-o>",lambda e:self.open_asset());root.bind("<Escape>",lambda e:self.cancel())
        if project:self.open_project(Path(project))
        root.after(85,self.poll)
    def style(self):
        s=ttk.Style(self.root);s.theme_use("clam")
        s.configure(".",background=PANEL,foreground=TXT,font=LOOK.font(10),fieldbackground=DARK,bordercolor=LINE,lightcolor=LINE,darkcolor=LINE,troughcolor=DARK,selectbackground="#28617b",selectforeground=TXT)
        s.configure("TFrame",background=PANEL);s.configure("TLabel",background=PANEL,foreground=TXT);s.configure("Muted.TLabel",foreground=MUTED)
        s.configure("TButton",padding=(9,6),background="#293d50",foreground=TXT,borderwidth=1);s.map("TButton",background=[("active","#3b5368"),("disabled",DARK)],foreground=[("disabled","#65788a")])
        s.configure("Accent.TButton",background="#247899",foreground="#ffffff",padding=(12,7));s.map("Accent.TButton",background=[("active","#3299be"),("disabled",DARK)])
        s.configure("TCombobox",fieldbackground=DARK,background="#293d50",foreground=TXT,arrowcolor=TXT,padding=4);s.map("TCombobox",fieldbackground=[("readonly",DARK)],foreground=[("readonly",TXT)])
        s.configure("Treeview",background=DARK,fieldbackground=DARK,foreground=TXT,rowheight=27,borderwidth=0);s.configure("Treeview.Heading",background="#26394a",foreground=MUTED,relief="flat",padding=(4,7))
        s.map("Treeview",background=[("selected","#1f5470")]);s.configure("TCheckbutton",background=PANEL,foreground=TXT);s.configure("Horizontal.TProgressbar",background=BLUE,troughcolor=DARK)
    def var(self,value=""):return tk.StringVar(self.root,value)
    def text(self,parent,value,size=10,color=TXT,bold=False,**kw):
        return tk.Label(parent,text=value,bg=parent.cget("bg") if isinstance(parent,(tk.Frame,tk.LabelFrame)) else PANEL,fg=color,font=LOOK.font(size,"bold" if bold else "normal"),anchor="w",**kw)
    def btn(self,p,t,fn,accent=False,**pack):
        b=ttk.Button(p,text=t,command=lambda:self.guard(fn),style="Accent.TButton" if accent else "TButton");b.pack(**pack);return b
    def bar(self,p):return tk.Frame(p,bg=PANEL)
    def combo(self,p,var,vals,fn=None,width=15):
        c=ttk.Combobox(p,textvariable=var,values=vals,state="readonly",width=width)
        if fn:c.bind("<<ComboboxSelected>>",lambda e:self.guard(fn))
        return c
    def build(self):
        header=LOOK.masthead(self.root,self)
        self.project_label=self.text(header,"  ·  Sin proyecto",10,MUTED);self.project_label.pack(side="left",padx=12)
        toolbar=LOOK.commands(self.root)
        self.btn(toolbar,"Lotes…",self.batch_window,side="right",padx=3)
        self.btn(toolbar,"Blender…",self.configure_blender,side="right");self.btn(toolbar,"Ayuda técnica",self.help,side="right",padx=4)
        for title,fn,accent in [("Proyecto…",self.choose_project,False),("Abrir activo",self.open_asset,False),("Agregar carpeta",self.add_folder,False),("Guardar",self.save,False),("Exportar…",self.export,True)]:
            self.btn(toolbar,title,fn,accent,side="left",padx=(0,4),pady=4)
        self.job_label=self.text(toolbar,"Listo",10,MUTED);self.job_label.pack(side="right",padx=8)
        body=ttk.Panedwindow(self.root,orient="horizontal");body.pack(fill="both",expand=True,padx=16)
        left=tk.Frame(body,bg=PANEL,width=260);center=tk.Frame(body,bg=PANEL,width=680);right=tk.Frame(body,bg=PANEL,width=340)
        body.add(left,weight=1);body.add(center,weight=5);body.add(right,weight=1);LOOK.panels(body)
        lh=self.bar(left);lh.pack(fill="x",padx=12,pady=12);self.text(lh,"Activos",13,TXT,True).pack(side="left");self.count=self.text(lh,"0",10,MUTED);self.count.pack(side="right")
        assetframe=self.bar(left);assetframe.pack(fill="both",expand=True,padx=8)
        self.assets=ttk.Treeview(assetframe,columns=("state",),show="tree headings",selectmode="extended");self.assets.heading("#0",text="Archivo");self.assets.heading("state",text="Estado");self.assets.column("#0",width=155,minwidth=90,stretch=True);self.assets.column("state",width=95,minwidth=80,stretch=False)
        asb=ttk.Scrollbar(assetframe,orient="vertical",command=self.assets.yview);self.assets.configure(yscrollcommand=asb.set);asb.pack(side="right",fill="y");self.assets.pack(side="left",fill="both",expand=True);self.assets.bind("<<TreeviewSelect>>",self.selection)
        for st,c in [("ready",GREEN),("failed",RED),("cancelled",AMBER),("dirty",AMBER),("processing",BLUE)]:self.assets.tag_configure(st,foreground=c)
        lb=self.bar(left);lb.pack(fill="x",padx=8,pady=8)
        self.btn(lb,"Inspeccionar",lambda:self.run("inspect"),side="left",fill="x",expand=True);self.btn(lb,"Recargar fuente",lambda:self.run("reload"),side="left",fill="x",expand=True,padx=(4,0))
        self.btn(left,"Reintentar fallidos",self.retry,fill="x",padx=8,pady=(0,8));self.btn(left,"Detalles / registro",self.details,fill="x",padx=8,pady=(0,10))
        centerhead=self.bar(center);centerhead.pack(fill="x",padx=12,pady=(10,4));self.text(centerhead,"Comparación",13,TXT,True).pack(side="left");self.view_status=self.text(centerhead,"Sin vista cargada",9,MUTED);self.view_status.pack(side="right")
        vr=LOOK.commands(center,padx=8)
        self.side=self.var("Original");self.combo(vr,self.side,["Original","Resultado"],self.schedule_render,10).pack(side="left",padx=(0,5))
        self.lod=self.var("LOD0");self.lod_box=self.combo(vr,self.lod,["LOD0"],self.preview_choice,6);self.lod_box.pack(side="left",padx=(0,5))
        self.part=self.var("Todas las piezas");self.part_box=self.combo(vr,self.part,["Todas las piezas"],self.schedule_render,15);self.part_box.pack(side="left",padx=(0,5),fill="x",expand=True)
        self.shading=self.var("Textura");self.combo(vr,self.shading,["Textura","Color","Arcilla"],self.schedule_render,8).pack(side="left",padx=(0,4))
        self.wire=tk.BooleanVar(value=False);ttk.Checkbutton(vr,text="Malla",variable=self.wire,command=self.schedule_render).pack(side="left");self.btn(vr,"Centrar",self.fit,side="right",padx=(4,0))
        self.canvas=tk.Canvas(center,bg=DARK,highlightthickness=1,highlightbackground=LINE,takefocus=True)
        from .view import AssetCamera
        from visual_core.ui import Controls
        self.camera=AssetCamera()
        self.tools=Controls(center,self.canvas,self.camera,"optimization",self.fit,self.schedule_render,lambda:setattr(self,"drag",None))
        self.tools.update("Datos")
        self.canvas.pack(fill="both",expand=True,padx=8,pady=3)
        self.canvas.bind("<Configure>",lambda e:self.schedule_render());self.canvas.bind("<Expose>",lambda e:self.schedule_render())
        for button in (1,2,3):
            self.canvas.bind(f"<ButtonPress-{button}>",self.start_drag);self.canvas.bind(f"<B{button}-Motion>",self.motion)
        self.canvas.bind("<MouseWheel>",lambda e:self.zoom(e.delta/120));self.canvas.bind("<Button-4>",lambda e:self.zoom(1));self.canvas.bind("<Button-5>",lambda e:self.zoom(-1))
        self.canvas.bind("<Key-plus>",lambda e:self.zoom(1));self.canvas.bind("<Key-minus>",lambda e:self.zoom(-1))
        anim=LOOK.commands(center,padx=8)
        self.clip=self.var("Pose actual");self.clip_box=self.combo(anim,self.clip,["Pose actual"],self.clip_choice,18);self.clip_box.pack(side="left",fill="x",expand=True,padx=(0,4))
        self.morph=self.var("Sin morph");self.morph_box=self.combo(anim,self.morph,["Sin morph"],self.morph_choice,14);self.morph_box.pack(side="left",fill="x",expand=True)
        self.play=ttk.Button(anim,text="Reproducir",command=self.play_toggle);self.play.pack(side="left",padx=4)
        self.btn(anim,"Cargar vista",self.request_preview,side="right")
        timeline=self.bar(center);timeline.pack(fill="x",padx=10,pady=(0,4));self.tlabel=self.text(timeline,"0 %",9,MUTED);self.tlabel.pack(side="right")
        self.time_var=tk.DoubleVar(value=0);self.timeline=ttk.Scale(timeline,from_=0,to=1,variable=self.time_var,command=self.seek);self.timeline.pack(side="left",fill="x",expand=True,padx=(0,8))
        self.note=self.text(center,"Órbita: izquierdo · Pan: medio/derecho · Zoom: rueda · Color base, no render PBR",9,MUTED,wraplength=600,justify="left");self.note.pack(fill="x",padx=12,pady=(0,6))
        metrics=self.bar(center);metrics.pack(fill="x",padx=8,pady=(0,8))
        self.stats=ttk.Treeview(metrics,columns=("before","after","budget"),show="tree headings",height=4);self.stats.heading("#0",text="Medición");self.stats.heading("before",text="Original");self.stats.heading("after",text="Resultado");self.stats.heading("budget",text="Meta / estado")
        for k,w in [("#0",150),("before",90),("after",90),("budget",140)]:self.stats.column(k,width=w,minwidth=60)
        self.stats.pack(fill="x")
        self.quality=self.text(center,"Calidad —   |   Presupuesto —",10,MUTED,True,wraplength=620,justify="left");self.quality.pack(fill="x",padx=12,pady=(0,8))
        # En alturas pequeñas el informe conserva su tabla, desplegable a demanda.
        self.compact_view=None
        def stats_visibility(show):
            self.show_metrics=show
            if show:
                metrics.pack(fill="x",padx=8,pady=(0,8))
                self.quality.pack(fill="x",padx=12,pady=(0,8))
            else:
                metrics.pack_forget()
                self.quality.pack_forget()
            toggle.configure(text="Ocultar cifras" if show else "Ver cifras")
        toggle=self.btn(centerhead,"Ocultar cifras",lambda:stats_visibility(not self.show_metrics),side="left",padx=5)
        self.show_metrics=True
        def layout_view(e):
            compact=e.height<560
            if compact!=self.compact_view:
                self.compact_view=compact
                if self.show_metrics==compact:stats_visibility(not compact)
        center.bind("<Configure>",layout_view,add="+")
        # Inspector scrolls at small DPI/window sizes; process button remains pinned.
        self.text(right,"Configuración",13,TXT,True).pack(fill="x",padx=12,pady=(12,5))
        scroll=tk.Canvas(right,bg=PANEL,highlightthickness=0,width=315);sb=ttk.Scrollbar(right,orient="vertical",command=scroll.yview);scroll.configure(yscrollcommand=sb.set)
        sb.pack(side="right",fill="y");scroll.pack(fill="both",expand=True)
        form=tk.Frame(scroll,bg=PANEL,padx=12,pady=4);self.inspector=form;win=scroll.create_window((0,0),window=form,anchor="nw")
        form.bind("<Configure>",lambda e:scroll.configure(scrollregion=scroll.bbox("all")));scroll.bind("<Configure>",lambda e:scroll.itemconfigure(win,width=e.width))
        def wheel(e):
            scroll.yview_scroll(-int(e.delta/120),"units");return "break"
        scroll.bind("<MouseWheel>",wheel);scroll.bind("<Button-4>",lambda e:scroll.yview_scroll(-2,"units"));scroll.bind("<Button-5>",lambda e:scroll.yview_scroll(2,"units"))
        self.profile=self.var("Móvil equilibrado");self.field(form,"Perfil de destino",self.combo(form,self.profile,[*LABELS,"Personalizado"],self.profile_changed))
        self.category=self.var("Automática");self.field(form,"Tipo de activo",self.combo(form,self.category,list(CATS),self.schedule_plan))
        self.target_kind=self.var("Automático");self.field(form,"Presupuesto geométrico",self.combo(form,self.target_kind,["Automático","Porcentaje","Triángulos"],self.schedule_plan))
        self.target=self.var("");self.field(form,"Objetivo (%, tris)",ttk.Entry(form,textvariable=self.target))
        self.texture=self.var("Perfil");self.field(form,"Resolución máxima de textura",self.combo(form,self.texture,["Perfil","Original","256","512","1024","2048","4096","8192"],self.schedule_plan))
        self.lods=self.var("Perfil");self.field(form,"Niveles adicionales",self.combo(form,self.lods,["Perfil","0","1","2","3"],self.schedule_plan))
        self.protect=tk.BooleanVar(value=True);ttk.Checkbutton(form,text="Proteger cara y manos",variable=self.protect,command=self.schedule_plan).pack(anchor="w",pady=(5,2))
        self.text(form,"Rig, acciones y morphs protegidos por defecto.",9,MUTED,wraplength=270,justify="left").pack(fill="x",pady=(2,5))
        self.btn(form,"Piezas / exclusiones…",self.parts,fill="x",pady=4)
        self.advanced_btn=self.btn(form,"Opciones avanzadas ▾",self.advanced,fill="x",pady=4)
        self.adv=tk.Frame(form,bg=PANEL)
        self.mat=self.var("");self.field(self.adv,"Meta de materiales (vacío = perfil)",ttk.Entry(self.adv,textvariable=self.mat))
        self.geo=tk.BooleanVar(value=True);self.tex=tk.BooleanVar(value=True);self.edge=tk.BooleanVar(value=True);self.orm=tk.BooleanVar(value=True);self.dedupe=tk.BooleanVar(value=True)
        for label,var in [("Reducir geometría",self.geo),("Reducir texturas",self.tex),("Proteger bordes / UV",self.edge),("Empaquetar ORM",self.orm),("Deduplicar texturas / materiales",self.dedupe)]:ttk.Checkbutton(self.adv,text=label,variable=var,command=self.schedule_plan).pack(anchor="w",pady=2)
        self.text(self.adv,"Atlas no disponible: conserva UV y materiales.",9,MUTED,wraplength=265,justify="left").pack(fill="x",pady=4)
        self.format_vars={f:tk.BooleanVar(value=f=="glb") for f in ("glb","fbx","obj","blend")}
        self.text(self.adv,"Formatos de salida",10,TXT,True).pack(fill="x",pady=3)
        ff=self.bar(self.adv);ff.pack(fill="x")
        for f,v in self.format_vars.items():ttk.Checkbutton(ff,text=f.upper(),variable=v,command=self.schedule_plan).pack(side="left")
        self.fbx=tk.BooleanVar(value=False);ttk.Checkbutton(self.adv,text="Aceptar límites PBR de FBX",variable=self.fbx,command=self.schedule_plan).pack(anchor="w")
        self.drop=tk.BooleanVar(value=False);ttk.Checkbutton(self.adv,text="Permitir quitar morphs solo en último LOD",variable=self.drop,command=self.schedule_plan).pack(anchor="w")
        self.text(self.adv,"Opción destructiva optativa; no afecta LOD0 ni la fuente.",9,MUTED,wraplength=265,justify="left").pack(fill="x",pady=4)
        self.plan_label=self.text(form,"Inspecciona un activo para calcular el plan.",10,MUTED,wraplength=275,justify="left");self.plan_label.pack(fill="x",pady=8)
        self.btn(form,"Copiar perfil a selección",self.apply_selection,fill="x",pady=(0,7))
        self.process_btn=self.btn(right,"Procesar selección",lambda:self.run("process"),True,fill="x",padx=12,pady=10)
        for v in (self.target,self.mat):v.trace_add("write",lambda *_:self.schedule_plan())
        foot=tk.Frame(self.root,bg=BG,padx=16,pady=8);foot.pack(side="bottom",fill="x",before=body)
        self.phase=self.text(foot,"Abre o crea un proyecto vacío.",10,MUTED);self.phase.pack(side="left",fill="x",expand=True)
        self.progress=ttk.Progressbar(foot,maximum=100,length=180);self.progress.pack(side="left",padx=10)
        self.btn(foot,"Cancelar",self.cancel,side="right")
    def field(self,p,label,w):
        self.text(p,label,9,MUTED).pack(fill="x",pady=(5,2));w.pack(fill="x")
    def guard(self,fn):
        try:return fn()
        except Exception as e:messagebox.showerror("Optimization Studio",str(e),parent=self.root)
    def idle(self):
        if self.jobs.busy or self.closing:raise RuntimeError("Hay un trabajo activo. Espera o cancélalo.")
    def selected(self):return list(self.assets.selection())
    def need(self):
        if not self.s:raise RuntimeError("Abre o crea un proyecto primero.")
        return self.s
    def choose_project(self):
        self.idle()
        p=filedialog.askdirectory(title="Selecciona proyecto existente o carpeta vacía")
        if p:self.open_project(Path(p))
    def open_project(self,p):
        self.idle()
        from ..util import lock,safe
        from ..core import Project
        if self.s and p.resolve()==self.s.root:return
        pr=Project(p,create=not (p/"project.json").is_file())
        newlock=lock(safe(pr.root,".editor.lock"));newlock.__enter__()
        try:new=Studio(pr.root)
        except Exception:
            newlock.__exit__(None,None,None);raise
        if self.editor_lock:self.editor_lock.__exit__(None,None,None)
        self.editor_lock=newlock;self.s=new;self.active=None;self.dirty=False;self.views={};self.loaded_signature=None;self.r=None;self.result=None;self.project_label.config(text="  ·  "+p.name);self.refresh_assets()
        if self.s.assets:
            key=next(iter(self.s.assets));self.assets.selection_set(key);self.selection()
        else:self.clear_display()
        self.phase.config(text="Proyecto abierto · fuente inmutable; usa Recargar fuente para actualizar.")
    def clear_display(self):
        self.loaded_label="";self.views={};self.loaded_signature=None;self.view_status.config(text="Sin vista cargada");self.plan_label.config(text="Inspecciona un activo para calcular el plan.");self.update_stats();self.schedule_render()
    def ensure_project(self):
        if not self.s:self.choose_project()
        return self.s
    def batch_window(self):
        from edie.modules.models.optimizador import App as Batch
        if getattr(self,'batch',None) and self.batch.window.winfo_exists():
            self.batch.window.lift()
            return
        window=tk.Toplevel(self.root)
        self.batch=Batch(window)
        window.title("D’Visual · Optimization Studio · Lotes")
        window.geometry("850x560")

    def configure_blender(self):
        self.idle()
        if not self.ensure_project():return
        p=filedialog.askopenfilename(title="Ejecutable Blender 4.2+ existente")
        if p:self.s.blender=p;self.s.save()
    def open_asset(self):
        self.idle()
        if not self.ensure_project():return
        paths=filedialog.askopenfilenames(title="Activos 3D",filetypes=[("Modelos 3D","*.glb *.gltf *.fbx *.obj *.blend"),("Todos","*.*")])
        ids=[]
        for p in paths:ids.append(self.s.add(p)["id"])
        if ids:self.refresh_assets();self.assets.selection_set(ids);self.assets.focus(ids[0]);self.selection();self.run("inspect")
    def add_folder(self):
        self.idle()
        if not self.ensure_project():return
        p=filedialog.askdirectory(title="Carpeta de activos")
        if not p:return
        recurse=messagebox.askyesno("Carpeta","¿Incluir subcarpetas?",parent=self.root)
        opts=self.s.assets[self.active] if self.active else {}
        # Copy global settings only; object IDs belong to one asset.
        override={k:v for k,v in opts.get("overrides",{}).items() if k not in ("protected","object_targets","importance")}
        items=self.s.add_folder(p,recurse,opts.get("profile","mobile_balanced"),override);self.refresh_assets()
        if items:self.assets.selection_set([a["id"] for a in items]);self.assets.focus(items[0]["id"]);self.selection()
        self.phase.config(text=f"{len(items)} activos agregados. Inspecciona o procesa la selección.")
    def refresh_assets(self):
        selected=self.selected();focus=self.assets.focus()
        for k in self.assets.get_children():self.assets.delete(k)
        if self.s:
            for key,a in self.s.assets.items():
                self.assets.insert("","end",iid=key,text=a["relative"],values=(STATUS.get(a["state"],a["state"]),),tags=(a["state"],))
            self.assets.selection_set([k for k in selected if k in self.s.assets])
            if focus in self.s.assets:self.assets.focus(focus)
        self.count.config(text=f"{len(self.s.assets) if self.s else 0} archivos")
    def selection(self,event=None):
        if self.jobs.busy:
            if self.selected()!=self.job_selection:self.assets.selection_set(self.job_selection)
            return
        if not self.s:return
        if self.dirty and self.active and not self.replan():
            self.assets.selection_set(self.active);return
        sel=self.selected();key=self.assets.focus() if self.assets.focus() in sel else (sel[0] if sel else None)
        if not key or key==self.active:return
        self.active=key;self.r=None;self.result=None;self.plan=None;self.clear_display();self.load_controls()
    def load_controls(self,keep_view=False):
        if not self.active:return
        a=self.s.assets[self.active];self.loading=True
        try:
            self.r=self.s.report(a);self.result=self.s.result(a)
            if self.r and self.result and self.r["source"]["content_hash"]!=self.result["source"]["content_hash"]:self.result=None
            o=a["overrides"];p=a["profile"];settings=profiles.resolve(p,o)
            self.profile.set("Personalizado" if any(k in o for k in ("triangles","ratio","max_texture","lods","materials")) else profiles.PROFILES[p]["label"])
            self.category.set(next(k for k,v in CATS.items() if v==settings["category"]))
            self.target_kind.set("Porcentaje" if settings.get("ratio") is not None else "Triángulos" if "triangles" in o and o["triangles"] is not None else "Automático")
            self.target.set(str(round(settings["ratio"]*100,4)) if settings.get("ratio") is not None else str(settings["triangles"] or "") if self.target_kind.get()=="Triángulos" else "")
            self.texture.set("Perfil" if "max_texture" not in o else str(o["max_texture"]) if o["max_texture"] else "Original")
            self.lods.set(str(len(o["lods"])) if "lods" in o else "Perfil")
            self.mat.set(str(o["materials"]) if o.get("materials") else "")
            for k,var in [("protect_face_hands",self.protect),("geometry",self.geo),("textures",self.tex),("protect_edges",self.edge),("pack_orm",self.orm),("dedupe",self.dedupe),("allow_fbx_material_loss",self.fbx)]:var.set(settings[k])
            self.drop.set(bool(settings["drop_morphs_lod"]))
            for f,v in self.format_vars.items():v.set(f in settings["formats"])
            meshes=self.r["meshes"] if self.r else [];clips=self.r["clips"] if self.r else []
            names=["Todas las piezas"]+[m["name"] for m in meshes];cl=["Pose actual"]+[c["name"] for c in clips];mo=["Sin morph"]+sorted({v["name"] for m in meshes for v in m["morphs"]})
            lv=[f"LOD{x['lod']}" for x in self.result["levels"]] if self.result else ["LOD0"]
            for var,box,vals in [(self.part,self.part_box,names),(self.clip,self.clip_box,cl),(self.morph,self.morph_box,mo),(self.lod,self.lod_box,lv)]:
                box.configure(values=vals)
                if not keep_view or var.get() not in vals:var.set(vals[0])
            self.plan=self.s.plan(a)
        finally:self.loading=False;self.dirty=False
        self.show_plan();self.update_stats()
    def profile_changed(self):
        if not self.active or self.jobs.busy:return
        a=self.s.assets[self.active]
        if self.profile.get()=="Personalizado":self.schedule_plan();return
        keep={k:v for k,v in a["overrides"].items() if k in ("protected","importance","object_targets")}
        self.s.set_options(a,LABELS[self.profile.get()],keep);self.load_controls(True)
    def schedule_plan(self):
        if self.loading or not self.active or self.jobs.busy:return
        self.dirty=True
        if self.plan_after:self.root.after_cancel(self.plan_after)
        self.plan_after=self.root.after(180,self.replan)
    def replan(self,show=False):
        self.plan_after=None
        if not self.active or self.jobs.busy:return False
        if not self.dirty:return True
        a=self.s.assets[self.active];p=LABELS.get(self.profile.get(),a["profile"]);o=copy.deepcopy(a["overrides"])
        try:
            for k in ("triangles","ratio","max_texture","lods","materials","drop_morphs_lod"):o.pop(k,None)
            o["category"]=CATS[self.category.get()]
            if self.target_kind.get()=="Porcentaje":o["ratio"]=float(self.target.get())/100
            elif self.target_kind.get()=="Triángulos":o["triangles"]=int(self.target.get())
            if self.texture.get()!="Perfil":o["max_texture"]=None if self.texture.get()=="Original" else int(self.texture.get())
            if self.lods.get()!="Perfil":
                n=int(self.lods.get());old=a["overrides"].get("lods");o["lods"]=old if old is not None and len(old)==n else ([.7,.4,.2] if p=="pc_high" else [.6,.3,.15] if p!="mobile_light" else [.5,.25,.125])[:n]
            if self.mat.get().strip():o["materials"]=int(self.mat.get())
            for k,v in [("protect_face_hands",self.protect),("geometry",self.geo),("textures",self.tex),("protect_edges",self.edge),("pack_orm",self.orm),("dedupe",self.dedupe),("allow_fbx_material_loss",self.fbx)]:o[k]=bool(v.get())
            o["formats"]=[k for k,v in self.format_vars.items() if v.get()]
            n=len(profiles.resolve(p,o)["lods"])
            if self.drop.get():
                if n==0:raise ValueError("Para quitar morphs debe existir un LOD lejano.")
                o["drop_morphs_lod"]=[n]
            # Keep canonical overrides stable; no semantic changes on save.
            defaults=profiles.resolve(p,{})
            o={k:v for k,v in o.items() if k not in defaults or defaults[k]!=v or k in ("triangles","ratio","max_texture","lods","materials")}
            self.s.set_options(a,p,o);self.dirty=False;self.plan=self.s.plan(a);self.assets.item(a["id"],values=(STATUS.get(a["state"],a["state"]),),tags=(a["state"],));self.show_plan();self.update_stats();return True
        except Exception as e:self.plan_label.config(text=str(e),fg=RED);self.plan=None;self.process_btn.state(["disabled"])
        return False
    def show_plan(self):
        self.process_btn.state(["!disabled"])
        if not self.plan:self.plan_label.config(text="Inspecciona para estimar; procesar también inspecciona.",fg=MUTED);return
        p=self.plan;tot=[sum(r["targets"][i] for r in p["objects"]) for i in range(p["levels"])]
        text=f"Objetivo solicitado: {fmt(p['requested_triangles'])} tris\nPlan estimado: "+" / ".join(fmt(x) for x in tot)
        if p["warnings"]:text+="\n"+"\n".join(p["warnings"])
        if self.result and not self.s.current(self.s.assets[self.active],self.result):text+="\nAjustes pendientes; el resultado anterior no se exportará."
        self.plan_label.config(text=text,fg=AMBER if p["warnings"] or (self.result and not self.s.current(self.s.assets[self.active],self.result)) else BLUE)
    def advanced(self):
        self.advanced_open=not self.advanced_open
        if self.advanced_open:self.adv.pack(fill="x",before=self.plan_label);self.advanced_btn.config(text="Opciones avanzadas ▴")
        else:self.adv.pack_forget();self.advanced_btn.config(text="Opciones avanzadas ▾")
    def parts(self):
        self.idle()
        if not self.r:raise RuntimeError("Inspecciona un activo primero.")
        a=self.s.assets[self.active];o=copy.deepcopy(a["overrides"]);w=tk.Toplevel(self.root);w.title("Piezas y protección");w.geometry("830x430");w.configure(bg=PANEL);w.transient(self.root);w.grab_set()
        t=ttk.Treeview(w,columns=("tris","target","reason"),show="tree headings",selectmode="extended")
        for k,lab,width in [("#0","Pieza",210),("tris","Tris",85),("target","Meta",85),("reason","Protección",380)]:t.heading(k,text=lab);t.column(k,width=width)
        t.pack(fill="both",expand=True,padx=10,pady=10)
        def refresh():
            t.delete(*t.get_children());p=profiles.build(self.r,a["profile"],o)
            collisions={n["id"] for n in self.r["nodes"] if n.get("possible_collision")}
            for row in p["objects"]:
                text="; ".join(row["reasons"]) or "Reducible"
                if row["id"] in o.get("importance",{}):text+=f" · Prioridad ×{o['importance'][row['id']]}"
                if row["id"] in collisions:text="Posible colisión · "+text
                t.insert("","end",iid=row["id"],text=row["name"],values=(fmt(row["before"]),fmt(row["targets"][0]),text))
        def protect(on):
            ids=set(o.get("protected",[]));ids.update(t.selection()) if on else ids.difference_update(t.selection());o["protected"]=sorted(ids);refresh()
        def target():
            n=simpledialog.askinteger("Meta por pieza","Triángulos objetivo (0 restablece)",parent=w,minvalue=0,maxvalue=20_000_000)
            if n is None:return
            if 0<n<4:messagebox.showwarning("Meta","Usa 0 o al menos 4 triángulos.",parent=w);return
            for k in t.selection():
                if n:o.setdefault("object_targets",{})[k]=n
                else:o.setdefault("object_targets",{}).pop(k,None)
            refresh()
        b=self.bar(w);b.pack(fill="x",padx=10,pady=8)
        self.btn(b,"Proteger selección",lambda:protect(True),side="left")
        def protect_collisions():
            ids={n["id"] for n in self.r["nodes"] if n.get("possible_collision") and n["id"] in t.get_children()}
            o["protected"]=sorted(ids|set(o.get("protected",[])));refresh()
        self.btn(b,"Colisiones",protect_collisions,side="left",padx=3);self.btn(b,"Quitar protección",lambda:protect(False),side="left",padx=4);self.btn(b,"Meta por pieza…",target,side="left")
        def importance():
            n=simpledialog.askfloat("Prioridad de pieza","Peso relativo 0.1 a 10 (1 = normal)",parent=w,minvalue=.1,maxvalue=10)
            if n is not None:
                for k in t.selection():o.setdefault("importance",{})[k]=n
                refresh()
        self.btn(b,"Prioridad…",importance,side="left",padx=3)
        def accept():self.s.set_options(a,a["profile"],o);w.destroy();self.load_controls(True)
        self.btn(b,"Aplicar",accept,True,side="right");refresh()
    def apply_selection(self):
        self.idle()
        if not self.active:return
        if not self.replan():return
        a=self.s.assets[self.active];global_opts={k:v for k,v in a["overrides"].items() if k not in ("protected","importance","object_targets")}
        for k in self.selected():
            other=self.s.assets[k]
            if k!=self.active:self.s.set_options(other,a["profile"],{**global_opts,**{k:v for k,v in other["overrides"].items() if k in ("protected","importance","object_targets")}})
        self.phase.config(text="Perfil global copiado; protecciones individuales conservadas.")
    def save(self):
        self.idle()
        if self.s:
            if self.active and not self.replan():return
            self.s.save();self.phase.config(text="Proyecto guardado.")
    def run(self,mode,ids=None):
        self.idle();self.need();ids=ids or self.selected()
        if not ids:raise RuntimeError("Selecciona uno o varios activos.")
        if self.active and self.plan_after:
            self.root.after_cancel(self.plan_after);self.plan_after=None
            if not self.replan() and mode in ("process","retry"):return
        if mode=="process" and self.active and self.active in ids and not self.replan():return
        if mode=="reload" and not messagebox.askyesno("Recargar","¿Inspeccionar los archivos externos actuales? El resultado anterior seguirá guardado.",parent=self.root):return
        if mode in ("process","retry") and any(self.s.assets[k]["overrides"].get("drop_morphs_lod") or self.s.assets[k]["overrides"].get("allow_fbx_material_loss") for k in ids):
            if not messagebox.askyesno("Confirmar opciones","Se han aceptado pérdidas explícitas en un LOD lejano o limitaciones FBX. ¿Procesar?",parent=self.root):return
        self.start(mode,lambda tick,cancel:self.s.run(ids,mode,tick,cancel))
    def retry(self):
        self.idle();ids=self.need().retry_ids()
        if not ids:raise RuntimeError("No hay activos fallidos.")
        self.run("retry",ids)
    def export(self):
        self.idle();self.need();ids=self.selected()
        if not ids:raise RuntimeError("Selecciona activos con un resultado confirmado.")
        if self.active and not self.replan():return
        for k in ids:
            if not self.s.current(self.s.assets[k]):raise RuntimeError("No hay resultado válido para el plan actual: "+self.s.assets[k]["relative"])
        parent=filedialog.askdirectory(title="Carpeta que recibirá el nuevo paquete")
        if not parent:return
        name=simpledialog.askstring("Paquete","Nombre de carpeta nueva",initialvalue="DVisual_exportados",parent=self.root)
        if not name:return
        if Path(name).name!=name or name in (".",".."):raise RuntimeError("Nombre de carpeta no válido.")
        fmt=simpledialog.askstring("Formato","all / glb / fbx / obj / blend",initialvalue="all",parent=self.root)
        if fmt is None:return
        fmt=fmt.strip().lower()
        if fmt not in ("all","glb","fbx","obj","blend"):raise RuntimeError("Formato no válido.")
        structure=messagebox.askyesno("Estructura","¿Conservar subcarpetas relativas?",parent=self.root)
        self.start("export",lambda tick,cancel:self.s.export(ids,Path(parent)/name,None if fmt=="all" else fmt,structure,tick,cancel))
    def start(self,name,fn):
        self.playing=False;self.play.config(text="Reproducir");self.job_label.config(text="Trabajo activo",fg=BLUE);self.progress["value"]=0
        self.job_selection=self.selected();self.frozen=[]
        def freeze(w):
            for c in w.winfo_children():
                if isinstance(c,(ttk.Button,ttk.Combobox,ttk.Entry,ttk.Checkbutton)) and not c.instate(["disabled"]):
                    c.state(["disabled"]);self.frozen.append(c)
                freeze(c)
        freeze(self.inspector);self.jobs.start(name,fn);self.process_btn.state(["disabled"])
    def cancel(self):
        if self.jobs.busy:self.jobs.cancel();self.phase.config(text="Cancelando de forma segura…")
    def clip_choice(self):
        if self.clip.get()!="Pose actual":self.morph.set("Sin morph")
        self.preview_choice()
    def morph_choice(self):
        if self.morph.get()!="Sin morph":self.clip.set("Pose actual")
        self.preview_choice()
    def preview_choice(self):
        self.playing=False;self.play.config(text="Reproducir");self.view_status.config(text="Pulsa Cargar vista para actualizar",fg=AMBER);self.update_stats()
    def signature(self):
        return (self.active,self.r["report_hash"] if self.r else None,self.result["result_hash"] if self.result else None,int(self.lod.get()[3:]),self.clip.get(),self.morph.get())
    def request_preview(self):
        self.idle()
        if not self.r:raise RuntimeError("Inspecciona primero.")
        signature=self.signature()
        if self.loaded_signature==signature and self.views and not self.preview_errors:self.schedule_render();return
        try:
            from .view import SurfaceRenderer,bounds,gl
        except Exception as e:raise RuntimeError("El visor requiere NumPy y OpenGL del entorno Motion existente. "+str(e))
        r=self.r;result=self.result;lod=signature[3];clip=None if signature[4]=="Pose actual" else signature[4];morph=None if signature[5]=="Sin morph" else signature[5]
        if morph:clip=None
        def task(tick,cancel):
            data={};errors={};steps=2 if result else 1
            for i,(name,x) in enumerate([("Original",None)]+([("Resultado",result)] if result else [])):
                if cancel():
                    errors[name]="Cancelado";break
                try:
                    pair=preview.fetch(self.s.project,r,result=x,lod=lod,clip=clip,morph=morph,blender=self.s.blender,progress=lambda p,v:tick(name,p,v,(i+v)/steps),cancelled=cancel);data[name]=preview.load(pair)
                except Exception as e:errors[name]=str(e)
            return signature,data,errors
        self.start("preview",task)
    def ensure_renderer(self):
        from .view import SurfaceRenderer,AssetCamera
        if self.camera is None:self.camera=AssetCamera()
        if self.renderer is None:
            if getattr(tk,"_DV_QT",False):self.canvas.native_gl(True)
            self.renderer=SurfaceRenderer(self.canvas.winfo_id() if sys.platform=="win32" else None)
            self.tools.update(self.renderer.pipeline.tier)
    def fit(self):
        if not self.views:return
        from .view import bounds
        asset=self.views.get("Original") or next(iter(self.views.values()))
        part="" if self.part.get()=="Todas las piezas" else self.part.get()
        index=round(self.time_var.get()*(len(asset[0]["frames"])-1))
        self.camera.fit(bounds(asset,part,index),aspect=self.canvas.winfo_width()/max(1,self.canvas.winfo_height()));self.schedule_render()
    def schedule_render(self):
        if not self.closing and self.render_after is None:self.render_after=self.root.after(self.tools.delay,self.render)
    def render(self):
        self.render_after=None
        if self.closing:return
        self.canvas.delete("all");w=self.canvas.winfo_width();h=self.canvas.winfo_height()
        if w<5 or h<5:return
        asset=self.views.get(self.side.get())
        if not asset:
            if getattr(tk,"_DV_QT",False):self.canvas.native_gl(False)
            if self.renderer and not self.views:self.renderer.clear_textures()
            self.tools.update("Datos")
            self.canvas.create_text(w/2,h/2,text=self.preview_errors.get(self.side.get(),"Inspecciona y carga una vista\npara comparar el modelo."),width=max(120,w-45),fill=MUTED,font=LOOK.font(12),justify="center");return
        try:
            self.tools.start()
            self.ensure_renderer()
            if getattr(tk,"_DV_QT",False) and self.renderer.ctx.direct:self.canvas.native_gl(True)
            self.tools.update(self.renderer.pipeline.tier)
            rw,rh=self.tools.target(w,h,self.renderer.ctx.direct)
            self.render_height=rh
            part="" if self.part.get()=="Todas las piezas" else self.part.get()
            index=round(self.time_var.get()*(len(asset[0]["frames"])-1))
            image=self.renderer.draw_asset(asset,index,self.camera,rw,rh,part=part,wire=self.wire.get(),mode={"Textura":"texture","Color":"color","Arcilla":"clay"}[self.shading.get()])
            self.tools.sample()
            if image is not None:
                ih,iw=image.shape[:2];self.photo=tk.PhotoImage(data=f"P6\n{iw} {ih}\n255\n".encode()+image.tobytes(),format="PPM");self.canvas.create_image(w/2,h/2,image=self.photo)
            self.view_status.config(text=self.loaded_label+(" · ajustes de vista pendientes" if self.loaded_signature!=self.signature() else ""),fg=AMBER if self.loaded_signature!=self.signature() else BLUE)
            groups=[g for g in asset[0]["frames"][index] if not part or g["part"]==part]
            triangles=sum(g["vertices"]//3 for g in groups)
            mapped=any(g["uv"] and g["material"]["texture"] for g in groups)
            info="UV y color base" if mapped else "Sin textura base"
            if not groups:info="Pieza ausente en esta vista"
            self.note.config(text=f"{self.side.get()} · {fmt(triangles)} triángulos en vista · {info} · "+" · ".join(asset[0]["warnings"]))
        except Exception as e:
            if self.renderer:
                self.renderer.close();self.renderer=None
            if getattr(tk,"_DV_QT",False):self.canvas.native_gl(False)
            self.tools.update("Sin GL")
            self.canvas.create_text(w/2,h/2,text="Visor no disponible: "+str(e),width=max(120,w-45),fill=RED,font=LOOK.font(11),justify="center")
    def start_drag(self,e):self.canvas.focus_set();self.drag=(e.x,e.y,e.num)
    def motion(self,e):
        if self.camera is None or not self.drag:return
        self.tools.moving();x,y,b=self.drag;self.drag=(e.x,e.y,b)
        if b==1:self.camera.orbit(e.x-x,e.y-y)
        else:self.camera.pan(e.x-x,e.y-y,getattr(self,"render_height",self.canvas.winfo_height()))
        self.schedule_render()
    def zoom(self,n):
        if self.camera:self.camera.zoom(n);self.schedule_render()
    def seek(self,value):
        a=self.views.get(self.side.get());f=float(value)
        if a:
            fractions=a[0]["fractions"];idx=round(f*(len(fractions)-1));f=fractions[idx]
            d=a[0]["duration_s"];self.tlabel.config(text=f"{round(f*100)} % · {f*d:.2f} s" if d else f"{round(f*100)} %")
        else:self.tlabel.config(text=f"{round(f*100)} %")
        self.schedule_render()
    def play_toggle(self):
        a=self.views.get(self.side.get())
        if not a or len(a[0]["frames"])<2:return
        self.playing=not self.playing;self.play.config(text="Pausar" if self.playing else "Reproducir");self.last_play=time.monotonic()
    def update_stats(self):
        self.stats.delete(*self.stats.get_children());self.stats.heading("after",text="Resultado "+self.lod.get())
        if not self.r:self.quality.config(text="Calidad —   |   Presupuesto —",fg=MUTED);return
        r=self.r;l=next((x for x in self.result["levels"] if x["lod"]==int(self.lod.get()[3:])),None) if self.result else None
        b=r["totals"];a=l["after"] if l else {};budget=l["budget"] if l else {}
        def add(label,bv,av,status="—"):self.stats.insert("","end",text=label,values=(bv,av,status))
        req=self.plan["requested_triangles"] if self.plan else None
        add("Triángulos",fmt(b["triangles"]),fmt(a["triangles"]) if l else "—",f"{l['reduction_pct']:.1f}% · meta {fmt(l['target_triangles'])}" if l else fmt(req) if req else "—")
        add("Materiales",fmt(b["material_count"]),fmt(a["material_count"]) if l else "—","OK" if budget.get("materials_met") else "Fuera" if l else "—")
        add("Texturas únicas",fmt(b["image_content_count"]),fmt(a["image_content_count"]) if l else "—","OK" if budget.get("textures_met") else "Fuera" if l else "—")
        add("GPU tex. estimada",mb(r["memory"]["estimated_gpu_rgba8_mips_bytes"]),mb(l["memory"]["estimated_gpu_rgba8_mips_bytes"]) if l else "—","RGBA8 + mipmaps")
        # Disk is separate from VRAM; package includes all LODs, not simultaneous triangles.
        disk=mb(sum(x["bytes"] for x in self.result["files"])) if self.result else "—"
        valid=self.result["validation"] if self.result else {};current=self.s.current(self.s.assets[self.active],self.result) if self.result else False
        msg=f"Calidad: {'verificada' if valid.get('valid') else '—'}  |  Presupuesto {self.lod.get()}: {'cumplido' if l and all(budget.values()) else 'no cumplido' if l else '—'} · Global: {'OK' if valid.get('budget_met') else 'fuera' if self.result else '—'}\nDisco original: {mb(sum(x['bytes'] for x in r['source']['files']))} · Paquete todos LOD: {disk}"
        if self.result and not current:msg+=" · resultado anterior"
        context=self.s.assets[self.active]
        if context.get("result") and not self.result:msg+=" · Resultado previo de otra fuente conservado; vuelve a procesar."
        if context.get("error"):msg+="\n"+context["error"]
        self.quality.config(text=msg,fg=RED if context.get("error") else AMBER if self.result and (not valid.get("budget_met") or not current) else GREEN if self.result else MUTED)
    def details(self):
        self.need()
        w=tk.Toplevel(self.root);w.title("Detalle técnico y registro");w.geometry("820x570");w.configure(bg=PANEL)
        t=tk.Text(w,bg=DARK,fg=TXT,insertbackground=TXT,wrap="word",padx=12,pady=12,font=("Consolas",10));t.pack(fill="both",expand=True,padx=10,pady=10)
        lines=[]
        for k in self.selected():
            a=self.s.assets[k];lines += [a["relative"],f"Estado: {STATUS.get(a['state'],a['state'])}",a.get("error",""),a.get("last_log","")]
            r=self.s.report(a);rs=self.s.result(a)
            if a.get("last_log"):
                from ..util import safe
                try:
                    with safe(self.s.root,a["last_log"]).open("rb") as f:
                        f.seek(max(0,os.fstat(f.fileno()).st_size-4000));lines += [f.read().decode("utf-8","replace")]
                except Exception:pass
            if r:
                lines += ["Texturas de fuente:"]+[f"{i['name']} · {i['width']}×{i['height']}" for i in r["images"]]
                lines += ["Alertas de fuente:"]+r.get("risks",[])
            if rs:
                for l in rs["levels"]:
                    lines += [f"LOD{l['lod']}: {fmt(l['after']['triangles'])} triángulos.",*l.get("warnings",[])]
                    lines += [f"{i['name']} · {i['width']}×{i['height']}" for i in l["images"]]
                    for row in l["objects"]:lines += [row["name"]+": "+("; ".join(row.get("protected_reasons",[])) or "sin bloqueo")]
                lines += [f"Registro Blender: jobs/{rs['id']}/blender.log"]
            lines+=[""]
        t.insert("1.0","\n".join(lines));t.configure(state="disabled")
    def help(self):
        messagebox.showinfo("Optimization Studio","Proyecto → Abrir activo → Ajustar perfil → Procesar → Cargar vista → Exportar.\n\nCtrl+O abre, Ctrl+S guarda, Esc cancela. Selección múltiple con Ctrl/Shift.\n\nClip: 9 muestras reales, morph: 0/100 % aislado. Vista previa no PBR; no se garantiza compatibilidad automática en motores. Consulta docs/GUIA_O2.md.",parent=self.root)
    def poll(self):
        import queue
        while True:
            try:event,args=self.jobs.events.get_nowait()
            except queue.Empty:break
            if event=="progress":
                key,phase,v,overall=args;self.progress["value"]=overall*100
                name=self.s.assets.get(key,{}).get("relative",key) if self.s else key
                phase={"import":"Importando","audit":"Auditando","inspect":"Inspección","cache_inspection":"Informe en caché","cache_result":"Resultado en caché","cache_preview":"Vista en caché","preview":"Vista evaluada","complete":"Validación terminada","export":"Exportando","ready":"Listo","dirty":"Plan pendiente","failed":"Falló","cancelled":"Cancelado"}.get(phase,phase)
                self.phase.config(text=f"{str(name)[:42]} · {phase} · {round(v*100)}%")
            elif event=="error":
                for c in self.frozen:c.state(["!disabled"])
                self.frozen=[]
                self.job_label.config(text="Error",fg=RED);self.phase.config(text=args[1]);self.process_btn.state(["!disabled"])
            else:
                name,data=args
                for c in self.frozen:c.state(["!disabled"])
                self.frozen=[];self.job_label.config(text="Listo",fg=MUTED);self.process_btn.state(["!disabled"])
                if name=="preview":
                    sig,views,errors=data
                    if views:
                        changed=self.loaded_signature is None or self.loaded_signature[0]!=sig[0]
                        if self.renderer:self.renderer.clear_textures()
                        self.views=views;self.loaded_signature=sig;self.loaded_label=f"{'LOD'+str(sig[3]) if 'Resultado' in views else 'Original'} · {sig[5] if sig[5]!='Sin morph' else sig[4]}"
                        self.preview_errors=errors
                        if changed:
                            try:self.fit()
                            except Exception as e:self.phase.config(text=str(e))
                        self.schedule_render()
                    else:self.preview_errors=errors;self.views={};self.schedule_render()
                    self.update_stats()
                    self.phase.config(text="Vista lista." if not errors else "Vista parcial: "+"; ".join(errors.values()))
                elif name=="export":
                    good=sum(x["status"]=="exported" for x in data);self.phase.config(text=f"Exportados {good}/{len(data)} · consulta batch_manifest.json")
                else:
                    self.refresh_assets()
                    if self.active:self.load_controls(True)
                    good=sum(x[1] in ("ready","inspected") for x in data);self.phase.config(text=f"Terminados {good}/{len(data)} · consulta estados y registro")
                    if self.r and not self.closing:self.root.after(250,self.auto_preview)
        if self.closing:
            if not self.jobs.busy:
                self.tools.close()
                if self.render_after is not None:self.root.after_cancel(self.render_after);self.render_after=None
                if self.renderer:
                    try:self.renderer.close()
                    except Exception:pass
                if self.editor_lock:self.editor_lock.__exit__(None,None,None);self.editor_lock=None
                self.root.destroy();return
        elif self.playing:
            a=self.views.get(self.side.get())
            if a:
                now=time.monotonic();duration=max(.8,a[0]["duration_s"]);self.time_var.set((self.time_var.get()+(now-self.last_play)/duration)%1);self.last_play=now;self.seek(self.time_var.get())
        self.root.after(85,self.poll)
    def auto_preview(self):
        if not self.jobs.busy and self.r and not self.closing:self.guard(self.request_preview)
    def close(self):
        if self.closing:return
        if getattr(self,'batch',None) and self.batch.running:
            messagebox.showinfo("Lote activo","Espera a que Blender termine de guardar el lote.",parent=self.root)
            return
        if self.jobs.busy:
            if not messagebox.askyesno("Cerrar","¿Cancelar el trabajo y esperar a que Blender termine antes de cerrar?",parent=self.root):return
            self.closing=True;self.jobs.cancel();self.phase.config(text="Cerrando de forma segura…")
        else:
            self.closing=True

def main():
    # Optional when this core is distributed independently of DVisual Engine.
    from pathlib import Path as _LocalePath
    import sys as _locale_sys
    _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
    if _locale_root is not None:
        if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
        from dvisual_i18n import install_ui
        install_ui()
    import argparse
    arg=argparse.ArgumentParser();arg.add_argument("--project");args=arg.parse_args()
    root=tk.Tk();app=App(root,args.project);root.mainloop()
if __name__=="__main__":main()
