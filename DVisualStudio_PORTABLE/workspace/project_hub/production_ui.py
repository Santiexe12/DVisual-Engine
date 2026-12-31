# SPDX-License-Identifier: GPL-3.0-or-later
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from . import production as core
from .workflow import t
from .publication import TARGETS
from .storage import read,local

class Production:
    def __init__(self,h,top):
        self.h=h
        row=h.strip(top)
        for label,fn in [(t('Comparar 3D','Compare 3D'),self.compare),(t('Automatizar','Automate'),self.editor),(t('Revisiones','Revisions'),self.history),(t('Aprender','Learn'),self.lessons),(t('Diagnóstico','Diagnostics'),self.audit)]:
            h.button(row,label,fn,primary=fn==self.editor)
        if hasattr(h.w,'q'):
            from .viewer import capture
            capture(h.w.q)
            ttk.Label(row,text=' F8 PNG · F9 MP4',style='Muted.TLabel').pack(side='left')
    def selected(self):
        h=self.h;h.tabs.select(0)
        rows=[h.rows[key] for key in h.tables['resources'].selection()]
        if not rows:raise ValueError(t('Selecciona recursos en la tabla.','Select resources in the table.'))
        return rows
    def compare(self):
        h=self.h;rows=self.selected()
        if len(rows)>2:raise ValueError(t('Selecciona uno o dos modelos.','Select one or two models.'))
        if not hasattr(h.w,'q'):raise ValueError('Qt · GLB / glTF / OBJ')
        reg=h.project()
        def show(models):
            from .viewer import Compare
            if getattr(self,'view',None):
                try:self.view.close()
                except RuntimeError:pass
            h.tables['resources'].selection_set(*[r['resource_id']+':'+str(r['revision']) for r in rows])
            h.status.set(t('Arrastra para girar. Cierra el visor y pulsa Automatizar.','Drag to orbit. Close the viewer and press Automate.'))
            self.view=Compare(h.w.q,models);self.view.show()
        h.run(lambda:[core.geometry(reg,r,h.cancel.is_set) for r in rows],show)
    def history(self):
        h=self.h;r=self.selected()[0];reg=h.project()
        rows=[x for x in reg.open_project()['resources'] if x['resource_id']==r['resource_id']]
        labels={f"v{x['revision']} · {x['created_utc'][:16]} · {x['file_set'][0]['sha256'][:10]}":x for x in reversed(rows)}
        choice=h.choose(list(labels),t('Recuperar en carpeta nueva','Restore to a new folder'))
        if not choice:return
        dest=filedialog.asksaveasfilename(parent=h.w,title=t('Carpeta nueva','New folder'))
        if dest:h.run(lambda:core.recover(reg,labels[choice],dest,h.cancel.is_set),h.status.set)
    def audit(self):
        h=self.h
        def done(rows):
            text='\n'.join(('✓ ' if ok else '⚠ ')+name for name,ok in rows)
            if messagebox.askyesno(t('Inventario de módulos','Module inventory'),text+'\n\n'+t('¿Abrir el diagnóstico del sistema?','Open system diagnostics?'),parent=h.w):h.app.diagnostics()
        h.run(core.audit,done)
    def lessons(self):
        h=self.h
        choices=[t('Comparar dos modelos','Compare two models'),t('Comprobar un lote','Validate a batch'),t('Enviar una toma a Animation','Send a take to Animation')]
        if not h.registry:
            h.flow.new()
            return
        choice=h.choose(choices,t('Ejercicios','Exercises'))
        if not choice:return
        self.exercise(choices.index(choice))
    def exercise(self,index):
        h=self.h
        if not h.registry:
            h.status.set(t('Empieza con Plantilla → Pulso.','Start with Template → Pulso.'));return
        rows=h.registry.open_project()['resources']
        models=[r for r in rows if r['media_format'] in ('glb','gltf','obj')]
        if index!=2 and len(models)<2:
            h.status.set(t('Importa dos modelos con Ctrl+I.','Import two models with Ctrl+I.'));return
        h.tabs.select(0)
        if index!=2:h.tables['resources'].selection_set(*[r['resource_id']+':'+str(r['revision']) for r in models[:2]])
        h.status.set(t('Gira ambos modelos. Cierra el visor y usa Automatizar para verificar la selección.','Orbit both models. Close the viewer and use Automate to check the selection.'))
        if index==0:self.compare()
        elif index==1:
            h.status.set(t('Elige Godot y ejecuta con las dos casillas desmarcadas.','Choose Godot and run with both boxes unchecked.'))
            self.editor()
        else:
            take=next((r for r in rows if r['kind']=='motion_take'),None)
            if not take:raise ValueError(t('Añade una toma NPZ de Motion.','Add a Motion NPZ take.'))
            h.tables['resources'].selection_set(take['resource_id']+':'+str(take['revision']))
            h.status.set(t('Pulsa Ctrl+T y revisa el proyecto de Animation antes de confirmar.','Press Ctrl+T and review the Animation destination before confirming.'))
    def editor(self):
        h=self.h;reg=h.project();rows=self.selected()
        w=tk.Toplevel(h.w);w.title(t('Flujo de producción','Production workflow'));w.transient(h.w);w.geometry('600x480');w.minsize(460,400)
        ttk.Label(w,text=t('Automatización por lotes','Batch automation'),style='Title.TLabel').pack(anchor='w',padx=16,pady=(14,5))
        saved=core.profiles()
        name=tk.StringVar(value='QA');target=tk.StringVar(value='Godot');formats=tk.StringVar(value='');limit=tk.StringVar(value='128')
        report=tk.BooleanVar(value=False);export=tk.BooleanVar(value=False)
        def load(cfg):
            for key,value in [('name',name),('target',target),('max_mib',limit),('report',report),('export',export)]:value.set(cfg[key])
            formats.set(','.join(cfg['formats']))
        def conf():
            return core.profile(dict(name=name.get().strip(),target=target.get(),formats=[f.strip().lower() for f in formats.get().split(',') if f.strip()],max_mib=int(limit.get()),report=bool(report.get()),export=bool(export.get())))
        def btn(parent,label,fn,primary=False):
            def invoke():
                try:fn()
                except Exception as exc:messagebox.showerror('DVisual',str(exc),parent=w)
            ttk.Button(parent,text=label,command=invoke,style='Accent.TButton' if primary else 'TButton').pack(side='left',padx=3,pady=2)
        if saved:
            load(saved[0])
            pick=tk.StringVar(value=saved[0]['name'])
            box=ttk.Combobox(w,values=[x['name'] for x in saved],textvariable=pick,state='readonly');box.pack(fill='x',padx=12,pady=6)
            box.bind('<<ComboboxSelected>>',lambda e:load(next(x for x in saved if x['name']==pick.get())))
        for label,var in [(t('Perfil','Profile'),name),(t('Destino','Target'),target),(t('Formatos separados por coma · vacío admite todos','Comma-separated formats · blank accepts all'),formats),(t('Límite del lote en MiB','Batch limit in MiB'),limit)]:
            ttk.Label(w,text=label).pack(anchor='w',padx=12,pady=3)
            field=ttk.Combobox(w,values=list(TARGETS),textvariable=var,state='readonly') if var is target else ttk.Entry(w,textvariable=var)
            field.pack(fill='x',padx=12)
        ttk.Label(w,text=t('Verificar archivos → comprobar límites →','Verify files → check limits →')+f' {len(rows)}').pack(padx=12,pady=7)
        for label,var in [(t('Guardar informe JSON','Save JSON report'),report),(t('Publicar copia local','Publish local copy'),export)]:
            ttk.Checkbutton(w,text=label,variable=var).pack(anchor='w',padx=12)
        def start():
            cfg=conf();dest=None
            if h.busy or h.registry is not reg or h.app.controller.active():raise ValueError(t('Cierra el estudio o vuelve a abrir el flujo.','Close the studio or reopen this workflow.'))
            if cfg['export'] and not messagebox.askyesno(cfg['target'],t('Los recursos requieren revisión en el motor de destino. El paquete Godot puede incluir un script de patrulla. ¿Continuar?','Review assets in the target engine. Godot packages may include a patrol script. Continue?'),parent=w):return
            if cfg['report'] or cfg['export']:
                dest=filedialog.asksaveasfilename(parent=w,title=t('Carpeta nueva para exportar o archivo de informe','New export directory or report filename'))
                if not dest:return
                if not messagebox.askyesno(cfg['target'],str(dest)+'\n'+'\n'.join(x['name'] for x in rows[:8])+'\n'+t('¿Crear los resultados?','Create outputs?'),parent=w):return
            w.destroy();h.run(lambda:core.run(reg,rows,cfg,dest,h.cancel.is_set),h.status.set)
        def imp():
            path=filedialog.askopenfilename(parent=w,filetypes=[('JSON','*.json')])
            if path:load(core.profile(read(local(path))))
        def share():
            path=filedialog.asksaveasfilename(parent=w,title='JSON',defaultextension='.json')
            if path:
                import json
                raw=json.dumps(conf(),ensure_ascii=False,indent=2)
                with local(path).open('x',encoding='utf8') as f:f.write(raw)
        def save():
            core.remember(conf());w.destroy();h.status.set(t('Perfil guardado','Profile saved'))
        bar=h.strip(w)
        btn(bar,t('Importar JSON','Import JSON'),imp);btn(bar,t('Exportar JSON','Export JSON'),share);btn(bar,t('Guardar perfil','Save profile'),save);btn(bar,t('Ejecutar','Run'),start,primary=True)
        w.grab_set()
