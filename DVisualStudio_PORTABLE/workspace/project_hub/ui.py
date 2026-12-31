"""Project workspace. All costly file verification runs in one cancellable worker."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from pathlib import Path
import threading,queue
from .registry import Registry,active_project,set_active_project,KINDS,STUDIOS
from .storage import resolve
from .handoffs import Handoffs,targets
from .storage import HubError
from ..amateur import tr2
from ..hud import command_strip

class Hub:
    def __init__(self,app):
        self.app=app;self.w=tk.Toplevel(app.root);self.w.title("Proyectos · DVisual");self.w.geometry("1120x700");self.w.minsize(680,510)
        self.cancel=threading.Event();self.q=queue.Queue();self.busy=False;self.registry=None;self.rows={};self.controls=[]
        self.w.protocol("WM_DELETE_WINDOW",self.close)
        top=ttk.Frame(self.w,padding=10);top.pack(fill="x")
        self.c=app.c
        header=ttk.Frame(top);header.pack(fill="x",pady=(0,8))
        ttk.Label(header,text=tr2("Gestión del proyecto","Project management"),style="Title.TLabel").pack(anchor="w")
        self.title=ttk.Label(header,text="Sin proyecto activo",style="Muted.TLabel",wraplength=900);self.title.pack(fill="x",anchor="w",pady=(3,0))
        bar=self.strip(top)
        for name,fn in [("Crear",self.create),("Abrir",self.open),("Desactivar",self.deactivate),("Carpeta",self.folder),("Actualizar",self.refresh)]:self.button(bar,name,fn)
        self.tabs=ttk.Notebook(self.w);self.tabs.pack(fill="both",expand=True,padx=10)
        self.tables={}
        for key,title,columns in [("resources","Recursos",("Nombre","Tipo","Revisión","Estado","Receptores")),("native","Proyectos nativos",("Estudio","Carpeta","Modo","Estado")),("handoffs","Transferencias",("Destino","Acción","Estado","Resultado"))]:
            tab=ttk.Frame(self.tabs,padding=8);self.tabs.add(tab,text=title)
            table=ttk.Treeview(tab,columns=columns,show="headings",selectmode="browse")
            for col in columns:table.heading(col,text=col);table.column(col,width=150)
            sb=ttk.Scrollbar(tab,command=table.yview);table.configure(yscrollcommand=sb.set);sb.pack(side="right",fill="y");table.pack(fill="both",expand=True)
            self.tables[key]=table;actions=self.strip(tab)
            if key=="resources":
                for name,fn in [("Registrar",self.register),("Nueva revisión",lambda:self.register(True)),("Verificar",self.verify),("Relocalizar",self.relink),("Desvincular",self.unlink)]:self.button(actions,name,fn)
            elif key=="native":
                self.button(actions,"Vincular proyecto",self.link);self.button(actions,"Abrir estudio",self.open_native);self.button(actions,"Desvincular",self.unlink_native)
            else:self.button(actions,"Cancelar pendiente",self.cancel_handoff)
        self.bottom=ttk.Frame(self.w,padding=10);self.bottom.pack(fill="x")
        self.status=tk.StringVar(value="Selecciona un proyecto existente o crea uno.");ttk.Label(self.bottom,textvariable=self.status,wraplength=520,style="Muted.TLabel").pack(side="left",fill="x",expand=True)
        self.stop=ttk.Button(self.bottom,text="Cancelar operación",command=self.cancel.set,state="disabled",style="Danger.TButton");self.stop.pack(side="right")
        try:self.registry=active_project()
        except Exception as e:self.status.set(str(e))
        from .extension_ui import Extension
        self.ext=Extension(self)
        from .workflow_ui import Flow
        self.flow=Flow(self,top)
        from .production_ui import Production
        self.production=Production(self,top)
        def resize(e):
            self.title.configure(wraplength=max(240,e.width-36))
            self.flow.detail.configure(wraplength=max(240,e.width-36))
        self.w.bind("<Configure>",resize,add="+")
        self.refresh()
        if self.registry:self.status.set("Ctrl+I · Importar   /   Ctrl+T · Enviar   /   Ctrl+E · Exportar")
    def strip(self,parent):
        return command_strip(parent,self.c,height=36,padx=0)
    def button(self,parent,label,fn,primary=False):
        style="Accent.TButton" if primary else "TButton"
        b=ttk.Button(parent,text=label,style=style,command=lambda:self.guard(fn))
        b.pack(side="left",padx=3,pady=2);self.controls.append(b);return b
    def guard(self,fn):
        if self.busy:return
        try:fn()
        except Exception as e:self.status.set(str(e))
    def project(self):
        if self.registry is None:raise ValueError("Abre un proyecto primero.")
        return self.registry
    def refresh(self):
        self.rows.clear()
        for t in self.tables.values():
            for i in t.get_children():t.delete(i)
        if not self.registry:
            self.title.configure(text="Sin proyecto activo")
            if hasattr(self,"ext"):self.ext.refresh()
            if hasattr(self,"flow"):self.flow.info()
            return
        r=self.registry;d=r.open_project();self.title.configure(text=d["display_name"]+" · "+str(r.root))
        for rec in d["resources"]:
            i=rec["resource_id"]+":"+str(rec["revision"]);self.rows[i]=rec
            state=tr2("Presente","Present") if all(resolve(r.root,m["location"]).is_file() for m in rec["file_set"]) else tr2("Archivo ausente","Missing file")
            self.tables["resources"].insert("","end",iid=i,values=(rec["name"],rec["kind"],rec["revision"],state,", ".join(targets(rec)) or "—"))
        for n in d["native_projects"]:
            p=resolve(r.root,n["location"]);self.rows[n["id"]]=n;self.tables["native"].insert("","end",iid=n["id"],values=(n["studio_id"],str(p),n["mode"],tr2("Presente","Present") if p.is_dir() else tr2("Ausente","Missing")))
        for h in Handoffs(r).list():
            i=h["request_id"];self.rows[i]=h;self.tables["handoffs"].insert("","end",iid=i,values=(h["receiver"],h["action"],h["state"],str(h["result"] or h["error"] or "")))
        if hasattr(self,"ext"):self.ext.refresh()
        if hasattr(self,"flow"):self.flow.info()
    def selected(self,key):
        ids=self.tables[key].selection()
        if not ids:raise ValueError("Selecciona una fila.")
        return self.rows[ids[0]]
    def choose(self,values,title):
        if not values:raise ValueError("No hay opciones compatibles.")
        d=tk.Toplevel(self.w);d.title(title);d.transient(self.w);d.grab_set()
        var=tk.StringVar(value=values[0]);ttk.Label(d,text=title).pack(padx=15,pady=8)
        ttk.Combobox(d,textvariable=var,values=values,state="readonly",width=44).pack(padx=15,pady=5)
        out=[];ttk.Button(d,text="Aceptar",command=lambda:(out.append(var.get()),d.destroy())).pack(pady=8)
        self.w.wait_window(d);return out[0] if out else None
    def external(self,p):
        if Path(p).is_relative_to(self.project().root):return False
        if not messagebox.askyesno("Referencia externa","¿Autorizar esta ruta externa? No se copiará ni eliminará su contenido.",parent=self.w):raise HubError("CANCELLED","Referencia cancelada.")
        return True
    def create(self):
        if self.app.controller.active():raise ValueError("Cierra el estudio actual antes de cambiar de proyecto.")
        p=filedialog.askdirectory(parent=self.w,title="Carpeta raíz")
        if p:
            n=simpledialog.askstring("Crear proyecto","Nombre",parent=self.w)
            if n:self.registry=Registry.create_project(p,n);set_active_project(self.registry);self.refresh()
    def open(self):
        if self.app.controller.active():raise ValueError("Cierra el estudio actual antes de cambiar de proyecto.")
        p=filedialog.askdirectory(parent=self.w,title="Raíz del proyecto DVisual")
        if p:
            r=Registry(p);r.open_project();set_active_project(r);self.registry=r;self.refresh()
    def deactivate(self):
        if self.app.controller.active():raise ValueError("Cierra el estudio actual antes de cambiar de proyecto.")
        set_active_project(None);self.registry=None;self.refresh()
    def folder(self):self.app.open_dir(self.project().root)
    def run(self,fn,done=None):
        self.busy=True;self.cancel.clear()
        for b in self.controls:b.configure(state="disabled")
        self.stop.configure(state="normal");self.status.set("Verificando archivos…")
        def work():
            try:self.q.put((True,fn()))
            except Exception as e:self.q.put((False,str(e)))
        def poll():
            try:ok,v=self.q.get_nowait()
            except queue.Empty:self.w.after(100,poll);return
            if ok=="progress":
                self.status.set(f"Copiados {v[0]:,} de {v[1]:,} bytes");self.w.after(100,poll);return
            self.busy=False;self.stop.configure(state="disabled")
            for b in self.controls:b.configure(state="normal")
            self.status.set("Operación completada" if ok else v)
            if ok:
                self.refresh()
                if done:self.guard(lambda:done(v))
            else:self.refresh()
        threading.Thread(target=work,daemon=True).start();self.w.after(100,poll)
    def register(self,new=False):
        r=self.project();old=self.selected("resources") if new else None;k=old["kind"] if old else self.choose(list(KINDS),"Tipo de recurso")
        if not k:return
        p=filedialog.askopenfilename(parent=self.w,title="Archivo finalizado")
        if not p:return
        ext=self.external(p);rev=r.open_project()["revision"]
        self.run(lambda:r.register_resource(rev,k,p,external=ext,resource_id=old["resource_id"] if old else None,cancel=self.cancel.is_set))
    def verify(self):
        r=self.project();x=self.selected("resources")
        self.run(lambda:r.resolve_resource(x["resource_id"],x["revision"],cancel=self.cancel.is_set),lambda _:self.status.set("Contenido verificado por SHA-256"))
    def relink(self):
        r=self.project();x=self.selected("resources");p=filedialog.askopenfilename(parent=self.w,title="Nueva ubicación del mismo archivo")
        if p:
            ext=self.external(p);rev=r.open_project()["revision"];self.run(lambda:r.relink_resource(rev,x["resource_id"],x["revision"],p,ext,self.cancel.is_set))
    def unlink(self):
        r=self.project();x=self.selected("resources")
        if messagebox.askyesno("Desvincular","¿Quitar referencia sin borrar archivos?",parent=self.w):r.unlink_resource(r.open_project()["revision"],x["resource_id"],x["revision"]);self.refresh()
    def link(self):
        r=self.project();s=self.choose(list(STUDIOS),"Estudio nativo")
        if not s:return
        p=filedialog.askdirectory(parent=self.w,title="Proyecto existente")
        if not p:return
        ext=self.external(p);managed=messagebox.askyesno("Permisos","¿Permitir escrituras mediante operaciones nativas de este estudio?",parent=self.w)
        r.register_native_project(r.open_project()["revision"],s,p,ext,managed);self.refresh()
    def unlink_native(self):
        r=self.project();x=self.selected("native")
        if messagebox.askyesno("Desvincular","¿Quitar referencia sin borrar archivos?",parent=self.w):
            r.document.change(r.open_project()["revision"],lambda d:d.update(native_projects=[n for n in d["native_projects"] if n["id"]!=x["id"]]));self.refresh()
    def open_native(self):
        r=self.project();x=self.selected("native")
        if self.app.controller.active():raise ValueError("Cierra primero el estudio actual.")
        self.app.controller.open(x["studio_id"],native=str(resolve(r.root,x["location"])))
    def send(self,quick=False):
        self.tabs.select(0)
        if len(self.tables["resources"].selection())!=1:raise ValueError("Selecciona un recurso / Select one resource")
        r=self.project();x=self.selected("resources");options=targets(x)
        if not options:raise ValueError("No hay receptores compatibles.")
        if self.app.controller.active():raise ValueError("Guarda y cierra primero el estudio actual.")
        receiver=next(iter(options)) if quick and len(options)==1 else self.choose(list(options),"Receptor")
        if not receiver:return
        native=None
        if options[receiver]!="index_asset":
            ns=[n for n in r.open_project()["native_projects"] if n["studio_id"]==receiver and n["mode"]=="managed"]
            if not ns:raise ValueError("Vincula primero un proyecto gestionado del receptor.")
            labels={str(resolve(r.root,n["location"])):n["id"] for n in ns};choice=next(iter(labels)) if quick and len(labels)==1 else self.choose(list(labels),"Proyecto receptor")
            if not choice:return
            native=labels[choice]
        if quick and native and len(labels)==1 and not messagebox.askyesno("DVisual",x["name"]+" → "+receiver+" · "+choice+"\n"+options[receiver]+"?",parent=self.w):return
        def launch(d):
            if self.app.controller.active() or not self.app.controller.open(receiver,handoff=d["request_id"]):
                Handoffs(r).transition(d["request_id"],d["revision"],"cancelled")
                self.refresh()
                raise ValueError("Cierra el estudio y vuelve a enviar. / Close the studio and send again.")
        self.run(lambda:Handoffs(r).create(x["resource_id"],x["revision"],receiver,native,self.cancel.is_set),launch)
    def cancel_handoff(self):
        r=self.project();x=self.selected("handoffs");Handoffs(r).transition(x["request_id"],x["revision"],"cancelled");self.refresh()
    def close(self):
        if self.busy:self.cancel.set();self.status.set("Cancelando; espera a que finalice.");return
        self.w.destroy()
