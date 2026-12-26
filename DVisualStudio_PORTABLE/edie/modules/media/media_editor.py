"""Editor de música e imágenes de carga, integrado en Studio."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import io, tempfile, shutil, subprocess, sys
from PIL import Image, ImageOps, ImageTk
import media_core as core
from studio_ui import Listing
from threading import Thread
from queue import SimpleQueue, Empty

class MediaEditor:
    def __init__(self,parent,provider,require):
        self.parent=parent; self.provider=provider; self.require=require
        self.root=None; self.state=dict(core.DEFAULT,images=[]); self.assets={}; self.dirty=False
        self.busy=False
        self.temp=tempfile.TemporaryDirectory(prefix='devil_preview_'); self.player=None; self.external=None
        self.active=tk.StringVar(value=core.DEFAULT['active']); self.gain=tk.DoubleVar(value=0); self.seconds=tk.DoubleVar(value=3.6)
        self.include=tk.BooleanVar(value=False); self.shuffle=tk.BooleanVar(value=False)
        self.track_names={k:tk.StringVar() for k in ('main','variant')}; self.status=tk.StringVar(value='Selecciona un proyecto para comenzar.')
        header=ttk.Frame(parent,padding=(16,10)); header.pack(fill='x')
        ttk.Label(header,text='Música y pantallas de carga',font=('Segoe UI',20,'bold')).pack(side='left')
        ttk.Button(header,text='Guardar en el juego',style='Hero.TButton',command=self.save).pack(side='right')
        ttk.Button(header,text='Deshacer último guardado',command=self.restore).pack(side='right',padx=6)
        note=ttk.Frame(parent,padding=(16,0,16,8)); note.pack(fill='x')
        ttk.Label(note,text='Edita recursos sin reemplazar escenas ni otros sistemas. Cierra Godot antes de guardar.').pack(anchor='w')
        tabs=ttk.Notebook(parent); tabs.pack(fill='both',expand=True,padx=12)
        music=ttk.Frame(tabs,padding=18); images=ttk.Frame(tabs,padding=14)
        tabs.add(music,text='Música global'); tabs.add(images,text='Imágenes de carga')
        ttk.Label(music,text='Tema de identidad',font=('Segoe UI',15,'bold')).pack(anchor='w')
        ttk.Label(music,text='Una sola pista activa en menú, cargas y todos los mundos; no se reinicia si ya está sonando.').pack(anchor='w',pady=(4,14))
        for k,title in [('main','Tema principal'),('variant','Variante de reserva')]:
            frame=ttk.LabelFrame(music,text=title,padding=12);frame.pack(fill='x',pady=5)
            ttk.Label(frame,textvariable=self.track_names[k],font=('Segoe UI',11)).pack(anchor='w')
            row=ttk.Frame(frame);row.pack(fill='x',pady=(8,0))
            for txt,cmd in [('Importar audio…',lambda k=k:self.choose_track(k)),('Escuchar',lambda k=k:self.preview_track(k)),('Restablecer pista',lambda k=k:self.default_track(k))]:
                ttk.Button(row,text=txt,command=cmd).pack(side='left',padx=(0,8))
        row=ttk.Frame(music);row.pack(fill='x',pady=(12,4))
        ttk.Label(row,text='Pista activa: ').pack(side='left')
        self.modes={'Principal':'main','Variante':'variant','Original por escena':'original'}
        self.mode=tk.StringVar(value=next(k for k,v in self.modes.items() if v==core.DEFAULT['active']))
        box=ttk.Combobox(row,textvariable=self.mode,state='readonly',values=list(self.modes))
        box.pack(side='left',padx=8)
        def set_mode(*args):
            self.active.set(self.modes[self.mode.get()])
            self.changed()
        box.bind('<<ComboboxSelected>>',set_mode)
        row=ttk.Frame(music);row.pack(fill='x',pady=6)
        ttk.Label(row,text='Ganancia adicional (dB)').pack(side='left')
        ttk.Scale(row,from_=-24,to=6,variable=self.gain,command=self.slider_gain).pack(side='left',fill='x',expand=True,padx=12)
        self.gain_label=ttk.Label(row,width=9);self.gain_label.pack(side='left')
        ttk.Button(row,text='Detener muestra',command=self.stop).pack(side='right')
        ttk.Label(music,text='La ganancia se suma a la mezcla original. Conserva el bus Music y el bucle del juego.').pack(anchor='w',pady=(4,10))
        ttk.Separator(music).pack(fill='x',pady=8)
        row=ttk.Frame(music);row.pack(fill='x')
        self.sfx=ttk.Button(row,text='Instalar 62 efectos del Mundo 2…',command=self.install_sfx)
        self.sfx.pack(side='left')
        installer=core.BASE.parent.parent/'extras'/'audio_mundo2'/'instalar_audio_mundo2.py'
        if not installer.is_file():
            self.sfx.configure(state='disabled')
            ttk.Label(row,text='Paquete histórico no incluido; utiliza tus propios efectos autorizados.').pack(side='left',padx=10)
        else:
            ttk.Label(row,text='Se revisa la versión antes de modificar el juego.').pack(side='left',padx=10)
        left=ttk.Frame(images);left.pack(side='left',fill='both',expand=True,padx=(0,12))
        right=ttk.Frame(images,width=440);right.pack(side='right',fill='both',expand=True)
        ttk.Label(left,text='Galería de carga',font=('Segoe UI',14,'bold')).pack(anchor='w')
        ttk.Label(left,text='Orden de presentación (máximo 12 imágenes).').pack(anchor='w',pady=(3,8))
        lf=ttk.Frame(left);lf.pack(fill='both',expand=True)
        self.list=Listing(lf,exportselection=False,height=8,activestyle='dotbox');self.list.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(lf,command=self.list.yview);scroll.pack(side='right',fill='y');self.list.configure(yscrollcommand=scroll.set)
        self.list.bind('<<ListboxSelect>>',lambda e:self.preview_image())
        row=ttk.Frame(left);row.pack(fill='x',pady=6)
        for txt,fn in [('Añadir…',self.choose_images),('Quitar',self.remove_image),('↑',lambda:self.move(-1)),('↓',lambda:self.move(1))]:
            ttk.Button(row,text=txt,command=fn).pack(side='left',padx=(0,5))
        ttk.Button(left,text='Añadir imágenes actuales de ui/capturas/carga',command=self.import_existing).pack(anchor='w',pady=(0,8))
        ttk.Checkbutton(left,text='Mezclar con capturas originales y automáticas',variable=self.include,command=self.changed).pack(anchor='w')
        ttk.Checkbutton(left,text='Orden aleatorio',variable=self.shuffle,command=self.changed).pack(anchor='w')
        row=ttk.Frame(left);row.pack(fill='x',pady=6)
        ttk.Label(row,text='Segundos por imagen').pack(side='left')
        if getattr(tk,'_DV_QT',False):
            from qtui.bridge import W
            class Interval(ttk.Spinbox):
                def make(self,parent):
                    q=W.QDoubleSpinBox(parent)
                    q.setDecimals(2)
                    q.valueChanged.connect(self.changed)
                    return q
                def _set(self,value):
                    old=self.q.blockSignals(True)
                    try:self.q.setValue(float(value))
                    finally:self.q.blockSignals(old)
            spin=Interval(row,from_=2,to=20,textvariable=self.seconds,width=8,command=self.changed)
            spin.q.setSingleStep(.5)
        else:
            spin=ttk.Spinbox(row,from_=2,to=20,increment=.5,textvariable=self.seconds,width=7,command=self.changed)
        self.interval=spin
        spin.pack(side='left',padx=8);spin.bind('<KeyRelease>',self.changed)
        ttk.Label(left,text='Sin imágenes personalizadas se conserva la galería original.',wraplength=360).pack(anchor='w')
        ttk.Label(right,text='Vista previa · recorte 16:9',font=('Segoe UI',14,'bold')).pack(anchor='w')
        self.canvas=tk.Canvas(right,width=440,height=248,bg='#15161a',highlightthickness=0);self.canvas.pack(fill='both',expand=True,pady=8)
        self.canvas.bind('<Configure>',lambda e:self.preview_image())
        self.image_label=tk.StringVar(value='');ttk.Label(right,textvariable=self.image_label,wraplength=430).pack(anchor='w')
        ttk.Label(right,text='La vista previa aproxima el encuadre. Godot mantiene sus propios fundidos, chistes, barra y movimiento.',wraplength=430).pack(anchor='w',pady=6)
        ttk.Label(parent,textvariable=self.status,padding=(16,8),wraplength=1000).pack(fill='x')
        self.refresh()

    def changed(self,*args):
        self.dirty=True
        self.status.set('Cambios sin guardar · pulsa Guardar en el juego.')

    def slider_gain(self,value):
        self.gain_label.configure(text=f'{float(value):+.1f} dB'); self.changed()
        if self.player:
            try:self.player.music.set_volume(min(1,10**(float(value)/20)*.5))
            except Exception:pass

    def reset_project(self):
        self.stop();self.assets={}; self.root=Path(self.provider()).parent if self.provider() else None
        try:self.state=core.load_state(self.root) if self.root else dict(core.DEFAULT,images=[])
        except Exception as e:
            messagebox.showerror('D’Visual · Media Studio',str(e),parent=self.parent);self.state=dict(core.DEFAULT,images=[])
        self.mode.set(next(k for k,v in self.modes.items() if v==self.state['active']))
        self.active.set(self.state['active']);self.gain.set(self.state['gain']);self.seconds.set(self.state['seconds']);self.include.set(self.state['include_original']);self.shuffle.set(self.state['shuffle']);self.dirty=False
        self.status.set('Proyecto conectado · configuración recuperada.' if self.root else 'Selecciona un proyecto para comenzar.')
        self.refresh()

    def refresh(self,index=0):
        for k in self.track_names:
            rel=self.state[k]
            present=rel in self.assets or (self.root is not None and (self.root/rel).is_file()) or (rel in (core.MAIN,core.VARIANT) and (core.TRACKS/Path(rel).name).is_file())
            self.track_names[k].set(Path(rel).name if present else 'Sin archivo asignado')
        self.gain_label.configure(text=f'{self.gain.get():+.1f} dB')
        self.list.delete(0,'end')
        for i,rel in enumerate(self.state['images']):self.list.insert('end',f'{i+1:02d}  {Path(rel).stem}')
        if self.state['images']:
            index=min(max(index,0),len(self.state['images'])-1);self.list.selection_set(index);self.list.see(index)
        self.preview_image()

    def choose_track(self,k):
        if not self.root and not self.require():return
        p=filedialog.askopenfilename(parent=self.parent,filetypes=[('Música compatible','*.ogg *.wav *.mp3'),('Todos','*.*')]);
        if not p:return
        try:
            rel,data=core.import_track(p);self.assets[rel]=data;self.state[k]=rel;self.changed();self.refresh()
        except Exception as e:messagebox.showerror('Audio',str(e),parent=self.parent)

    def default_track(self,k):
        self.state[k]=core.MAIN if k=='main' else core.VARIANT
        rel=self.state[k]
        if self.active.get()==k and not ((self.root and (self.root/rel).is_file()) or (core.TRACKS/Path(rel).name).is_file()):
            self.active.set('original');self.mode.set('Original por escena')
        self.changed();self.refresh()

    def get_bytes(self,rel):
        if rel in self.assets:return self.assets[rel]
        if self.root and (self.root/rel).is_file():return (self.root/rel).read_bytes()
        if rel in (core.MAIN,core.VARIANT) and (core.TRACKS/Path(rel).name).is_file():return (core.TRACKS/Path(rel).name).read_bytes()
        raise ValueError('No hay archivo asignado. Importa audio propio o autorizado.')

    def preview_track(self,k):
        self.stop()
        try:
            rel=self.state[k]; p=Path(self.temp.name)/Path(rel).name;p.write_bytes(self.get_bytes(rel))
            try:
                import pygame
                pygame.mixer.init();self.player=pygame.mixer;self.player.music.load(str(p));self.player.music.set_volume(min(1,10**(self.gain.get()/20)*.5));self.player.music.play()
            except Exception:
                if self.player:
                    self.player.quit();self.player=None
                ffplay=shutil.which('ffplay')
                if not ffplay:raise RuntimeError('No se pudo abrir el reproductor. Instala las dependencias y comprueba tu dispositivo de audio.')
                self.external=subprocess.Popen([ffplay,'-nodisp','-autoexit','-loglevel','error','-volume',str(min(100,int(50*10**(self.gain.get()/20)))) ,str(p)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            self.status.set('Escuchando '+p.name)
        except Exception as e:messagebox.showerror('Escuchar',str(e),parent=self.parent)

    def stop(self):
        if self.player:
            try:self.player.music.stop();self.player.music.unload();self.player.quit()
            except Exception:pass
            self.player=None
        if self.external:
            if self.external.poll() is None:self.external.terminate()
            self.external=None

    def choose_images(self):
        if not self.root and not self.require():return
        paths=filedialog.askopenfilenames(parent=self.parent,filetypes=[('Imágenes','*.png *.jpg *.jpeg *.webp *.bmp'),('Todos','*.*')]);self.add_images(paths)

    def import_existing(self):
        if not self.root:
            if not self.require():return
        if not self.root:return
        d=self.root/'ui/capturas/carga';paths=sorted(p for p in d.glob('*') if p.suffix.lower() in ('.png','.jpg','.jpeg','.webp'))
        if not paths:messagebox.showinfo('Imágenes','No hay imágenes en ui/capturas/carga.',parent=self.parent);return
        self.add_images(paths)

    def add_images(self,paths):
        errors=[];added=0
        for p in paths:
            if len(self.state['images'])>=12:errors.append('Se alcanzó el máximo de 12 imágenes.');break
            try:
                rel,data=core.import_image(p)
                if rel not in self.state['images']:
                    self.state['images'].append(rel);self.assets[rel]=data;added+=1
            except Exception as e:errors.append(f'{Path(p).name}: {e}')
        if added:self.changed();self.refresh(len(self.state['images'])-1)
        if errors:messagebox.showwarning('Imágenes','\n'.join(errors),parent=self.parent)

    def remove_image(self):
        sel=self.list.curselection()
        if sel:self.state['images'].pop(sel[0]);self.changed();self.refresh(sel[0])

    def move(self,d):
        sel=self.list.curselection()
        if not sel:return
        i=sel[0];j=i+d;arr=self.state['images']
        if 0<=j<len(arr):arr[i],arr[j]=arr[j],arr[i];self.changed();self.refresh(j)

    def preview_image(self):
        self.canvas.delete('all');sel=self.list.curselection();w=max(40,self.canvas.winfo_width());h=max(40,self.canvas.winfo_height())
        if not sel or sel[0]>=len(self.state['images']):
            self.canvas.create_text(w/2,h/2,text='Añade imágenes de carga',fill='#bbb');self.image_label.set('');return
        rel=self.state['images'][sel[0]]
        try:
            im=Image.open(io.BytesIO(self.get_bytes(rel)));size=im.size
            # Simula 16:9 sin alterar los recursos originales.
            tw=int(min(w,h*16/9));th=max(1,int(tw*9/16));im=ImageOps.fit(im,(tw,th));self.photo=ImageTk.PhotoImage(im)
            self.canvas.create_image(w/2,h/2,image=self.photo);self.image_label.set(f'{Path(rel).name} · {size[0]} × {size[1]}')
        except Exception as e:self.canvas.create_text(w/2,h/2,text=str(e),fill='white',width=w-10)

    def save(self):
        if self.busy:return False
        if not self.root:
            if not self.require():return False
        if not self.root:return False
        if not messagebox.askyesno('D’Visual · Media Studio','¿Guardar música e imágenes en el proyecto? Cierra Godot antes. Se creará un respaldo de los archivos modificados.',parent=self.parent):return False
        try:
            s=dict(self.state,active=self.active.get(),gain=self.gain.get(),seconds=self.seconds.get(),include_original=self.include.get(),shuffle=self.shuffle.get())
            backup=core.apply(self.root,s,self.assets);self.state=core.validate(s);self.assets={};self.dirty=False
            self.status.set('Guardado · reinicia el juego y espera la importación de Godot.' if backup else 'Ya estaba guardado · sin cambios.')
            messagebox.showinfo('D’Visual · Media Studio',f'Configuración aplicada.\nRespaldo: {backup}' if backup else 'No había cambios.',parent=self.parent);return True
        except Exception as e:messagebox.showerror('No se guardó',str(e),parent=self.parent);return False

    def restore(self):
        if self.busy:return
        if not self.root:return
        if not messagebox.askyesno('Deshacer','¿Restaurar el último guardado de música e imágenes? Se descartan los cambios pendientes en esta pestaña.',parent=self.parent):return
        try:core.restore_latest(self.root);self.reset_project();self.status.set('Último guardado restaurado.')
        except Exception as e:messagebox.showerror('Deshacer',str(e),parent=self.parent)

    def install_sfx(self):
        if not self.root and not self.require():return
        if not self.root:return
        if not messagebox.askyesno('Efectos Mundo 2','¿Instalar los 62 efectos del Mundo 2? Cierra Godot. Si hay scripts de otra versión, el instalador se detendrá sin escribir.',parent=self.parent):return
        installer=core.BASE.parent.parent/'extras'/'audio_mundo2'/'instalar_audio_mundo2.py'
        if not installer.is_file():
            messagebox.showinfo('Efectos','El paquete histórico no se distribuye. Utiliza efectos propios o autorizados.',parent=self.parent);return
        if self.busy:return
        self.busy=True
        self.sfx.configure(state="disabled")
        self.status.set("Comprobando archivos del Mundo 2…")
        queue=SimpleQueue()
        def job():
            try:
                r=subprocess.run([sys.executable,'-I','-X','utf8',str(installer),str(self.root)],capture_output=True,text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                queue.put((r.returncode,(r.stdout+'\n'+r.stderr).strip()))
            except Exception as exc:queue.put((1,str(exc)))
        def check():
            try:failed,msg=queue.get_nowait()
            except Empty:
                self.parent.after(100,check)
                return
            self.busy=False
            self.sfx.configure(state="normal")
            self.status.set("Revisa los conflictos" if failed else "Mundo 2 comprobado")
            (messagebox.showerror if failed else messagebox.showinfo)("Mundo 2",msg,parent=self.parent)
        Thread(target=job,daemon=True).start()
        self.parent.after(100,check)

    def can_leave(self):
        if self.busy:return False
        if not self.dirty:return True
        choice=messagebox.askyesnocancel('D’Visual · Media Studio','Hay cambios de música o carga sin guardar. ¿Guardarlos?',parent=self.parent)
        if choice is None:return False
        if choice:return self.save()
        return True

    def close(self):self.stop();self.temp.cleanup()
