"""Folder Optimizer Studio — native Tk; never accesses widgets from background jobs."""
from __future__ import annotations
import datetime as dt, fnmatch, json, os, sys, time, tkinter as tk
from pathlib import Path, PurePosixPath
from tkinter import ttk,filedialog,messagebox,simpledialog
from workspace.studio import StudioLook
from workspace.ui import open_directory
from ..service import FolderOptimizer
from ..models import FOError, as_data, require, canonical, Cancelled
from ..classifier import normalize_extensions,parse_rules
from .workflow import Index,Selection,Worker,rule_document

ACTIONS={"Cuarentena (reversible)":"quarantine","Copiar":"copy","Mover":"move","Organizar por extensión":"organize_extension","Organizar por categoría":"organize_category","Solo analizar":"analyze","Mover y reparar Godot":"project","Borrar definitivamente":"delete"}
PAGE=100
def amount(n):
    for unit in ("B","KiB","MiB","GiB","TiB"):
        if n<1024 or unit=="TiB":return f"{n:.1f} {unit}" if unit!="B" else f"{n} B"
        n/=1024
def date_ns(s):
    return int(dt.datetime.fromisoformat(s).timestamp()*1e9)
def risk(r):
    return ", ".join(r.flags) if r.flags else "Revisar"
def tree(parent,columns,select="extended",height=10):
    outer=ttk.Frame(parent);outer.pack(fill="both",expand=True)
    t=ttk.Treeview(outer,columns=[x[0] for x in columns],show="headings",selectmode=select,height=height)
    for key,label,width in columns:t.heading(key,text=label);t.column(key,width=width,minwidth=35,stretch=key in ("path","source","destination","name","reason"))
    sy=ttk.Scrollbar(outer,command=t.yview);sx=ttk.Scrollbar(outer,orient="horizontal",command=t.xview);t.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
    t.grid(row=0,column=0,sticky="nsew");sy.grid(row=0,column=1,sticky="ns");sx.grid(row=1,column=0,sticky="ew");outer.rowconfigure(0,weight=1);outer.columnconfigure(0,weight=1)
    return t
def clear(t):t.delete(*t.get_children())
def settext(t,value):
    t.configure(state="normal");t.delete("1.0","end");t.insert("1.0",str(value));t.configure(state="disabled")
def text(parent,height=8):
    box=ttk.Frame(parent);box.pack(fill="both",expand=True)
    t=tk.Text(box,wrap="word",height=height,width=20,relief="flat",padx=7,pady=6)
    s=ttk.Scrollbar(box,command=t.yview);t.configure(yscrollcommand=s.set);s.pack(side="right",fill="y");t.pack(side="left",fill="both",expand=True);t.configure(state="disabled");return t
def row(parent):f=ttk.Frame(parent);f.pack(fill="x",pady=3);return f
def button(parent,label,cmd,primary=False,side="left"):
    b=ttk.Button(parent,text=label,command=cmd,style="Accent.TButton" if primary else "TButton");b.pack(side=side,padx=(0,5));return b
def entry(parent,var,label=None,width=15):
    if label:ttk.Label(parent,text=label,style="Muted.TLabel").pack(anchor="w",pady=(5,0))
    e=ttk.Entry(parent,textvariable=var,width=width);e.pack(fill="x");return e

class App:
    def __init__(self,root,state_dir=None,home=None):
        self.root=root;self.look=StudioLook("folder_optimizer",home);self.look.style(root);self.look.size(root,1366,768,990,570)
        self.root.title("D’Visual Engine · Folder Optimizer | Alpha 0.10.1");self.root.protocol("WM_DELETE_WINDOW",self.close)
        self.worker=Worker();self.job=None;self.done=None;self.closing=False;self.deadline=0;self.generation=0;self.filter_job=None;self.refresh_pending=False;self.svc=None;self.index=None;self.snapshot=None;self.analysis=None;self.selection=Selection();self.offset=0;self.plan_win=None;self.plan_dialog=None;self.rules=[];self.history_rows={};self.run=None;self.ops=[];self.ext_offset=0;self.active_view=[];self.duplicate_only=False
        self.state_dir=state_dir
        self.root_var=tk.StringVar();self.status=tk.StringVar(value="Preparando diario local…");self.selected_var=tk.StringVar(value="Sin selección");self.page_var=tk.StringVar();self.stats=tk.StringVar(value="Selecciona una raíz y analiza sus metadatos.");self.ext_var=tk.StringVar();self.search=tk.StringVar();self.category=tk.StringVar(value="Todas");self.minimum=tk.StringVar();self.maximum=tk.StringVar();self.since=tk.StringVar();self.before=tk.StringVar();self.exclude=tk.StringVar();self.project_mode=tk.BooleanVar(value=False);self.action=tk.StringVar(value=next(iter(ACTIONS)));self.dest=tk.StringVar();self.collision=tk.StringVar(value="skip");self.structure=tk.BooleanVar(value=True);self.empty=tk.BooleanVar(value=False);self.use_rules=tk.BooleanVar(value=False)
        self.controls=[];self.build()
        for var in (self.ext_var,self.search,self.category,self.minimum,self.maximum,self.since,self.before):var.trace_add("write",self.changed_filter)
        self.project_mode.trace_add("write",self.changed_filter)
        for var in (self.action,self.dest,self.collision,self.structure,self.empty,self.use_rules,self.root_var,self.exclude):var.trace_add("write",self.invalidate)
        root.bind("<Control-o>",lambda e:self.browse());root.bind("<Escape>",lambda e:self.cancel());root.bind("<Control-f>",lambda e:self.ext_entry.focus_set())
        self.start("Diario local",lambda cancel,emit:self._init_service(),self.ready)
        self.root.after(30,self.pump)
    def _init_service(self):
        s=FolderOptimizer(self.state_dir);pending=s.project.history();return s,pending
    def ready(self,result):
        self.svc,project_runs=result
        n=len(self.svc.recovery.pending)+sum(x["state"] in ("RUNNING","ROLLING_BACK","RECOVERY_REQUIRED","COMMITTED_CLEANUP") for x in project_runs)
        self.status.set("Listo. Selecciona una carpeta." if not n else f"Hay {n} operaciones pendientes. Consulta Historial.")
    def build(self):
        r=self.root;self.look.masthead(r,self);header=self.look.commands(r)
        self.root_entry=ttk.Entry(header,textvariable=self.root_var);self.root_entry.pack(side="left",fill="x",expand=True,padx=(3,6))
        self.browse_btn=button(header,"Examinar",self.browse);self.scan_btn=button(header,"Analizar",self.scan,True);self.cancel_btn=button(header,"Cancelar",self.cancel);self.cancel_btn.state(["disabled"])
        self.history_btn=button(header,"Historial",self.show_history)
        self.controls.extend([self.root_entry,self.browse_btn,self.scan_btn,self.history_btn])
        self.tabs=ttk.Notebook(r);self.tabs.pack(fill="both",expand=True,padx=10,pady=(0,5))
        self.explorer=ttk.Frame(self.tabs);self.hist=ttk.Frame(self.tabs,padding=8);self.rule_tab=ttk.Frame(self.tabs,padding=8);self.godot=ttk.Frame(self.tabs,padding=8)
        for f,t in [(self.explorer,"Archivos"),(self.hist,"Historial"),(self.rule_tab,"Reglas"),(self.godot,"Godot")]:self.tabs.add(f,text=t)
        self.tabs.bind("<<NotebookTabChanged>>",self.tab_changed)
        panes=ttk.Panedwindow(self.explorer,orient="horizontal");panes.pack(fill="both",expand=True)
        left=ttk.Frame(panes,padding=(8,6));center=ttk.Frame(panes,padding=(8,6));right=ttk.Frame(panes,padding=(8,6))
        panes.add(left,weight=1);panes.add(center,weight=4);panes.add(right,weight=2);self.look.panels(panes)
        # Scrollable filters: works at 1024×600 and when font scale is enlarged.
        lc=tk.Canvas(left,width=215,highlightthickness=0,bg=self.look.c["bg"]);ls=ttk.Scrollbar(left,command=lc.yview);lc.configure(yscrollcommand=ls.set);lc.pack(side="left",fill="both",expand=True);ls.pack(side="right",fill="y")
        lf=ttk.Frame(lc);wid=lc.create_window((0,0),window=lf,anchor="nw");lf.bind("<Configure>",lambda e:lc.configure(scrollregion=lc.bbox(wid)));lc.bind("<Configure>",lambda e:lc.itemconfigure(wid,width=e.width))
        ttk.Label(lf,text="Filtros",style="Section.TLabel").pack(anchor="w");self.ext_entry=entry(lf,self.ext_var,"Extensiones, ej. tmp, .tar.gz");entry(lf,self.search,"Buscar nombre (texto)")
        ttk.Label(lf,text="Categoría",style="Muted.TLabel").pack(anchor="w",pady=(5,0));self.cat=ttk.Combobox(lf,textvariable=self.category,values=["Todas"],state="readonly",width=15);self.cat.pack(fill="x")
        sizes=row(lf);a=ttk.Frame(sizes);a.pack(side="left",fill="x",expand=True);b=ttk.Frame(sizes);b.pack(side="left",fill="x",expand=True,padx=(3,0));entry(a,self.minimum,"Mín. bytes",7);entry(b,self.maximum,"Máx. bytes",7)
        entry(lf,self.since,"Desde (AAAA-MM-DD)");entry(lf,self.before,"Antes de (AAAA-MM-DD)");entry(lf,self.exclude,"Excluir al escanear (coma)")
        ttk.Checkbutton(lf,text="Modo Godot",variable=self.project_mode).pack(anchor="w",pady=3)
        button(row(lf),"Limpiar filtros",self.reset_filters)
        ttk.Label(lf,text="Extensiones detectadas",style="Section.TLabel").pack(anchor="w",pady=(8,2))
        self.ext_tree=tree(lf,[("extension","Ext.",57),("count","Nº",43),("size","Tamaño",72)],"browse",height=7);self.ext_tree.bind("<<TreeviewSelect>>",self.ext_selected)
        ebar=row(lf);button(ebar,"◀",lambda:self.extension_page(-1));button(ebar,"▶",lambda:self.extension_page(1));self.ext_page_label=ttk.Label(ebar,text="");self.ext_page_label.pack(side="left")
        ttk.Label(center,text="Inventario",style="Section.TLabel").pack(anchor="w")
        bar=row(center);button(bar,"Seleccionar visibles",lambda:self.choose_all(False));button(bar,"Todos resultados",lambda:self.choose_all(True));button(bar,"Quitar selección",self.deselect)
        self.table=tree(center,[("name","Nombre",135),("path","Ruta relativa",175),("ext","Ext.",55),("size","Tamaño",84),("category","Categoría",115),("risk","Riesgo",110)])
        self.table.bind("<<TreeviewSelect>>",self.table_selected)
        pag=row(center);button(pag,"Anterior",lambda:self.page(-1));button(pag,"Siguiente",lambda:self.page(1));ttk.Label(pag,textvariable=self.page_var).pack(side="left");ttk.Label(center,textvariable=self.selected_var,style="Muted.TLabel").pack(anchor="w")
        ttk.Label(right,text="Resumen",style="Section.TLabel").pack(anchor="w");self.summary=ttk.Label(right,textvariable=self.stats,wraplength=260,justify="left");self.summary.pack(anchor="w",fill="x",pady=(7,4));right.bind("<Configure>",lambda e:self.summary.configure(wraplength=max(130,e.width-16)))
        button(row(right),"Analizar duplicados",self.analyze)
        button(row(right),"Seleccionar duplicados",self.choose_duplicates)
        self.details=text(right,12);self.details.configure(bg=self.look.c["panel"],fg=self.look.c["text"],insertbackground=self.look.c["text"])
        self.build_history();self.build_rules();self.build_godot()
        footer=ttk.Frame(r,padding=(10,2));footer.pack(fill="x")
        a=row(footer);ttk.Label(a,text="Acción").pack(side="left",padx=(0,5));self.action_box=ttk.Combobox(a,textvariable=self.action,values=list(ACTIONS),state="readonly",width=26);self.action_box.pack(side="left",padx=(0,5))
        ttk.Label(a,text="Destino").pack(side="left");self.dest_entry=ttk.Entry(a,textvariable=self.dest);self.dest_entry.pack(side="left",fill="x",expand=True,padx=5);button(a,"Examinar",self.destination);self.preview_btn=button(a,"Previsualizar plan",self.preview,True,side="right");self.execute_btn=button(a,"Reabrir plan",self.reopen_plan,side="right");self.execute_btn.state(["disabled"])
        b=row(footer);ttk.Label(b,text="Colisiones").pack(side="left");ttk.Combobox(b,textvariable=self.collision,values=["skip","rename","keep_both"],state="readonly",width=12).pack(side="left",padx=4)
        ttk.Checkbutton(b,text="Conservar estructura",variable=self.structure).pack(side="left");ttk.Checkbutton(b,text="Limpiar vacías",variable=self.empty).pack(side="left");ttk.Checkbutton(b,text="Usar reglas",variable=self.use_rules).pack(side="left")
        ttk.Label(b,text="Papelera no disponible",style="Muted.TLabel").pack(side="right")
        status=row(footer);self.progress=ttk.Progressbar(status,mode="determinate",length=140);self.progress.pack(side="left",padx=(0,8));ttk.Label(status,textvariable=self.status).pack(side="left",fill="x",expand=True)
        self.controls.extend([self.preview_btn,self.action_box,self.dest_entry])
    def build_history(self):
        top=row(self.hist);button(top,"Actualizar",self.refresh_history);self.restore_btn=button(top,"Restaurar selección",lambda:self.history_plan(False));self.purge_btn=button(top,"Purgar selección…",lambda:self.history_plan(True));button(top,"Abrir cuarentena",self.open_quarantine);button(top,"Exportar informe",self.export_history)
        panes=ttk.Panedwindow(self.hist,orient="vertical");panes.pack(fill="both",expand=True);a=ttk.Frame(panes);b=ttk.Frame(panes);panes.add(a,weight=1);panes.add(b,weight=3)
        self.hist_tree=tree(a,[("id","Ejecución",235),("kind","Tipo",105),("state","Estado",135),("time","Fecha",200)],"browse",4);self.hist_tree.bind("<<TreeviewSelect>>",self.history_selected)
        opsbar=row(b);button(opsbar,"Recuperar pendientes",self.recover);button(opsbar,"Conservar ambas",lambda:self.reconcile("keep_both"));button(opsbar,"Finalizar movimiento",lambda:self.reconcile("finish_move"));button(opsbar,"Revertir Godot…",self.rollback_project)
        self.op_tree=tree(b,[("source","Origen",170),("destination","Destino",170),("state","Estado",130),("reason","Detalle",310)]);self.op_tree.bind("<<TreeviewSelect>>",self.op_selected)
        self.hist_status=tk.StringVar(value="Selecciona una ejecución.");ttk.Label(self.hist,textvariable=self.hist_status,wraplength=850).pack(fill="x",pady=5)
    def build_rules(self):
        ttk.Label(self.rule_tab,text="Reglas personalizadas",style="Section.TLabel").pack(anchor="w")
        ttk.Label(self.rule_tab,text="Prioridad mayor primero; se previsualizan antes de ejecutar. Importar no aplica cambios.",style="Muted.TLabel").pack(anchor="w",pady=5)
        bar=row(self.rule_tab)
        for label,fn in [("Nueva",lambda:self.edit_rule(False)),("Editar",lambda:self.edit_rule(True)),("Activar/desactivar",self.toggle_rule),("Subir prioridad",lambda:self.change_priority(1)),("Bajar prioridad",lambda:self.change_priority(-1)),("Quitar",self.remove_rule),("Importar",self.import_rules),("Guardar / exportar",self.export_rules)]:button(bar,label,fn)
        self.rule_tree=tree(self.rule_tab,[("id","ID",120),("priority","Prioridad",75),("enabled","Activa",65),("predicates","Filtros",250),("destination","Destino lógico",180),("exclusions","Exclusiones",140)],"browse")
    def build_godot(self):
        ttk.Label(self.godot,text="Referencias Godot",style="Section.TLabel").pack(anchor="w")
        bar=row(self.godot);button(bar,"Analizar referencias",self.analyze);button(bar,"Ver todos los enlaces",self.render_graph);button(bar,"Sólo archivo seleccionado",lambda:self.render_graph(True))
        self.graph_label=tk.StringVar(value="Escanea un proyecto y analiza las referencias.");ttk.Label(self.godot,textvariable=self.graph_label,wraplength=900).pack(fill="x",pady=3)
        self.graph_tree=tree(self.godot,[("source","Origen",200),("kind","Tipo",90),("reference","Referencia",200),("destination","Destino",210),("state","Estado",115)],"browse")
        pag=row(self.godot);button(pag,"Anterior",lambda:self.graph_page(-1));button(pag,"Siguiente",lambda:self.graph_page(1));self.graph_page_label=ttk.Label(pag,text="");self.graph_page_label.pack(side="left")
        self.graph_detail=text(self.godot,5);self.graph_detail.configure(bg=self.look.c["panel"],fg=self.look.c["text"])
    def error(self,e):self.status.set(str(e));messagebox.showerror("Folder Optimizer",str(e),parent=self.root)
    def start(self,label,fn,on_done):
        if self.job is not None or self.closing:return False
        self.job=label;self.done=on_done;self.status.set(label+"…");self.progress.configure(value=0,maximum=100);self.progress.start(17);self.cancel_btn.state(["!disabled"])
        for b in self.controls:
            try:b.state(["disabled"])
            except tk.TclError:pass
        self.worker.start(fn);return True
    def pump(self):
        if not self.root.winfo_exists():return
        self.worker.drain(self.on_message)
        if self.closing:
            if self.job is None or time.monotonic()>self.deadline:self.root.destroy();return
        self.root.after(30,self.pump)
    def on_message(self,kind,value):
        if kind=="progress":
            if value.total:
                self.progress.stop();self.progress.configure(maximum=max(1,value.total),value=value.processed)
            self.status.set(f"{self.job}: {value.processed}/{value.total or '?'} · {amount(value.bytes)} · {value.message}");return
        cb=self.done;self.job=None;self.done=None;self.progress.stop();self.progress.configure(value=0);self.cancel_btn.state(["disabled"])
        for b in self.controls:
            try:b.state(["!disabled"])
            except tk.TclError:pass
        if self.closing:return
        if kind=="error":self.error(value)
        else:
            try:cb(value)
            except Exception as e:self.error(e)
        if self.refresh_pending:self.refresh_pending=False;self.schedule_filter()
    def cancel(self):
        if self.job:self.worker.stop();self.status.set("Cancelación solicitada; esperando punto seguro…")
    def close(self):
        if self.job:
            if not messagebox.askyesno("Cerrar","Cancelar la operación y esperar un punto seguro? Si no termina, el diario permite recuperar al iniciar.",parent=self.root):return
            self.worker.stop();self.closing=True;self.deadline=time.monotonic()+12;self.status.set("Cerrando tras cancelación segura…")
        else:self.root.destroy()
    def browse(self):
        if self.job:return
        p=filedialog.askdirectory(parent=self.root,mustexist=True)
        if p:self.root_var.set(p)
    def destination(self):
        if self.job:return
        p=filedialog.askdirectory(parent=self.root,mustexist=True)
        if p:self.dest.set(p)
    def invalidate(self,*_):
        self.generation+=1
        if hasattr(self,"execute_btn"):self.execute_btn.state(["disabled"])
        self.current_plan=None
        if self.plan_win and self.plan_win.winfo_exists():self.plan_win.destroy();self.plan_win=None
    def reset_filters(self):
        for v in (self.ext_var,self.search,self.minimum,self.maximum,self.since,self.before):v.set("")
        self.category.set("Todas")
    def changed_filter(self,*_):
        self.invalidate();self.duplicate_only=False;self.selection.clear();self.update_selection();self.schedule_filter()
    def schedule_filter(self):
        if self.filter_job:self.root.after_cancel(self.filter_job)
        self.filter_job=self.root.after(250,self.filter)
    def filters(self):
        f={}
        if self.ext_var.get().strip():f["extensions"]=self.ext_var.get()
        if self.search.get().strip():f["name"]="*"+self.search.get().strip()+"*"
        if self.category.get()!="Todas":f["category"]=self.category.get()
        for var,key in ((self.minimum,"min_bytes"),(self.maximum,"max_bytes")):
            if var.get().strip():f[key]=int(var.get());require(f[key]>=0,"FILTER","Tamaño negativo")
        for var,key in ((self.since,"since_ns"),(self.before,"before_ns")):
            if var.get().strip():f[key]=date_ns(var.get().strip())
        require(f.get("min_bytes",0)<=f.get("max_bytes",2**63),"FILTER","Rango de tamaño invertido")
        require(f.get("since_ns",-2**63)<f.get("before_ns",2**63),"FILTER","Rango de fecha invertido")
        return f
    def scan(self):
        if not self.svc or self.job:return
        path=self.root_var.get().strip()
        if not path:self.error("Selecciona una carpeta");return
        excludes=[x.strip() for x in self.exclude.get().split(",") if x.strip()]
        chain=getattr(self,'_analyze_after_scan',None)==path
        self._analyze_after_scan=None
        self.invalidate();self.snapshot=None;self.index=None;self.analysis=None;self.selection.view([]);self.duplicate_only=False;self.offset=0;self.render_page()
        def work(cancel,emit):
            s=self.svc.scan(path,{"exclusions":excludes},cancel,emit);return s,Index(s)
        def completed(result):
            self.scanned(result,chain and self.root_var.get()==path)
        self.start("Escaneo de metadatos",work,completed)
    def scanned(self,result,chain=False):
        self.snapshot,self.index=result;s=self.snapshot;self.cat.configure(values=["Todas"]+sorted(s.total["categories"]));self.ext_offset=0;self.render_ext()
        self.status.set(f"{s.total['files']} archivos · {'completo' if s.complete else 'incompleto'}");self.stats.set(f"{s.total['files']} archivos · {amount(s.total['logical_bytes'])}\nEspacio físico liberable: desconocido\n{len(s.errors)} errores de lectura")
        self.filter(chain and self.snapshot.complete)
    def filter(self,chain=False):
        self.filter_job=None
        if not self.index:return
        if self.job:self.refresh_pending=True;return
        try:f=self.filters()
        except Exception as e:self.status.set("Filtro inválido: "+str(e));self.selection.view([]);self.render_page();return
        generation=self.generation;idx=self.index;project=self.project_mode.get()
        def task(cancel,emit):return idx.filter(f,cancel)
        def done(view):
            if generation!=self.generation:return
            self.selection.view(view.records);self.offset=0;self.render_page();self.stats.set(f"{len(view.records)} resultados · {amount(view.logical)} lógicos\n{self.snapshot.total['files']} archivos en snapshot\nEspacio físico: desconocido\n"+" · ".join(f"{k}: {v}" for k,v in sorted(self.snapshot.total["categories"].items(),key=lambda x:-x[1])[:5]) + ("\nModo proyecto: sólo operaciones conservadoras" if project else ""))
            self.status.set("Filtros aplicados; selección vacía.")
            if chain:self.analyze()
        self.start("Filtrar inventario",task,done)
    def render_ext(self):
        clear(self.ext_tree)
        if not self.snapshot:return
        t=self.snapshot.total;exts=sorted(t["extensions"])
        for ext in exts[self.ext_offset:self.ext_offset+PAGE]:
            self.ext_tree.insert("","end",values=(ext or "(sin sufijo)",t["extensions"][ext],amount(t["extension_bytes"][ext])))
        self.ext_page_label.configure(text=f"{self.ext_offset//PAGE+1}/{max(1,(len(exts)+PAGE-1)//PAGE)}")
    def extension_page(self,step):
        if not self.snapshot:return
        self.ext_offset=max(0,min(self.ext_offset+step*PAGE,max(0,(len(self.snapshot.total["extensions"])-1)//PAGE*PAGE)));self.render_ext()
    def ext_selected(self,e):
        rows=self.ext_tree.selection()
        if rows:
            x=self.ext_tree.item(rows[0],"values")[0]
            self.ext_var.set("<dotfile>,<sin-extension>" if x=="(sin sufijo)" else x)
    def current_rows(self):return self.selection.rows[self.offset:self.offset+PAGE]
    def render_page(self):
        self.painting=True
        clear(self.table)
        for r in self.current_rows():
            self.table.insert("","end",iid=r.record_id,values=(PurePosixPath(r.relative_path).name,r.relative_path,r.extension,amount(r.size_bytes),r.category,risk(r)))
        visible=[r.record_id for r in self.current_rows() if r.record_id in self.selection.ids]
        self.table.selection_set(visible);self.page_var.set(f"{min(self.offset+1,len(self.selection.rows))}–{min(self.offset+PAGE,len(self.selection.rows))} / {len(self.selection.rows)}")
        self.update_selection();self.root.after_idle(lambda:setattr(self,"painting",False))
    def update_selection(self):
        self.selected_var.set(f"{len(self.selection.ids)} archivos seleccionados · incluye páginas no visibles si se eligieron expresamente")
    def table_selected(self,e):
        if getattr(self,"painting",False):return
        old=self.selection.ids.copy();self.selection.choose(self.table.selection(),self.current_rows())
        if old!=self.selection.ids:self.duplicate_only=False;self.invalidate();self.update_selection()
        ids=self.table.selection()
        if ids:
            rec=next((r for r in self.current_rows() if r.record_id==ids[0]),None)
            if rec:
                cls=(self.analysis.godot.get("classifications",{}).get(rec.relative_path,"") if self.analysis else "")
                settext(self.details,f"{rec.relative_path}\n\n{rec.category} · {amount(rec.size_bytes)}\nRiesgo: {risk(rec)}\n{cls}\n\nIdentidad de archivo: {rec.device}:{rec.inode_or_file_id}\nEnlaces: {rec.attributes.get('nlink')}\n\n"+self.analysis_summary())
    def page(self,d):
        if self.job:return
        self.offset=max(0,min(self.offset+d*PAGE,max(0,(len(self.selection.rows)-1)//PAGE*PAGE)));self.render_page()
    def choose_all(self,all_results):
        if self.job:return
        if all_results and not messagebox.askyesno("Selección completa",f"Seleccionar todos los archivos de los {len(self.selection.rows)} resultados filtrados, incluidas otras páginas?",parent=self.root):return
        self.duplicate_only=False;self.selection.all(None if all_results else self.current_rows());self.invalidate();self.render_page()
    def deselect(self):
        self.duplicate_only=False;self.selection.clear();self.invalidate();self.render_page()
    def choose_duplicates(self):
        if not self.analysis or not self.analysis.complete or self.job:
            self.error("Primero realiza un análisis de duplicados completo.");return
        ids={rid for g in self.analysis.duplicates for rid in g["members"][1:]}
        rows={r.record_id for r in self.selection.rows if r.kind=="file"}
        chosen=ids&rows
        if not chosen:self.status.set("No hay duplicados exactos en los resultados.");return
        if not messagebox.askyesno("Duplicados",f"Seleccionar {len(chosen)} duplicados exactos en el filtro actual? Se excluyen los ejemplares conservados.",parent=self.root):return
        self.selection.ids=chosen;self.duplicate_only=True;self.invalidate();self.render_page()
    def analysis_summary(self):
        if not self.analysis:return "Analiza duplicados y referencias para más información."
        a=self.analysis
        names={r.record_id:r.relative_path for r in self.snapshot.records} if self.snapshot else {}
        return f"{len(a.duplicates)} grupos duplicados · {len(a.pbr_candidates)} conjuntos PBR\n{len(a.godot.get('edges',[]))} referencias · {len(a.godot.get('risks',[]))} riesgos Godot\n"+ "\n".join(f"{g['sha256'][:10]}… · {len(g['members'])} archivos; conservar {names.get(g['keeper'],g['keeper'])}" for g in a.duplicates[:12])
    def analyze(self):
        if not self.snapshot or not self.svc or self.job:return
        sid=self.snapshot.id
        self.start("Analizar duplicados y referencias",lambda c,e:self.svc.analyze(sid,{},c,e),self.analyzed)
    def analyzed(self,a):
        self.analysis=a;self.invalidate();settext(self.details,self.analysis_summary()+"\n\n"+ "\n".join(a.warnings[:10]));self.render_graph();self.status.set("Análisis completo." if a.complete else "Análisis parcial; algunos cambios se bloquearán.")
    def render_graph(self,selected=False):
        if not self.analysis:return
        g=self.analysis.godot;edges=g.get("edges",[])
        if selected:
            ids={r.relative_path for r in self.selection.selected()};edges=[e for e in edges if e["source"] in ids or e["target"] in ids]
        self.graph_rows=edges+[dict(source=x["path"],kind="riesgo",reference=x["reason"],target="",resolved=False) for x in g.get("risks",[]) if not selected or x["path"] in ids]
        self.graph_rows+= [dict(source=p,kind="clasificación",reference=s,target="",resolved=s!="indeterminado") for p,s in g.get("classifications",{}).items() if not selected or p in ids]
        self.graph_offset=0;self.graph_page(0);self.graph_label.set(f"{len(edges)} enlaces · {len(g.get('risks',[]))} incertidumbres · {len(g.get('cache_candidates',[]))} cachés candidatas (no limpieza automática)")
        settext(self.graph_detail,"Proyectos: "+", ".join(g.get("projects",[]))+"\n"+ "\n".join(x["path"]+": "+x["reason"] for x in g.get("risks",[])[:20]))
    def graph_page(self,d):
        if not hasattr(self,"graph_rows"):return
        self.graph_offset=max(0,min(self.graph_offset+d*PAGE,max(0,(len(self.graph_rows)-1)//PAGE*PAGE)));clear(self.graph_tree)
        for e in self.graph_rows[self.graph_offset:self.graph_offset+PAGE]:self.graph_tree.insert("","end",values=(e["source"],e["kind"],e["reference"],e.get("target") or "—","Resuelto" if e.get("resolved") else "Revisar"))
        self.graph_page_label.configure(text=f"{self.graph_offset//PAGE+1}/{max(1,(len(self.graph_rows)+PAGE-1)//PAGE)}")
    def preview(self,only=None):
        if self.job or not self.snapshot:return
        if Path(self.root_var.get()).absolute()!=Path(self.snapshot.root):self.error("La raíz cambió. Escanea otra vez.");return
        selected=[r for r in self.selection.selected() if only is None or r.record_id in only]
        if not selected:self.error("Selecciona archivos visibles o todos los resultados de manera explícita.");return
        action=ACTIONS[self.action.get()];sid=self.snapshot.id;gen=self.generation;dest=self.dest.get().strip()
        opts=dict(collision=self.collision.get(),keep_structure=self.structure.get(),clean_empty=self.empty.get())
        if dest:opts["destination"]=dest
        if self.use_rules.get():opts["rules"]=rule_document(self.rules)
        if self.analysis:opts["analysis_id"]=self.analysis.id
        if self.duplicate_only:opts["duplicate_only"]=True
        if action=="project":
            if not self.project_mode.get():self.error("Activa Modo Godot y selecciona una carpeta de destino dentro del proyecto.");return
            try:
                target=Path(dest).absolute().relative_to(Path(self.snapshot.root));moves={r.relative_path:(PurePosixPath(target.as_posix())/PurePosixPath(r.relative_path).name).as_posix() for r in selected}
                require(dest,"GODOT","Selecciona destino existente")
            except Exception as e:self.error("Destino debe estar en el proyecto: "+str(e));return
            def work(c,e):
                p=self.svc.project.build(sid,moves,cancel=c,emit=e);self.svc.project.validate(p,c);return p,None
        else:
            ids=[r.record_id for r in selected]
            def work(c,e):
                p=self.svc.build_plan(sid,ids,action,opts);return p,self.svc.validate_plan(p)
        self.start("Construir plan sin modificar archivos",work,lambda res:self.plan_ready(res,gen,selected,action))
    def plan_ready(self,res,gen,selected=None,action=None):
        if gen!=self.generation:return
        p,v=res;self.current_plan=(p,v,gen,selected,action);self.status.set("Plan preparado. Revisa operaciones y bloqueos.")
        self.execute_btn.state(["!disabled"]);self.reopen_plan()
    def reopen_plan(self):
        if not getattr(self,"current_plan",None) or self.job:return
        if self.plan_win and self.plan_win.winfo_exists():self.plan_win.lift();return
        p,v,gen,selected,action=self.current_plan
        self.plan_dialog=PlanDialog(self,p,v,gen,selected,action);self.plan_win=self.plan_dialog.win
    def execute_plan(self,p,gen,phrase=None,closed=False,confirmed=False):
        if not confirmed or self.job or gen!=self.generation or not getattr(self,"current_plan",None):return
        actual=self.current_plan[0];expected=actual.get("digest") if isinstance(actual,dict) else actual.digest;given=p.get("digest") if isinstance(p,dict) else p.digest
        if expected!=given:return
        self.current_plan=None;self.execute_btn.state(["disabled"])
        if isinstance(p,dict):
            fn=lambda c,e:self.svc.project.execute(p["id"],p["digest"],affirmative=True,project_closed=closed,cancel=c,emit=e)
        else:
            def fn(c,e):
                token=self.svc.confirm(p.id,p.digest,affirmative=True,permanent_confirmation=phrase)
                return self.svc.execute(p.id,token,c,e)
        self.start("Aplicar plan confirmado",fn,self.finished)
    def finished(self,result):
        self.invalidate();self.snapshot=None;self.index=None;self.analysis=None;self.selection.view([]);self.duplicate_only=False;self.offset=0;self.render_page();clear(self.ext_tree)
        d=as_data(result);self.status.set(f"Ejecución: {d['state']}. Consulta historial y vuelve a escanear.")
        self.show_history()
    def tab_changed(self,e):
        if self.tabs.select()==str(self.hist) and self.svc and not self.job:self.refresh_history()
    def show_history(self):
        self.tabs.select(self.hist)
        if self.svc and not self.job:self.refresh_history()
    def refresh_history(self):
        if not self.svc or self.job:return
        self.start("Leer historial",lambda c,e:(self.svc.history(),self.svc.project.history()),self.hist_ready)
    def hist_ready(self,res):
        clear(self.hist_tree);self.history_rows={}
        for kind,rows in zip(("Archivos","Godot"),res):
            for h in rows:
                rid=h["run_id"];self.history_rows[rid]=kind;ts=h.get("started_ns");when=dt.datetime.fromtimestamp(ts/1e9).strftime("%Y-%m-%d %H:%M:%S") if ts else "—"
                self.hist_tree.insert("","end",iid=rid,values=(rid,kind,h["state"],when))
        self.status.set(f"{len(self.history_rows)} ejecuciones registradas.")
    def history_selected(self,e):
        rows=self.hist_tree.selection()
        if not rows or self.job:return
        self.run=rows[0];rid=self.run;kind=self.history_rows[rid]
        if kind=="Godot":fn=lambda c,e:self.svc.project.report(rid)
        else:fn=lambda c,e:self.svc.operations(rid)
        self.start("Leer operaciones",fn,lambda x:self.ops_ready(rid,kind,x))
    def ops_ready(self,rid,kind,result):
        if self.run!=rid:return
        clear(self.op_tree);self.ops=[]
        if kind=="Godot":self.ops=result["steps"];self.hist_status.set(result["state"]+" · "+result["error"])
        else:self.ops=result;self.hist_status.set("Selecciona operaciones de cuarentena confirmadas para restaurar/purgar.")
        for n,o in enumerate(self.ops):
            item=o.get("item",{});self.op_tree.insert("","end",iid=str(n),values=(item.get("source",o.get("source","")),item.get("destination",o.get("destination","")) or "—",o.get("state",o.get("phase","")),o.get("error","")))
    def selected_ops(self):return [self.ops[int(x)] for x in self.op_tree.selection()]
    def op_selected(self,e):
        sel=self.selected_ops()
        if sel:self.hist_status.set(f"{len(sel)} operaciones seleccionadas · "+str(sel[0].get("error",""))[:200])
    def history_plan(self,purge):
        if self.job or not self.run or self.history_rows.get(self.run)!="Archivos":return
        ids=[o["item_id"] for o in self.selected_ops() if o["state"]=="COMMITTED" and o.get("item",{}).get("action")=="quarantine"]
        if not ids:self.error("Selecciona operaciones confirmadas de cuarentena.");return
        run=self.run;self.invalidate();gen=self.generation
        col=self.collision.get()
        def work(c,e):
            p=self.svc.purge_plan(run,ids) if purge else self.svc.restore_plan(run,ids,col);return p,self.svc.validate_plan(p)
        self.start("Previsualizar purga" if purge else "Previsualizar restauración",work,lambda x:self.plan_ready(x,gen,None,"purge" if purge else "restore"))
    def open_quarantine(self):
        if self.svc:
            try:open_directory(self.svc.journal.quarantine)
            except Exception as e:self.error(e)
    def export_history(self):
        if self.job or not self.run:return
        rid=self.run;kind=self.history_rows.get(rid)
        file=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",filetypes=[("JSON","*.json"),("CSV","*.csv")])
        if not file:return
        def work(c,e):
            data=self.svc.project.report(rid) if kind=="Godot" else self.svc.operations(rid)
            fmt="csv" if file.lower().endswith(".csv") else "json"
            if fmt=="csv" and kind=="Godot":data=data["steps"]
            self.svc.export_report(data,file,fmt);return file
        self.start("Exportar informe",work,lambda x:self.status.set("Informe guardado: "+x))
    def recover(self):
        if not self.svc or self.job:return
        if not messagebox.askyesno("Recuperación","Confirma que Godot/editor y otros procesos que usan los proyectos pendientes están cerrados. ¿Reconciliar el diario?",parent=self.root):return
        def work(c,e):return self.svc.recover_pending(),self.svc.project.recover(project_closed=True)
        self.start("Reconciliar diario",work,lambda x:(self.status.set(f"{len(x[0].pending)} pendientes de archivos; revisar Godot en historial"),self.refresh_history()))
    def reconcile(self,choice):
        if not self.run or self.job:return
        rows=self.selected_ops()
        if len(rows)!=1 or rows[0].get("state")!="RECOVERY_REQUIRED" or "item_id" not in rows[0]:self.error("Selecciona una operación de archivos pendiente.");return
        run=self.run;item=rows[0]["item_id"]
        if not messagebox.askyesno("Reconciliación explícita",f"¿{choice}? El servicio verifica las dos copias antes de actuar.",parent=self.root):return
        self.start("Reconciliar",lambda c,e:self.svc.reconcile(run,item,choice,f"{choice}:{run}:{item}",c),lambda x:self.refresh_history())
    def rollback_project(self):
        if self.job or not self.run or self.history_rows.get(self.run)!="Godot":return
        rid=self.run;self.invalidate();gen=self.generation
        self.start("Previsualizar reversión Godot",lambda c,e:(self.svc.project.rollback_plan(rid,c),None),lambda x:self.plan_ready(x,gen,None,"rollback"))
    def rule_selected(self):
        ids=self.rule_tree.selection();return next((r for r in self.rules if ids and r["id"]==ids[0]),None)
    def render_rules(self):
        self.rules=rule_document(self.rules)["rules"];clear(self.rule_tree)
        for r in self.rules:self.rule_tree.insert("","end",iid=r["id"],values=(r["id"],r["priority"],"Sí" if r["enabled"] else "No",canonical(r["predicates"]),r["destination"],", ".join(r["exclusions"])))
        self.invalidate()
    def edit_rule(self,editing):
        current=self.rule_selected() if editing else None
        if editing and not current:return
        template=current or {"id":"regla","priority":10,"enabled":True,"predicates":{"extensions":["tmp"]},"destination":"Temporales","exclusions":[]}
        w=tk.Toplevel(self.root);w.title("Editar regla JSON");w.geometry("550x430");w.transient(self.root);w.grab_set()
        ttk.Label(w,text="Predicados declarativos; no se ejecuta código.",padding=8).pack(anchor="w")
        editor=tk.Text(w,height=15,wrap="none",bg=self.look.c["panel"],fg=self.look.c["text"],insertbackground=self.look.c["text"]);editor.pack(fill="both",expand=True,padx=8);editor.insert("1.0",json.dumps(template,ensure_ascii=False,indent=2))
        def save():
            try:r=json.loads(editor.get("1.0","end"));candidate=[x for x in self.rules if x is not current]+[r];self.rules=rule_document(candidate)["rules"];self.render_rules();w.destroy()
            except Exception as e:messagebox.showerror("Regla inválida",str(e),parent=w)
        button(row(w),"Validar y guardar",save,True);button(row(w),"Cancelar",w.destroy)
    def toggle_rule(self):
        r=self.rule_selected()
        if r:r["enabled"]=not r["enabled"];self.render_rules()
    def change_priority(self,d):
        r=self.rule_selected()
        if r:r["priority"]+=d;self.render_rules()
    def remove_rule(self):
        r=self.rule_selected()
        if r:self.rules.remove(r);self.render_rules()
    def import_rules(self):
        file=filedialog.askopenfilename(parent=self.root,filetypes=[("JSON","*.json")])
        if not file:return
        try:
            q=Path(file);require(q.is_file() and not q.is_symlink() and q.stat().st_size<=2*1024*1024,"SCHEMA","Preset demasiado grande o enlazado")
            self.rules=[as_data(r) for r in parse_rules(json.loads(q.read_text(encoding="utf-8")))];self.render_rules()
        except Exception as e:self.error(e)
    def export_rules(self):
        if not self.svc or self.job:return
        file=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",filetypes=[("JSON","*.json")])
        if file:
            doc=rule_document(self.rules);self.start("Guardar reglas",lambda c,e:self.svc.export_report(doc,file),lambda _:self.status.set("Preset guardado; no se aplicó ninguna regla."))

class PlanDialog:
    def __init__(self,app,p,v,gen,selected,action):
        self.app=app;self.p=p;self.v=v;self.gen=gen;self.selected=selected;self.action=action;self.project=isinstance(p,dict)
        self.data=p if self.project else p.data();self.items=self.data["items"];self.offset=0
        w=tk.Toplevel(app.root);self.win=w;w.title("Previsualización · sin cambios");w.transient(app.root);w.geometry("940x570");w.minsize(760,440);w.grab_set()
        top=ttk.Frame(w,padding=8);top.pack(fill="x");ttk.Label(top,text="Revisa el plan antes de aplicar",style="Title.TLabel").pack(anchor="w")
        eligible=len(self.items) if self.project else v.eligible;blocked=0 if self.project else len(v.blocked)
        ttk.Label(top,text=f"{len(self.items)} pasos · {eligible} aplicables · {blocked} bloqueados · {amount(sum(i.get('bytes',0) for i in self.items))} lógicos").pack(anchor="w")
        ttk.Label(top,text="Huella: "+self.data["digest"],style="Muted.TLabel").pack(anchor="w")
        panes=ttk.Panedwindow(w,orient="vertical");panes.pack(fill="both",expand=True,padx=8);a=ttk.Frame(panes);b=ttk.Frame(panes);panes.add(a,weight=3);panes.add(b,weight=2)
        self.table=tree(a,[("source","Origen",195),("destination","Destino",195),("action","Acción / riesgo",130),("reason","Motivo o bloqueo",250)])
        self.table.bind("<<TreeviewSelect>>",self.detail);bar=row(a);button(bar,"Anterior",lambda:self.page(-1));button(bar,"Siguiente",lambda:self.page(1));self.count=ttk.Label(bar,text="");self.count.pack(side="left")
        if selected is not None:button(bar,"Excluir recursos y recalcular",self.exclude)
        self.detail_text=text(b,7);self.detail_text.configure(bg=app.look.c["panel"],fg=app.look.c["text"]);settext(self.detail_text,"\n".join(self.data.get("warnings",[])+self.data.get("blocks",[])))
        self.confirm=tk.BooleanVar(value=False);self.closed=tk.BooleanVar(value=False);self.phrase=tk.StringVar();self.irrev=any(i.get("action") in ("delete","purge") for i in self.items)
        self.required=f"BORRAR {len(self.items)} ARCHIVOS {sum(i['bytes'] for i in self.items)} BYTES" if self.irrev else None
        foot=ttk.Frame(w,padding=8);foot.pack(fill="x")
        ttk.Checkbutton(foot,text="He revisado el plan, rutas, riesgos y bloqueos. Confirmo sólo esta huella.",variable=self.confirm).pack(anchor="w")
        if self.project:ttk.Checkbutton(foot,text="Godot/editor y demás procesos que usan el proyecto están cerrados.",variable=self.closed).pack(anchor="w")
        if self.irrev:
            ttk.Label(foot,text="Irreversible. Escribe exactamente: "+self.required).pack(anchor="w");entry(foot,self.phrase)
        b=row(foot);button(b,"Exportar plan",self.export);button(b,"Cancelar",w.destroy,side="right");self.apply=button(b,"Aplicar confirmado",self.execute,True,side="right")
        for var in (self.confirm,self.closed,self.phrase):var.trace_add("write",lambda *_:self.gate())
        self.page(0);self.gate()
    def gate(self):
        ok=not self.app.job and self.confirm.get() and (not self.project or self.closed.get()) and (not self.irrev or self.phrase.get()==self.required) and (self.project or self.v.valid) and self.gen==self.app.generation
        self.apply.state(["!disabled"] if ok else ["disabled"])
    def page(self,d):
        self.offset=max(0,min(self.offset+d*PAGE,max(0,(len(self.items)-1)//PAGE*PAGE)));clear(self.table)
        for n,i in enumerate(self.items[self.offset:self.offset+PAGE],self.offset):
            self.table.insert("","end",iid=str(n),values=(i["source"],i.get("destination") or "—",i.get("action","Reparar Godot"),(next((x["error"] for x in self.v.blocked if x["item_id"]==i.get("id")),None) if self.v else None) or i.get("blocked") or i.get("reason") or ("Editar referencias" if i.get("diff") else "Mover recurso/sidecar")))
        self.count.configure(text=f"{self.offset//PAGE+1}/{max(1,(len(self.items)+PAGE-1)//PAGE)}")
    def detail(self,e):
        rows=self.table.selection()
        if not rows:return
        i=self.items[int(rows[0])]
        settext(self.detail_text,(i.get("diff") or f"{i['source']} → {i.get('destination')}\n"+str(i.get("reason","")))+"\n"+str(i.get("blocked") or "")+"\nReferencias: "+", ".join(i.get("references",[])))
    def exclude(self):
        if self.project:
            paths={self.items[int(n)]["source"] for n in self.table.selection()};remove={r.record_id for r in self.selected if r.relative_path in paths}
            if not remove:messagebox.showinfo("Plan compuesto","Las ediciones y sidecars no se excluyen solos; selecciona el recurso principal.",parent=self.win);return
        else:remove={self.items[int(n)]["record_id"] for n in self.table.selection()}
        keep={r.record_id for r in self.selected}-remove
        if not remove:return
        if not keep:messagebox.showinfo("Plan","No quedaría ningún recurso. Cancela el plan.",parent=self.win);return
        self.app.selection.ids.intersection_update(keep);self.app.invalidate();self.app.render_page();self.app.preview(keep)
    def export(self):
        path=filedialog.asksaveasfilename(parent=self.win,defaultextension=".json",filetypes=[("JSON","*.json")])
        if path:
            self.app.start("Exportar plan",lambda c,e:self.app.svc.export_report(self.data,path),lambda _:self.app.status.set("Plan guardado sin ejecutar."));self.gate()
            def enable_when_done():
                if self.win.winfo_exists():
                    self.gate()
                    if self.app.job:self.win.after(80,enable_when_done)
            self.win.after(80,enable_when_done)
    def execute(self):
        if "disabled" in self.apply.state():return
        if self.gen!=self.app.generation:return
        self.win.destroy();self.app.execute_plan(self.p,self.gen,self.phrase.get() if self.irrev else None,self.closed.get(),confirmed=self.confirm.get())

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
    p=argparse.ArgumentParser(description="D’Visual Folder Optimizer");p.add_argument("--state-dir");a=p.parse_args()
    root=tk.Tk();app=App(root,a.state_dir)
    import os
    if os.environ.get("DV_NATIVE_PROJECT"):
        app.root_var.set(os.environ["DV_NATIVE_PROJECT"]);app.status.set("Carpeta seleccionada; analiza solo cuando tú lo solicites.")
    root.mainloop()
