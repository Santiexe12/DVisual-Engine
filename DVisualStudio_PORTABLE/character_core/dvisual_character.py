"""D'Visual Character desktop client. Uses the released CharacterCore API directly."""
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys, os, tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser
import threading, queue, json, subprocess, uuid, math, re
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'src'))
from character_core.api import CharacterCore
from character_core.config import load_config
from character_core.live.session import Draft
from character_core.live.client import LiveClient
from character_core.live.viewport import Viewport
from character_core.backend.install import install
BG='#11151e'; PANEL='#202a39'; TEXT='#e4edf8'; MUTED='#a3b4c9'; ACCENT='#55a8ff'
# W3: load the shared visual contract from the installed suite (also for direct entry).
for _suite_parent in Path(__file__).resolve().parents:
    if (_suite_parent / "workspace" / "studio.py").is_file():
        sys.path.insert(0,str(_suite_parent));break
from workspace.studio import StudioLook
LOOK=StudioLook('character')
BG=LOOK.c['bg']; PANEL=LOOK.c['panel']; TEXT=LOOK.c['text']; MUTED=LOOK.c['muted']; ACCENT=LOOK.c['accent']

def style(w):
    w.configure(bg=BG); s=ttk.Style(w); s.theme_use('clam')
    s.configure('.',font=LOOK.font(10),background=PANEL,foreground=TEXT,fieldbackground='#2c394b')
    s.configure('TFrame',background=BG); s.configure('TLabel',background=BG)
    s.configure('TButton',padding=7); s.map('TButton',background=[('active','#365473')])
    s.configure('TNotebook',background=BG); s.configure('TNotebook.Tab',padding=(12,8))
    s.configure('Horizontal.TProgressbar',background=ACCENT)
class App:
    def __init__(self,w,core):
        self.w=w; self.core=core; self.q=queue.Queue(); self.project=None; self.rev=0; self.busy=False; self.job=None; self.photo=None; self.partmap={}; self.controlvars={}; self.snapshot={}; self.buttons=[]
        self.draft=None; self.token=uuid.uuid4().hex; self.live_active=False; self.live_disabled=False
        self.dragging=False;self.final_priority=False;self.live_timer=None; self.save_timer=None; self.material_timer=None; self.barrier_action=None
        self.entry_timers={}; self.textvars={}; self.entry_widgets={}; self.invalid=set()
        self.ui_sync=False; self.save_failed=False; self.external=False; self.has_assets=False; self.closing=False
        self.material_pending=None; self.material_waiting=None; self.material_failed=False; self.material_loading=False; self.pose_widgets=[];self.shape_widgets=[];self.material_entries=[];self.material_invalid=False
        self.live_config=core.config.get('live',{})
        self.live_client=LiveClient(core,self.q.put)
        core.subscribe(lambda e:self.q.put(('event',e)))
        w.title("D'Visual Engine — Character"); LOOK.size(w,1180,760,850,600); style(w); LOOK.style(w)
        top=LOOK.masthead(w,self)
        self.status=tk.StringVar(value='Abre o crea un personaje'); ttk.Label(top,textvariable=self.status,foreground=MUTED).pack(side='right')
        bar=LOOK.commands(w)
        self.btn(bar,'Nuevo',self.new).configure(style='Accent.TButton'); self.btn(bar,'Abrir',self.open); self.btn(bar,'Importar modelo',self.import_model)
        self.btn(bar,'Diagnóstico',lambda:self.work('Comprobando entorno',core.doctor,self.report)); self.btn(bar,'Configurar MPFB',self.setup); self.btn(bar,'Elegir Blender',self.blender)
        mid=ttk.Panedwindow(w,orient='horizontal'); mid.pack(fill='both',expand=True,padx=12,pady=8)
        left=ttk.Frame(mid,padding=(0,0,6,0),width=540); mid.add(left,weight=1)
        self.view_host=ttk.Frame(left); self.view_host.pack(fill='both',expand=True)
        self.view=tk.Label(self.view_host,text='Crea o abre un personaje\nNuevo · Abrir · Importar modelo',bg=LOOK.c['panel'],fg=LOOK.c['muted'],font=LOOK.font(12,'normal'),anchor='center',justify='center')
        self.view.pack(fill='both',expand=True)
        self.viewport=Viewport(self.view_host,self.compatibility)
        self.view_mode='body'
        controls=ttk.Frame(left); controls.pack(fill='x')
        ttk.Button(controls,text='Cuerpo',command=lambda:self.fit('body')).pack(side='left')
        ttk.Button(controls,text='Rostro',command=lambda:self.fit('head')).pack(side='left')
        from workspace.face_map import launch
        self.btn(controls,"Face Map",lambda:launch(self.project))
        self.btn(controls,'PNG',lambda:self.preview(self.view_mode))
        self.btn(controls,'Carpeta del proyecto',self.folder)
        ttk.Label(left,text='Arrastre: orbitar · Rueda: zoom · Central/derecho: desplazar',foreground=MUTED).pack(anchor='w')
        recovery=ttk.Frame(left); recovery.pack(fill='x')
        ttk.Button(recovery,text='Reintentar',command=self.retry).pack(side='left')
        ttk.Button(recovery,text='Revertir borrador',command=self.revert).pack(side='left')
        inspector=ttk.Frame(mid,width=500); mid.add(inspector,weight=1); self.tabs=ttk.Notebook(inspector,width=460); self.tabs.pack(fill='both',expand=True); LOOK.panels(mid)
        self.panels={}
        for k,l in [('shape','Forma'),('rig','Rig y pose'),('wardrobe','Ropa'),('materials','Materiales'),('export','Exportar')]:
            f=ttk.Frame(self.tabs,padding=10); self.tabs.add(f,text=l); self.panels[k]=f
        self.build_shape(); self.build_wardrobe(); self.build_materials(); self.build_export()
        bottom=ttk.Frame(w,padding=(12,0,12,8)); bottom.pack(side='bottom',fill='x',before=mid)
        self.progress=ttk.Progressbar(bottom,maximum=100); self.progress.pack(fill='x')
        self.log=tk.Text(bottom,height=3,bg=PANEL,fg=MUTED,relief='flat',state='disabled',font=('Consolas',9)); self.log.pack(fill='x',pady=4)
        ttk.Button(bottom,text='Cancelar trabajo',command=self.cancel).pack(side='left')
        w.protocol('WM_DELETE_WINDOW',self.close); w.after(25,self.tick)
    def btn(self,p,label,fn):
        b=ttk.Button(p,text=label,command=lambda:self.barrier(fn)); b.pack(side='left',padx=3,pady=4); self.buttons.append(b); return b
    def row(self,p,label,values=(),initial=''):
        r=ttk.Frame(p); r.pack(fill='x',pady=3); ttk.Label(r,text=label,width=18).pack(side='left')
        v=tk.StringVar(value=initial); b=ttk.Combobox(r,values=values,textvariable=v,state='readonly' if values else 'normal'); b.pack(side='left',fill='x',expand=True); return v,b
    def buttons_row(self,p):
        r=ttk.Frame(p); r.pack(fill='x'); return r
    def build_shape(self):
        p=self.panels['shape']; self.presets={x['label']:x['id'] for x in self.core.list_presets()}
        self.preset,_=self.row(p,'Tipo de personaje',list(self.presets),next(iter(self.presets)))
        self.btn(self.buttons_row(p),'Generar personaje',self.generate)
        self.groups={'Cuerpo':'body','Cabeza':'head','Rostro':'face','Apariencia':'appearance'}
        self.group,g=self.row(p,'Editar',list(self.groups),'Cuerpo'); g.bind('<<ComboboxSelected>>',lambda e:self.render_controls())
        area=ttk.Frame(p); area.pack(fill='both',expand=True)
        self.scroll=tk.Canvas(area,bg=BG,highlightthickness=0,height=170); sb=ttk.Scrollbar(area,orient='vertical',command=self.scroll.yview)
        sb.pack(side='right',fill='y'); self.scroll.configure(yscrollcommand=sb.set); self.scroll.pack(side='left',fill='both',expand=True)
        self.controlpanel=ttk.Frame(self.scroll); self.win=self.scroll.create_window((0,0),window=self.controlpanel,anchor='nw')
        self.controlpanel.bind('<Configure>',lambda e:self.scroll.configure(scrollregion=self.scroll.bbox('all')))
        self.scroll.bind('<Configure>',lambda e:self.scroll.itemconfigure(self.win,width=e.width))
        self.scroll.bind('<MouseWheel>',lambda e:self.scroll.yview_scroll(-1 if e.delta>0 else 1,'units'))
        hr=ttk.Frame(p);hr.pack(fill='x',pady=3)
        ttk.Label(hr,text='Altura (metros)',width=18).pack(side='left')
        self.height=tk.StringVar(value='');self.heightbox=ttk.Entry(hr,textvariable=self.height)
        self.heightbox.pack(side='left',fill='x',expand=True)
        self.height.trace_add('write',lambda *_:self.text_changed('meters',self.height))
        self.heightbox.bind('<Return>',lambda e:self.finish_text('meters',self.height))
        self.heightbox.bind('<FocusOut>',lambda e:self.finish_text('meters',self.height))
        p=self.panels['rig']; opts=self.core.get_options(); self.rigs={v['labels']['es']:k for k,v in opts['rig_profiles'].items()}
        self.poses={v['labels']['es']:k for k,v in opts['poses'].items()}
        self.exprs={v['labels']['es']:k for k,v in opts['expressions'].items()}
        self.rigs={'Sin esqueleto':None,**self.rigs}
        self.rig,rb=self.row(p,'Esqueleto',list(self.rigs),'Sin esqueleto')
        self.pose,pb=self.row(p,'Pose',list(self.poses),next(iter(self.poses))); self.expression,eb=self.row(p,'Expresión',list(self.exprs),next(iter(self.exprs)))
        self.pose_widgets=[rb,pb,eb]
        for widget,action in ((rb,self.set_rig),(pb,self.set_pose),(eb,self.set_expression)):
            widget.bind('<<ComboboxSelected>>',lambda e,action=action:self.barrier(action))
        self.load_controls(self.core.list_controls())
    def load_controls(self,descriptors):
        self.ui_sync=True
        try:
            self.desc=descriptors
            self.controlvars={d['id']:tk.DoubleVar(value=d['value']) for d in descriptors}
            self.textvars={d['id']:tk.StringVar(value=f"{d['value']:.5g}") for d in descriptors}
            self.snapshot={d['id']:d['value'] for d in descriptors}
            for cid,var in self.textvars.items():
                var.trace_add('write',lambda *_,cid=cid,var=var:self.text_changed(cid,var))
            self.render_controls()
        finally:self.ui_sync=False

    def render_controls(self):
        for c in self.controlpanel.winfo_children():c.destroy()
        self.entry_widgets={};self.shape_widgets=[]
        if self.external:
            ttk.Label(self.controlpanel,text='Modelo importado: edición de forma no disponible.',wraplength=350).pack(anchor='w')
        for d in self.desc:
            if self.external or d['category']!=self.groups[self.group.get()] or not d.get('available',True):continue
            cid=d['id']; r=ttk.Frame(self.controlpanel);r.pack(fill='x',pady=3); ttk.Label(r,text=d['label']).pack(anchor='w')
            v=self.controlvars[cid]
            scale=ttk.Scale(r,from_=d['min'],to=d['max'],variable=v,
                            command=lambda value,cid=cid:self.slider(cid,value))
            scale.pack(side='left',fill='x',expand=True)
            scale.bind('<ButtonPress-1>',lambda e:self.drag_started())
            scale.bind('<ButtonRelease-1>',lambda e:self.drag_finished())
            entry=ttk.Entry(r,textvariable=self.textvars[cid],width=8)
            entry.pack(side='right')
            self.entry_widgets[cid]=entry;self.shape_widgets.extend([scale,entry])
            for event in ('<Return>','<FocusOut>'):
                entry.bind(event,lambda e,cid=cid:self.finish_text(cid,self.textvars[cid]))
            if not self.draft or not self.rev:
                scale.state(['disabled']);entry.state(['disabled'])
        self.scroll.yview_moveto(0)

    def set_text(self,var,value):
        was=self.ui_sync; self.ui_sync=True
        try:var.set(value)
        finally:self.ui_sync=was

    def drag_started(self):
        self.dragging=True
        if self.save_timer is not None:self.w.after_cancel(self.save_timer);self.save_timer=None

    def drag_finished(self):
        self.dragging=False;self.final_priority=True
        self.dispatch_live()
        self.schedule_save()

    def slider(self,cid,value):
        if self.ui_sync or not self.draft or not self.rev or self.external or self.busy or self.closing:return
        value=round(float(value),5)
        self.set_text(self.textvars[cid],f'{value:.5g}')
        self.cancel_entry(cid);self.invalid.discard(cid)
        try:self.edit({cid:value})
        except Exception:
            self.invalid.add(cid)
            self.status.set(f'Valor inválido: {cid}')

    def cancel_entry(self,cid):
        timer=self.entry_timers.pop(cid,None)
        if timer is not None:self.w.after_cancel(timer)

    def text_changed(self,cid,var):
        if self.ui_sync or not self.draft or self.external or not self.rev:return
        self.cancel_entry(cid)
        self.entry_timers[cid]=self.w.after(320,lambda:self.finish_text(cid,var))

    def finish_text(self,cid,var):
        self.cancel_entry(cid)
        if self.ui_sync or not self.draft or not self.rev or self.external or self.closing:return
        if self.busy:return
        try:
            raw=var.get().strip().replace(',','.')
            value=float(raw) if raw or cid!='meters' else None
            if value is not None and not math.isfinite(value):raise ValueError('Número no finito')
            if cid=='meters':
                if value is not None and not 1.2<=value<=2.2:raise ValueError('Altura: 1.2–2.2 m')
                self.edit({},height_changed=True,height=value)
            else:
                self.edit({cid:value})
                self.controlvars[cid].set(value)
            self.invalid.discard(cid)
        except Exception as e:
            self.invalid.add(cid);self.status.set(f'Valor inválido: {cid}');self.logmsg(str(e))

    def edit(self,changes,**options):
        if not self.draft:return
        try:changed=self.draft.edit(changes,**options)
        except Exception as exc:
            self.logmsg(exc);self.status.set('Valor inválido')
            raise
        if not changed:return
        if 'height' in changes:self.set_text(self.height,'')
        self.status.set(('Ajustando ropa…' if self.has_assets else 'Actualizando…') if not self.save_failed else 'Borrador pendiente de revisión')
        self.schedule_live()
        self.schedule_save()

    def schedule_live(self):
        if self.live_timer is None and not self.live_disabled:
            self.live_timer=self.w.after(self.live_config.get('coalesce_ms',35),self.dispatch_live)

    def dispatch_live(self):
        if self.live_timer is not None:self.w.after_cancel(self.live_timer);self.live_timer=None
        if self.live_disabled or self.live_active or not self.draft or not self.rev or self.closing:return
        item=self.draft.take()
        if item is None:return
        seq,rev,patch=item
        try:
            self.live_client.submit(self.token,seq,self.project,rev,patch,snapshot=not self.draft.dirty)
            self.live_active=True
        except Exception as exc:
            self.draft.inflight=None
            self.compatibility(str(exc))

    def live_result(self,item):
        token,seq,result,error=item
        self.live_active=False
        if token!=self.token or not self.draft:
            self.schedule_live();self.continue_barrier();return
        accepted=self.draft.receive(seq)
        if error and accepted and not self.live_disabled:
            self.compatibility(error)
        elif accepted and not self.live_disabled:
            try:
                key,frame,topology,stats=result
                self.view.pack_forget()
                self.viewport.pack(fill='both',expand=True)
                self.viewport.update_idletasks()
                self.viewport.upload(key,frame,topology)
                self.status.set('En vivo · '+('Guardando…' if self.draft.saving else 'Actualizando…' if self.draft.dirty else 'Guardado'))
            except Exception as exc:self.compatibility(str(exc))
        if self.draft.pending:
            if self.final_priority:self.final_priority=False;self.dispatch_live()
            else:self.schedule_live()
        self.continue_barrier()

    def compatibility(self,error):
        if self.live_disabled:return
        self.live_disabled=True
        self.live_client.release()
        self.logmsg('Modo de compatibilidad: '+str(error))
        self.viewport.pack_forget()
        try:self.viewport.suspend()
        except Exception as exc:self.logmsg(exc)
        self.view.configure(text='Modo de compatibilidad · '+str(error),wraplength=340)
        self.view.pack(fill='both',expand=True)
        self.status.set('Modo de compatibilidad')
        if self.draft and not self.draft.dirty and not self.busy and not self.barrier_action:self.auto_png()

    def fit(self,view):
        self.view_mode=view
        if self.live_disabled:
            self.barrier(lambda:self.preview(view))
        else:self.viewport.fit(view)

    def schedule_save(self):
        if self.save_timer is not None:self.w.after_cancel(self.save_timer)
        if not self.dragging:self.save_timer=self.w.after(self.live_config.get('settle_ms',550),self.save_draft)

    def save_draft(self):
        if self.save_timer is not None:self.w.after_cancel(self.save_timer);self.save_timer=None
        if self.busy or self.save_failed or not self.draft or self.closing:return
        request=self.draft.begin_save()
        if request is None:return
        rev,(changes,options)=request; path=self.project; token=self.token
        self.status.set('Guardando…')
        def run():
            try:
                jid=self.core.commit_live(path,changes,rev,**options)
                self.job=jid
                result=self.core.wait_job(jid)
                if result['state']!='succeeded':
                    err=result.get('error') or {'message':result['state']}
                    raise RuntimeError(str(err))
                info=self.core.open_project(path)
                parts=self.core.list_parts(path)['parts']
                self.q.put(('saved',(token,info,parts,None)))
            except Exception as exc:
                try:info=self.core.open_project(path)
                except Exception:info=None
                self.q.put(('saved',(token,info,None,str(exc))))
        threading.Thread(target=run,daemon=True).start()

    def saved(self,item):
        token,info,parts,error=item
        self.job=None
        if token!=self.token or not self.draft:return
        if error:
            self.draft.saving=None
            if info and info['revision']!=self.draft.revision:
                conflicts=self.draft.rebase(info['revision'],info['controls'],info['height_target_m'])
                if not conflicts:
                    self.rev=info['revision'];self.sync_fields();self.schedule_live()
                    if self.draft.dirty:self.save_draft()
                    return
                error+=' · Conflicto: '+', '.join(conflicts)
                choice=messagebox.askyesnocancel('Conflicto de revisión',
                    error+'\nSí: conservar mis controles sobre la nueva revisión.\nNo: descartar mi borrador.\nCancelar: conservarlo sin guardar.')
                if choice is not None:
                    if not choice:self.draft.revert()
                    self.draft.rebase(info['revision'],info['controls'],info['height_target_m'],force=True)
                    self.rev=info['revision'];self.sync_fields();self.schedule_live()
                    if self.draft.dirty:self.save_draft()
                    else:self.refresh()
                    return
            self.save_failed=True;self.barrier_action=None
            if self.material_waiting is not None:
                self.material_pending=self.material_waiting;self.material_waiting=None;self.material_failed=True
                self.unlock_material()
            self.status.set('Error de guardado · borrador conservado')
            self.logmsg(error)
            messagebox.showerror('No se confirmó el borrador',error+'\nReintenta o revierte el borrador antes de continuar.')
            return
        self.rev=info['revision'];self.last_info=info
        self.draft.accept_save(self.rev,info['controls'],info['height_target_m'])
        self.sync_fields()
        self.update_parts(info,parts,preserve=True)
        self.status.set('Guardado' if not self.draft.dirty else 'Actualizando…')
        if self.draft.dirty:self.schedule_save()
        self.schedule_live()
        if self.live_disabled and not self.draft.dirty and not self.barrier_action:self.auto_png()
        self.continue_barrier()

    def sync_fields(self):
        if not self.draft:return
        self.ui_sync=True
        try:
            for k,v in self.draft.values.items():
                if k not in self.invalid and k not in self.entry_timers:
                    self.controlvars[k].set(v);self.textvars[k].set(f'{v:.5g}')
            if 'meters' not in self.invalid and 'meters' not in self.entry_timers:
                self.height.set('' if self.draft.target_height is None else str(self.draft.target_height))
        finally:self.ui_sync=False

    def barrier(self,action):
        if self.busy or self.closing:return
        if self.barrier_action is not None:
            self.status.set('Esperando guardado antes de continuar…');return
        if self.material_failed:
            messagebox.showwarning("Material pendiente","Reintenta o revierte el ajuste de material.")
            return
        if self.material_invalid:
            if not messagebox.askyesno('Material inválido','Descartar este ajuste de material?'):return
            self.material_invalid=False;self.sync_material()
        if self.material_pending is not None:
            if self.material_timer is not None:self.w.after_cancel(self.material_timer);self.material_timer=None
            self.barrier_action=action
            self.commit_material()
            return
        for cid in list(self.entry_timers):
            self.finish_text(cid,self.height if cid=='meters' else self.textvars[cid])
        if self.invalid:
            if not messagebox.askyesno('Valores inválidos','Descartar solo las entradas inválidas y continuar?'):return
            self.invalid.clear();self.sync_fields()
        if self.save_failed:
            messagebox.showwarning('Borrador pendiente','Reintenta o revierte antes de continuar.');return
        self.dragging=False
        self.barrier_action=action
        self.continue_barrier()

    def continue_barrier(self):
        if self.barrier_action is None or self.busy or self.save_failed:return
        if self.draft and self.draft.saving:return
        for cid in list(self.entry_timers):
            self.finish_text(cid,self.height if cid=='meters' else self.textvars[cid])
        if self.invalid:
            self.barrier_action=None
            if self.material_waiting is not None:
                self.material_pending=self.material_waiting;self.material_waiting=None;self.material_failed=True
                self.unlock_material()
            self.status.set('Corrige los valores inválidos antes de continuar')
            return
        if self.draft and self.draft.dirty:
            self.save_draft();return
        action,self.barrier_action=self.barrier_action,None
        action()

    def retry(self):
        if self.busy or (self.draft and self.draft.saving):return
        self.save_failed=False
        if self.material_failed:
            self.material_failed=False;self.commit_material();return
        if self.draft and self.draft.dirty:self.save_draft()
        if self.live_disabled:
            self.live_disabled=False
            if self.draft:
                self.draft.pending=True;self.schedule_live()

    def revert(self):
        if self.busy or not self.draft or self.draft.saving:return
        if not messagebox.askyesno('Revertir','Descartar cambios no guardados?'):return
        for cid in list(self.entry_timers):self.cancel_entry(cid)
        self.invalid.clear();self.save_failed=False;self.material_failed=False;self.material_pending=None;self.material_waiting=None;self.material_invalid=False;self.unlock_material();self.draft.revert();self.sync_fields()
        self.refresh()

    def auto_png(self):
        if self.live_disabled and self.project and self.rev and not self.busy and not self.closing:
            self.preview(self.view_mode)

    def build_wardrobe(self):
        p=self.panels['wardrobe']; ttk.Label(p,text='Biblioteca de ropa y accesorios',font=LOOK.font(14,'bold')).pack(anchor='w')
        self.slots={'Todos':None,**{x:x for x in self.core.get_options()['slots']}}
        self.slot,_=self.row(p,'Tipo',list(self.slots),'Todos'); self.asset,self.assetbox=self.row(p,'Recurso'); self.assetbox.configure(state='readonly')
        r=self.buttons_row(p); self.btn(r,'Buscar',self.assets); self.btn(r,'Vestir',self.attach); self.btn(r,'Importar prenda',self.import_asset)
        self.btn(self.buttons_row(p),'Descargar biblioteca de ropa (~281 MB)',self.wardrobe_pack)
        self.attached,self.attachedbox=self.row(p,'Prenda puesta'); self.attachedbox.configure(state='readonly')
        self.btn(self.buttons_row(p),'Quitar prenda',self.remove)
        ttk.Label(p,text='Las prendas externas pueden requerir ajuste. El núcleo registra advertencias de deformación y licencias.',wraplength=420,foreground=MUTED).pack(anchor='w',pady=12)
    def build_materials(self):
        p=self.panels['materials']; self.part,self.partbox=self.row(p,'Pieza'); self.partbox.configure(state='readonly')
        self.material,self.matbox=self.row(p,'Material'); self.matbox.configure(state='readonly')
        self.matmap={}; self.assetmap={}; self.attachmap={}
        self.rolemap={d['label']:d['id'] for d in self.core.list_roles()}
        self.role,_=self.row(p,'Identificar como',list(self.rolemap),next(iter(self.rolemap)))
        r=self.buttons_row(p); self.btn(r,'Detectar piezas',lambda:self.change('Clasificando',self.core.classify_parts)); self.btn(r,'Corregir nombre',self.override); self.btn(r,'Ver catálogo',self.materials)
        self.color=tk.StringVar(value=''); self.gloss=tk.StringVar(value=''); self.relief=tk.StringVar(value='')
        for name,var in [('Color (opcional)',self.color),('Brillo (0–100)',self.gloss),('Relieve (0–200)',self.relief)]:
            r=ttk.Frame(p);r.pack(fill='x',pady=4);ttk.Label(r,text=name,width=20).pack(side='left'); entry=ttk.Entry(r,textvariable=var); entry.pack(side='left',fill='x',expand=True);self.material_entries.append(entry)
            if var is self.color:self.btn(r,'Elegir',self.pick_color)
        self.partbox.bind('<<ComboboxSelected>>',lambda e:self.part_selected())
        self.matbox.bind('<<ComboboxSelected>>',lambda e:self.material_selected())
        for var in (self.color,self.gloss,self.relief):
            var.trace_add('write',lambda *_:self.material_changed())
        self.btn(self.buttons_row(p),'Asignar material',self.apply_material)
        ttk.Label(p,text='Deja los ajustes vacíos para usar los valores actuales o predeterminados. No todos los materiales admiten todos los controles.',wraplength=420,foreground=MUTED).pack(anchor='w',pady=10)
    def build_export(self):
        p=self.panels['export']; self.profiles={x['label']:x['id'] for x in self.core.list_export_profiles()['profiles']}
        self.profile,_=self.row(p,'Destino',list(self.profiles),'Móvil equilibrado')
        self.fmt,_=self.row(p,'Formato',['glb','gltf','fbx','obj','blend'],'glb')
        self.btn(self.buttons_row(p),'Analizar personaje',self.analyze); self.btn(self.buttons_row(p),'Exportar personaje',self.export)
        ttk.Label(p,text='GLB recomendado para intercambio. Los LOD y la optimización se generan en copias; revisa los informes de exportación.',wraplength=420,foreground=MUTED).pack(anchor='w',pady=12)
    def logmsg(self,msg):
        self.log.configure(state='normal');self.log.insert('end',str(msg)+'\n');self.log.see('end');self.log.configure(state='disabled')
    def work(self,name,fn,callback=None,error_callback=None):
        if self.busy:return
        self.busy=True; self.job=None; self.status.set(name);self.progress.configure(value=0)
        for b in self.buttons:b.configure(state='disabled')
        for widget in self.shape_widgets+self.pose_widgets+self.material_entries+[self.heightbox,self.partbox,self.matbox]:
            widget.configure(state='disabled')
        def runner():
            try:self.q.put(('done',(callback,fn())))
            except Exception as e:self.q.put(('error',(error_callback,str(e))))
        threading.Thread(target=runner,daemon=True).start()
    def runjob(self,jid):
        self.job=jid; result=self.core.wait_job(jid)
        if result['state']!='succeeded':raise RuntimeError(str(result.get('error') or result['state']))
        return result['result']
    def change(self,name,fn):
        if not self.project:return messagebox.showinfo('Proyecto','Crea o abre un proyecto.')
        path=self.project
        self.work(name,lambda:self.runjob(fn(path)),lambda result:self.refresh())
    def refresh(self):
        path=self.project
        if not path:return
        def load():
            info=self.core.open_project(path); descriptors=self.core.list_controls(path)
            parts=self.core.list_parts(path)['parts'] if info['revision'] else []
            return info,descriptors,parts
        self.work('Cargando revisión',load,self.loaded)
    def loaded(self,data):
        info,ctrl,parts=data
        self.project=info['path'];self.rev=info['revision'];self.w.title(f"D'Visual Engine — Character · {Path(self.project).name}")
        self.last_info=info
        self.external=not info['model_capabilities']['body_morphs']['available']
        self.draft=Draft(self.rev,info['controls'],info['height_target_m']);self.dragging=False
        self.save_failed=False;self.invalid.clear()
        for cid in list(self.entry_timers):self.cancel_entry(cid)
        self.load_controls(ctrl);self.sync_fields()
        self.set_text(self.rig,next((k for k,v in self.rigs.items() if v==info['rig_profile']),'Sin esqueleto'))
        self.set_text(self.pose,next((k for k,v in self.poses.items() if v==info['pose']),next(iter(self.poses))))
        self.set_text(self.expression,next((k for k,v in self.exprs.items() if v==info['expression']['id']),next(iter(self.exprs))))
        for widget in self.pose_widgets:widget.configure(state='disabled' if self.external or not self.rev else 'readonly')
        self.heightbox.configure(state='disabled' if self.external or not self.rev else 'normal')
        self.update_parts(info,parts,preserve=True)
        self.status.set(f"{Path(self.project).name} · revisión {self.rev}")
        preview=getattr(self,'_pulso_preview',None)
        if preview and self.rev==1 and str(self.project)==preview[0]:
            self.photo=tk.PhotoImage(file=str(preview[1]))
            self.view.configure(image=self.photo,text='')
            self.status.set('Nova · KayKit CC0 · PNG')
            return
        if self.rev:
            if self.live_disabled and not self.barrier_action:self.auto_png()
            else:self.schedule_live()
        else:
            self.view.configure(image='',text='Genera un personaje');self.view.pack(fill='both',expand=True)

    def update_parts(self,info,parts,preserve=False):
        old=self.partmap.get(self.part.get(),{}).get('part_id') if preserve else None
        self.partmap={f"{p['label']} · {p['part_id']}"+(' ⚠' if p.get('requires_review') else ''):p for p in parts if p.get('kind')!='skeleton'}
        self.set_combo(self.part,self.partbox,self.partmap)
        if old:
            for label,p in self.partmap.items():
                if p['part_id']==old:self.part.set(label);break
        a=info.get('asset_instances',{});a=a if isinstance(a,dict) else {x.get('instance_id',str(i)):x for i,x in enumerate(a)}
        self.has_assets=bool(a)
        self.attachmap={f"{k} · {v.get('slot','')}":k for k,v in a.items()}
        self.set_combo(self.attached,self.attachedbox,self.attachmap)
        if not self.material_pending and not self.material_waiting and not self.material_invalid:self.sync_material()

    def set_combo(self,v,b,m):
        vals=list(m); b.configure(values=vals);v.set(vals[0] if vals else '')
    def new(self):
        parent=filedialog.askdirectory(title='Carpeta donde guardar el proyecto')
        if not parent:return
        name=simpledialog.askstring('Proyecto','Nombre de la carpeta nueva')
        if not name or name in ('.','..') or Path(name).name!=name:return
        self.work('Creando proyecto',lambda:self.core.create_project(Path(parent)/name),lambda d:self.set_project(d['path']))
    def set_project(self,p):
        self.live_client.release()
        self.project=p;self.token=uuid.uuid4().hex;self.draft=None
        self.live_disabled=False;self.save_failed=False
        self.viewport.pack_forget()
        if self.viewport.ready:self.viewport.clear()
        self.photo=None;self.view.configure(image='',text='Cargando personaje…');self.view.pack(fill='both',expand=True)
        self.refresh()
    def open(self):
        p=filedialog.askdirectory(title='Carpeta con project.json')
        if p:self.set_project(p)
    def generate(self):
        preset=self.presets[self.preset.get()]; self.change('Generando humano',lambda s:self.core.create_human(s,preset))
    def set_rig(self):
        v=self.rigs[self.rig.get()];self.change('Esqueleto',lambda s:self.core.set_rig(s,v,self.rev))
    def set_pose(self):
        v=self.poses[self.pose.get()];self.change('Pose',lambda s:self.core.set_pose(s,v,self.rev))
    def set_expression(self):
        v=self.exprs[self.expression.get()];self.change('Expresión',lambda s:self.core.set_expression(s,v,expected_revision=self.rev))
    def assets(self):
        slot=self.slots[self.slot.get()]
        self.work('Consultando ropa',lambda:self.core.list_assets(filters={'slot':slot} if slot else None),lambda d:self.show_assets(d['items']))
    def show_assets(self,items):
        self.assetmap={f"{a['name']} · {a['id']}":a for a in items};self.set_combo(self.asset,self.assetbox,self.assetmap)
    def attach(self):
        a=self.assetmap.get(self.asset.get())
        if a:self.change('Ajustando prenda',lambda s:self.core.attach_asset(s,a['id'],a['slot']))
    def remove(self):
        aid=self.attachmap.get(self.attached.get())
        if aid:self.change('Quitando prenda',lambda s:self.core.remove_asset(s,aid))
    def wardrobe_pack(self):
        if messagebox.askyesno('Biblioteca','Descargar el pack oficial de ropa (~281 MB)?'):self.work('Descargando pack',lambda:self.core.install_pack('makehuman-system-assets'),lambda _:self.assets())
    def import_asset(self):
        f=filedialog.askopenfilename(filetypes=[('Prendas','*.mhclo *.obj *.fbx *.glb')]); slot=self.slots[self.slot.get()]
        if not f:return
        if not slot:return messagebox.showinfo('Tipo','Elige un tipo de prenda primero.')
        unit=simpledialog.askstring('Unidades','m, dm, cm o mm',initialvalue='m') if f.lower().endswith('.obj') else None
        if f.lower().endswith('.obj') and unit not in ('m','dm','cm','mm'):return
        self.work('Importando prenda privada',lambda:self.core.import_asset(f,slot,private=True,unit=unit),lambda _:self.assets())
    def import_model(self):
        f=filedialog.askopenfilename(filetypes=[('Modelos','*.glb *.gltf *.fbx *.obj')])
        if not f:return
        p=filedialog.askdirectory(title='Carpeta de proyectos')
        if not p:return
        name=simpledialog.askstring('Nuevo proyecto','Nombre de carpeta nueva')
        if not name or name in ('.','..') or Path(name).name!=name:return
        unit=simpledialog.askstring('Unidades OBJ','m, dm, cm o mm',initialvalue='m') if f.lower().endswith('.obj') else None
        if f.lower().endswith('.obj') and unit not in ('m','dm','cm','mm'):return
        def run():
            d=self.core.import_character(f,Path(p)/name,unit=unit); self.runjob(d['job_id']);return str(Path(p)/name)
        self.work('Importando personaje',run,self.set_project)
    def materials(self):
        self.work('Consultando PBR',lambda:self.core.list_materials(filters={'installed':True}),self.show_materials)
    def show_materials(self,d):
        self.matmap={'Material original':'original',**{f"{x['label']} · {x['id']}":x['id'] for x in d['items']}};self.set_combo(self.material,self.matbox,self.matmap);self.sync_material()
    def pick_color(self):
        color=colorchooser.askcolor()[1]
        if color:self.color.set(color)
    def override(self):
        p=self.partmap.get(self.part.get()); role=self.rolemap.get(self.role.get())
        if self.project and p and role:self.work('Corrigiendo identificación',lambda:self.core.set_part_override(self.project,p['part_id'],role),lambda _:self.refresh())
    def sync_material(self):
        self.material_loading=True
        try:
            p=self.partmap.get(self.part.get())
            if not p:return
            mid=p['material']['material_id']
            self.material.set(next((k for k,v in self.matmap.items() if v==mid),''))
            values=p['material']['values']
            for var,key in ((self.color,'color'),(self.gloss,'gloss'),(self.relief,'relief')):
                var.set(str(values.get(key,'')))
        finally:self.material_loading=False

    def part_selected(self):
        if self.material_pending:self.commit_material()
        self.material_invalid=False
        self.sync_material()

    def material_selected(self):
        if self.material_pending:self.commit_material()
        self.material_invalid=False
        # Seleccionar una nueva asignación es intencional; el botón asigna.
        self.material_loading=True
        try:
            for var in (self.color,self.gloss,self.relief):var.set('')
        finally:self.material_loading=False

    def material_changed(self):
        if self.material_loading or self.busy or not self.project:return
        p=self.partmap.get(self.part.get()); mid=self.matmap.get(self.material.get())
        if not p or mid != p['material']['material_id']:return
        try:
            values=self.material_values(p,mid)
        except ValueError as e:
            if self.material_timer is not None:self.w.after_cancel(self.material_timer);self.material_timer=None
            self.material_pending=None;self.material_invalid=True;self.status.set(str(e));return
        self.material_invalid=False
        if values==p['material']['values']:
            if self.material_timer is not None:self.w.after_cancel(self.material_timer);self.material_timer=None
            self.material_pending=None;self.material_failed=False;return
        self.material_pending=(self.project,p['part_id'],mid,values)
        if self.material_timer is not None:self.w.after_cancel(self.material_timer)
        self.material_timer=self.w.after(550,self.commit_material)

    def material_values(self,p,mid):
        values=dict(p['material']['values']) if mid==p['material']['material_id'] else {}
        for name,var,maximum in (('gloss',self.gloss,100),('relief',self.relief,200)):
            raw=var.get().strip()
            if raw:
                value=float(raw)
                if not math.isfinite(value) or not 0<=value<=maximum:raise ValueError(f'{name}: 0–{maximum}')
                values[name]=value
            else:values.pop(name,None)
        color=self.color.get().strip()
        if color:
            if not re.fullmatch(r'#[0-9a-fA-F]{6}',color):raise ValueError('Color: #rrggbb')
            values['color']=color
        else:values.pop('color',None)
        return values

    def commit_material(self):
        if self.material_timer is not None:self.w.after_cancel(self.material_timer);self.material_timer=None
        item,self.material_pending=self.material_pending,None
        if not item:return
        if self.busy or self.save_failed:
            self.material_pending=item;self.material_failed=True
            self.status.set('Material pendiente · reintentar')
            return
        project,part,mid,values=item
        if project!=self.project:return
        follow=self.barrier_action
        self.barrier_action=None
        self.material_waiting=item
        for widget in self.material_entries+[self.partbox,self.matbox]:widget.configure(state='disabled')
        def action():
            self.execute_material(item,follow)
        self.barrier(action)
        if self.barrier_action is None and not self.busy and self.material_waiting is not None:
            self.material_pending=self.material_waiting;self.material_waiting=None;self.material_failed=True
            self.unlock_material()

    def unlock_material(self):
        for widget in self.material_entries:widget.configure(state='normal')
        for widget in (self.partbox,self.matbox):widget.configure(state='readonly')

    def execute_material(self,item,follow=None):
        project,part,mid,values=item;rev=self.rev
        self.material_waiting=None
        def failed():
            self.material_pending=item;self.material_failed=True
            self.status.set('Error de material · ajuste conservado')
        self.work('Aplicando material',
                  lambda:self.runjob(self.core.apply_material(project,part,mid,values,expected_revision=rev)),
                  lambda _:self.refresh(),failed)
        self.barrier_action=follow

    def apply_material(self):
        p=self.partmap.get(self.part.get());mid=self.matmap.get(self.material.get())
        if not p or not mid:return messagebox.showinfo('Material','Selecciona pieza y material.')
        try:values=self.material_values(p,mid)
        except ValueError as e:return messagebox.showerror('Material',str(e))
        if mid==p['material']['material_id'] and values==p['material']['values']:return
        self.execute_material((self.project,p['part_id'],mid,values))

    def analyze(self):
        if self.project:
            p=self.project; profile=self.profiles[self.profile.get()]
            self.work('Analizando',lambda:self.runjob(self.core.analyze_character(p,profile)),self.report)
    def export(self):
        if not self.project:return
        parent=filedialog.askdirectory(title='Carpeta donde exportar')
        if not parent:return
        name=simpledialog.askstring('Exportar','Nombre de carpeta nueva',initialvalue='character_export')
        if not name or name in ('.','..') or Path(name).name!=name:return
        p,fmt,prof,rev=self.project,self.fmt.get(),self.profiles[self.profile.get()],self.rev
        self.work('Exportando',lambda:self.runjob(self.core.export_character(p,fmt,str(Path(parent)/name),prof,expected_revision=rev)),self.report)
    def preview(self,view):
        if not self.project or not self.rev:return
        p=self.project
        self.work('Renderizando vista previa',lambda:self.runjob(self.core.get_preview(p,{'image':True,'glb':False,'view':view,'width':300,'height':400})),self.show_preview)
    def show_preview(self,result):
        if not self.live_disabled:
            win=tk.Toplevel(self.w);win.title('Vista PNG')
            image=tk.PhotoImage(file=str(Path(result['folder'])/'preview.png'))
            label=tk.Label(win,image=image);label.image=image;label.pack()
        else:
            self.viewport.pack_forget();self.view.pack(fill='both',expand=True)
            self.photo=tk.PhotoImage(file=str(Path(result['folder'])/'preview.png'));self.view.configure(image=self.photo,text='')
            self.status.set('Modo de compatibilidad · Guardado')
    def reset_live_runtime(self):
        self.live_client.release()
        self.token=uuid.uuid4().hex
        self.live_disabled=False
        if self.draft:
            self.draft.inflight=None;self.draft.pending=True
    def runtime_report(self,result):
        self.report(result)
        if self.rev:self.schedule_live()
    def setup(self):
        if messagebox.askyesno('Instalar MPFB','Descargar MPFB2 (~46 MB) desde la fuente original?'):
            self.reset_live_runtime()
            self.work('Instalando MPFB',install,self.runtime_report)
    def blender(self):
        f=filedialog.askopenfilename(title='Selecciona blender.exe')
        if f:
            self.reset_live_runtime()
            os.environ['CHARACTER_CORE_BLENDER']=f
            self.core.config['backend']['blender_executable']=f
            self.core._runtime=None
            self.work('Comprobando Blender',self.core.doctor,self.runtime_report)
    def folder(self):
        if self.project:
            if os.name=='nt':os.startfile(self.project)
            else:subprocess.Popen(['xdg-open',self.project])
    def report(self,x):
        win=tk.Toplevel(self.w);win.title('Informe');win.geometry('700x490'); t=tk.Text(win,bg=PANEL,fg=TEXT,wrap='word');t.pack(fill='both',expand=True);t.insert('1.0',json.dumps(x,indent=2,ensure_ascii=False,default=str));t.configure(state='disabled')
    def cancel(self):
        if self.job:self.core.cancel_job(self.job);self.status.set('Cancelando…')
        elif self.busy:self.logmsg('Esta operación aún no admite cancelación.')
    def close(self):
        if self.busy:return messagebox.showinfo('Trabajo activo','Espera o cancela el trabajo.')
        self.barrier(self.close_confirmed)
    def close_confirmed(self):
        self.closing=True;self.status.set('Cerrando visor…')
        # El hilo activo termina o alcanza su timeout y limpia su proceso propio.
        self.live_client.stop()
    def tick(self):
        try:
            while True:
                kind,item=self.q.get_nowait()
                if kind=='event':
                    self.logmsg(item.get('message','')); p=item.get('progress')
                    if p is not None:self.progress.configure(value=p*100)
                elif kind=='live':self.live_result(item)
                elif kind=='saved':self.saved(item)
                elif kind=='live_closed':
                    self.viewport.destroy();self.w.destroy();return
                else:
                    self.busy=False;self.job=None
                    for b in self.buttons:b.configure(state='normal')
                    enabled=bool(self.rev and not self.external)
                    for widget in self.shape_widgets+[self.heightbox]:widget.configure(state='normal' if enabled else 'disabled')
                    for widget in self.pose_widgets:widget.configure(state='readonly' if enabled else 'disabled')
                    for widget in self.material_entries:widget.configure(state='normal')
                    for widget in (self.partbox,self.matbox):widget.configure(state='readonly')
                    if kind=='error':
                        self.barrier_action=None;self.status.set('Error')
                        err_cb,error=item
                        if err_cb:err_cb()
                        if getattr(self,'last_info',None):
                            info=self.last_info
                            self.set_text(self.rig,next((k for k,v in self.rigs.items() if v==info['rig_profile']),'Sin esqueleto'))
                            self.set_text(self.pose,next((k for k,v in self.poses.items() if v==info['pose']),next(iter(self.poses))))
                            self.set_text(self.expression,next((k for k,v in self.exprs.items() if v==info['expression']['id']),next(iter(self.exprs))))
                        self.logmsg(error);messagebox.showerror('Error',error)
                    else:
                        cb,data=item;self.status.set('Listo');self.progress.configure(value=100)
                        try:
                            if cb:cb(data)
                            if not self.busy:self.continue_barrier()
                        except Exception as e:self.logmsg(e);messagebox.showerror('Error',str(e))
        except queue.Empty:pass
        self.w.after(25,self.tick)
def main():
    # Optional when this core is distributed independently of DVisual Engine.
    from pathlib import Path as _LocalePath
    import sys as _locale_sys
    _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
    if _locale_root is not None:
        if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
        from dvisual_i18n import install_ui
        install_ui()
    path=os.environ.get('DVISUAL_CHARACTER_CONFIG')
    cfg=load_config(path) if path else load_config()
    if not path:cfg['backend']['threads']=2;cfg['project']['output_root']=str(Path.home()/'DVisual'/'characters')
    w=tk.Tk();app=App(w,CharacterCore(cfg))
    if os.environ.get("DV_NATIVE_PROJECT"):app.set_project(os.environ["DV_NATIVE_PROJECT"])
    w.mainloop()
if __name__=='__main__':main()
