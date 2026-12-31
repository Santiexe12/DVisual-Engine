# SPDX-License-Identifier: GPL-3.0-or-later
"""Presentation preferences and shortcuts. No project settings are changed."""
import os, tempfile, tkinter as tk
from pathlib import Path
from tkinter import messagebox
from dvisual_i18n import language

def tr2(es,en):
    return en if language()=='en' else es

def read_mode(home):
    try: value=(Path(home)/'hud_mode.txt').read_text('ascii').strip()
    except (OSError,UnicodeError): return None
    return value if value in ('amateur','pro') else None

def save_mode(home,value):
    if value not in ('amateur','pro'):raise ValueError(value)
    home=Path(home);home.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=home,delete=False) as f:
        tmp=Path(f.name)
        f.write(value.encode('ascii'))
    try:os.replace(tmp,home/'hud_mode.txt')
    finally:tmp.unlink(missing_ok=True)

def title(mode):
    return 'Amateur' if mode=='amateur' else tr2('Profesional','Professional')

def choose(root,home,callback):
    existing=getattr(root,'_mode_dialog',None)
    if existing and existing.winfo_exists():existing.lift();return
    w=tk.Toplevel(root);root._mode_dialog=w;w.withdraw();w.transient(root)
    w.title(tr2('Modo de interfaz','Interface mode'))
    bg='#101a2b';w.configure(bg=bg)
    width=min(700,root.winfo_screenwidth()-28);height=min(310,root.winfo_screenheight()-32)
    w.geometry(f'{width}x{height}+{(root.winfo_screenwidth()-width)//2}+{(root.winfo_screenheight()-height)//2}')
    qt=bool(getattr(tk,'_DV_QT',False))
    selecting=False
    def select(mode):
        nonlocal selecting
        if selecting or not w.winfo_exists():return
        selecting=True
        try:save_mode(home,mode)
        except OSError as exc:
            try:messagebox.showerror('D’Visual',str(exc),parent=w)
            finally:selecting=False
            return
        # Hide before destruction; Qt must never keep the owner blocked by
        # a native modal window. Delay the callback until the click/close
        # event has returned, especially when it opens Settings or a guide.
        if not qt:w.grab_release()
        w.withdraw()
        w.destroy()
        root._mode_dialog=None
        def complete():
            if not root.winfo_exists():return
            if qt and root.q.isVisible():
                root.q.raise_()
                root.q.activateWindow()
            callback(mode)
        if root.winfo_exists():root.after_idle(complete)
    def select_key(event,mode):
        select(mode)
        return 'break'
    def line(label,size,fg):
        tk.Label(w,text=label,bg=bg,fg=fg,font=('Segoe UI',size,'bold')).pack(pady=4)
    line('D’VISUAL ENGINE',10,'#a6bdf6')
    line(tr2('¿Cómo quieres trabajar?','How would you like to work?'),20,'#f4f7ff')
    line(tr2('Puedes cambiarlo cuando quieras desde Ajustes.','You can change this anytime in Settings.'),10,'#c3cfe3')
    cards=tk.Frame(w,bg=bg);cards.pack(fill='both',expand=True,padx=18,pady=18)
    w.choices={}
    for key,color,hover,sub,desc in [
        ('amateur','#10605e','#12766c',tr2('“Principiante”','“Beginner”'),tr2('Pasos guiados y ejemplos','Guided steps and examples')),
        ('pro','#294889','#3859a4',tr2('Acceso directo','Quick access'),tr2('Todas las herramientas','All tools'))]:
        text=title(key)+'\n'+sub+'\n\n'+desc
        b=tk.Button(cards,text=text,command=lambda k=key:select(k),font=('Segoe UI',12,'bold'),bg=color,fg='white',activebackground=hover,activeforeground='white',relief='flat',bd=0,highlightthickness=2,highlightbackground=bg,highlightcolor='white',cursor='hand2',width=1)
        b.pack(side='left',fill='both',expand=True,padx=6)
        if getattr(tk,'_DV_QT',False):b.q.setMinimumHeight(135)
        b.bind('<Return>',lambda e,k=key:select_key(e,k));w.choices[key]=b
    w.protocol('WM_DELETE_WINDOW',lambda:select(read_mode(home) or 'amateur'))
    # Like the first-run guide, this is a transient, non-blocking Qt
    # dialog. A mode is a presentation preference, not a required action.
    # Retain the conventional grab for the native Tk implementation.
    w.deiconify();w.lift()
    if not qt:w.grab_set()
    w.choices[read_mode(home) or 'amateur'].focus_set()

# Commands delegate to the editor, retaining its original checks and confirmations.
ACTIONS={
'npc':[('Importar mapa','Import map','import_dialog'),('Dibujar ruta','Draw route','@route'),('Terminar trazo','Finish path','finish'),('Crear NPC','Add NPC','@agent'),('Simular / pausa','Play / pause','toggle_play'),('Validar','Validate','validate'),('Exportar','Export','export')],
'character':[('Nuevo','New','new'),('Abrir','Open','open'),('Importar modelo','Import model','import_model'),('Generar','Generate','generate'),('Exportar','Export','export')],
'motion':[('Importar vídeos','Import videos','import_video'),('Abrir sesión','Open session','open_session'),('Procesar','Process','@process'),('Revisar','Review','@review'),('Exportar','Export','@motion_out')],
'animation':[('Nuevo','New','new_project'),('Abrir','Open','open_project'),('Importar toma','Import take','import_take'),('Reproducir','Play','toggle'),('Exportar','Export','export')],
'facial':[('Nuevo','New','@new_face'),('Abrir','Open','@open_face'),('Pista neutra','Neutral track','neutral_track'),('Reproducir','Play','toggle'),('Exportar','Export','export')],
'voice':[('Preparar motor','Set up engine','prep'),('Guardar frase','Save line','save_line'),('Generar','Generate','generate_current'),('Diálogos','Dialogue','@lines'),('Exportar','Export','export_all')],
'asset':[('Buscar carpeta','Browse folder','choose_library'),('Leer proyecto','Read project','choose_project'),('Crear catálogo','Save catalog','report'),('Copiar selección','Copy selection','copy')],
'folder_optimizer':[('Elegir y analizar','Choose and analyze','@folder'),('Analizar','Analyze','analyze'),('Vista previa','Preview','preview'),('Historial','History','show_history')],
'optimization':[('Proyecto','Project','choose_project'),('Añadir modelo','Add model','open_asset'),('Ajustar vista','Fit view','fit'),('Procesar','Process','@opt'),('Exportar','Export','export')]
}

def stage(k,a):
    if k=='npc':
        if not a.s:return 0
        if a.points:return 2
        if not a.s.doc.data['routes']:return 1
        return 4 if a.s.doc.data['agents'] else 3
    if k=='character':return 0 if not a.project else (4 if a.rev else 3)
    if k=='motion':return 3 if a.skeleton is not None else (2 if a.session else 0)
    if k=='animation':return 0 if not a.state else (3 if a.state.scene.pose is not None else 2)
    if k=='facial':return 0 if not a.session.project else (3 if a.snap and a.snap.duration else 2)
    if k=='voice':return 2 if a.text.get('1.0','end-1c').strip() else (3 if a.project.lines else 0)
    if k=='asset':return 2 if a.items else 0
    if k=='folder_optimizer':return 2 if a.analysis else (1 if a.snapshot else 0)
    return 0 if not a.s else (3 if a.plan else 1)

def busy(k,a):
    if k=='npc':return a.worker.busy
    if k=='animation':return a.runner.active
    if k in ('facial','optimization'):return a.jobs.busy
    if k=='folder_optimizer':return bool(a.job or not a.svc)
    return bool(getattr(a,'busy',False))

def dispatch(k,a,cmd):
    if busy(k,a):raise ValueError(tr2('Espera a que termine la operación actual.','Wait for the current operation to finish.'))
    if k=='npc' and cmd!='import_dialog' and not a.s:raise ValueError(tr2('Importa un mapa o abre un proyecto primero.','Import a map or open a project first.'))
    if cmd in ('@route','@agent'):
        if a.points:raise ValueError(tr2('Termina el trazo actual.','Finish the current path.'))
        if cmd=='@agent' and not a.s.doc.data['routes']:raise ValueError(tr2('Dibuja una ruta primero.','Draw a route first.'))
        a.tab.set('NPC' if cmd=='@agent' else 'Rutas')
        if cmd=='@agent' and len(a.s.doc.data['routes'])==1:
            from npc_drawer.behavior.models import agent
            route=a.s.doc.data['routes'][0];pt=route['nodes'][0]
            names={v['name'] for v in a.s.doc.data['agents']}
            n=1
            while f'NPC {n}' in names:n+=1
            record=agent(f'NPC {n}',a.s.ensure_profile(),pt['surface_id'],pt['position'],route_ids=[route['id']])
            a.selected={a.s.add('agents',record)};a.changed();return
        a.filter_now();return a.new_entity()
    if cmd=='@folder':
        from tkinter import filedialog
        path=filedialog.askdirectory(parent=a.root,mustexist=True)
        if path:
            a.root_var.set(path);a._analyze_after_scan=path;a.scan()
        return
    if cmd=='@review':
        a.tabs.select(a.review)
        if a.skeleton is None and a.session:a.load_skeleton()
        elif a.skeleton is not None:a.toggle()
        return
    if cmd=='@lines':return a.tabs.select(1)
    if cmd in ('@new_face','@open_face'):return a.open(cmd=='@new_face')
    if cmd in ('@process','@motion_out'):return a.pipeline(cmd=='@motion_out')
    if cmd=='@opt':return a.run('process')
    return getattr(a,cmd)()

def example(key,a,home):
    import shutil
    src=Path(__file__).parent/'pulso'
    if busy(key,a):raise ValueError(tr2('Hay una operación en curso.','An operation is running.'))
    if (stage(key,a)!=0 or getattr(a,'dirty',False) or getattr(a,'editor_dirty',False)
        or getattr(a,'recording',False) or os.getenv('DV_MANAGED_NATIVE') or os.getenv('DV_NATIVE_PROJECT')
        or (key=='folder_optimizer' and a.root_var.get())
        or (key=='asset' and (a.library.get() or a.slots))):
        raise ValueError(tr2('Conservamos tu trabajo. Abre el ejemplo en una sesión vacía.','Your work is safe. Open this example in an empty session.'))
    base=home/'Ejemplos';base.mkdir(parents=True,exist_ok=True)
    p=Path(tempfile.mkdtemp(prefix='Pulso-',dir=base))
    def copy(name):
        return shutil.copytree(src/'Ejemplos'/name,p/name)
    if key=='npc':
        from npc_drawer.ui.session import Session
        from npc_drawer.core.storage import Project
        def loaded(s):
            route=s.doc.data['routes'][0]
            a.sid=route['nodes'][0]['surface_id'];a.set_session(s)
            a.active_route=route['id'];a.selected={a.active_route};a.inspect();a.fit()
            a.toggle_play()
        a.task('Pulso',lambda j:Session(Project(copy('Pulso.dvworld'))),loaded)
    elif key=='motion':
        from mocap_core.animation.data import load_npz
        import numpy as np
        data=load_npz(src/'Ejemplos/Pulso.npz')
        data['times_ns']=np.rint(data['times_s']*1e9).astype('int64')
        a.skeleton=data;a.tabs.select(a.review);a.slider.configure(to=len(data['times_ns'])-1);a.frame.set(0)
        a.quality_label.configure(text=tr2('Ejemplo sintético · 30 fps','Synthetic sample · 30 fps'));a.draw();a.toggle()
    elif key=='animation':a.open_project(str(copy('Animacion')))
    elif key=='facial':
        path=copy('Rostro');a.run('Pulso',lambda j:a.session.open(path))
    elif key=='voice':
        from voice_core.project import Project
        new=Project.open(copy('Voces'));a.project.close();a.project=new;a.current=None;a.voice_id.set(new.voices[0]['id']);a.refresh();a.tabs.select(1)
    elif key=='asset':a.start(str(shutil.copytree(src/'Proyecto/assets',p/'Assets')))
    elif key=='folder_optimizer':
        path=str(shutil.copytree(src/'Proyecto',p/'Proyecto'))
        a.root_var.set(path);a._analyze_after_scan=path;a.scan()
    elif key=='optimization':
        path=shutil.copy2(src/'Pulso_NPC.glb',p)
        a.open_project(p/'Pulso');uid=a.s.add(str(path))['id']
        a.refresh_assets();a.assets.selection_set(uid);a.assets.focus(uid);a.selection();a.run('inspect')
    elif key=='character':
        path=shutil.copytree(src/'Nova',p/'Nova');a._pulso_preview=(str(path),src/'Nova.png');a.set_project(str(path))

TIPS={
'npc':('Marca dos o más puntos sobre el suelo.','Mark at least two points on the floor.'),
'asset':('Elige una carpeta con modelos o imágenes.','Choose a folder with models or images.'),
'character':('Crea un personaje o abre uno existente.','Create a character or open an existing one.'),
'motion':('Usa un vídeo o prueba el movimiento de ejemplo.','Use video or try the sample motion.'),
'facial':('Crea un proyecto para editar expresiones.','Create a project to edit expressions.'),
'animation':('Abre un proyecto o prueba un clip.','Open a project or try a clip.'),
'voice':('Elige una voz y escribe una frase.','Pick a voice and type a line.'),
'optimization':('Elige la carpeta del proyecto.','Choose your project folder.'),
'folder_optimizer':('El análisis conserva los originales.','Analysis keeps your files intact.')}
class Shelf:
    def __init__(self,look,root,host,editor):
        self.look=look;self.root=root;self.editor=editor;self.key=look.key
        self.mode=read_mode(look.home) or 'amateur';self.expanded=False;self.last=None;self.trays=[]
        from .hud import command_strip
        self.bar=command_strip(host,look.c,height=38,padx=6)
        root._dv_shelf=self
        root.after_idle(self.tick)
    def switch(self,mode):
        self.mode=mode;self.expanded=False;self.last=None;self.draw()
    def run(self,cmd):
        try:
            if cmd=='sample':example(self.key,self.editor,self.look.home)
            else:dispatch(self.key,self.editor,cmd)
        except Exception as exc:messagebox.showerror('D’Visual',str(exc),parent=self.root)
        self.draw()
    def toggle(self):
        self.expanded=not self.expanded;self.draw()
    def button(self,txt,fn,primary=False,side='left'):
        c=self.look.c
        from .hud import button_colors
        colors=button_colors(c,c['button'] if primary else c['panel_hover'],c['on_button'] if primary else c['text'])
        b=tk.Button(self.bar,text=txt,command=fn,font=self.look.font(9,'bold'),bg=colors['bg'],fg=colors['fg'],activebackground=colors['hover'],activeforeground=colors['hover_fg'],highlightcolor=colors['focus'],highlightthickness=1,relief='flat',bd=0,padx=8,pady=5,cursor='hand2')
        b.pack(side=side,padx=3,pady=3)
    def tick(self):
        if not self.bar.winfo_exists():return
        mode=read_mode(self.look.home) or self.mode
        if mode!=self.mode:self.switch(mode)
        else:self.draw()
        self.bar.after(700,self.tick)
    def draw(self):
        if not self.bar.winfo_exists():return
        k=self.key;a=self.editor;pro=self.mode=='pro';i=stage(k,a)
        compact=self.root.winfo_width()<1040 or self.look.layout['font_scale']>115
        state=(i,self.mode,self.expanded,compact,len(self.trays))
        if state==self.last:return
        self.last=state
        for b in self.bar.winfo_children():b.destroy()
        for outer in self.trays:
            if pro or self.expanded:outer.pack(fill='x',pady=(2,3))
            else:outer.pack_forget()
        self.button(title(self.mode)+' ▾',lambda:choose(self.root,self.look.home,self.switch),side='right')
        if not pro:self.button(tr2('Menos','Less') if self.expanded else tr2('Más opciones','More tools'),self.toggle,side='right')
        entries=ACTIONS[k]
        pair={'npc':(0,3,2,1,5),'motion':(1,0,3,4),'character':(1,0,1,4,1),'animation':(1,0,1,4),'facial':(1,0,1,4),'voice':(1,0,1,4),'asset':(1,0,3),'folder_optimizer':(1,0,3),'optimization':(1,0,1,4)}
        order=list(dict.fromkeys([i,pair[k][i]]))
        if pro:order=list(range(len(entries)))
        for n in order if pro else order[:(1 if compact else 2)]:
            es,en,cmd=entries[n]
            self.button(tr2(es,en),lambda action=cmd:self.run(action),n==i)
        if i==0:self.button(tr2('Probar ejemplo','Try sample'),lambda:self.run('sample'))
        if not pro and not compact:
            hint=tr2(*TIPS[k]) if i==0 and k!='npc' or k=='npc' and i in (1,2) else tr2('Siguiente paso · ','Next step · ')+tr2(*entries[i][:2])
            if i and not (k=='npc' and i in (1,2)):
                hint=tr2(*{
                 'npc':('Elige una ruta para tu personaje.' if i==3 else 'Observa la ruta o revisa los avisos.','Choose a path for your character.' if i==3 else 'Watch movement or review warnings.'),
                 'asset':('Selecciona los archivos que quieras usar.','Select the files to use.'),
                 'voice':('Revisa las frases antes de exportar.','Review lines before exporting.'),
                 'folder_optimizer':('Revisa el plan antes de aplicar cambios.','Review the plan before making changes.'),
                 'optimization':('Revisa el perfil y el destino.','Check the profile and destination.'),
                 'motion':('Comprueba la toma en la vista 3D.','Review the take in the 3D view.'),
                 'facial':('Ajusta la expresión en la línea de tiempo.','Edit expression keys on the timeline.'),
                 'character':('Revisa las piezas y materiales.','Review parts and materials.'),
                 'animation':('Comprueba el movimiento del personaje.','Review the character motion.')}[k])
            tk.Label(self.bar,text=hint,font=self.look.font(9),bg=self.look.c['sidebar'],fg=self.look.c['muted']).pack(side='left',padx=6)
        self.bar._dv_refresh_commands()
