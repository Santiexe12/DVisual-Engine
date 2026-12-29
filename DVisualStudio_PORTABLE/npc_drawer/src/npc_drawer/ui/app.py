"""Tk W3 editor. Workers never call Tk; preview uses ND1 tiles and ND2 simulation."""
from __future__ import annotations
import argparse,copy,csv,json,math,os,queue,sys,threading,time,re
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog,colorchooser
from PIL import ImageTk
import numpy as np
from ..core.errors import Job,NDError,check
from ..core.storage import Project
from ..core.safeio import atomic_write,canonical
from ..behavior.models import ROUTE_TYPES,group,agent,schedule,entry,interaction,portal,zone,base,profile
from ..behavior.routes import find,index_routes,search_routes,export_routes,import_routes
from ..behavior.geometry import Region
from ..behavior.population import generate
from ..behavior.simulation import Simulation
from ..navigation.planner import NavigationProvider
from ..spatial.preview import PreviewRenderer,TileCache
from ..spatial.masks import manual_polygon
from ..exporters.package import export_bundle,validate_export
from .session import Session

SUITE=Path(__file__).resolve().parents[4]
if str(SUITE) not in sys.path:sys.path.insert(0,str(SUITE))
from workspace.studio import StudioLook

TABS={"Rutas":"routes","NPC":"agents","Grupos":"population_groups","Zonas":"zones","Interacciones":"interactions","Portales":"portals","Horarios":"schedules","Eventos":"events","Perfiles":"profiles","Problemas":"problems"}
TOOLS=("Seleccionar","Mano","Lápiz ruta","Polilínea","Curva","Pincel zona","Borrar zona","Interacción","Portal","Medir","Obstáculo","Área transitable")
PAGE=100
def color(value,fallback="#75d4ac"):
    return value if isinstance(value,str) and re.fullmatch(r"#[0-9a-fA-F]{6}",value) else fallback

class Worker:
    def __init__(self,root,status):
        self.root=root;self.status=status;self.q=queue.Queue(maxsize=4);self.job=None;self.closing=False;self.thread=None;self.callback=None;self.error=None;self.poll_id=root.after(30,self.poll)
    @property
    def busy(self):return self.job is not None
    def start(self,fn,done,err):
        if self.busy:return False
        self.job=Job();job=self.job;self.callback=done;self.error=err
        def task():
            try:self.q.put((True,fn(job)))
            except Exception as e:self.q.put((False,e))
        self.thread=threading.Thread(target=task,daemon=True);self.thread.start();return True
    def poll(self):
        try:ok,result=self.q.get_nowait()
        except queue.Empty:pass
        else:
            done,err=self.callback,self.error;self.job=None;self.thread=None
            if not self.closing:
                if ok:done(result)
                else:err(result)
        if not self.closing:self.poll_id=self.root.after(30,self.poll)
    def cancel(self):
        if self.job:self.job.cancel()
    def close(self):
        self.closing=True;self.cancel();self.root.after_cancel(self.poll_id)

class Editor:
    def __init__(self,root,home=None):
        self.root=root;self.look=StudioLook("npc",home);self.look.style(root);self.c=self.look.c
        self.look.size(root,1366,768,900,540);root.title("D’Visual Engine — NPC Drawer")
        self.s=None;self.sid=None;self.selected=set();self.active_route=None;self.node_ids=set();self.active_kind="routes";self.problems=[];self.reports=[];self.search_job=None;self.render_job=None;self.sim=None;self.play=False;self.sim_pending=False;self.sim_report=None
        self.cache=TileCache(64*1024**2);self.photo=None;self.mini_photo=None;self.mini_meta=None;self.mini_key=None;self.base_item=None;self.scale=1.;self.ox=0.;self.oy=0.;self.render_serial=0;self.rendered=None;self.gesture=None;self.points=[];self.portal_start=None;self.route_idx=[];self.overlay_items=[];self.zone_geoms={};self.page=0;self.node_page=0;self.schedule_page=0;self.filters={};self.sort_mode="name";self.fitted=False;self.last_size=None
        self.status=tk.StringVar(value="Importa un mapa o abre un proyecto .dvworld.");self.coords=tk.StringVar(value="—");self.tool=tk.StringVar(value=TOOLS[0]);self.query=tk.StringVar();self.tab=tk.StringVar(value="Rutas");self.surface=tk.StringVar();self.snap=tk.BooleanVar(value=True);self.snap_mode=tk.StringVar(value="Superficie");self.grid=tk.BooleanVar(value=True);self.heat=tk.BooleanVar(value=False);self.speed=tk.StringVar(value="1");self.seed=tk.StringVar(value="0");self.clock=tk.StringVar(value="0");self.mode=tk.StringVar(value="Borrador")
        self.worker=Worker(root,self.status);self.preview_worker=Worker(root,self.status);self.build();self.bind();root.protocol("WM_DELETE_WINDOW",self.close);self.autosave_seconds=60;self.config_path=self.look.home/"npc_editor.json"
        try:self.autosave_seconds=max(10,min(3600,int(json.loads(self.config_path.read_text())["autosave_seconds"])))
        except (OSError,ValueError,KeyError,TypeError):pass
        self.autosave_id=root.after(self.autosave_seconds*1000,self.autosave)
    def button(self,parent,text,fn,style=None):
        b=ttk.Button(parent,text=text,command=lambda:self.guard(fn),**({"style":style} if style else {}));b.pack(side="left",padx=2,pady=2);return b
    def guard(self,fn):
        try:return fn()
        except (NDError,OSError,ValueError,KeyError,TypeError) as e:self.status.set(str(e));messagebox.showerror("NPC Drawer",str(e),parent=self.root)
    def fail(self,e):
        self.status.set(str(e))
        if getattr(e,"code",None)!="CANCELLED":messagebox.showerror("NPC Drawer",str(e),parent=self.root)
    def task(self,label,fn,done):
        self.status.set(label)
        if not self.worker.start(fn,done,self.fail):self.status.set("Hay una operación en curso. Cancela o espera.")
    def build(self):
        self.look.masthead(self.root,self);top=self.look.commands(self.root,padx=6)
        for text,fn in [("Importar",self.import_dialog),("Abrir",self.open_dialog),("Guardar",self.save),("↶",lambda:self.undo()),("↷",lambda:self.undo(True)),("Validar",self.validate),("Simular",self.toggle_play),("Exportar",self.export),("Cancelar",self.cancel)]:
            b=self.button(top,text,fn)
            if text=="Importar":b.configure(style="Accent.TButton")
        second=self.look.commands(self.root,padx=6)
        ttk.Label(second,text="Herramienta").pack(side="left")
        cb=ttk.Combobox(second,textvariable=self.tool,values=TOOLS,state="readonly",width=17);cb.pack(side="left",padx=3);cb.bind("<<ComboboxSelected>>",lambda e:self.cancel_gesture())
        self.button(second,"Terminar trazo",self.finish);self.button(second,"Ajustar",self.fit);self.button(second,"Solo mapa",self.toggle_panels)
        ttk.Checkbutton(second,text="Snap",variable=self.snap).pack(side="left");ttk.Combobox(second,textvariable=self.snap_mode,values=("Superficie","Grid","Segmento"),state="readonly",width=9).pack(side="left");ttk.Checkbutton(second,text="Cuadrícula",variable=self.grid,command=self.draw).pack(side="left");ttk.Checkbutton(second,text="Ocupación",variable=self.heat,command=self.draw).pack(side="left")
        ttk.Label(second,text="Superficie").pack(side="left",padx=(7,2));self.surface_combo=ttk.Combobox(second,textvariable=self.surface,state="readonly",width=22);self.surface_combo.pack(side="left",fill="x",expand=True);self.surface_combo.bind("<<ComboboxSelected>>",self.change_surface)
        bottom=ttk.Frame(self.root);bottom.pack(side="bottom",fill="x");ttk.Label(bottom,textvariable=self.status,style="Muted.TLabel").pack(side="left",fill="x",expand=True,padx=8);ttk.Label(bottom,textvariable=self.coords).pack(side="right",padx=8)
        self.vertical=ttk.Panedwindow(self.root,orient="vertical");self.vertical.pack(fill="both",expand=True)
        self.horiz=ttk.Panedwindow(self.vertical,orient="horizontal");self.vertical.add(self.horiz,weight=5)
        self.left=ttk.Frame(self.horiz,padding=4,width=220);self.center=ttk.Frame(self.horiz);self.right=ttk.Frame(self.horiz,padding=4,width=260)
        self.horiz.add(self.left,weight=0);self.horiz.add(self.center,weight=1);self.horiz.add(self.right,weight=0);self.look.panels(self.horiz,default_ratios=(.23,.72))
        ttk.Label(self.left,text="Mapa y biblioteca",style="Section.TLabel").pack(anchor="w")
        self.layers=ttk.Treeview(self.left,columns=("state",),show="tree headings",height=3);self.layers.heading("#0",text="Capas");self.layers.heading("state",text="Vis.");self.layers.column("#0",width=135);self.layers.column("state",width=45,stretch=False);self.layers.pack(fill="x");self.layers.bind("<Double-1>",lambda e:self.guard(self.layer_toggle))
        layerbar=ttk.Frame(self.left);layerbar.pack(fill="x");self.button(layerbar,"Capa…",self.layer_edit);self.button(layerbar,"Recuperar",self.recover)
        layerbar2=ttk.Frame(self.left);layerbar2.pack(fill="x");self.button(layerbar2,"Escala",self.calibration);self.button(layerbar2,"Capas",self.layer_menu)
        ttk.Combobox(self.left,textvariable=self.tab,values=list(TABS),state="readonly").pack(fill="x",pady=3);self.tab.trace_add("write",lambda *_:self.filter_now())
        searchbar=ttk.Frame(self.left);searchbar.pack(fill="x");ttk.Entry(searchbar,textvariable=self.query,width=14).pack(side="left",fill="x",expand=True);self.button(searchbar,"Filtros",self.filter_dialog);self.query.trace_add("write",lambda *_:self.debounce())
        self.library=ttk.Treeview(self.left,columns=("state","refs"),show="tree headings",selectmode="extended");self.library.heading("#0",text="Nombre",command=self.sort_name);self.library.heading("state",text="Estado");self.library.heading("refs",text="Uso");self.library.column("#0",width=135);self.library.column("state",width=65);self.library.column("refs",width=35,stretch=False);self.library.pack(fill="both",expand=True);self.library.bind("<<TreeviewSelect>>",self.select_library);self.library.bind("<Double-1>",lambda e:self.focus_selected())
        nav=ttk.Frame(self.left);nav.pack(side="bottom",fill="x",before=self.library);self.button(nav,"‹",lambda:self.turn_page(-1));self.page_label=ttk.Label(nav,text="0");self.page_label.pack(side="left");self.button(nav,"›",lambda:self.turn_page(1))
        actions=ttk.Frame(self.left);actions.pack(side="bottom",fill="x",before=self.library);self.button(actions,"Nuevo",self.new_entity);self.button(actions,"Duplicar",self.duplicate)
        actions2=ttk.Frame(self.left);actions2.pack(side="bottom",fill="x",before=self.library);self.button(actions2,"CSV",self.csv_dialog);self.button(actions2,"Más",self.more)
        legend=ttk.Frame(self.center);legend.pack(fill="x")
        for title,color in (("■ Colisión","#db6152"),("■ Navegación","#2fb37c")):
            ttk.Label(legend,text=title,foreground=color).pack(side="left",padx=3)
        self.layer_hint=ttk.Label(legend,text="Mapa 2D")
        self.layer_hint.pack(side="left",padx=3)
        self.layers.bind("<<TreeviewSelect>>",lambda e:self.map_key())
        self.canvas=tk.Canvas(self.center,bg="#19222c",highlightthickness=0,takefocus=True);self.canvas.pack(fill="both",expand=True);self.canvas.bind("<Configure>",self.resize)
        ttk.Label(self.right,text="Inspector",style="Section.TLabel").pack(anchor="w")
        self.inspector=ttk.Frame(self.right);self.inspector.pack(fill="x")
        self.nodes=ttk.Treeview(self.right,columns=("number","id","xyz","floor","wait","speed","action","valid"),show="headings",height=7,selectmode="extended")
        for key,label,width in [("number","#",30),("id","ID",60),("xyz","XYZ",110),("floor","Piso",55),("wait","Espera",50),("speed","Vel.",45),("action","Acción",65),("valid","Estado",55)]:self.nodes.heading(key,text=label);self.nodes.column(key,width=width,stretch=True)
        node_scroll=ttk.Scrollbar(self.right,orient="horizontal",command=self.nodes.xview);self.nodes.configure(xscrollcommand=node_scroll.set);node_scroll.pack(side="bottom",fill="x");self.nodes.pack(fill="both",expand=True);self.nodes.bind("<<TreeviewSelect>>",self.select_node);self.nodes.bind("<Double-1>",lambda e:self.guard(self.edit_node));self.nodes.bind("<ButtonPress-1>",self.node_press,add="+");self.nodes.bind("<ButtonRelease-1>",self.node_release,add="+")
        nb=ttk.Frame(self.right);nb.pack(side="bottom",fill="x",before=self.nodes);self.button(nb,"↑",lambda:self.reorder(-1));self.button(nb,"↓",lambda:self.reorder(1));self.button(nb,"Editar",self.edit_node);self.button(nb,"Borrar",self.remove_node);self.button(nb,"‹",lambda:self.node_turn(-1));self.button(nb,"›",lambda:self.node_turn(1))
        self.timeline=ttk.Frame(self.vertical,padding=4);self.vertical.add(self.timeline,weight=1)
        t=ttk.Frame(self.timeline);t.pack(fill="x")
        self.button(t,"▶ / pausa",self.toggle_play);self.button(t,"Tick",self.tick);self.button(t,"Reiniciar",self.reset_sim)
        for label,var,width in [("Seed",self.seed,6),("Hora (s)",self.clock,9)]:
            ttk.Label(t,text=label).pack(side="left");ttk.Entry(t,textvariable=var,width=width).pack(side="left",padx=2)
        self.button(t,"Ir a hora",self.seek);ttk.Combobox(t,textvariable=self.speed,values=("1","2","5","10"),state="readonly",width=3).pack(side="left");self.button(t,"Evento",self.event_dialog);self.button(t,"CSV/JSON",self.sim_export);self.button(t,"‹",lambda:self.schedule_turn(-1));self.button(t,"›",lambda:self.schedule_turn(1))
        self.timeline_canvas=tk.Canvas(self.timeline,height=95,bg=self.c["panel"],highlightthickness=0);self.timeline_canvas.pack(fill="both",expand=True);self.timeline_canvas.bind("<ButtonPress-1>",self.timeline_press);self.timeline_canvas.bind("<ButtonRelease-1>",self.timeline_release)
        self.timeline_info=ttk.Label(self.timeline,text="Simulación detenida");self.timeline_info.pack(anchor="w");self.timeline_canvas.bind("<Configure>",lambda e:self.draw_timeline())
        self.panels_hidden=False
        def timeline_size():
            if self.panels_hidden or not self.vertical.winfo_exists():return
            h=self.vertical.winfo_height()
            if h<100:return
            if getattr(tk,"_DV_QT",False):self.vertical.q.setSizes([round(h*.75),round(h*.25)])
            else:self.vertical.sashpos(0,round(h*.75))
        self.root.after(200,timeline_size)
    def bind(self):
        c=self.canvas
        for seq,fn in [("<ButtonPress-1>",self.press),("<B1-Motion>",self.motion),("<ButtonRelease-1>",self.release),("<Motion>",self.hover),("<MouseWheel>",lambda e:self.zoom(e.x,e.y,1 if e.delta>0 else -1)),("<Button-4>",lambda e:self.zoom(e.x,e.y,1)),("<Button-5>",lambda e:self.zoom(e.x,e.y,-1)),("<ButtonPress-2>",self.pan_press),("<B2-Motion>",self.motion),("<ButtonRelease-2>",self.release)]:c.bind(seq,fn)
        def key(fn):
            def cb(e):
                if isinstance(e.widget,(tk.Entry,ttk.Entry,ttk.Combobox,tk.Text)):return
                self.guard(fn);return "break"
            return cb
        for seq,fn in [("<Control-z>",lambda:self.undo()),("<Control-y>",lambda:self.undo(True)),("<Control-s>",self.save),("<Escape>",self.cancel_gesture),("<Return>",self.finish),("<Delete>",self.remove_node),("<f>",self.fit)]:self.root.bind(seq,key(fn))
        for seq,dx,dz in [("<Left>",-1,0),("<Right>",1,0),("<Up>",0,-1),("<Down>",0,1)]:c.bind(seq,lambda e,x=dx,z=dz:self.guard(lambda:self.nudge(x,z)))
    def set_session(self,s):
        self.s=s;self.selected=set();self.node_ids=set();self.active_route=None;self.sim=None;self.sim_report=None;self.play=False;self.problems=[];self.reports=[];self.render_serial+=1;self.mini_key=None;self.mini_photo=None;self.cache=TileCache(64*1024**2);self.fitted=False;self.refresh();self.root.update_idletasks();self.fit();self.status.set(str(s.project.root))
    def allow_switch(self):
        if self.worker.busy:return False
        if self.s and self.s.dirty:return messagebox.askyesno("Cambios","Descartar cambios no guardados?",parent=self.root)
        return True
    def import_dialog(self):
        if not self.allow_switch():return
        src=filedialog.askopenfilename(parent=self.root,title="Mapa compatible")
        if not src:return
        if Path(src).suffix.lower() in ('.tscn','.scn'):
            from workspace.amateur import tr2
            messagebox.showinfo('Godot',tr2('Abre la escena en Godot y exporta la geometría como glTF binario (.glb). Importa ese archivo aquí. Los nodos creados al ejecutar el juego requieren una exportación en ejecución.','Open the scene in Godot and export its geometry as binary glTF (.glb). Import that file here. Nodes created at runtime require a runtime export.'),parent=self.root)
            return
        dest=filedialog.asksaveasfilename(parent=self.root,defaultextension=".dvworld",title="Nueva carpeta .dvworld")
        if not dest:return
        opts={}
        if Path(src).suffix.lower() in (".png",".jpg",".jpeg",".webp",".bmp",".svg"):
            scale=simpledialog.askfloat("Calibrar","Metros por píxel (cancelar = sin escala).",minvalue=.000001,parent=self.root)
            if scale is not None:
                rot=simpledialog.askfloat("Orientación","Rotación en grados",initialvalue=0,parent=self.root)
                if rot is None:return
                opts={"scale":scale,"rotation":rot,"origin":[0,0,0],"units":"meter"}
        self.task("Importando mapa…",lambda j:Session.create(src,dest,opts,j),self.set_session)
    def open_dialog(self):
        if not self.allow_switch():return
        p=filedialog.askdirectory(parent=self.root,title="Seleccionar .dvworld")
        if p:self.task("Abriendo…",lambda j:Session(Project(p)),self.set_session)
    def save(self):
        if not self.s or not self.s.dirty:return
        s=self.s;g=s.generation;doc=s.snapshot();token=s.token
        def done(rev):
            s.saved(g,rev);self.status.set(f"Revisión {rev} guardada"+(" (hay cambios nuevos)" if s.dirty else ""))
        self.task("Guardando revisión…",lambda j:s.save_snapshot(doc,token,j),done)
    def autosave(self):
        if self.s and self.s.dirty and not self.worker.busy and not self.gesture:self.save()
        self.autosave_id=self.root.after(self.autosave_seconds*1000,self.autosave)
    def recover(self):
        if not self.s:return
        rows=self.s.project.recover()
        rev=simpledialog.askinteger("Recuperar","Revisión verificada: "+", ".join(str(r["revision"]) for r in rows),parent=self.root)
        if rev is not None and messagebox.askyesno("Recuperar","Restaurar como nueva revisión?",parent=self.root):
            p=self.s.project;token=self.s.token
            self.task("Restaurando…",lambda j:(p.restore(rev,token,j),Session(p))[1],self.set_session)
    def refresh(self):
        if not self.s:return
        d=self.s.doc.data;self.surface_rows={f"{x.get('name',x['source_key'])} · {x['id'][:8]}":x["id"] for x in d["surfaces"]};self.surface_combo["values"]=list(self.surface_rows)
        val=next((k for k,v in self.surface_rows.items() if v==self.sid),next(iter(self.surface_rows),""))
        self.surface.set(val);self.sid=self.surface_rows.get(val)
        self.layers.delete(*self.layers.get_children())
        for l in sorted(d["layers"],key=lambda x:x["order_key"]):self.layers.insert("","end",iid=l["id"],text=(l.get("folder","")+"/" if l.get("folder") else "")+l["name"],values=("Sí" if l["visible"] else "No",))
        self.fill_library();self.build_index();self.inspect();self.draw_timeline();self.draw()
    def change_surface(self,e=None):
        pending=self.portal_start if self.tool.get()=="Portal" else None
        self.sid=self.surface_rows.get(self.surface.get());self.cancel_gesture();self.portal_start=pending;self.schedule_render();self.draw()
    def calibration(self):
        if not self.s:return
        scale=simpledialog.askfloat("Calibración","Metros por píxel",minvalue=.000001,parent=self.root)
        if scale is None:return
        rot=simpledialog.askfloat("Calibración","Rotación (grados)",initialvalue=0,parent=self.root)
        if rot is None:return
        raw=simpledialog.askstring("Calibración","Origen X,Y,Z",initialvalue="0,0,0",parent=self.root)
        if not raw:return
        flip=messagebox.askyesno("Orientación","Invertir eje vertical?",parent=self.root)
        self.s.calibrate_planar(scale,rot,list(map(float,raw.split(","))),flip);self.changed();self.fit()
    def layer_menu(self):
        if not self.s:return
        menu=tk.Menu(self.root,tearoff=False)
        menu.add_command(label="Crear superficie manual",command=lambda:self.tool.set("Área transitable"))
        if self.layers.selection():
            id=self.layers.selection()[0]
            menu.add_command(label="Aislar capa",command=lambda:self.guard(lambda:self.update_layer(id,"isolate")))
            menu.add_command(label="Mostrar todas",command=lambda:self.guard(lambda:self.update_layer(id,"show")))
            menu.add_command(label="Subir capa",command=lambda:self.guard(lambda:self.update_layer(id,"up")))
            menu.add_command(label="Bajar capa",command=lambda:self.guard(lambda:self.update_layer(id,"down")))
            menu.add_command(label="Agrupar capa",command=lambda:self.guard(lambda:self.update_layer(id,"group")))
            menu.add_command(label="Clonar visual",command=lambda:self.guard(lambda:self.update_layer(id,"clone")))
        menu.tk_popup(self.root.winfo_pointerx(),self.root.winfo_pointery())
    def update_layer(self,id,op):
        from ..core.models import uid
        d=self.s.doc.data;l=next(l for l in d["layers"] if l["id"]==id)
        def apply():
            if op=="isolate":
                for row in d["layers"]:row["visible"]=row["id"]==id
            elif op=="show":
                for row in d["layers"]:row["visible"]=True
            elif op in ("up","down"):
                rows=sorted(d["layers"],key=lambda a:a["order_key"]);i=rows.index(l);j=max(0,min(len(rows)-1,i+(-1 if op=="up" else 1)));rows[i],rows[j]=rows[j],rows[i]
                for i,row in enumerate(rows):row["order_key"]=i
            elif op=="group":
                name=simpledialog.askstring("Grupo de capas","Carpeta (separar subcarpetas con /)",initialvalue=l.get("folder",""),parent=self.root)
                if name is not None:l["folder"]=name
            elif op=="clone":
                clone=copy.deepcopy(l);clone.update(id=uid(),name=l["name"]+" (visual)",source_key="manual:"+uid(),source="manual",visible=False,locked=True)
                if l["kind"]=="mesh":
                    clone["role"]="visual";clone["surface_ids"]=[]
                    for sid in l["surface_ids"]:
                        surface=copy.deepcopy(next(x for x in d["surfaces"] if x["id"]==sid));surface.update(id=uid(),layer_id=clone["id"],source="manual",source_key="manual:"+uid(),walkability="unknown")
                        clone["surface_ids"].append(surface["id"]);d["surfaces"].append(surface)
                d["layers"].append(clone)
        self.s.spatial(op,apply);self.changed();self.schedule_render()
    def layer_toggle(self):
        if not self.s or not self.layers.selection():return
        id=self.layers.selection()[0]
        l=next(x for x in self.s.doc.data["layers"] if x["id"]==id)
        self.s.spatial("Visibilidad",lambda:l.update(visible=not l["visible"]));self.refresh();self.schedule_render()
    def layer_edit(self):
        if not self.s or not self.layers.selection():return
        id=self.layers.selection()[0];l=next(x for x in self.s.doc.data["layers"] if x["id"]==id)
        name=simpledialog.askstring("Capa","Nombre",initialvalue=l["name"],parent=self.root)
        if name is None:return
        op=simpledialog.askfloat("Capa","Opacidad 0–1",initialvalue=l["opacity"],minvalue=0,maxvalue=1,parent=self.root)
        if op is None:return
        lock=messagebox.askyesno("Capa","¿Bloquear edición?",parent=self.root)
        self.s.spatial("Capa",lambda:l.update(name=name,opacity=op,locked=lock));self.refresh();self.schedule_render()
    def debounce(self):
        if self.search_job:self.root.after_cancel(self.search_job)
        self.search_job=self.root.after(200,self.filter_now)
    def filter_now(self):
        self.search_job=None;self.page=0;self.selected=set() if self.active_kind!=TABS[self.tab.get()] else self.selected;self.fill_library()
    def filter_dialog(self):
        if not self.s:return
        win=tk.Toplevel(self.root);win.title("Filtros combinados");frame=ttk.Frame(win,padding=8);frame.pack(fill="both")
        fields={}
        for i,(k,title) in enumerate([("tag","Etiqueta"),("floor","Piso (UUID/fragmento)"),("status","Estado"),("profile","Perfil (UUID/fragmento)"),("folder","Carpeta"),("min_length","Longitud mínima")]):
            ttk.Label(frame,text=title).grid(row=i,column=0,sticky="w");v=tk.StringVar(value=self.filters.get(k,""));ttk.Entry(frame,textvariable=v).grid(row=i,column=1);fields[k]=v
        order=tk.StringVar(value=self.sort_mode);ttk.Label(frame,text="Orden").grid(row=6,column=0);ttk.Combobox(frame,textvariable=order,values=["name","manual","usage","status","length"],state="readonly").grid(row=6,column=1)
        def apply():
            self.filters={k:v.get().strip().casefold() for k,v in fields.items() if v.get().strip()}
            if self.filters.get("min_length"):float(self.filters["min_length"])
            self.sort_mode=order.get();win.destroy();self.filter_now()
        ttk.Button(frame,text="Aplicar",command=lambda:self.guard(apply)).grid(row=7,columnspan=2,sticky="ew")
    def sort_name(self):self.sort_reversed=not getattr(self,"sort_reversed",False);self.fill_library()
    def turn_page(self,d):self.page=max(0,self.page+d);self.fill_library()
    def fill_library(self):
        if not self.s:return
        k=TABS[self.tab.get()];self.active_kind=k;d=self.s.doc.data;q=self.query.get().casefold().strip()
        if k=="problems":rows=[{"id":str(i),"name":x.get("message",x.get("code","Problema")),"status":x.get("severity","warning")} for i,x in enumerate(self.problems)]
        else:
            rows=d.get(k,[])
            refs_search={}
            if k=="routes":
                for item in d["agents"]+d["profiles"]+d["schedules"]+d.get("population_groups",[]):
                    refs_search[item["id"]]=item.get("name","")
                inv=index_routes(d)
                def hay(r):
                    names=[refs_search.get(i,"") for i in r.get("profile_ids",[])]
                    names.extend(str(v) for v in inv.get(r["id"],[]))
                    for a in d["agents"]+d.get("population_groups",[]):
                        if r["id"] in a.get("route_ids",[]):names.append(a["name"])
                    return " ".join(names)
            else:
                def hay(r):return ""
            rows=[r for r in rows if not q or all(token in (" ".join([r.get("name","")," ".join(r.get("tags",[])),r["id"],r.get("status",""),str(r.get("level_id","")),r.get("folder",""),hay(r)])).casefold() for token in q.split())]
        def length(r):return sum(math.dist(a["position"],b["position"]) for a,b in zip(r.get("nodes",[]),r.get("nodes",[])[1:]))
        if k!="problems":
            f=self.filters
            rows=[r for r in rows if all(test for test in (
                not f.get("tag") or any(f["tag"] in t.casefold() for t in r.get("tags",[])),
                not f.get("floor") or f["floor"] in str(r.get("level_id",r.get("surface_id",""))).casefold(),
                not f.get("status") or f["status"] in str(r.get("status",r.get("state",""))).casefold(),
                not f.get("profile") or f["profile"] in str(r.get("profile_ids",r.get("profile_id",""))).casefold(),
                not f.get("folder") or f["folder"] in r.get("folder","").casefold(),
                not f.get("min_length") or length(r)>=float(f["min_length"])
            ))]
        usages=index_routes(d) if self.sort_mode=="usage" and k=="routes" else {}
        keys={"name":lambda r:r.get("name","").casefold(),"manual":lambda r:r.get("order_key",0),"usage":lambda r:len(usages.get(r["id"],[])),"status":lambda r:r.get("status",r.get("state","")),"length":length}
        rows=sorted(rows,key=keys[self.sort_mode],reverse=getattr(self,"sort_reversed",False))
        self.library.delete(*self.library.get_children());self.page=min(self.page,max(0,(len(rows)-1)//PAGE));refs=index_routes(d) if k=="routes" else {}
        for r in rows[self.page*PAGE:(self.page+1)*PAGE]:self.library.insert("","end",iid=r["id"],text=(r.get("folder","")+"/" if r.get("folder") else "")+r.get("name",""),values=(r.get("status",r.get("state","")),len(refs.get(r["id"],[]))))
        self.library.selection_set([i for i in self.selected if self.library.exists(i)]);self.page_label.config(text=f"{self.page+1}/{max(1,math.ceil(len(rows)/PAGE))} · {len(rows)}")
    def select_library(self,e=None):
        if not self.s:return
        ids=set(self.library.selection());visible=set(self.library.get_children());self.selected=(self.selected-visible)|ids
        if self.active_kind=="routes" and ids:
            new=next(iter(ids))
            if new!=self.active_route:self.node_page=0;self.node_ids.clear()
            self.active_route=new
        self.inspect();self.draw()
    def record(self):
        if not self.s or not self.selected:return None
        return next((r for r in self.s.doc.data.get(self.active_kind,[]) if r["id"] in self.selected),None)
    def focus_selected(self):
        r=self.record()
        if self.active_kind=="problems" and self.library.selection():
            p=self.problems[int(self.library.selection()[0])];id=p.get("details",{}).get("entity");r=next((r for k in TABS.values() for r in self.s.doc.data.get(k,[]) if r["id"]==id),None)
        if not r:return
        pts=[n["position"] for n in r.get("nodes",[])] or ([r["position"]] if "position" in r else [])
        if pts:
            p=np.mean(pts,axis=0);self.ox=self.canvas.winfo_width()/2-p[0]*self.scale;self.oy=self.canvas.winfo_height()/2-p[2]*self.scale;self.schedule_render();self.draw()
    def inspect(self):
        for w in self.inspector.winfo_children():w.destroy()
        self.nodes.delete(*self.nodes.get_children());r=self.record()
        if not r:return
        ttk.Label(self.inspector,text=r.get("name",""),wraplength=210,style="Header.TLabel").pack(anchor="w")
        ttk.Label(self.inspector,text=f"{r['id'][:8]} · {r.get('status',r.get('state',''))}",style="Muted.TLabel").pack(anchor="w")
        bar=ttk.Frame(self.inspector);bar.pack(fill="x");self.button(bar,"Propiedades",self.properties)
        if self.active_kind=="routes":
            self.active_route=r["id"];ns=r["nodes"];length=sum(math.dist(a["position"],b["position"]) for a,b in zip(ns,ns[1:]))
            unit="m" if self.s.doc.data["units"]=="meter" else "u."
            ttk.Label(self.inspector,text=f"{r['type']} · {len(ns)} nodos · {length:.2f} {unit}").pack(anchor="w")
            report=next((p for p in self.reports if p.get("route_id")==r["id"]),None)
            if report:
                ttk.Label(self.inspector,text=f"Navegación: {'OK' if report['valid'] else 'REVISAR'} · {report.get('duration_s')} s",wraplength=200).pack(anchor="w")
            ttk.Label(self.inspector,text=f"Referencias: {len(index_routes(self.s.doc.data).get(r['id'],[]))}",style="Muted.TLabel").pack(anchor="w")
            self.node_page=min(self.node_page,max(0,(len(ns)-1)//PAGE))
            surface_names={s["id"]:s.get("name",s["id"][:8]) for s in self.s.doc.data["surfaces"]}
            for n in ns[self.node_page*PAGE:(self.node_page+1)*PAGE]:
                self.nodes.insert("","end",iid=n["id"],values=(n.get("route_node_index",0)+1,n["id"][:8],", ".join(f"{x:.2f}" for x in n["position"]),surface_names.get(n["surface_id"],"huérfano"),n.get("wait",0),n.get("speed") or "—",n.get("action_enter",""),"Revisar" if n.get("orphaned") else "—"))
            ttk.Label(self.inspector,text=f"Nodos {self.node_page+1}/{max(1,math.ceil(len(ns)/PAGE))}",style="Muted.TLabel").pack(anchor="w")
            self.nodes.selection_set([n for n in self.node_ids if self.nodes.exists(n)])
            b=ttk.Frame(self.inspector);b.pack(fill="x");self.button(b,"Invertir",lambda:self.route_op("reverse",r["id"]));self.button(b,"Suavizar",lambda:self.route_op("smooth",r["id"],NavigationProvider(self.s.doc),self.s.ensure_profile()))
        elif self.active_kind=="population_groups":
            self.button(bar,"Generar",self.generate_population);self.button(bar,"Asignar",self.assign_refs)
        elif self.active_kind=="agents":self.button(bar,"Asignar",self.assign_refs)
        elif self.active_kind=="schedules":
            self.button(bar,"Bloque",self.add_schedule_entry)
        elif self.active_kind=="portals":
            self.button(bar,"Abrir/cerrar",lambda:self.patch_current({"enabled":not r.get("enabled",True)}))
    def route_op(self,method,*args):
        self.s.behavior(method,lambda:getattr(self.s.routes,method)(*args));self.changed()
    def properties(self):
        r=self.record()
        if not r:return
        # Editable scalar fields, preserving all untouched mixed values and references.
        fields=[k for k in ("name","description","folder","type","color","tags","priority","corridor_width","count","capacity","density","radius","height","max_speed","duration","cooldown","enabled","excluded","locked","favorite","archived","weight") if k in r]
        w=tk.Toplevel(self.root);w.title("Propiedades");w.transient(self.root);vars={}
        body=ttk.Frame(w,padding=10);body.pack(fill="both",expand=True)
        for i,k in enumerate(fields):
            ttk.Label(body,text=k).grid(row=i,column=0,sticky="w")
            v=tk.StringVar(value=json.dumps(r[k],ensure_ascii=False) if not isinstance(r[k],str) else r[k]);vars[k]=v
            if k=="type" and self.active_kind=="routes":widget=ttk.Combobox(body,textvariable=v,values=ROUTE_TYPES,state="readonly")
            else:widget=ttk.Entry(body,textvariable=v,width=32)
            widget.grid(row=i,column=1,sticky="ew",pady=1)
        def apply():
            values={}
            for k,v in vars.items():
                old=r[k];new=v.get() if isinstance(old,str) else json.loads(v.get())
                if new!=old:values[k]=new
            if self.active_kind=="routes":
                from ..behavior.models import rebuild_segments
                def op(d):
                    for row in d["routes"]:
                        if row["id"] in self.selected:
                            check(not row.get("locked") or values=={"locked":False},"ROUTE_LOCKED","Ruta bloqueada")
                            row.update(copy.deepcopy(values));row["revision"]+=1;row["status"]="draft"
                            if "type" in values:rebuild_segments(row)
                self.s.behavior("Propiedades",lambda:self.s.history.transact("Propiedades",op))
            else:self.s.patch(self.active_kind,self.selected,values)
            w.destroy();self.changed()
        ttk.Button(body,text="Aplicar",command=lambda:self.guard(apply)).grid(row=len(fields),columnspan=2,sticky="ew")
    def patch_current(self,values):
        self.s.patch(self.active_kind,self.selected,values);self.changed()
    def node_turn(self,d):
        self.node_page=max(0,self.node_page+d);self.inspect()
    def schedule_turn(self,d):
        self.schedule_page=max(0,self.schedule_page+d);self.draw_timeline()
    def select_node(self,e=None):
        self.node_ids=(self.node_ids-set(self.nodes.get_children()))|set(self.nodes.selection());self.draw()
    def node_press(self,e):self.drag_node=self.nodes.identify_row(e.y)
    def node_release(self,e):
        a=getattr(self,"drag_node",None);b=self.nodes.identify_row(e.y)
        if a and b and a!=b and self.active_route:
            r=find(self.s.doc.data,self.active_route);ids=[n["id"] for n in r["nodes"]];ids.remove(a);ids.insert(ids.index(b),a);self.guard(lambda:self.route_op("reorder",r["id"],ids))
    def reorder(self,delta):
        if not self.active_route or not self.node_ids:return
        r=find(self.s.doc.data,self.active_route);ids=[n["id"] for n in r["nodes"]]
        for i in (range(1,len(ids)) if delta<0 else range(len(ids)-2,-1,-1)):
            if ids[i] in self.node_ids and ids[i+delta] not in self.node_ids:ids[i],ids[i+delta]=ids[i+delta],ids[i]
        self.route_op("reorder",r["id"],ids)
    def edit_node(self):
        if not self.active_route or not self.node_ids:return
        r=find(self.s.doc.data,self.active_route);n=next(n for n in r["nodes"] if n["id"] in self.node_ids)
        raw=simpledialog.askstring("Nodo","XYZ (solo un nodo), espera, velocidad (vacío = sin override), acción al llegar.\nSeparar con ;",initialvalue=",".join(map(str,n["position"]))+";"+str(n.get("wait",0))+";"+str(n.get("speed") or "")+";"+n.get("action_enter","idle"),parent=self.root)
        if raw is None:return
        p,w,v,a=raw.split(";");changes={}
        for k,new in (("wait",float(w)),("speed",float(v) if v else None),("action_enter",a)):
            if new!=n.get(k):changes[k]=new
        if len(self.node_ids)==1:
            pos=list(map(float,p.split(",")))
            if pos!=n["position"]:changes["position"]=pos
        if not changes:return
        self.route_op("patch_nodes",r["id"],list(self.node_ids),changes)
    def remove_node(self):
        if self.active_route and self.node_ids and messagebox.askyesno("Eliminar","Eliminar nodos seleccionados?",parent=self.root):self.route_op("remove_nodes",self.active_route,list(self.node_ids),True)
    def nudge(self,dx,dz):
        if self.active_route and self.node_ids:self.route_op("transform",self.active_route,list(self.node_ids),(dx*.25,0,dz*.25))
    def duplicate(self):
        r=self.record()
        if r and self.active_kind=="routes":
            id=self.s.behavior("Duplicar",lambda:self.s.routes.duplicate(r["id"]));self.selected={id};self.changed()
    def more(self):
        if not self.s:return
        r=self.record()
        menu=tk.Menu(self.root,tearoff=False)
        if r and self.active_kind=="routes":
            menu.add_command(label="Archivar ruta",command=lambda:self.guard(lambda:self.route_op("delete",r["id"],True)))
            menu.add_command(label="Eliminar sin referencias",command=lambda:self.guard(lambda:self.route_op("delete",r["id"],False)) if messagebox.askyesno("Eliminar","Eliminar definitivamente?",parent=self.root) else None)
            menu.add_command(label="Ajustar nodos",command=lambda:self.guard(lambda:self.route_op("snap",r["id"],list(self.node_ids) or [n["id"] for n in r["nodes"]],NavigationProvider(self.s.doc),self.s.ensure_profile())))
            menu.add_command(label="Simplificar",command=lambda:self.guard(lambda:self.route_op("simplify",r["id"],.1,NavigationProvider(self.s.doc),self.s.ensure_profile())))
            menu.add_command(label="Remuestrear 0.5 m",command=lambda:self.guard(lambda:self.route_op("resample",r["id"],.5)))
            menu.add_command(label="Dividir en nodo seleccionado",command=lambda:self.guard(self.split_route))
            menu.add_command(label="Unir con otra ruta",command=lambda:self.guard(self.merge_route))
            menu.add_command(label="Copiar ruta",command=lambda:setattr(self,"copied_route",copy.deepcopy(r)))
            menu.add_command(label="Tangentes del nodo",command=lambda:self.guard(self.edit_handles))
            menu.add_command(label="Asignar perfil",command=lambda:self.guard(self.assign_profile))
        if hasattr(self,"copied_route"):
            menu.add_command(label="Pegar ruta",command=lambda:self.guard(self.paste_route))
        menu.add_command(label="Cambiar tema",command=lambda:self.guard(self.change_theme))
        menu.add_command(label="Proyecto portable",command=lambda:self.guard(self.portable));menu.add_command(label="Intervalo autoguardado",command=lambda:self.guard(self.autosave_config))
        menu.tk_popup(self.root.winfo_pointerx(),self.root.winfo_pointery())
    def split_route(self):
        r=self.record()
        if r and len(self.node_ids)==1:
            index=next(i for i,n in enumerate(r["nodes"]) if n["id"] in self.node_ids)
            policy=simpledialog.askstring("Dividir","Política de referencias: keep_first, expand_lists o cancelar",initialvalue="keep_first",parent=self.root)
            if policy:self.route_op("split",r["id"],index,policy)
    def merge_route(self):
        r=self.record()
        if not r:return
        other=self.choose("routes","Segunda ruta")
        if other and other!=r["id"] and messagebox.askyesno("Unir","Actualizar referencias de ambas rutas?",parent=self.root):self.route_op("merge",r["id"],other,True)
    def paste_route(self):
        from ..behavior.routes import clone_route
        r=clone_route(self.copied_route);r["name"]+=" (copia)"
        id=self.s.add("routes",r);self.tab.set("Rutas");self.selected={id};self.changed()
    def assign_profile(self):
        r=self.record();pid=self.choose("profiles","Perfil")
        if r and pid:self.route_op("metadata",r["id"],{"profile_ids":[pid]})
    def edit_handles(self):
        if self.active_route and len(self.node_ids)==1:
            r=find(self.s.doc.data,self.active_route);n=next(n for n in r["nodes"] if n["id"] in self.node_ids);p=n["position"]
            a=simpledialog.askstring("Tangente","Punto de control entrada X,Y,Z",initialvalue=",".join(map(str,[p[0]-.25,p[1],p[2]])),parent=self.root)
            b=simpledialog.askstring("Tangente","Punto de control salida X,Y,Z",initialvalue=",".join(map(str,[p[0]+.25,p[1],p[2]])),parent=self.root)
            if a and b:
                from ..behavior.models import position
                handles=[position(list(map(float,a.split(",")))),position(list(map(float,b.split(","))))]
                nav=NavigationProvider(self.s.doc);pid=(r.get("profile_ids") or [self.s.ensure_profile()])[0];nid=n["id"]
                def op(rr,d):
                    lookup={k["id"]:k for k in rr["nodes"]};lookup[nid]["handles"]=handles
                    for seg in rr["segments"]:
                        if nid not in (seg["from"],seg["to"]):continue
                        start,end=lookup[seg["from"]],lookup[seg["to"]]
                        if start["surface_id"]!=end["surface_id"] or seg.get("portal_id"):continue
                        p0=np.array(start["position"]);p3=np.array(end["position"])
                        p1=np.array(start["handles"][1]) if start.get("handles") else p0+(p3-p0)/3
                        p2=np.array(end["handles"][0]) if end.get("handles") else p3-(p3-p0)/3
                        count=max(2,min(1000,math.ceil((np.linalg.norm(p1-p0)+np.linalg.norm(p2-p1)+np.linalg.norm(p3-p2))/.25)))
                        pts=[((1-t)**3*p0+3*(1-t)**2*t*p1+3*(1-t)*t*t*p2+t**3*p3).tolist() for t in np.linspace(0,1,count)]
                        check(all(nav.segment_valid(x,y,start["surface_id"],pid) for x,y in zip(pts,pts[1:])),"CURVE_INVALID","Curva fuera de la navegación; no se guardan cambios")
                        seg["curve"]=pts
                self.s.behavior("Tangentes",lambda:self.s.routes.edit(r["id"],"Tangentes",op));self.changed()
    def change_theme(self):
        from workspace.model import THEMES
        theme=simpledialog.askstring("Tema"," / ".join(THEMES),initialvalue=self.look.theme,parent=self.root)
        if theme:
            self.look.store.set_theme(theme);self.look.reload();self.look.style(self.root);self.c=self.look.c;self.timeline_canvas.configure(bg=self.c["panel"]);self.draw_timeline()
    def autosave_config(self):
        n=simpledialog.askinteger("Autoguardado","Intervalo en segundos",initialvalue=self.autosave_seconds,minvalue=10,maxvalue=3600,parent=self.root)
        if n is not None:
            self.autosave_seconds=n;self.config_path.parent.mkdir(parents=True,exist_ok=True);atomic_write(self.config_path,canonical({"autosave_seconds":n}))
            self.root.after_cancel(self.autosave_id);self.autosave_id=self.root.after(n*1000,self.autosave)
    def portable(self):
        if self.s:
            check(not self.s.dirty,"SAVE_REQUIRED","Guarda antes de empaquetar")
            p=filedialog.asksaveasfilename(parent=self.root,defaultextension=".zip")
            if p:self.task("Empaquetando…",lambda j:self.s.project.portable(p,j),lambda _:self.status.set("Proyecto portable guardado"))
    def csv_dialog(self):
        if not self.s:return
        if messagebox.askyesno("CSV","¿Exportar lista? No = importar rutas CSV/JSON.",parent=self.root):
            p=filedialog.asksaveasfilename(parent=self.root,defaultextension=".csv")
            if p:
                check(not Path(p).exists(),"OUTPUT_EXISTS","Seleccione archivo nuevo")
                if self.active_kind=="routes":atomic_write(Path(p),export_routes(self.s.doc,"csv",list(self.selected) or None))
                else:
                    rows=self.s.doc.data.get(self.active_kind,[])
                    with open(p,"x",encoding="utf-8",newline="") as f:
                        w=csv.writer(f);w.writerow(["id","name","record_json"]);w.writerows((r["id"],r.get("name",""),json.dumps(r,ensure_ascii=False)) for r in rows)
        else:
            p=filedialog.askopenfilename(parent=self.root,filetypes=[("Datos","*.csv *.json")])
            if p:
                check(Path(p).stat().st_size<=32*1024**2,"ROUTE_LIMIT","Archivo grande")
                if self.active_kind=="agents":
                    self.import_agents_csv(p);return
                # Import into copy, then publish through existing history.
                d=self.s.snapshot();ids=import_routes(d,Path(p).read_bytes(),Path(p).suffix[1:])
                if messagebox.askyesno("Importación",f"Agregar {len(ids)} rutas validadas?",parent=self.root):
                    new=[r for r in d.data["routes"] if r["id"] in ids];self.s.behavior("Importar",lambda:self.s.history.transact("Importar",lambda x:x["routes"].extend(new)));self.changed()
    def import_agents_csv(self,path):
        with open(path,encoding="utf-8-sig",newline="") as stream:
            reader=csv.DictReader(stream);headers=reader.fieldnames or [];rows=[]
            for r in reader:
                check(len(rows)<10000,"CSV_LIMIT","Máximo 10000 filas");rows.append(r)
        check(rows and headers,"CSV","CSV sin filas")
        mapping=simpledialog.askstring("Mapear columnas","Nombre,X,Y,Z: escribe cuatro encabezados separados por coma. Disponibles: "+", ".join(headers),initialvalue="name,x,y,z",parent=self.root)
        if not mapping:return
        cols=mapping.split(",");check(len(cols)==4 and set(cols)<=set(headers),"CSV","Columnas desconocidas")
        id=self.choose("profiles","Perfil de los NPC")
        if not id:return
        self.can_edit_surface();records=[]
        for r in rows:
            pos=[float(r[k]) for k in cols[1:]];hit=self.s.point(pos[0],pos[2],self.sid)
            check(abs(hit[1]-pos[1])<=.05,"CSV_FLOOR","Y no corresponde a superficie seleccionada")
            records.append(agent(r[cols[0]],id,self.sid,hit))
        first="\n".join(r["name"]+" "+str(r["position"]) for r in records[:5])
        if messagebox.askyesno("Previsualizar CSV",f"{len(records)} NPC nuevos, UUID independientes.\n{first}\n¿Confirmar?",parent=self.root):
            self.s.behavior("CSV NPC",lambda:self.s.history.transact("CSV NPC",lambda d:d["agents"].extend(records)));self.changed()
    def choose(self,collection,prompt,optional=False):
        rows=self.s.doc.data[collection];text="\n".join(f"{i+1}: {r['name']}" for i,r in enumerate(rows))
        if not rows:return None
        n=simpledialog.askinteger("Seleccionar",prompt+"\n"+text,minvalue=1,maxvalue=len(rows),parent=self.root)
        return rows[n-1]["id"] if n else None
    def new_entity(self):
        if not self.s:return
        k=self.active_kind
        if k=="routes":self.tool.set("Polilínea");self.status.set("Marca nodos; Terminar trazo.");return
        if k=="zones":self.tool.set("Pincel zona");return
        if k=="interactions":self.tool.set("Interacción");return
        if k=="portals":self.tool.set("Portal");return
        name=simpledialog.askstring("Nuevo","Nombre",parent=self.root)
        if not name:return
        if k=="profiles":r=profile(name)
        elif k=="population_groups":
            p=self.s.ensure_profile();z=self.choose("zones","Zona de aparición");rt=self.choose("routes","Ruta");sc=self.choose("schedules","Horario (cancelar = ninguno)")
            count=simpledialog.askinteger("Población","Cantidad",minvalue=1,maxvalue=1000,parent=self.root)
            if count is None or not z:return
            r=group(name,p,count=count,spawn_zone_ids=[z],route_ids=[rt] if rt else [],schedule_id=sc)
        elif k=="schedules":r=schedule(name,[])
        elif k=="agents":
            p=self.s.ensure_profile();rt=self.choose("routes","Ruta");rr=find(self.s.doc.data,rt) if rt else None
            if not rr:return
            n=rr["nodes"][0];r=agent(name,p,n["surface_id"],n["position"],route_ids=[rt])
        elif k=="events":
            z=self.choose("zones","Destino de evento")
            if not z:return
            r=base(name,condition={"key":"alarm","op":"eq","value":True},target_type="zone",target_id=z,priority=10,duration=0,resume="resume",agent_ids=[],group_ids=[])
        else:return
        self.selected={self.s.add(k,r)};self.changed()
    def assign_refs(self):
        r=self.record()
        if not r:return
        route_id=self.choose("routes","Ruta (cancelar para conservar)")
        schedule_id=self.choose("schedules","Horario (cancelar para conservar)")
        values={}
        if route_id:values["route_ids"]=[route_id]
        if schedule_id:values["schedule_id"]=schedule_id
        if self.active_kind=="population_groups":
            for field,title in [("spawn_zone_ids","Aparición"),("work_zone_ids","Trabajo"),("home_zone_ids","Vivienda")]:
                z=self.choose("zones",title+" (cancelar para conservar)")
                if z:values[field]=[z]
        self.patch_current(values)
    def add_schedule_entry(self):
        r=self.record()
        if not r:return
        rid=self.choose("routes","Ruta del horario")
        if not rid:return
        a=simpledialog.askinteger("Horario","Inicio segundos 0–86399",minvalue=0,maxvalue=86399,parent=self.root)
        b=simpledialog.askinteger("Horario","Fin (puede cruzar medianoche)",minvalue=0,maxvalue=86400,parent=self.root)
        if a is not None and b is not None:self.patch_current({"entries":r["entries"]+[entry(a,b,"route",rid)]})
    def generate_population(self):
        r=self.record();s=self.s
        if not r:return
        snap=s.snapshot();g=s.generation
        def done(res):
            if s.generation!=g:self.status.set("El proyecto cambió: generación descartada");return
            rows=copy.deepcopy(snap.data["agents"]);s.behavior("Población",lambda:s.history.transact("Población",lambda d:d.update(agents=rows)));self.changed();self.status.set("Población generada; consulta el estado en NPC")
        self.task("Generando población…",lambda j:generate(snap,NavigationProvider(snap,j),r["id"],job=j),done)
    def changed(self):
        self.play=False;self.sim=None;self.sim_report=None;self.reports=[];self.refresh()
    def undo(self,redo=False):
        if self.s and self.s.undo(redo):self.changed();self.schedule_render()
    # Canvas coordinate contract: XZ clockwise screen, exact affine inverse.
    def screen(self,x,z):return x*self.scale+self.ox,z*self.scale+self.oy
    def world(self,x,y):return (x-self.ox)/self.scale,(y-self.oy)/self.scale
    def resize(self,e=None):
        if self.s:
            if not self.fitted:self.fit()
            else:self.schedule_render();self.draw()
    def fit(self):
        if not self.s:return
        lo,hi=self.s.doc.data["bounds"];w=max(100,self.canvas.winfo_width());h=max(100,self.canvas.winfo_height())
        raw=min((w-25)/max(hi[0]-lo[0],.0001),(h-25)/max(hi[2]-lo[2],.0001))
        self.scale=2.**max(-20,min(20,math.floor(math.log2(raw))));self.ox=w/2-self.scale*(lo[0]+hi[0])/2;self.oy=h/2-self.scale*(lo[2]+hi[2])/2
        self.fitted=True;self.schedule_render();self.draw()
    def zoom(self,x,y,d):
        if not self.s:return
        X,Z=self.world(x,y);self.scale=max(2.**-20,min(2.**20,self.scale*2.**d));self.ox=x-X*self.scale;self.oy=y-Z*self.scale
        self.schedule_render();self.draw()
    def toggle_panels(self):
        if not self.panels_hidden:self.horiz.forget(self.left);self.horiz.forget(self.right);self.vertical.forget(self.timeline)
        else:self.horiz.insert(0,self.left,weight=0);self.horiz.add(self.right,weight=0);self.vertical.add(self.timeline,weight=1)
        self.panels_hidden=not self.panels_hidden
        if not self.panels_hidden:
            self.root.update_idletasks();w=self.horiz.winfo_width()
            if w>200:self.horiz.sashpos(0,round(w*.22));self.horiz.sashpos(1,round(w*.76))
            self.schedule_render()
    def schedule_render(self):
        if not self.s:return
        self.render_serial+=1
        if self.render_job:self.root.after_cancel(self.render_job)
        self.render_job=self.root.after(70,self.render_base)
    def render_base(self):
        self.render_job=None
        if not self.s:return
        if self.preview_worker.busy:
            self.preview_worker.cancel();self.render_job=self.root.after(70,self.render_base);return
        w,h=min(4096,max(1,self.canvas.winfo_width())),min(4096,max(1,self.canvas.winfo_height()))
        self.ox=round(self.ox);self.oy=round(self.oy);b=(*self.world(0,0),*self.world(w,h));serial=self.render_serial;doc=self.s.snapshot();cache=self.cache;zoom=round(math.log2(self.scale));sid=self.sid
        levels=[]
        if sid:
            surf=next((s for s in doc.data["surfaces"] if s["id"]==sid),None)
            if surf:levels=[surf["level_id"]] if surf["level_id"] else []
        mini_key=(id(self.s),self.s.spatial_revision,tuple(levels));need_mini=mini_key!=self.mini_key
        def render(job):
            renderer=PreviewRenderer(doc,cache,job)
            result=renderer.render(w,h,bounds=b,level_ids=levels,show_navigation=True,show_collision=True,zoom_level=zoom)
            mini=renderer.render(180,112,level_ids=levels,show_navigation=True,show_collision=True) if need_mini else None
            return result,mini
        def done(result):
            if serial!=self.render_serial:return
            (im,meta),mini=result
            if mini:
                self.mini_photo=ImageTk.PhotoImage(mini[0],master=self.canvas);self.mini_meta=mini[1];self.mini_key=mini_key
            self.photo=ImageTk.PhotoImage(im,master=self.canvas)
            if self.base_item is None:self.base_item=self.canvas.create_image(0,0,anchor="nw",image=self.photo,tags="base")
            else:self.canvas.itemconfigure(self.base_item,image=self.photo);self.canvas.coords(self.base_item,0,0)
            self.canvas.tag_lower(self.base_item);self.rendered=(self.scale,self.ox,self.oy);self.draw()
        self.preview_worker.start(render,done,lambda e:self.status.set("Vista: "+str(e)) if getattr(e,"code",None)!="CANCELLED" else None)
    def build_index(self):
        self.route_idx=[];self.seg_coords=[];self.seg_meta=[];self.zone_geoms={}
        if not self.s:return
        d=self.s.doc.data;layers={l["id"]:l for l in d["layers"]};self.zone_geoms={z["id"]:Region(z["geometry"]) for z in d["zones"]}
        for r in d["routes"]:
            if r.get("archived") or not layers.get(r.get("layer_id"),{"visible":True})["visible"]:continue
            lookup={n["id"]:n for n in r["nodes"]}
            for seg in r["segments"]:
                a,b=lookup[seg["from"]],lookup[seg["to"]]
                if a.get("surface_id")!=b.get("surface_id"):continue
                pts=[a["position"],*seg.get("curve",[]),b["position"]]
                for p,q in zip(pts,pts[1:]):
                    self.seg_coords.append((p[0],p[2],q[0],q[2]));self.seg_meta.append((r["id"],a["surface_id"],color(r.get("color")),r["status"]))
            self.route_idx.extend((r["id"],n["id"],n["surface_id"],n["position"]) for n in r["nodes"])
        self.seg_coords=np.asarray(self.seg_coords,dtype=float).reshape(-1,4)
    def map_key(self):
        if not self.s:return
        selected=self.layers.selection()
        layer=next((v for v in self.s.doc.data["layers"] if selected and v["id"]==selected[0]),None)
        name="Sin selección" if layer is None else layer["name"][:25]+("" if layer["visible"] else " (oculta)")
        text=f"{self.scale:.4g} px/m · {name}"
        if self.layer_hint.cget("text")!=text:self.layer_hint.configure(text=text)
    def draw(self):
        if not self.s:return
        self.map_key()
        c=self.canvas;c.delete("overlay");w,h=c.winfo_width(),c.winfo_height();left,top=self.world(0,0);right,bottom=self.world(w,h)
        if self.base_item is not None:
            if self.rendered and self.rendered[0]==self.scale:c.coords(self.base_item,self.ox-self.rendered[1],self.oy-self.rendered[2]);c.itemconfigure(self.base_item,state="normal")
            else:c.itemconfigure(self.base_item,state="hidden")
        if self.grid.get():
            step=2.**math.ceil(math.log2(55/self.scale));start=math.floor(left/step)*step
            for x in np.arange(start,right+step,step):
                xx,_=self.screen(x,0);c.create_line(xx,0,xx,h,fill="#35424d",tags="overlay")
            for z in np.arange(math.floor(top/step)*step,bottom+step,step):
                _,yy=self.screen(0,z);c.create_line(0,yy,w,yy,fill="#35424d",tags="overlay")
        d=self.s.doc.data
        for z in d["zones"]:
            if z.get("surface_id")!=self.sid:continue
            g=self.zone_geoms.get(z["id"]) or Region(z["geometry"]);x0,z0,x1,z1=g.bounds
            if x1<left or x0>right or z1<top or z0>bottom:continue
            zone_color=color(z.get("color"),"#e6b569")
            if g.kind in ("polygon","multipolygon"):
                for outer,holes in g.polys:
                    for ring in [outer,*holes]:
                        c.create_polygon(*[p for x,y in ring for p in self.screen(x,y)],outline=zone_color,fill="",width=2 if z["id"] in self.selected else 1,tags="overlay")
            elif g.kind=="mask":
                # Only visible rows; consolidate horizontal runs using encoded tiles.
                for tx,tz,runs in z["geometry"]["tiles"]:
                    for rz,a,b in runs:
                        x=g.origin[0]+(tx*64+a)*g.cell;zz=g.origin[1]+(tz*64+rz)*g.cell;end=x+(b-a)*g.cell
                        if end<left or x>right or zz+g.cell<top or zz>bottom:continue
                        c.create_rectangle(*self.screen(x,zz),*self.screen(end,zz+g.cell),fill=zone_color,stipple="gray25",outline="",tags="overlay")
            else:c.create_rectangle(*self.screen(x0,z0),*self.screen(x1,z1),outline=zone_color,dash=(4,2),tags="overlay")
        drawn=0
        if len(self.seg_coords):
            a=self.seg_coords;visible=np.where((np.maximum(a[:,0],a[:,2])>=left)&(np.minimum(a[:,0],a[:,2])<=right)&(np.maximum(a[:,1],a[:,3])>=top)&(np.minimum(a[:,1],a[:,3])<=bottom))[0]
            # Suppress redundant lines below a pixel, not full visible segments.
            for i in visible:
                rid,sid,line_color,status=self.seg_meta[i]
                if self.sid and sid!=self.sid:continue
                x,z,X,Z=a[i]
                if abs(x-X)*self.scale+abs(z-Z)*self.scale<.7 and rid!=self.active_route:continue
                options=dict(fill=line_color,width=3 if rid==self.active_route else 1,dash=(4,3) if status in ("draft","warning") else (),arrow="last" if rid==self.active_route and math.hypot(x-X,z-Z)*self.scale>30 else "none",tags=("route_render","route:"+rid),state="normal")
                xy=(*self.screen(x,z),*self.screen(X,Z))
                if drawn<len(self.overlay_items):
                    item=self.overlay_items[drawn];c.coords(item,*xy);c.itemconfigure(item,**options)
                else:self.overlay_items.append(c.create_line(*xy,**options))
                drawn+=1
        for item in self.overlay_items[drawn:]:c.itemconfigure(item,state="hidden")
        c.tag_raise("route_render")
        for report in self.reports:
            if report.get("route_id")!=self.active_route:continue
            for result in report.get("segments",[]):
                points=result.get("waypoints",[])
                for a,b in zip(points,points[1:]):
                    if a["surface_id"]==b["surface_id"]==self.sid:
                        p,q=a["position"],b["position"]
                        c.create_line(*self.screen(p[0],p[2]),*self.screen(q[0],q[2]),fill="#77aaff" if result.get("status")=="OK" else "#ec9c9c",dash=(2,3),width=2,tags="overlay")
        for rid,nid,sid,p in self.route_idx:
            if sid!=self.sid or rid!=self.active_route:continue
            x,y=self.screen(p[0],p[2])
            if -5<x<w+5 and -5<y<h+5:c.create_oval(x-4,y-4,x+4,y+4,fill="#ffffff" if nid in self.node_ids else "#75d4ac",outline="#19222c",tags=("overlay","node:"+nid))
        for k in ("interactions","portals"):
            for r in d[k]:
                sid=r.get("surface_id",r.get("from_surface"));p=r.get("position",r.get("start"))
                if sid!=self.sid or not p:continue
                x,y=self.screen(p[0],p[2])
                if 0<x<w and 0<y<h:c.create_rectangle(x-4,y-4,x+4,y+4,outline="#e6b569",width=2,tags="overlay")
        states=(self.sim_report or {}).get("agents",[]) if self.sim_report else d["agents"]
        if self.heat.get() and self.sim_report:
            from collections import Counter
            occupancy=Counter((math.floor(a["position"][0]),math.floor(a["position"][2])) for a in states if a.get("surface_id")==self.sid and a.get("state") not in ("INACTIVE","DESPAWNING"))
            for (x,z),n in occupancy.items():
                if left-1<x<right and top-1<z<bottom:
                    c.create_rectangle(*self.screen(x,z),*self.screen(x+1,z+1),fill="#e6b569" if n<3 else "#ec9c9c",stipple="gray50",outline="",tags="overlay")
                    if self.scale>20:c.create_text(*self.screen(x+.5,z+.5),text=str(n),fill="white",tags="overlay")
        for a in states:
            if a.get("surface_id")!=self.sid:continue
            p=a["position"];x,y=self.screen(p[0],p[2])
            if 0<x<w and 0<y<h:
                col="#ec9c9c" if a.get("state")=="BLOCKED" else "#77aaff";c.create_oval(x-3,y-3,x+3,y+3,fill=col,outline="",tags="overlay")
        if self.points:
            pts=[self.screen(p[0],p[1]) for p in self.points]
            if len(pts)>1:c.create_line(*[x for p in pts for x in p],fill="#ffe182",width=2,dash=(4,2),tags="overlay")
            for x,y in pts[:100]:c.create_oval(x-2,y-2,x+2,y+2,fill="#ffe182",tags="overlay")
        unit="m" if d["units"]=="meter" else "u."
        rr=2.**math.floor(math.log2(100/self.scale));c.create_line(12,h-20,12+rr*self.scale,h-20,fill="white",width=2,tags="overlay");c.create_text(12,h-26,text=f"{rr:g} {unit}",anchor="sw",fill="white",tags="overlay");c.create_text(w-10,12,text="— Ruta  ·  ○ NPC  ·  □ Interacción/portal",anchor="ne",fill="white",tags="overlay")
        if self.mini_photo is not None and w>340 and h>180:
            xx,yy=w-190,h-126;c.create_image(xx,yy,image=self.mini_photo,anchor="nw",tags="overlay")
            m=np.asarray(self.mini_meta["screen_from_plane"])
            p=m@np.array([left,top,1]);q=m@np.array([right,bottom,1])
            c.create_rectangle(xx+max(0,min(180,p[0])),yy+max(0,min(112,p[1])),xx+max(0,min(180,q[0])),yy+max(0,min(112,q[1])),outline="white",width=1,tags="overlay")
    def hover(self,e):
        if not self.s:return
        x,z=self.world(e.x,e.y);self.coords.set(f"X {x:.2f}  Z {z:.2f}  ·  {self.s.doc.data['units']}  ·  {self.surface.get()}")
    def snapped_xz(self,x,z):
        if not self.snap.get():return x,z
        mode=self.snap_mode.get()
        if mode=="Grid":return round(x/.25)*.25,round(z/.25)*.25
        if mode=="Segmento" and len(self.seg_coords):
            best=None;radius=12/self.scale
            for i,(x0,z0,x1,z1) in enumerate(self.seg_coords):
                if self.seg_meta[i][1]!=self.sid or self.seg_meta[i][0]==self.active_route:continue
                vx,vz=x1-x0,z1-z0;den=vx*vx+vz*vz
                if den<=1e-18:continue
                t=max(0,min(1,((x-x0)*vx+(z-z0)*vz)/den));a,b=x0+t*vx,z0+t*vz;dist=math.hypot(a-x,b-z)
                if dist<=radius and (best is None or dist<best[0]):best=(dist,a,b)
            if best:return best[1],best[2]
        return x,z
    def can_edit_surface(self):
        check(self.sid is not None,"SURFACE","Define primero área transitable y elige superficie")
        s=next(s for s in self.s.doc.data["surfaces"] if s["id"]==self.sid);l=next(l for l in self.s.doc.data["layers"] if l["id"]==s["layer_id"]);check(not l["locked"],"LAYER_LOCKED","Capa bloqueada")
    def pan_press(self,e):self.gesture=("pan",e.x,e.y,self.ox,self.oy)
    def press(self,e):
        if not self.s:return
        self.canvas.focus_set();tool=self.tool.get();p=self.world(e.x,e.y)
        if tool=="Mano":self.pan_press(e);return
        if tool=="Seleccionar":
            hits=self.canvas.find_overlapping(e.x-4,e.y-4,e.x+4,e.y+4);tags=[t for i in hits for t in self.canvas.gettags(i)]
            nid=next((t[5:] for t in reversed(tags) if t.startswith("node:")),None);rid=next((t[6:] for t in reversed(tags) if t.startswith("route:")),None)
            if nid and self.active_route:
                if e.state&5:self.node_ids.symmetric_difference_update({nid})
                else:self.node_ids={nid}
                self.gesture=("drag",e.x,e.y);self.inspect();self.draw()
            elif rid:self.tab.set("Rutas");self.selected={rid};self.active_route=rid;self.node_ids.clear();self.refresh()
            else:self.gesture=("marquee",e.x,e.y)
        elif tool in ("Lápiz ruta","Pincel zona","Borrar zona"):self.points=[p];self.gesture=("stroke",)
        elif tool in ("Polilínea","Curva","Obstáculo","Área transitable","Medir"):
            self.points.append(p);self.draw()
            if tool=="Medir" and len(self.points)==2:self.guard(self.finish)
        elif tool in ("Interacción","Portal"):
            self.guard(lambda:self.point_action(tool,p))
    def motion(self,e):
        if not self.gesture:return
        kind=self.gesture[0]
        if kind=="pan":
            _,x,y,ox,oy=self.gesture;self.ox=ox+e.x-x;self.oy=oy+e.y-y;self.draw();self.schedule_render()
        elif kind=="stroke":
            p=self.world(e.x,e.y)
            if math.dist(self.points[-1],p)>=max(.08,2/self.scale) and len(self.points)<4096:self.points.append(p);self.draw()
        elif kind in ("drag","marquee"):
            self.canvas.delete("ghost");_,x,y=self.gesture
            if kind=="marquee":self.canvas.create_rectangle(x,y,e.x,e.y,outline="#ffe182",dash=(4,2),tags="ghost")
            else:self.canvas.create_line(x,y,e.x,e.y,fill="#ffe182",dash=(4,2),tags="ghost")
    def release(self,e):
        if not self.gesture:return
        g=self.gesture;self.gesture=None;self.canvas.delete("ghost")
        if g[0]=="stroke":self.guard(self.finish)
        elif g[0]=="drag":
            dx,dz=(e.x-g[1])/self.scale,(e.y-g[2])/self.scale
            if abs(dx)+abs(dz)>1e-8:
                def move():
                    self.can_edit_surface();r=find(self.s.doc.data,self.active_route)
                    if self.snap.get():
                        # Reproject each affected node on its own fixed surface; reject off-surface.
                        def op(rr,d):
                            for n in rr["nodes"]:
                                if n["id"] in self.node_ids:
                                    p=n["position"];n["position"]=self.s.point(p[0]+dx,p[2]+dz,n["surface_id"])
                        self.s.behavior("Mover",lambda:self.s.routes.edit(r["id"],"Mover",op));self.changed()
                    else:self.route_op("transform",r["id"],list(self.node_ids),(dx,0,dz))
                self.guard(move)
        elif g[0]=="marquee":
            x0,x1=sorted((g[1],e.x));y0,y1=sorted((g[2],e.y));self.node_ids={nid for rid,nid,sid,p in self.route_idx if rid==self.active_route and sid==self.sid and x0<=self.screen(p[0],p[2])[0]<=x1 and y0<=self.screen(p[0],p[2])[1]<=y1};self.inspect();self.draw()
    def cancel_gesture(self):
        self.gesture=None;self.points=[];self.portal_start=None;self.canvas.delete("ghost");self.draw()
    def finish(self):
        if not self.s or not self.points:return
        tool=self.tool.get();pts=self.points[:];self.points=[]
        if tool=="Medir":
            check(len(pts)==2,"MEASURE","Dos puntos");self.status.set(f"Distancia XZ: {math.dist(*pts):.3f} {self.s.doc.data['units']}");self.draw();return
        if tool in ("Área transitable","Obstáculo"):
            check(len(pts)>=3,"POLYGON","Marca tres o más puntos")
            y=simpledialog.askfloat("Elevación","Altura Y explícita",initialvalue=0,parent=self.root)
            if y is None:return
            l=self.s.spatial("Área",lambda:manual_polygon(self.s.doc,pts,"walkable" if tool=="Área transitable" else "obstacle",height=y));self.sid=l["surface_ids"][0];self.changed();self.schedule_render();return
        self.can_edit_surface()
        if tool in ("Pincel zona","Borrar zona"):
            existing=self.record() if self.active_kind=="zones" else None
            radius=simpledialog.askfloat("Pincel","Radio en unidades mundo",initialvalue=1,minvalue=.05,maxvalue=100,parent=self.root)
            if radius is None:return
            name=existing["name"] if existing else simpledialog.askstring("Zona","Nombre",parent=self.root)
            if not name:return
            id=self.s.brush(name,pts,self.sid,radius,existing["id"] if existing else None,tool=="Borrar zona");self.tab.set("Zonas");self.selected={id};self.changed();return
        if tool in ("Lápiz ruta","Polilínea","Curva"):
            points=[self.s.point(*self.snapped_xz(x,z),self.sid) for x,z in pts];check(len(points)>=2,"ROUTE","Mínimo dos puntos")
            name=simpledialog.askstring("Ruta","Nombre",initialvalue="Ruta "+str(len(self.s.doc.data["routes"])+1),parent=self.root)
            if not name:return
            if tool=="Lápiz ruta":
                pid=self.s.ensure_profile();provider=NavigationProvider(self.s.doc);id=self.s.behavior("Trazo",lambda:self.s.routes.freehand(name,points,self.sid,provider=provider,profile_id=pid))
            else:id=self.s.add_route(name,points,self.sid,snap=self.snap.get())
            if tool=="Curva":self.s.behavior("Curva",lambda:self.s.routes.smooth(id,NavigationProvider(self.s.doc),self.s.ensure_profile()))
            self.tab.set("Rutas");self.active_route=id;self.selected={id};self.changed()
    def point_action(self,tool,p):
        self.can_edit_surface();pos=self.s.point(*p,self.sid)
        if tool=="Portal" and self.portal_start is None:self.portal_start=(pos,self.sid);self.status.set("Selecciona piso y punto de destino");return
        name=simpledialog.askstring(tool,"Nombre",parent=self.root)
        if not name:return
        if tool=="Interacción":k="interactions";r=interaction(name,self.sid,pos)
        else:
            k="portals";start,sid=self.portal_start;r=portal(name,sid,self.sid,start,pos);self.portal_start=None
        self.selected={self.s.add(k,r)};self.tab.set(next(t for t,v in TABS.items() if v==k));self.changed()
    def validate(self):
        if not self.s:return
        snap=self.s.snapshot();g=self.s.generation
        def done(result):
            if self.s.generation!=g:self.status.set("Validación obsoleta");return
            self.problems,self.reports=result;self.tab.set("Problemas");self.status.set(f"Validación: {len(self.problems)} diagnósticos");self.fill_library();self.draw()
        self.task("Validando navegación…",lambda j:validate_export(snap,j),done)
    def export(self):
        if not self.s:return
        p=filedialog.asksaveasfilename(title="Nueva carpeta de exportación",parent=self.root)
        if not p:return
        prod=messagebox.askyesno("Exportación","Modo producción (bloquea errores)? No = borrador marcado.",parent=self.root)
        if prod:check(not self.s.dirty,"SAVE_REQUIRED","Guarda proyecto antes de producción")
        warnings=messagebox.askyesno("Advertencias","Aceptar advertencias no críticas?",parent=self.root) if prod else False
        selected=list(self.selected) if self.selected and self.active_kind!="problems" and messagebox.askyesno("Subset","Exportar selección y dependencias?",parent=self.root) else None
        snap=self.s.snapshot();self.task("Exportando datos neutrales…",lambda j:export_bundle(snap,p,selected,prod,warnings,job=j),lambda m:self.status.set(f"Exportación {m['mode']}: {m['error_count']} errores, {m['warning_count']} advertencias"))
    def reset_sim(self):
        self.play=False;self.sim=None;self.sim_report=None;self.draw();self.draw_timeline()
    def toggle_play(self):
        if not self.s:return
        self.play=not self.play
        if self.play:self.tick()
    def tick(self):
        if not self.s or self.worker.busy:return
        snap=self.s.snapshot() if self.sim is None else None;sim=self.sim;g=self.s.generation;seed=int(self.seed.get());clock=int(self.clock.get());n=max(1,min(10,int(self.speed.get()))) if self.play else 1
        def work(j):
            s=sim or Simulation(snap,seed,job=j)
            s.job=j;s.nav.job=j
            if sim is None:s.skip_time(clock)
            for _ in range(n):j.check();s.step()
            return s,s.report()
        def done(result):
            if not self.s or self.s.generation!=g:return
            self.sim,self.sim_report=result;self.clock.set(str(self.sim_report["game_seconds"]));self.draw();self.draw_timeline()
            self.timeline_info.config(text=f"Tick {self.sim_report['tick']} · activos {self.sim_report['active']} · virtualizados {self.sim_report['virtualized']} · {self.sim_report['states']}")
            if self.play:self.root.after(100,self.tick)
        self.task("Simulación local",work,done)
    def seek(self):
        self.play=False
        if self.sim:self.sim.skip_time(int(self.clock.get()));self.sim_report=self.sim.report();self.draw_timeline()
        else:self.tick()
    def event_dialog(self):
        if self.sim is None:return
        self.play=False
        name=simpledialog.askstring("Condición","Clave registrada (ej. alarm)",initialvalue="alarm",parent=self.root)
        if not name:return
        value=simpledialog.askstring("Valor","JSON: true / false / número / texto entre comillas",parent=self.root)
        if value is not None:self.sim.set_context({name:json.loads(value)});self.sim_report=self.sim.report();self.draw_timeline()
    def sim_export(self):
        if not self.sim_report:return
        p=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json")
        if not p:return
        check(not Path(p).exists(),"OUTPUT_EXISTS","Archivo nuevo")
        if p.lower().endswith(".csv"):
            with open(p,"x",encoding="utf8",newline="") as f:
                w=csv.writer(f);w.writerow(["event_json"]);w.writerows([json.dumps(e,ensure_ascii=False)] for e in self.sim_report["timeline"])
        else:atomic_write(Path(p),canonical(self.sim_report))
    def draw_timeline(self):
        if not self.s:return
        c=self.timeline_canvas;c.delete("all");w=max(200,c.winfo_width());scale=(w-110)/86400
        for hour in range(0,25,4):
            x=105+hour*3600*scale;c.create_text(x,10,text=f"{hour:02}:00",fill=self.c["muted"]);c.create_line(x,18,x,1000,fill=self.c["border"])
        self.blocks=[]
        self.schedule_page=min(self.schedule_page,max(0,(len(self.s.doc.data["schedules"])-1)//5))
        for i,s in enumerate(self.s.doc.data["schedules"][self.schedule_page*5:(self.schedule_page+1)*5]):
            y=24+20*i;c.create_text(5,y+8,text=s["name"][:15],anchor="w",fill=self.c["text"])
            for e in s["entries"]:
                ranges=[(e["start"],e["end"])] if e["start"]<e["end"] else [(e["start"],86400),(0,e["end"])]
                for a,b in ranges:
                    x0=105+a*scale;x1=105+b*scale;c.create_rectangle(x0,y,x1,y+16,fill=self.c["accent"],outline="");self.blocks.append((x0,y,x1,y+16,s["id"],e["id"],scale,e["start"],e["end"]))
        try:t=int(self.clock.get())%86400
        except ValueError:t=0
        x=105+t*scale;c.create_line(x,19,x,1000,fill=self.c["danger"],width=2)
    def timeline_press(self,e):
        self.timeline_drag=(e.x,next((b for b in self.blocks if b[0]<=e.x<=b[2] and b[1]<=e.y<=b[3]),None))
    def timeline_release(self,e):
        if not self.s:return
        x,b=getattr(self,"timeline_drag",(e.x,None))
        if b:
            delta=round((e.x-x)/b[6]/900)*900
            if delta:
                s=next(r for r in self.s.doc.data["schedules"] if r["id"]==b[4]);entries=copy.deepcopy(s["entries"])
                for row in entries:
                    if row["id"]==b[5]:row["start"]=(b[7]+delta)%86400;row["end"]=(b[8]+delta)%86400
                self.guard(lambda:self.s.patch("schedules",{s["id"]},{"entries":entries}));self.changed()
        else:
            self.clock.set(str(max(0,min(86399,round((e.x-105)/max(1,self.timeline_canvas.winfo_width()-110)*86400)))));self.guard(self.seek)
    def cancel(self):
        self.play=False;self.worker.cancel();self.preview_worker.cancel();self.cancel_gesture();self.status.set("Cancelación solicitada")
    def close(self):
        self.play=False
        if self.s and self.s.dirty and not messagebox.askyesno("Cerrar","Hay cambios sin guardar. ¿Cerrar sin guardarlos?",parent=self.root):return
        if self.worker.busy and not messagebox.askyesno("Cerrar","Cancelar operación en curso?",parent=self.root):return
        self.worker.close();self.preview_worker.close();self.root.after_cancel(self.autosave_id);self.root.destroy()

def main(argv=None):
    # Optional when this core is distributed independently of DVisual Engine.
    from pathlib import Path as _LocalePath
    import sys as _locale_sys
    _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
    if _locale_root is not None:
        if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
        from dvisual_i18n import install_ui
        install_ui()
    p=argparse.ArgumentParser(description="NPC Drawer visual");p.add_argument("project",nargs="?");args=p.parse_args(argv)
    root=tk.Tk();app=Editor(root)
    if args.project:app.task("Abriendo…",lambda j:Session(Project(args.project)),app.set_session)
    root.mainloop();return 0
