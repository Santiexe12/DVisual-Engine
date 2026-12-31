"""Adaptadores visuales locales, sin cambiar el puente de los otros estudios."""
import os, sys, json, shutil, zipfile, tempfile, subprocess
from pathlib import Path
from queue import SimpleQueue, Empty
from threading import Thread
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from catalog import TOOLS
from hud_install import write
BASE=Path(__file__).resolve().parent
QT=getattr(tk,'_DV_QT',False)

class Listing(tk.Listbox):
    if QT:
        def see(self,index):
            item=self.q.item(index)
            if item:self.q.scrollToItem(item)
        def yview(self,*args):
            bar=self.q.verticalScrollBar()
            if not args:return (0,1)
            if args[0]=='moveto':bar.setValue(round(float(args[1])*bar.maximum()))
            else:bar.setValue(bar.value()+int(args[1]))
        def delete(self,first,last=None):
            old=self.q.blockSignals(True)
            try:
                if first==0 and last=='end':self.q.clear()
                else:super().delete(first,last)
            finally:self.q.blockSignals(old)

def snapshot(root,out):
    out=out.resolve()
    if out.is_relative_to(root):raise ValueError("Guarda el ZIP fuera del proyecto.")
    paths=[root/'project.godot',*sorted(root.glob('*.json')),*sorted((root/'scripts').rglob('*'))]
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        tmp=Path(folder)/'scripts.zip'
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as archive:
            for f in paths:
                if f.is_file() and f.resolve().is_relative_to(root):
                    archive.write(f,f.relative_to(root))
        with zipfile.ZipFile(tmp) as archive:
            if archive.testzip():raise ValueError('Error de integridad del respaldo.')
        os.replace(tmp,out)

def fonts(root,paths):
    from PIL import ImageFont
    files={}
    for name,source in zip(('zombodiac-tallada.ttf','texto.ttf'),paths):
        dest=root/'assets/fonts'/name
        if dest.resolve()!=dest:raise ValueError('Destino enlazado.')
        ImageFont.truetype(str(source),18)
        files[dest]=Path(source).read_bytes()
    previous={f:f.read_bytes() if f.exists() else None for f in files}
    changed=[f for f in files if previous[f]!=files[f]]
    if not changed:return 'Las fuentes ya están vinculadas.'
    location=Path(tempfile.mkdtemp(prefix='.edie-fuentes-',dir=root))
    (location/'.gdignore').touch()
    for f in changed:
        if previous[f] is not None:write(location/f.name,previous[f])
    done=[]
    try:
        for f in changed:
            write(f,files[f]);done.append(f)
    except Exception:
        for f in done:
            if previous[f] is None:f.unlink(missing_ok=True)
            else:write(f,previous[f])
        raise
    return 'Fuentes vinculadas. Activa Tipografía en Interface Studio. Respaldo en '+str(location)

class Godot:
    def __init__(self,w,root,state):
        self.win=w
        self.root=root
        self.config=state/'godot.txt'
        self.busy=False
        self.child=None
        default=shutil.which('godot') or shutil.which('godot4') or ''
        try:
            legacy=Path(os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')/'DevilStudio/settings.json'
            saved=json.loads(legacy.read_text(encoding='utf8'))['godot']
            if Path(saved).is_file():default=saved
        except (OSError,ValueError,TypeError,KeyError):pass
        self.exe=tk.StringVar(value=self.config.read_text(encoding='utf8') if self.config.exists() else default)
        self.status=tk.StringVar(value='Listo')
        panel=ttk.Frame(w,padding=16);panel.pack(fill='both',expand=True,padx=12,pady=10)
        def label(t,size=10):
            ttk.Label(panel,text=t,font=('Segoe UI',size,'bold' if size>10 else 'normal'),wraplength=700).pack(anchor='w',pady=5)
        label('Godot 4',16)
        line=ttk.Frame(panel);line.pack(fill='x',pady=5)
        ttk.Entry(line,textvariable=self.exe).pack(side='left',fill='x',expand=True)
        ttk.Button(line,text='Elegir ejecutable',command=self.pick).pack(side='left',padx=5)
        buttons=ttk.Frame(panel);buttons.pack(fill='x',pady=10)
        for title,editor in [('Ejecutar juego',False),('Abrir editor',True)]:
            ttk.Button(buttons,text=title,command=lambda flag=editor:self.launch(flag)).pack(side='left',padx=4)
        label('Proyecto',14)
        label('El respaldo incluye project.godot, scripts y JSON de la raíz. Guarda los recursos del juego por separado.')
        ttk.Button(panel,text='Respaldar scripts en ZIP',command=self.backup).pack(anchor='w',pady=6)
        label('Interfaz y pruebas',14)
        ttk.Button(panel,text='Vincular fuentes TTF de títulos y lectura',command=self.choose_fonts).pack(anchor='w',pady=5)
        label('Para instalar las salas 3D, abre Taller → Interfaz → Mundo Test con Godot cerrado. Para probar armas y cosméticos, entra en Configuración → General → Personalización de armas dentro del juego compatible.')
        ttk.Label(panel,textvariable=self.status,wraplength=700).pack(anchor='w',pady=12)
        w.protocol('WM_DELETE_WINDOW',self.close)
    def close(self):
        if self.busy:self.status.set('Espera a que finalice el respaldo.')
        else:self.win.destroy()
    def pick(self):
        path=filedialog.askopenfilename(parent=self.win,title='Selecciona Godot 4')
        if path:self.exe.set(path)
    def launch(self,editor):
        if self.child and self.child.poll() is None:
            self.status.set('Ya hay una sesión abierta desde esta ventana.')
            return
        if not self.exe.get():self.pick()
        if not self.exe.get():return
        try:
            path=Path(self.exe.get()).resolve()
            if not path.is_file():raise ValueError('Elige el ejecutable de Godot.')
            write(self.config,str(path).encode())
            self.child=subprocess.Popen([str(path),'--path',str(self.root)]+(['--editor'] if editor else []))
            self.status.set('Godot iniciado')
            self.win.after(900,self.watch)
        except (OSError,ValueError) as exc:self.status.set(str(exc))
    def watch(self):
        code=self.child.poll()
        if code is None:self.win.after(900,self.watch)
        else:self.status.set('Godot cerrado' if not code else f'Godot terminó con código {code}')
    def backup(self):
        if self.busy:return
        path=filedialog.asksaveasfilename(parent=self.win,initialdir=str(self.root.parent),initialfile=self.root.name+'-scripts.zip',defaultextension='.zip',filetypes=[('ZIP','*.zip')])
        if not path:return
        self.busy=True
        self.status.set('Creando y verificando respaldo…')
        queue=SimpleQueue()
        def job():
            try:snapshot(self.root,Path(path));queue.put('ZIP verificado · '+path)
            except Exception as exc:queue.put(str(exc))
        def poll():
            try:msg=queue.get_nowait()
            except Empty:self.win.after(100,poll);return
            self.busy=False
            self.status.set(msg)
        Thread(target=job,daemon=True).start()
        self.win.after(100,poll)
    def choose_fonts(self):
        if self.busy:return
        paths=[]
        for kind in ('títulos','lectura'):
            path=filedialog.askopenfilename(parent=self.win,title='Fuente de '+kind,filetypes=[('TrueType','*.ttf')])
            if not path:return
            paths.append(path)
        if messagebox.askyesno('Fuentes','¿Copiar las fuentes y respaldar las anteriores con Godot cerrado?',parent=self.win):
            try:self.status.set(fonts(self.root,paths))
            except Exception as exc:self.status.set(str(exc))

def open_editor(win,key,game,state):
    folder={'media':'media','combat':'audio','batch':'models'}.get(key)
    if folder:sys.path.insert(0,str(BASE/'modules'/folder))
    name,_,art=TOOLS[key]
    from workspace.model import Store,THEMES
    from workspace.hud import apply_ttk
    store=Store(Path(os.environ.get('LOCALAPPDATA',Path.home()))/'DVisualDesktop'/'workspace.json')
    c=THEMES[store.state['theme']]
    def font(size,weight='normal'):
        layout=store.state['layout']
        return (layout['font'],max(8,round(size*layout['font_scale']/100)),weight)
    if QT:tk.apply_theme(c,font(10))
    apply_ttk(win,c,font);win.configure(bg=c['bg'])
    win.title('D’Visual · '+name)
    win.geometry(f'{min(1090,win.winfo_screenwidth()-40)}x{min(800,win.winfo_screenheight()-60)}')
    bar=tk.Frame(win,bg=c['sidebar'])
    bar.pack(fill='x')
    icon=tk.Canvas(bar,width=36,height=36,bg=c['sidebar'],highlightthickness=0)
    icon.pack(side='left',padx=10,pady=6)
    for stroke in art.split(';'):icon.create_line(*map(int,stroke.split()),fill=c['accent'],width=2)
    tk.Label(bar,text=name,font=('Segoe UI',13,'bold'),bg=c['sidebar'],fg=c['text']).pack(side='left')
    if game:tk.Label(bar,text=game.name,bg=c['sidebar'],fg=c['muted']).pack(side='right',padx=15)
    frame=ttk.Frame(win);frame.pack(fill='both',expand=True)
    provider=lambda:str(game/'project.godot') if game else ''
    if key=='media':
        from media_editor import MediaEditor
        ui=MediaEditor(frame,provider,lambda:bool(game))
        ui.reset_project()
        def close():
            if ui.can_leave():ui.close();win.destroy()
        win.protocol('WM_DELETE_WINDOW',close)
        win.bind('<Control-s>',lambda e:ui.save())
    elif key=='combat':
        from menu_combate import main
        ui=main(frame,provider)
        def close():
            ui['cleanup']()
            win.destroy()
        win.protocol('WM_DELETE_WINDOW',close)
    elif key=='batch':
        from optimizador import App
        ui=App(frame,embedded=True)
        if game and (game/'assets/modelos').is_dir():ui.source.set(str(game/'assets/modelos'))
        def close():
            if ui.running:messagebox.showinfo('Lote activo','Espera a que Blender termine de exportar.')
            else:win.destroy()
        win.protocol('WM_DELETE_WINDOW',close)
    else:ui=Godot(win,game,state)
    return ui
