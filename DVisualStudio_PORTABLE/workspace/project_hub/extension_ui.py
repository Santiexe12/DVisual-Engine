"""B tabs and real export/recovery actions inside A's project window."""
import threading,queue,sys,subprocess
from pathlib import Path
from tkinter import ttk,filedialog,messagebox,simpledialog
from .ledger import Ledger,settings,set_settings
from .publication import TARGETS,compatibility,plan,publish
from .native_export import voice_export,GENERATORS
from .storage import HubError,resolve

class Extension:
    def __init__(self,hub):
        self.h=hub
        self.recovery=self.tab("Recuperación",("Estudio","Proyecto","Estado","Última revisión confirmada"))
        self.jobs=self.tab("Trabajos",("Operación","Estado","Actualizado","Resultado"))
        self.btn(self.recovery,"Verificar y abrir",self.reopen);self.btn(self.recovery,"Descartar aviso",self.dismiss);self.btn(self.recovery,"Recuperación nativa…",self.native_recover)
        self.btn(self.recovery,"Guardado automático",self.autosave)
        self.btn(self.jobs,"Actualizar",self.refresh)
        self.btn(self.jobs,"Abrir paquete",self.open_package)
        self.btn(self.jobs,"Reconciliar interrupción",self.reconcile)
        hub.tables["resources"].configure(selectmode="extended")
        resource_parent=hub.tables["resources"].master
        # Resource toolbar stays on the existing tab; add separate export action row.
        exportbar=ttk.Frame(resource_parent);exportbar.pack(fill="x",pady=3)
        hub.button(exportbar,"Exportar nativo…",self.export_native)
        hub.button(exportbar,"Publicar archivo independiente…",self.standalone)
    def tab(self,name,cols):
        tab=ttk.Frame(self.h.tabs,padding=8);self.h.tabs.add(tab,text=name)
        t=ttk.Treeview(tab,columns=cols,show="headings",selectmode="browse")
        for col in cols:t.heading(col,text=col);t.column(col,width=150)
        t.pack(fill="both",expand=True);row=ttk.Frame(tab);row.pack(fill="x")
        return (t,row)
    def btn(self,tab,label,fn):self.h.button(tab[1],label,fn)
    def refresh(self):
        self.rows={};self.jrows={}
        for t,_ in (self.recovery,self.jobs):
            for i in t.get_children():t.delete(i)
        if self.h.registry is None:return
        l=Ledger(self.h.registry)
        for r in l.interrupted():
            key=r["session_id"];self.rows[key]=r
            self.recovery[0].insert("","end",iid=key,values=(r["studio"],Path(r["native"]).name,r["state"],(r["saved"] or {}).get("sha256","—")[:12]))
        for j in l.list("jobs"):
            key=j["job_id"];self.jrows[key]=j
            self.jobs[0].insert("","end",iid=key,values=(j["operation"],j["state"],j["updated_utc"],str(j["result"] or j["error"] or "")))
        from .handoffs import Handoffs
        for j in Handoffs(self.h.registry).list():
            self.jobs[0].insert("","end",iid="handoff:"+j["request_id"],values=(j["action"],j["state"],j["updated_utc"],str(j["result"] or j["error"] or "")))
    def selected(self,tab,rows):
        ids=tab[0].selection()
        if not ids or ids[0] not in rows:raise HubError("INVALID_REQUEST","Selecciona un registro compatible.")
        return rows[ids[0]]
    def reopen(self):
        h=self.h;r=self.selected(self.recovery,self.rows)
        if h.app.controller.active() or r["state"]=="unknown":raise HubError("LOCK_BUSY","Propiedad del estudio no confirmada; no se abrirá otra instancia.")
        if r["studio"] in ("folder_optimizer","asset"):
            if messagebox.askyesno("Abrir estudio","Se abrirá la herramienta nativa sin iniciar ninguna recuperación automática.",parent=h.w):h.app.controller.open(r["studio"],native=r["native"])
            return
        if not messagebox.askyesno("Recuperación","¿Verificar y abrir la última revisión confirmada? No se reescribe el puntero.",parent=h.w):return
        def verify():
            import desktop_manager as mgr
            from .diagnostics import _run
            studio=r["studio"];py=mgr.ready(studio)
            if py is None:raise HubError("ENV_MISSING","Entorno nativo no disponible. Consulta Diagnóstico.")
            folder=mgr.SPECS[studio][0]
            code,out=_run([str(py),"-m","workspace.project_hub.recovery",r["session_id"]],mgr.ROOT/folder,mgr.env_for(folder),h.cancel.is_set,timeout=90)
            if code:raise HubError("RECOVERY_INVALID","No se pudo verificar la revisión nativa; conserva los archivos.")
            return True
        h.run(verify,lambda _:h.app.controller.open(r["studio"],native=r["native"]))
    def native_recover(self):
        h=self.h;r=self.selected(self.recovery,self.rows);reg=h.project()
        if h.app.controller.active() or r["state"]!="interrupted":raise HubError("LOCK_BUSY","No se puede recuperar mientras el propietario sea desconocido o esté activo.")
        if not any(n["studio_id"]==r["studio"] and n["mode"]=="managed" and str(resolve(reg.root,n["location"]))==r["native"] for n in reg.open_project()["native_projects"]):raise HubError("INVALID_REQUEST","Se requiere permiso gestionado del proyecto nativo")
        def invoke(*args):
            import desktop_manager as mgr,json
            from .diagnostics import _run
            studio=r["studio"];py=mgr.ready(studio)
            if py is None:raise HubError("ENV_MISSING","Entorno nativo ausente.")
            folder=mgr.SPECS[studio][0]
            code,out=_run([str(py),"-m","workspace.project_hub.recovery",r["session_id"],*args],mgr.ROOT/folder,mgr.env_for(folder),h.cancel.is_set,timeout=120)
            if code:raise HubError("RECOVERY_INVALID","Operación nativa no confirmada.")
            return json.loads(out)
        if r["studio"]=="npc":
            def select(d):
                labels={f'Revisión {x["revision"]} · {x["sha256"][:12]}':x["revision"] for x in d["candidates"]}
                choice=h.choose(list(labels),"Snapshots NPC verificados")
                if choice and messagebox.askyesno("Restaurar NPC","¿Restaurar la revisión verificada mediante el mecanismo nativo? Se conserva el historial.",parent=h.w):
                    h.run(lambda:invoke("npc-restore",str(labels[choice]),d["token"] or "none"),lambda _:h.app.controller.open("npc",native=r["native"]))
            h.run(lambda:invoke("npc-list"),select)
        elif r["studio"]=="motion":
            if messagebox.askyesno("Recuperar Motion","¿Revisar la captura interrumpida mediante la recuperación nativa? No se activará cámara ni se inventarán cuadros.",parent=h.w):h.run(lambda:invoke("motion-recover"),lambda _:h.app.controller.open("motion",native=r["native"]))
        else:raise HubError("UNSUPPORTED","Para este estudio usa Verificar y abrir; no se modifica su puntero de revisión.")
    def dismiss(self):
        if messagebox.askyesno("Descartar aviso","Solo se oculta el aviso; no se borran datos.",parent=self.h.w):Ledger(self.h.project()).dismiss(self.selected(self.recovery,self.rows));self.refresh()
    def autosave(self):
        r=self.h.project();enabled=settings(r)["autosave"]
        if messagebox.askyesno("Guardado automático",("Desactivar" if enabled else "Activar")+" guardado automático en proyectos gestionados compatibles?",parent=self.h.w):set_settings(r,not enabled);self.h.status.set("Guardado automático "+("desactivado" if enabled else "activado"))
    def open_package(self):
        row=self.selected(self.jobs,self.jrows);p=(row["result"] or {}).get("path")
        if not p or row["state"]!="succeeded":raise HubError("INVALID_REQUEST","No hay paquete publicado.")
        self.h.app.open_dir(p)
    def reconcile(self):
        if self.h.app.controller.active():raise HubError("LOCK_BUSY","Cierra el estudio actual.")
        Ledger(self.h.project()).abandoned_jobs();self.refresh()
    def export(self):
        h=self.h;r=h.project();rows=[h.rows[i] for i in h.tables["resources"].selection()]
        if not rows:raise HubError("INVALID_REQUEST","Selecciona uno o varios recursos.")
        if h.app.controller.active():raise HubError("LOCK_BUSY","Cierra el estudio activo.")
        from .workflow import prefs,save,t
        choices=[k for k in TARGETS if all(compatibility(x,k)[0] for x in rows)]
        choices.sort(key=lambda k:k!=prefs().get('target'))
        target=h.choose(choices,t("Perfil de exportación","Export profile"))
        if not target:return
        warning="\n".join(dict.fromkeys(compatibility(x,target)[1] for x in rows))
        dest=filedialog.asksaveasfilename(parent=h.w,title="Carpeta nueva de publicación")
        if not dest:return
        preview="\n".join(x["name"]+" · v"+str(x["revision"]) for x in rows[:8])
        warning=t(warning,"Keep the folder structure. Check scale, materials and rigs. NPZ and JSON require custom integration.")
        if target=="Godot":preview+="\nDVisual.tscn · Godot 4"
        if not messagebox.askyesno(t("Revisar publicación","Review export"),f'{target} · {len(rows)}\n{preview}\n{warning}\n{sum(m["bytes"] for x in rows for m in x["file_set"]):,} bytes.\n'+t("¿Copiar los archivos?","Copy these files?"),parent=h.w):return
        save(target=target)
        def work():
            import time
            last=[0.]
            def report(a,b):
                now=time.monotonic()
                if a==b or now-last[0]>=.25:last[0]=now;h.q.put(("progress",(a,b)))
            p=plan(r,[(x["resource_id"],x["revision"]) for x in rows],target,dest,True,h.cancel.is_set)
            return publish(r,p["plan_id"],h.cancel.is_set,report)
        h.run(work,lambda d:h.status.set("Paquete verificado: "+str(dest)))
    def standalone(self):
        from .registry import Registry,KINDS
        from .storage import home
        h=self.h
        if h.app.controller.active():raise HubError("LOCK_BUSY","Cierra el estudio actual.")
        kind=h.choose(list(KINDS),"Tipo de archivo finalizado")
        if not kind:return
        source=filedialog.askopenfilename(parent=h.w,title="Archivo finalizado y autorizado")
        if not source:return
        fmt=Path(source).suffix.lower().lstrip(".")
        targets=[t for t in TARGETS if fmt in TARGETS[t] and fmt in KINDS[kind][1] and kind!="npc_world"]
        target=h.choose(targets,"Destino de publicación independiente")
        if not target:return
        dest=filedialog.asksaveasfilename(parent=h.w,title="Carpeta de publicación nueva")
        if not dest:return
        if not messagebox.askyesno("Publicación independiente","¿Autorizar la referencia externa y copiar el archivo finalizado con sus dependencias? Se guardará un recibo local; no se activa otro proyecto ni se escribe en el original.",parent=h.w):return
        def work():
            root=home()/"project-hub"/"standalone";root.mkdir(parents=True,exist_ok=True)
            r=Registry(root)
            if not r.document.path.exists():r=Registry.create_project(root,"Publicaciones independientes")
            x=r.register_resource(r.open_project()["revision"],kind,source,external=True,cancel=h.cancel.is_set)
            p=plan(r,[(x["resource_id"],x["revision"])],target,dest,True,h.cancel.is_set)
            return publish(r,p["plan_id"],h.cancel.is_set)
        h.run(work,lambda _:h.status.set("Publicación independiente verificada: "+str(dest)))
    def export_native(self):
        h=self.h;r=h.project()
        if h.app.controller.active():raise HubError("LOCK_BUSY","Cierra el estudio activo.")
        studios={n["studio_id"] for n in r.open_project()["native_projects"] if (n["studio_id"] in GENERATORS and n["mode"]=="managed") or n["studio_id"]=="voice"}
        studio=h.choose(sorted(studios),"Exportador nativo")
        if studio=="voice":return self.export_voice()
        if not studio:return
        links={str(resolve(r.root,n["location"])):n["id"] for n in r.open_project()["native_projects"] if n["studio_id"]==studio and n["mode"]=="managed"}
        choice=h.choose(list(links),"Proyecto origen")
        if not choice:return
        fmt=h.choose(list(GENERATORS[studio]),"Formato")
        if not fmt:return
        selection=None
        if studio in ("motion","animation","optimization"):
            selection=simpledialog.askstring("Identificador de origen","ID exacto del clip o resultado nativo",parent=h.w)
            if not selection:return
        dest=filedialog.asksaveasfilename(parent=h.w,title="Carpeta nueva dentro de la raíz suite")
        if not dest:return
        if not messagebox.askyesno("Exportador nativo",f'¿Ejecutar {studio} · {fmt}? Puede usar su motor nativo. Si se solicita cancelar, se espera a que el nativo finalice de forma segura.',parent=h.w):return
        def work():
            import desktop_manager as mgr,json
            from .diagnostics import _run
            py=mgr.ready(studio)
            if py is None:raise HubError("ENV_MISSING","Entorno nativo ausente; usa Diagnóstico.")
            if h.cancel.is_set():raise HubError("CANCELLED","Exportación cancelada antes del inicio")
            folder=mgr.SPECS[studio][0]
            from .storage import identifier,local
            import time
            token=identifier();cancel_file=local(r.root/".dvisual"/"controls"/(token+".cancel"));cancel_file.parent.mkdir(parents=True,exist_ok=True)
            request=json.dumps(dict(link_id=links[choice],format=fmt,destination=dest,selection=selection,cancel_token=token))
            try:
                with (mgr.LOG/(studio+"-native-export.log")).open("a",encoding="utf8") as f:
                    proc=subprocess.Popen([str(py),"-m","workspace.project_hub.native_export",request],cwd=mgr.ROOT/folder,env=mgr.env_for(folder),stdout=f,stderr=subprocess.STDOUT,creationflags=mgr.FLAGS)
                    while proc.poll() is None:
                        if h.cancel.is_set() and not cancel_file.exists():
                            with cancel_file.open("xb") as control:control.write(b"cancel")
                        time.sleep(.2)
                if proc.returncode:raise HubError("CANCELLED" if h.cancel.is_set() else "EXPORT_FAILED","Exportación nativa no confirmada; consulta registros y trabajos.")
                return True
            finally:cancel_file.unlink(missing_ok=True)
        h.run(work,lambda _:h.status.set("Exportación nativa completada y registrada."))
    def export_voice(self):
        h=self.h;r=h.project()
        if h.app.controller.active():raise HubError("LOCK_BUSY","Cierra el estudio activo.")
        ns={str(resolve(r.root,n["location"])):n["id"] for n in r.open_project()["native_projects"] if n["studio_id"]=="voice"}
        if not ns:raise HubError("MISSING_RESOURCE","Vincula primero un proyecto Voice.")
        choice=h.choose(list(ns),"Proyecto Voice"); 
        if not choice:return
        dest=filedialog.asksaveasfilename(parent=h.w,title="Nueva carpeta de exportación Voice dentro de la raíz del proyecto")
        if not dest:return
        if not messagebox.askyesno("Exportación nativa Voice","¿Exportar todas las tomas actuales? No se generará voz nueva.",parent=h.w):return
        h.run(lambda:voice_export(r,ns[choice],dest),lambda _:h.status.set("Exportación nativa registrada; ya puedes publicar el recurso."))
