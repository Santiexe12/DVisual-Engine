"""Voice Studio, shared W4 styling with Tk and Qt bridge. All long operations threaded."""
from __future__ import annotations
import os,queue,threading,time,shutil,sys,subprocess,math
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox,filedialog,simpledialog
from workspace.studio import StudioLook
from workspace.amateur import tr2
from .backend.models import CATALOG,available,model,model_dir,python_path,cache,home,runtime,bundled
from .backend.prepare import diagnose,prepare,estimate
from .backend.protocol import VoiceError,MAX_LINES,MAX_SECONDS,segments
from .backend.service import VoiceService
from .project import Project,csv_preview,safe
from .audio import Player,waveform
from .export import export,dialogue_csv

def mb(n):return f'{n/1_000_000:,.1f} MB'

class App:
    def __init__(self,root):
        self.root=root;self.look=StudioLook('voice');self.look.style(root);self.look.size(root,1240,720,900,580);root.title("D’Visual Engine — Voice")
        self.project=Project();self.service=VoiceService();self.player=Player();self.q=queue.Queue(maxsize=160);self.wave_jobs=queue.Queue(maxsize=1);self.stop=threading.Event();self.busy=False;self.wave=[];self.audio_path=None;self.current=None;self.dirty=False;self.editor_dirty=False;self.closing=False;self.preview_path=None
        self.operation_started=None
        self.phase_deadline=None
        self.spinning=False
        self.elapsed=tk.StringVar()
        self.summary=tk.StringVar()
        self.take_stats=tk.StringVar(value='Genera una toma para medir su rendimiento.')
        self.diag_info=tk.StringVar(value='Pulsa Comprobar equipo para revisar el motor y el modelo seleccionado.')
        self.cancel_controls=[]
        self.status=tk.StringVar(value='Prepara el motor para generar voz' if not python_path().is_file() else 'Motor local listo para iniciar al generar')
        self.model_id=tk.StringVar(value='spanish');self.voice_id=tk.StringVar(value='');self.search=tk.StringVar();self.filter=tk.StringVar();self.count=tk.StringVar(value='0 caracteres');self.duration=tk.StringVar(value='Sin audio');self.normalize=tk.BooleanVar(value=False);self.concat=tk.BooleanVar(value=False);self.pause_ms=tk.StringVar(value='250');self.volume=tk.DoubleVar(value=75);self.threads=tk.StringVar(value='2')
        self.build();self.defaults();self.refresh();threading.Thread(target=self.wave_loop,daemon=True).start();root.protocol('WM_DELETE_WINDOW',self.close);root.after(80,self.poll)
        root.bind('<Control-s>',lambda e:self.guard(self.save));root.bind('<Control-o>',lambda e:self.guard(self.open))
    def button(self,parent,text,fn,side='left',accent=False):
        b=ttk.Button(parent,text=text,command=lambda:self.guard(fn),style='Accent.TButton' if accent else 'TButton');b.pack(side=side,padx=2,pady=2);return b
    def guard(self,fn):
        try:return fn()
        except Exception as e:messagebox.showerror('Voice Studio',f'{getattr(e,"code","")}: {e}',parent=self.root)
    def build(self):
        r=self.root;c=self.look.c
        mast=self.look.masthead(r,self);head=self.look.commands(r)
        for text,fn in [('Nuevo',self.new),('Abrir',self.open),('Guardar',self.save),('Exportar',self.export_all),('Preparar motor',self.prep),('Diagnóstico',self.diag)]:self.button(head,text,fn,accent=text in ('Preparar motor',))
        ttk.Label(mast,text='CPU · local',style='Muted.TLabel').pack(side='right',padx=8)
        main=ttk.Frame(r,padding=(10,4));main.pack(fill='both',expand=True)
        self.tabs=ttk.Notebook(main);self.tabs.pack(fill='both',expand=True)
        studio=ttk.Frame(self.tabs,padding=6);dialogs=ttk.Frame(self.tabs,padding=6);self.tabs.add(studio,text='Editor de voz');self.tabs.add(dialogs,text='Diálogos')
        left=ttk.Frame(studio,width=260);left.pack(side='left',fill='y',padx=(0,10))
        ttk.Label(left,text='BIBLIOTECA DE VOCES',style='Section.TLabel').pack(anchor='w')
        ttk.Label(left,text='Buscar voz',style='Muted.TLabel').pack(anchor='w')
        ent=ttk.Entry(left,textvariable=self.search);ent.pack(fill='x',pady=5);ent.bind('<KeyRelease>',lambda e:self.refresh_voices())
        libarea=ttk.Frame(left);libarea.pack(fill='both',expand=True)
        self.library=ttk.Treeview(libarea,columns=('label','model','state'),show='headings',height=10,selectmode='browse')
        for k,t,w in [('label','Voz',100),('model','Modelo',74),('state','Estado',70)]:self.library.heading(k,text=t);self.library.column(k,width=w,stretch=True)
        self.library.pack(side='left',fill='both',expand=True);sb=ttk.Scrollbar(libarea,orient='vertical',command=self.library.yview);sb.pack(side='right',fill='y');self.library.configure(yscrollcommand=sb.set)
        if getattr(tk,'_DV_QT',False):self.library.q.setAlternatingRowColors(False)
        self.library.bind('<<TreeviewSelect>>',lambda e:self.guard(self.pick_voice))
        bar=ttk.Frame(left);bar.pack(fill='x');self.button(bar,'Añadir preset',self.add_voice);self.button(bar,'Eliminar',self.remove_voice)
        self.button(left,'Generar muestra de voz',self.preview_voice,side='top');self.button(left,'Permisos y licencia',self.license,side='top')
        ttk.Label(left,text='Presets oficiales · sin clonación\nNo se envía texto ni audio a la red.',style='Muted.TLabel',justify='left').pack(anchor='w',pady=8)
        center=ttk.Frame(studio);center.pack(side='left',fill='both',expand=True)
        top=ttk.Frame(center);top.pack(fill='x')
        ttk.Label(top,text='Modelo').pack(side='left')
        self.model_keys=tuple(CATALOG)
        self.models=ttk.Combobox(top,state='readonly',values=[model(k)['label'] for k in self.model_keys],width=19);self.models.pack(side='left',padx=4);self.models.bind('<<ComboboxSelected>>',lambda e:self.pick_model())
        ttk.Label(top,text='Personaje').pack(side='left',padx=(12,0))
        self.voices=ttk.Combobox(top,state='readonly',width=24);self.voices.pack(side='left',fill='x',expand=True,padx=4);self.voices.bind('<<ComboboxSelected>>',lambda e:self.select_choice())
        ttk.Label(center,text='Texto para sintetizar',style='Section.TLabel').pack(anchor='w',pady=(12,4))
        self.text=tk.Text(center,height=8,wrap='word',bg=c['panel'],fg=c['text'],insertbackground=c['text'],font=self.look.font(12),relief='flat',padx=8,pady=8);self.text.pack(fill='both',expand=True);self.text.bind('<KeyRelease>',lambda e:self.changed_text())
        ttk.Label(center,textvariable=self.count,style='Muted.TLabel').pack(anchor='e')
        actions=ttk.Frame(center);actions.pack(fill='x',pady=5)
        self.gen=self.button(actions,'Generar',self.generate_current,accent=True);self.cancel_controls.append(self.button(actions,'Cancelar',self.cancel));self.button(actions,'Guardar línea',self.save_line);self.button(actions,'Nueva línea',self.clear_line)
        settings=ttk.Frame(center);settings.pack(fill='x')
        ttk.Checkbutton(settings,text='Normalizar pico −1 dBFS',variable=self.normalize,command=lambda:setattr(self,'editor_dirty',True)).pack(side='left')
        ttk.Label(settings,text='Hilos de CPU').pack(side='left',padx=(12,4));ttk.Combobox(settings,state='readonly',values=('1','2','3','4'),textvariable=self.threads,width=3).pack(side='left')
        self.canvas=tk.Canvas(center,height=80,bg=c['panel'],highlightthickness=0);self.canvas.pack(fill='x',pady=(7,4));self.canvas.bind('<Configure>',lambda e:self.draw_wave())
        play=ttk.Frame(center);play.pack(fill='x')
        self.play_button=self.button(play,'Reproducir',self.play);self.play_button.configure(state='disabled');self.button(play,'Pausar / continuar',self.player.pause);self.button(play,'Detener',self.player.stop)
        ttk.Label(play,text='Vol.').pack(side='left',padx=(8,2));ttk.Scale(play,from_=0,to=100,variable=self.volume,orient='horizontal',length=84,command=self.set_volume).pack(side='left');ttk.Label(play,textvariable=self.duration,style='Muted.TLabel').pack(side='right')
        dbar=ttk.Frame(dialogs);dbar.pack(fill='x')
        for text,fn in [('Añadir',self.new_dialog),('Editar',self.edit_dialog),('Duplicar',self.duplicate),('Borrar',self.delete_lines),('↑',lambda:self.move(-1)),('↓',lambda:self.move(1)),('Importar CSV',self.import_csv),('Exportar CSV',self.csvout)]:self.button(dbar,text,fn)
        fbar=ttk.Frame(dialogs);fbar.pack(fill='x',pady=5);ttk.Label(fbar,text='Filtrar').pack(side='left');f=ttk.Entry(fbar,textvariable=self.filter);f.pack(side='left',fill='x',expand=True,padx=6);f.bind('<KeyRelease>',lambda e:self.refresh_lines())
        cols=('id','speaker','lang','text','state','duration','takes')
        gridarea=ttk.Frame(dialogs);gridarea.pack(fill='both',expand=True)
        self.table=ttk.Treeview(gridarea,columns=cols,show='headings',selectmode='extended')
        for k,t,w in zip(cols,('UUID','Personaje','Idioma','Texto','Estado','Duración','Tomas'),(90,115,80,290,84,74,65)):self.table.heading(k,text=t);self.table.column(k,width=w,stretch=k=='text')
        self.table.pack(side='left',fill='both',expand=True);ds=ttk.Scrollbar(gridarea,orient='vertical',command=self.table.yview);ds.pack(side='right',fill='y');self.table.configure(yscrollcommand=ds.set)
        if getattr(tk,'_DV_QT',False):self.table.q.setAlternatingRowColors(False)
        self.table.bind('<Double-1>',lambda e:self.guard(self.edit_dialog));self.table.bind('<<TreeviewSelect>>',lambda e:self.guard(self.refresh_takes))
        tb=ttk.Frame(dialogs);tb.pack(fill='x',pady=4)
        self.button(tb,'Generar selección',lambda:self.batch(self.selected()),accent=True);self.button(tb,'Generar faltantes',self.missing);self.cancel_controls.append(self.button(tb,'Cancelar',self.cancel));self.button(tb,'Exportar selección',lambda:self.export_ids(self.selected()))
        takebar=ttk.Frame(dialogs);takebar.pack(fill='x')
        ttk.Label(takebar,text='Tomas').pack(side='left');self.takes=ttk.Combobox(takebar,state='readonly',width=36);self.takes.pack(side='left',padx=4);self.button(takebar,'Escuchar toma',self.listen_take);self.button(takebar,'Detener',self.player.stop)
        ttk.Checkbutton(takebar,text='Concatenar',variable=self.concat).pack(side='left',padx=(12,0));ttk.Label(takebar,text='Pausa ms').pack(side='left');ttk.Entry(takebar,textvariable=self.pause_ms,width=6).pack(side='left')
        details=ttk.Frame(self.tabs,padding=16)
        self.tabs.add(details,text='Rendimiento y diagnóstico')
        for title,value in [('Diálogo del proyecto',self.summary),('Toma de audio activa',self.take_stats),('Equipo y almacenamiento',self.diag_info)]:
            ttk.Label(details,text=title,style='Section.TLabel').pack(anchor='w',pady=(10,4))
            ttk.Label(details,textvariable=value,justify='left',wraplength=780).pack(anchor='w',fill='x')
        diagnostic_actions=ttk.Frame(details);diagnostic_actions.pack(fill='x',pady=(8,0))
        self.button(diagnostic_actions,'Comprobar equipo',self.diag,accent=True)
        self.button(diagnostic_actions,'Reiniciar motor',self.reset_engine)
        self.button(diagnostic_actions,'Abrir registro',self.open_engine_log)
        foot=ttk.Frame(r,padding=(12,4));foot.pack(fill='x')
        # Cancellation is always visible, even on the diagnostics tab.
        self.cancel_controls.append(self.button(foot,'Cancelar',self.cancel,side='right'))
        for control in self.cancel_controls:control.configure(state='disabled')
        self.bar=ttk.Progressbar(foot,mode='determinate',length=116);self.bar.pack(side='right')
        ttk.Label(foot,textvariable=self.elapsed).pack(side='right',padx=8)
        ttk.Label(foot,textvariable=self.status,wraplength=660).pack(side='left',fill='x',expand=True)
    def defaults(self):
        if not self.project.voices:
            self.project.add_voice('Lola','spanish','lola');self.project.add_voice('Marius','spanish','marius');self.project.add_voice('Alba','english','alba')
    def idle(self):
        if self.busy:raise VoiceError('LIMIT_EXCEEDED','Espera o cancela la operación activa')
    def changed_text(self):
        self.editor_dirty=True;self.char_count()
    def char_count(self):self.count.set(f'{len(self.text.get("1.0","end-1c")):,} caracteres')
    def refresh(self):self.refresh_voices();self.refresh_choices();self.refresh_lines()
    def refresh_voices(self):
        q=self.search.get().casefold()
        for i in self.library.get_children():self.library.delete(i)
        for v in self.project.voices:
            if q and q not in (v['label']+' '+v['language']+' '+v['source_ref']).casefold():continue
            self.library.insert('','end',iid=v['id'],values=(v['label'],v['model_id'],'Local' if available(v['model_id']) else 'Preparar'))
    def pick_model(self):
        index=self.models.current()
        if index>=0:
            self.model_id.set(self.model_keys[index]);self.refresh_choices()
    def refresh_choices(self):
        self.models.current(self.model_keys.index(self.model_id.get()))
        self.choices=[v for v in self.project.voices if v['model_id']==self.model_id.get()]
        self.voices.configure(values=[v['label']+' · '+v['source_ref'] for v in self.choices])
        if self.choices:
            i=next((i for i,v in enumerate(self.choices) if v['id']==self.voice_id.get()),0);self.voices.current(i);self.voice_id.set(self.choices[i]['id'])
        else:self.voices.set('');self.voice_id.set('')
    def select_choice(self):
        i=self.voices.current()
        if i>=0:self.voice_id.set(self.choices[i]['id'])
    def pick_voice(self):
        ids=self.library.selection()
        if ids:
            v=self.project.voice(ids[0]);self.model_id.set(v['model_id']);self.voice_id.set(v['id']);self.refresh_choices()
    def add_voice(self):
        self.idle();mid=self.model_id.get();d=tk.Toplevel(self.root);d.title('Añadir voz oficial');d.transient(self.root);d.grab_set()
        preset=tk.StringVar(value=model(mid)['voices'][0]);label=tk.StringVar(value=preset.get().title())
        ttk.Label(d,text=model(mid)['label'],padding=8).pack();ttk.Combobox(d,textvariable=preset,values=model(mid)['voices'],state='readonly').pack(fill='x',padx=12);ttk.Entry(d,textvariable=label).pack(fill='x',padx=12,pady=5)
        def add():
            self.project.add_voice(label.get(),mid,preset.get());self.dirty=True;self.refresh();d.destroy()
        self.button(d,'Añadir',add)
    def remove_voice(self):
        self.idle();ids=self.library.selection()
        if ids and messagebox.askyesno('Eliminar','¿Eliminar solo este registro de voz?',parent=self.root):
            self.project.remove_voice(ids[0]);self.dirty=True;self.refresh()
    def preview_voice(self):
        self.idle()
        if not self.voice_id.get():raise VoiceError('INVALID_VOICE','Selecciona una voz')
        v=self.project.voice(self.voice_id.get());mid=v['model_id']
        if not available(mid):raise VoiceError('MODEL_MISSING','Prepara el modelo primero')
        phrase='Hola. Esta es una muestra de mi voz.' if v['language']=='spanish' else 'Hello. This is a sample of my voice.'
        threads=int(self.threads.get())
        def run():
            result=self.service.request('generate',model=mid,voice=v['source_ref'],text=phrase,stop=self.stop,event=lambda e:self.notice('engine',e) if e['event'] in ('phase','chunk') else None,max_seconds=30,threads=threads)
            self.q.put(('preview',result['file']));return 'READY · muestra de voz'
        self.start(run)
    def reference_info(self):
        messagebox.showinfo('Referencias propias','La versión pública de Kyutai excluye la clonación. Voice V1 no importa WAV de referencia ni solicita credenciales. No se debe usar un modelo restringido sin autorización. Utiliza los presets oficiales; los WAV generados sí se pueden exportar.',parent=self.root)
    def license(self):
        messagebox.showinfo('Origen','Kyutai Pocket TTS 4.0.1 · MIT (código). Pesos/embeddings públicos: CC BY 4.0, catálogo oficial sin clonación. Consulta THIRD_PARTY_NOTICES.md para fuentes y derechos; no implica permiso irrestricto para imitar personas.',parent=self.root)
    def clear_line(self):
        self.idle();self.reset_audio();self.current=None;self.text.delete('1.0','end');self.normalize.set(False);self.char_count();self.editor_dirty=False
    def save_line(self):
        self.idle();vid=self.voice_id.get()
        if not vid:raise VoiceError('INVALID_VOICE','Añade o elige una voz del modelo')
        text=self.text.get('1.0','end-1c');list(segments(text))
        if self.current:self.project.edit(self.current,vid,text,self.normalize.get())
        else:self.current=self.project.add_line(vid,text,{'speed':1.,'normalize':self.normalize.get()})['id']
        self.dirty=True;self.editor_dirty=False;self.project.save();self.refresh_lines();return self.current
    def generate_current(self):
        id=self.save_line();self.batch([id])
    def refresh_lines(self):
        keep=set(self.table.selection());q=self.filter.get().casefold()
        for id in self.table.get_children():self.table.delete(id)
        ready=0
        duration=0.
        takes=0
        for l in self.project.lines:
            v=self.project.voice(l['speaker_id']);t=self.project.current_take(l)
            takes+=len(l['takes'])
            if t:
                ready+=1
                duration+=t['duration']
            if q and q not in (v['label']+' '+l['text']+' '+l['id']+' '+l['status']).casefold():continue
            self.table.insert('','end',iid=l['id'],values=(l['id'][:8],v['label'],l['language'],l['text'].replace('\n',' '),{'pending':'Por generar','ready':'Lista','obsolete':'Texto modificado'}.get(l['status'],l['status']),f'{t["duration"]:.2f}s' if t else '—',len(l['takes'])))
        count=len(self.project.lines)
        self.summary.set(f'Líneas listas: {ready}/{count}   ·   Por generar: {count-ready}   ·   Audio vigente: {duration:.2f} s   ·   Tomas: {takes}')
        retained=[id for id in keep if self.table.exists(id)]
        if retained:self.table.selection_set(*retained)
        self.refresh_takes()
    def selected(self):return list(self.table.selection())
    def new_dialog(self):self.clear_line();self.tabs.select(0);self.text.focus_set()
    def edit_dialog(self):
        self.idle();ids=self.selected()
        if len(ids)!=1:return
        l=self.project.line(ids[0]);self.current=l['id'];v=self.project.voice(l['speaker_id'])
        self.model_id.set(v['model_id']);self.voice_id.set(v['id']);self.refresh_choices();self.text.delete('1.0','end');self.text.insert('1.0',l['text']);self.normalize.set(l['settings'].get('normalize',False));self.char_count();self.editor_dirty=False;self.tabs.select(0)
        t=self.project.current_take(l)
        if t:self.show_audio(safe(self.project.root,t['path']),t)
        else:self.reset_audio()
    def duplicate(self):
        self.idle()
        for id in self.selected():self.project.duplicate(id)
        self.dirty=True;self.project.save();self.refresh_lines()
    def delete_lines(self):
        self.idle();ids=set(self.selected())
        if ids and messagebox.askyesno('Borrar líneas','¿Quitar estas líneas del proyecto? Los archivos originales se conservan localmente.',parent=self.root):
            self.project.lines[:]=[l for l in self.project.lines if l['id'] not in ids]
            if self.current in ids:self.clear_line()
            self.dirty=True;self.project.save();self.refresh_lines()
    def move(self,direction):
        self.idle();ids=self.selected()
        if len(ids)!=1:return
        l=self.project.line(ids[0]);i=self.project.lines.index(l);j=i+direction
        if 0<=j<len(self.project.lines):self.project.lines[i],self.project.lines[j]=self.project.lines[j],self.project.lines[i];self.dirty=True;self.project.save();self.refresh_lines()
    def refresh_takes(self):
        ids=self.selected();self.take_list=self.project.line(ids[0])['takes'] if len(ids)==1 else []
        self.takes.configure(values=[f'{t["id"][:8]} · {({"ready":"Vigente","obsolete":"Anterior"}.get(t["status"],t["status"]))} · {t["duration"]:.2f}s' for t in self.take_list])
        if self.take_list:self.takes.current(len(self.take_list)-1)
        else:self.takes.set('')
    def listen_take(self):
        i=self.takes.current()
        if i>=0:self.show_audio(safe(self.project.root,self.take_list[i]['path']),self.take_list[i]);self.play()
    def import_csv(self):
        self.idle();p=filedialog.askopenfilename(filetypes=[('CSV','*.csv')],parent=self.root)
        if not p:return
        rows=csv_preview(p)
        if set(x['id'] for x in rows)&set(l['id'] for l in self.project.lines):raise VoiceError('INVALID_REQUEST','UUID ya existente en proyecto')
        preview='\n'.join(f'{x["speaker"]} ({x["language"]}): {x["text"][:70]}' for x in rows[:8])
        if not messagebox.askyesno('Vista previa CSV',f'{len(rows)} líneas. Voces nuevas usarán el preset oficial del idioma.\n\n{preview}\n\n¿Importar?',parent=self.root):return
        for x in rows:
            mid=x['language'];v=next((v for v in self.project.voices if v['label']==x['speaker'] and v['language']==mid),None)
            if not v:v=self.project.add_voice(x['speaker'],mid,model(mid)['voices'][0])
            self.project.add_line(v['id'],x['text'],id=x['id'])
        self.dirty=True;self.project.save();self.refresh()
    def csvout(self):
        self.idle();p=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV','*.csv')],parent=self.root)
        if p:dialogue_csv(self.project,p)
    def missing(self):self.batch([l['id'] for l in self.project.lines if not self.project.current_take(l)])
    def batch(self,ids):
        self.idle()
        if not ids:raise VoiceError('INVALID_REQUEST','No hay líneas que generar')
        if len(ids)>MAX_LINES:raise VoiceError('LIMIT_EXCEEDED','Máximo 200 líneas por trabajo')
        tasks=[]
        for l in self.project.lines:
            if l['id'] not in ids:continue
            v=self.project.voice(l['speaker_id']);list(segments(l['text']))
            if not available(v['model_id']):raise VoiceError('MODEL_MISSING',f'Prepara {v["model_id"]} antes de generar')
            tasks.append((l['id'],self.project.revision(l),v['model_id'],v['source_ref'],l['text']))
        threads=int(self.threads.get())
        def run():
            seconds=0
            for i,(id,rev,mid,voice,text) in enumerate(tasks):
                if self.stop.is_set():raise VoiceError('CANCELLED','Cancelado')
                self.q.put(('progress',(i,len(tasks),f'Generando línea {i+1}/{len(tasks)}')))
                result=self.service.request('generate',model=mid,voice=voice,text=text,stop=self.stop,event=lambda e:self.notice('engine',e) if e['event'] in ('phase','chunk') else None,max_seconds=MAX_SECONDS-seconds,threads=threads)
                try:
                    if self.stop.is_set():raise VoiceError('CANCELLED','Cancelado')
                    take=self.project.commit(id,rev,result);seconds+=result['duration']
                    self.q.put(('take',(id,take)))
                finally:result['file'].unlink(missing_ok=True)
            return f'Generación terminada · {len(tasks)} línea(s) · {seconds:.2f} s de audio'
        self.start(run)
    def start(self,fn):
        self.idle();self.stop.clear();self.busy=True;self.operation_started=time.monotonic();self.phase_deadline=None;self.elapsed.set('0 s')
        for control in self.cancel_controls:control.configure(state='normal')
        self.gen.configure(state='disabled');self.bar.configure(value=0,maximum=100);self.status.set('Procesando…')
        def task():
            try:self.q.put(('done',fn()))
            except Exception as e:self.q.put(('error',(getattr(e,'code','IO_ERROR'),str(e))))
        threading.Thread(target=task,daemon=True).start()
    def cancel(self):
        if self.busy:
            self.stop.set();self.phase_deadline=None;self.status.set('Cancelando la operación…')
    def managed_autosave(self):
        # Native save only, never create a temporary project or start an engine.
        import os
        managed=os.environ.get("DV_MANAGED_NATIVE")
        if not managed or self.project.temp or str(self.project.root)!=str(Path(managed).resolve()) or self.busy or self.closing:return
        now=time.monotonic()
        if now-getattr(self,"last_managed_autosave",0)<60:return
        self.last_managed_autosave=now
        if not self.dirty and not self.editor_dirty:return
        try:
            from workspace.project_hub.registry import active_project
            from workspace.project_hub.ledger import settings
            r=active_project()
            if not r or not settings(r)["autosave"]:return
            if self.editor_dirty and not self.text.get("1.0","end-1c").strip():return
            if self.editor_dirty:
                self.save_line();self.dirty=False
            else:self.save()
            self.status.set("Guardado automático · proyecto gestionado")
        except Exception as e:self.status.set("Guardado automático no confirmado: "+str(e))
    def poll(self):
        self.managed_autosave()
        if self.closing:return
        if self.busy and self.operation_started is not None:
            now=time.monotonic();clock=f'{int(now-self.operation_started)} s'
            if self.phase_deadline is not None and not self.stop.is_set():
                clock+=f' · {tr2("límite","limit")} {max(0,math.ceil(self.phase_deadline-now))} s'
            if clock!=self.elapsed.get():self.elapsed.set(clock)
        try:
            for _ in range(80):
                try:k,v=self.q.get_nowait()
                except queue.Empty:break
                if k=='progress':
                    a,b,msg=v;self.phase_deadline=None;self.stop_spinner();self.bar.configure(maximum=max(1,b),value=a);self.status.set(msg)
                elif k=='engine':
                    if v.get('event')=='phase' and not self.spinning:
                        self.bar.configure(mode='indeterminate');self.bar.start();self.spinning=True
                    if not self.stop.is_set():
                        if v.get('budget_seconds') is not None:
                            self.phase_deadline=v.get('deadline_monotonic',time.monotonic()+v['budget_seconds'])
                        self.status.set(v.get('message',f'Audio generado · {v.get("seconds",0):.2f} s generados'))
                elif k=='take':
                    id,t=v;self.dirty=True;self.refresh_lines();self.show_audio(safe(self.project.root,t['path']),t)
                elif k=='preview':
                    self.player.stop()
                    if self.preview_path:self.preview_path.unlink(missing_ok=True)
                    self.preview_path=v;self.show_audio(v)
                elif k=='wave':
                    path,info,w=v
                    if path==self.audio_path:self.wave=w;self.duration.set(f'{info["duration"]:.2f} s · {info["rate"]} Hz');self.draw_wave()
                elif k in ('done','error'):
                    self.stop_spinner()
                    self.elapsed.set(f'{time.monotonic()-self.operation_started:.1f} s')
                    self.operation_started=None;self.phase_deadline=None
                    for control in self.cancel_controls:control.configure(state='disabled')
                    self.busy=False;self.gen.configure(state='normal')
                    if k=='done':self.status.set(str(v));self.bar.configure(value=100,maximum=100)
                    else:self.status.set(f'{v[0]} · {v[1]}');self.bar.configure(value=0)
                    self.refresh()
                elif k=='diag':self.show_diag(v)
        finally:self.root.after(80,self.poll)
    def stop_spinner(self):
        if self.spinning:
            self.bar.stop();self.bar.configure(mode='determinate',maximum=100,value=0);self.spinning=False
    def notice(self,kind,value):
        try:self.q.put_nowait((kind,value))
        except queue.Full:pass
    def reset_audio(self):
        self.player.stop()
        self.audio_path=None
        self.wave=[]
        self.duration.set('Sin audio')
        self.take_stats.set('Selecciona o genera una toma.')
        self.play_button.configure(state='disabled')
        self.draw_wave()
    def show_audio(self,path,take=None):
        self.play_button.configure(state='normal')
        self.duration.set('Leyendo audio…')
        metrics=(take or {}).get('metrics',{})
        if take:
            parts=[f"Audio {take['duration']:.2f} s",f"{take['rate']} Hz"]
            if 'load_seconds' in metrics:
                load=metrics['load_seconds']
                parts.append(f'Carga {load:.2f} s' if load else 'Modelo reutilizado')
            if 'compute_seconds' in metrics:parts.append(f"Síntesis {metrics['compute_seconds']:.2f} s")
            if metrics.get('rtf',0)>0:parts.append(f"{1/metrics['rtf']:.2f} s de audio por segundo de cálculo")
            self.take_stats.set('   ·   '.join(parts))
        else:self.take_stats.set('Muestra temporal de la biblioteca.')
        self.audio_path=Path(path);self.wave=[];self.draw_wave();p=self.audio_path
        try:self.wave_jobs.get_nowait()
        except queue.Empty:pass
        self.wave_jobs.put_nowait(p)
    def wave_loop(self):
        while not self.closing:
            try:p=self.wave_jobs.get(timeout=.2)
            except queue.Empty:continue
            try:info,w=waveform(p);self.notice('wave',(p,info,w))
            except Exception:pass
    def draw_wave(self):
        c=self.canvas;c.delete('all');w=max(1,c.winfo_width());h=max(1,c.winfo_height());c.create_line(0,h/2,w,h/2,fill=self.look.c['border'])
        if self.wave:
            step=w/len(self.wave)
            for i,(lo,hi) in enumerate(self.wave):
                x=(i+.5)*step;c.create_line(x,h/2-hi*h*.45,x,h/2-lo*h*.45,fill=self.look.c['accent'])
    def play(self):
        if self.audio_path:self.player.volume=int(self.volume.get());self.player.play(self.audio_path)
    def set_volume(self,value):self.player.set_volume(value)
    def save(self):
        self.idle()
        if self.editor_dirty and self.text.get('1.0','end-1c').strip():self.save_line()
        if self.project.temp:
            p=filedialog.asksaveasfilename(defaultextension='.dvvoice',filetypes=[('Proyecto Voice','*.dvvoice')],parent=self.root)
            if not p:return False
            relative=self.audio_path.relative_to(self.project.root) if self.audio_path and self.audio_path.is_relative_to(self.project.root) else None
            self.player.stop()
            self.project.save_as(p)
            if relative:self.audio_path=safe(self.project.root,relative.as_posix())
        else:self.project.save()
        self.dirty=False;self.status.set('Proyecto guardado · '+str(self.project.root));return True
    def discard_ok(self):
        if not self.dirty and not self.editor_dirty:return True
        response=messagebox.askyesnocancel('Proyecto','¿Guardar cambios antes de continuar?',parent=self.root)
        return False if response is None else self.save() if response else True
    def new(self):
        self.idle()
        if not self.discard_ok():return
        self.player.stop();self.project.close();self.project=Project();self.audio_path=None;self.wave=[];self.clear_line();self.defaults();self.dirty=False;self.refresh();self.draw_wave()
    def open(self):
        self.idle()
        if not self.discard_ok():return
        p=filedialog.askdirectory(title='Abrir carpeta .dvvoice',parent=self.root)
        if not p:return
        project=Project.open(p);self.player.stop();self.project.close();self.project=project;self.audio_path=None;self.wave=[];self.clear_line();self.refresh();self.draw_wave();self.dirty=False
    def export_all(self):self.export_ids(None)
    def export_ids(self,ids):
        self.idle()
        if ids==[]:raise VoiceError('INVALID_REQUEST','Selecciona líneas')
        dest=filedialog.asksaveasfilename(title='Nombre de carpeta de exportación nueva',parent=self.root)
        if dest:
            concat=self.concat.get();pause=int(self.pause_ms.get())
            self.start(lambda:(export(self.project,dest,ids,concat,pause),f'Exportado: {dest}')[1])
    def engine_event(self,e):
        if e.get('event')=='phase':self.notice('engine',e)
    def reset_engine(self):
        self.idle()
        def run():
            # Preserve the output directory, including any current voice sample.
            self.service.kill()
            return 'Motor reiniciado · inicia al generar'
        self.start(run)
    def open_engine_log(self):
        log=self.service.log
        if not log.is_file():
            messagebox.showinfo('Voice Studio','Aún no hay registro del motor. Genera o comprueba el equipo primero.',parent=self.root)
            return
        if os.name=='nt':os.startfile(str(log))
        elif sys.platform=='darwin':subprocess.Popen(['open',str(log)])
        else:subprocess.Popen(['xdg-open',str(log)])
    def engine_info(self,data,threads):
        if data['runtime_present']:
            try:
                result=self.service.request('capabilities',threads=threads,stop=self.stop,event=self.engine_event)
                elapsed=result['runtime_seconds']
                data['runtime_check']=f"Pocket TTS {result['pocket']} / {result['torch']} · "+(f'Inicio {elapsed:.1f} s' if elapsed else 'Motor reutilizado')
            except VoiceError as e:
                if e.code=='CANCELLED':raise
                data['runtime_check']=str(e)
        return data
    def diag(self):
        self.idle();mid=self.model_id.get();threads=int(self.threads.get());self.tabs.select(2)
        def run():
            data=self.engine_info(diagnose(mid,probe=False),threads)
            self.q.put(('diag',(mid,data)))
            return 'Diagnóstico finalizado' if data.get('runtime_check','').startswith('Pocket TTS') else 'Diagnóstico finalizado · motor no disponible'
        self.start(run)
    def show_diag(self,d):
        mid,data=d
        engine=data.get('runtime_check','Pendiente de instalación')
        state='Archivos presentes' if data['model_ready'] else 'Faltan archivos'
        self.diag_info.set(
            f"Motor CPU · {engine}\n{model(mid)['label']} · {state}\n"
            f"Entorno instalado · {mb(data['runtime_actual_bytes'])}    Modelo local · {mb(data['cached_model_bytes'])}\n"
            f"Disco disponible · {mb(data['free_bytes'])}    Procesadores lógicos · {data['cpu']}\n"
            f"Carpeta de modelos · {data['cache']}\nRegistro del motor · {self.service.log}"
        )
        self.tabs.select(2)
    def prep(self):
        self.idle();mid=self.model_id.get();d=estimate(mid)
        dialog=tk.Toplevel(self.root);dialog.title('Preparación explícita');dialog.transient(self.root);dialog.grab_set()
        ttk.Label(dialog,text=f'{model(mid)["label"]}\nRuedas: {mb(d["wheel_bytes"])} · modelo y voces: {mb(d["model_bytes"])}\nFaltantes estimados: {mb(d["remaining_wheels"]+d["remaining_model"])}\nDisco recomendado: {mb(d["wheel_bytes"]*8+d["model_bytes"])}\nCaché: {cache()}\nCC BY 4.0 · sin clonación',padding=12,justify='left').pack()
        localw=tk.StringVar();localm=tk.StringVar();install=tk.BooleanVar(value=not python_path().exists())
        if bundled():
            install.set(False)
            ttk.Label(dialog,text='Motor CPU incluido · solo se prepara el modelo').pack(anchor='w',padx=12)
        else:ttk.Checkbutton(dialog,text='Instalar/reparar runtime dedicado',variable=install).pack(anchor='w',padx=12)
        for label,var in ([('Modelo local (opcional)',localm)] if bundled() else [('Ruedas locales (opcional)',localw),('Modelo local (opcional)',localm)]):
            row=ttk.Frame(dialog,padding=4);row.pack(fill='x');ttk.Label(row,text=label).pack(side='left');ttk.Entry(row,textvariable=var,width=28).pack(side='left');self.button(row,'Elegir',lambda v=var:v.set(filedialog.askdirectory(parent=dialog) or v.get()))
        def confirm():
            lw=localw.get() or None;lm=localm.get() or None;ins=install.get();threads=int(self.threads.get())
            if not messagebox.askyesno('Consentimiento','¿Preparar estos archivos? Si no seleccionaste una carpeta local, se usarán los repositorios oficiales por HTTPS. No se envían textos ni voces.',parent=dialog):return
            dialog.destroy();self.player.stop();self.audio_path=None;self.wave=[];self.draw_wave();self.service.close();self.service=VoiceService()
            def run():
                last=[0.]
                def progress(name,count,total):
                    if time.monotonic()-last[0]>.1 or count==total:self.notice('progress',(count,total or 1,name+' · '+mb(count)+' / '+mb(total) if total else name));last[0]=time.monotonic()
                d=prepare(mid,local_wheels=lw,local_models=lm,stop=self.stop,progress=progress,install=ins,probe=False)
                d=self.engine_info(d,threads);self.q.put(('diag',(mid,d)))
                if ins and not d.get('runtime_check','').startswith('Pocket TTS'):raise VoiceError('DEPENDENCY_MISSING','La prueba del motor falló; consulta el diagnóstico')
                return 'Preparación terminada' if d.get('runtime_check','').startswith('Pocket TTS') else 'Archivos preparados · motor no disponible; consulta Diagnóstico'
            self.start(run)
        self.button(dialog,'Preparar',confirm,accent=True);self.button(dialog,'Cerrar',dialog.destroy)
        def remove():
            if messagebox.askyesno('Liberar modelo',f'¿Quitar solo el caché de {mid}? No elimina proyectos ni WAV.',parent=dialog):
                dialog.destroy();self.player.stop();self.audio_path=None;self.wave=[];self.draw_wave();self.service.close();self.service=VoiceService();self.start(lambda:(shutil.rmtree(model_dir(mid)) if model_dir(mid).exists() else None,'Caché liberada')[1])
        self.button(dialog,'Liberar modelo',remove)
        def remove_runtime():
            if bundled():return
            if messagebox.askyesno('Liberar runtime','¿Quitar solo el entorno Voice? Se conservan ruedas, modelos y proyectos.',parent=dialog):
                dialog.destroy();self.player.stop();self.audio_path=None;self.wave=[];self.draw_wave();self.service.close();self.service=VoiceService()
                def run():
                    target=runtime()
                    if target.exists():shutil.rmtree(target)
                    return 'Runtime Voice liberado'
                self.start(run)
        if not bundled():self.button(dialog,'Liberar runtime',remove_runtime)
    def close(self):
        if self.busy:
            if messagebox.askyesno('Cerrar','¿Cancelar operación y esperar cierre seguro?',parent=self.root):self.cancel()
            return
        if not self.discard_ok():return
        self.closing=True;self.player.stop();self.service.close();self.project.close();self.root.destroy()

def main():
    # Optional when this core is distributed independently of DVisual Engine.
    from pathlib import Path as _LocalePath
    import sys as _locale_sys
    _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
    if _locale_root is not None:
        if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
        from dvisual_i18n import install_ui
        install_ui()
    root=tk.Tk();app=App(root)
    import os
    if os.environ.get("DV_NATIVE_PROJECT"):
        project=Project.open(os.environ["DV_NATIVE_PROJECT"]);app.project.close();app.project=project;app.refresh()
        if os.environ.get("DV_MANAGED_NATIVE"):project.enable_save_guard();app.last_managed_autosave=time.monotonic()
    root.mainloop()
if __name__=='__main__':main()
