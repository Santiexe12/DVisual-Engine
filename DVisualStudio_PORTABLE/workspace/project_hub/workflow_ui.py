# SPDX-License-Identifier: GPL-3.0-or-later
from tkinter import ttk,filedialog,messagebox
from .workflow import t,template,intake,prefs,save,targets,Path
from .registry import set_active_project
from .publication import TARGETS,compatibility

def drops(window,callback):
    if not hasattr(window,'q'):return
    from qtui.binding import C
    class Drop(C.QObject):
        def eventFilter(self,obj,event):
            if event.type() in (C.QEvent.DragEnter,C.QEvent.Drop) and event.mimeData().hasUrls():
                urls=event.mimeData().urls()
                if urls and all(u.isLocalFile() for u in urls):
                    event.acceptProposedAction()
                    if event.type()==C.QEvent.Drop:
                        paths=[u.toLocalFile() for u in urls]
                        window.after_idle(lambda:callback(paths))
                    return True
            return False
    window._drop=Drop(window.q)
    window.q.setAcceptDrops(True)
    window.q.installEventFilter(window._drop)

class Flow:
    def __init__(self,h,top):
        self.h=h
        bar=h.strip(top)
        h.button(bar,t('Plantilla','Template'),self.new)
        h.button(bar,t('Importar lote','Import batch'),self.add,primary=True)
        h.button(bar,t('Enviar selección','Send selection'),lambda:h.send(True))
        h.button(bar,t('Exportar','Export'),self.export)
        h.button(bar,t('Instalar plugin Godot','Install Godot plugin'),self.plugin)
        self.eco=h.button(bar,'',self.toggle)
        self.eco_label()
        self.detail=ttk.Label(top,text='',wraplength=820,style='Muted.TLabel');self.detail.pack(fill='x',anchor='w',pady=4)
        h.tables['resources'].bind('<<TreeviewSelect>>',lambda e:self.info())
        for key,fn in [('i',self.add),('e',self.export),('t',lambda:h.send(True))]:
            h.w.bind('<Control-'+key+'>',lambda e,f=fn:h.guard(f))
        drops(h.w,lambda paths:h.guard(lambda:self.add(paths)))
    def plugin(self):
        from .connect import install
        folder=filedialog.askdirectory(parent=self.h.w,mustexist=True)
        if folder and messagebox.askyesno('Godot',t('¿Crear addons/dvisual en ','Create addons/dvisual in ')+folder+'?',parent=self.h.w):
            install(folder)
            self.h.status.set(t('Actívalo en Proyecto → Ajustes del proyecto → Plugins.','Enable it in Project → Project Settings → Plugins.'))
    def eco_label(self):
        from . import storage,publication
        storage.BLOCK=publication.BLOCK=262144 if prefs().get('eco') else 1048576
        self.eco.configure(text=t('Ahorro','Eco mode')+(' ✓' if prefs().get('eco') else ' ○'))
    def toggle(self):
        save(eco=not prefs().get('eco'));self.eco_label()
        self.h.status.set(t('El ajuste se aplica al abrir el próximo estudio.','Applies to the next studio launch.'))
    def new(self):
        h=self.h
        if h.app.controller.active():raise ValueError(t('Cierra el estudio activo.','Close the active studio.'))
        choice=h.choose(['Pulso',t('Proyecto vacío','Empty project')],t('Crear en una carpeta nueva','Create in a new folder'))
        if not choice:return
        folder=filedialog.askdirectory(parent=h.w,mustexist=True)
        if not folder:return
        def done(reg):
            set_active_project(reg);h.registry=reg;h.refresh();h.tabs.select(0)
        h.run(lambda:template(folder,choice=='Pulso',h.cancel.is_set),done)
    def add(self,paths=None):
        h=self.h
        if not h.registry:
            h.status.set(t('Crea una plantilla o abre un proyecto antes de importar.','Create a template or open a project first.'))
            return
        reg=h.project()
        paths=paths or filedialog.askopenfilenames(parent=h.w)
        if not paths:return
        if len(paths)>128:raise ValueError(t('Máximo 128 archivos.','Up to 128 files.'))
        outside=[str(p) for p in paths if not Path(p).is_relative_to(reg.root)]
        if outside and not messagebox.askyesno(t('Referencias externas','External references'),t('¿Vincular archivos externos sin moverlos?','Link external files without moving them?')+'\n'+str(len(outside))+'\n'+'\n'.join(outside[:4]),parent=h.w):return
        def done(result):
            rows,errors=result;tree=h.tables['resources'];h.tabs.select(0)
            if rows:tree.selection_set(*[r['resource_id']+':'+str(r['revision']) for r in rows])
            h.status.set((t('Cancelado · ','Cancelled · ') if h.cancel.is_set() else '')+t('Listos','Ready')+f' {len(rows)} · '+t('Revisar','Review')+f' {len(errors)}')
            if errors:messagebox.showinfo(t('Revisar','Review'),'\n'.join(errors[:8]),parent=h.w)
        h.run(lambda:intake(reg,paths,h.cancel.is_set),done)
    def info(self):
        h=self.h
        rows=[h.rows[key] for key in h.tables['resources'].selection() if key in h.rows]
        if not rows:
            text=t('Crea una plantilla o abre un proyecto.','Create a template or open a project.') if not h.registry else t('Importa archivos (Ctrl+I) o selecciona recursos para exportar (Ctrl+E).','Import files (Ctrl+I) or select resources to export (Ctrl+E).')
            if h.ext.rows:text+=t(' Sesiones interrumpidas en Recuperación.',' Interrupted sessions in Recovery.')
        else:
            dest=', '.join(k for k in TARGETS if all(compatibility(r,k)[0] for r in rows))
            size=sum(m['bytes'] for r in rows for m in r['file_set'])
            text=f'{len(rows)} · {size/1048576:.2f} MiB · '+(dest or t('Requiere exportación nativa','Native export required'))
            if len(rows)==1:
                r=rows[0];receivers=', '.join(targets(r))
                text+=f" · {r['created_utc'][:16].replace('T',' ')} UTC"
                if receivers:text+=' · Ctrl+T → '+receivers
        self.detail.configure(text=text)
    def export(self):
        self.h.tabs.select(0)
        self.h.ext.export()
