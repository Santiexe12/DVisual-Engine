"""Proceso aislado de EDIE. No hereda la sustitución Tk/Qt del workspace."""
import sys,os,json,subprocess,traceback,tempfile,shutil,importlib
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from bundled_runtime import active as bundled
sys.path[:0]=[str(BASE/'tools'),str(BASE)]
from catalog import TOOLS
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)

def interpreter(folder):
    return folder/('Scripts/python.exe' if os.name=='nt' else 'bin/python')

def run(cmd,**kw):
    return subprocess.run(list(map(str,cmd)),creationflags=FLAGS,**kw)

def execute(key,result,game,args):
    state=result.parent
    env=state/'python'
    if key=='prepare':
        if bundled():
            import numpy, PIL, pygame
            from PIL import ImageTk
            return 'NumPy, Pillow y pygame incluidos y comprobados.'
        run([sys.executable,'-I','-m','venv',env],check=True,timeout=180)
        run([interpreter(env),'-I','-m','pip','install','--only-binary=:all:','numpy>=1.26,<3','Pillow>=10,<14','pygame-ce>=2.5.3,<3'],check=True,timeout=480)
        return 'Entorno de EDIE preparado.'
    if key not in TOOLS:raise ValueError('Herramienta desconocida')
    needs=key.startswith('generar_') or key in ('godot','media','hud_editor','round_editor','Crear_personaje','Crear_traje','biblioteca_assets','gestor_audio')
    if not bundled() and key in ('godot','media') and '--child' not in sys.argv and interpreter(env).is_file() and interpreter(env).absolute()!=Path(sys.executable).absolute():
        child=run([interpreter(env),'-I','-B',__file__,*sys.argv[1:],'--child'])
        if result.is_file():sys.exit(child.returncode)
    if needs:
        try:
            import PIL,numpy
            from PIL import ImageTk
        except ImportError:
            if bundled():raise RuntimeError('Componentes incluidos dañados. Usa Diagnóstico y reparación.')
            if '--child' not in sys.argv:
                for folder in [env]+[state.parent/'envs'/x for x in ('npc','character','light','tracking')]:
                    py=interpreter(folder)
                    if py.is_file() and run([py,'-I','-c','import tkinter,numpy;from PIL import ImageTk'],timeout=25).returncode==0:
                        child=run([py,'-I','-B',__file__,*sys.argv[1:],'--child'])
                        if result.is_file():sys.exit(child.returncode)
            raise RuntimeError('Faltan NumPy o Pillow. Pulsa Preparar dependencias en el Taller.')
    root=Path(game).resolve()
    if not key.startswith('generar_') and key not in ('inspect_fbx','combat','batch') and (not game or not (root/'project.godot').is_file()):
        raise ValueError('Falta project.godot.')
    os.environ.update(EDIE_STATE=str(state),EDIE_GAME=str(root))
    if key=='inspect_fbx':
        import lector_fbx
        f=Path(args[0])
        data=lector_fbx.analyze(f.read_bytes())
        if not data:raise ValueError('No se pudo leer la estructura del FBX binario.')
        yn=lambda value:'Sí' if value else 'No'
        return f"{f.name}\nDuración · {data['duration']} s\nNodos de modelo · {data['bones']}\nMalla · {yn(data['has_mesh'])}\nMixamo · {yn(data['mixamo'])}\nDesplazamiento estimado · {data['travel']} m"
    if key.startswith('generar_'):
        if key=='generar_voces':
            if not shutil.which('ffmpeg'):raise ValueError('Instala FFmpeg y agrégalo a PATH para codificar voces OGG.')
            os.environ['EDIE_LINES']=args[0]
        with tempfile.TemporaryDirectory(dir=args[-1],prefix='.edie-') as tmp:
            os.environ['EDIE_OUTPUT']=tmp
            module=importlib.import_module(key)
            if key=='generar_extras':
                module.make_heartbeat();module.make_multis();module.make_achievement();module.make_animals()
            else:module.main()
            files=[f for f in Path(tmp).rglob('*') if f.is_file()]
            if not files or any(not f.stat().st_size for f in files):raise ValueError('Salida vacía')
            dest=Path(tmp).with_name(key.removeprefix('generar_')+'-'+Path(tmp).name[6:])
            if dest.exists():raise FileExistsError(dest)
            Path(tmp).rename(dest)
        return f'{len(files)} archivos exportados en\n{dest}'
    if key in ('hud_install','install_test_rooms'):
        from transaction import install
        return install(root,key)
    integrated=key in ('combat','media','godot','batch')
    if integrated:
        sys.path.insert(0,str(BASE.parent))
        try:
            from qtui import activate
            activate()
        except (ImportError,OSError,RuntimeError):
            pass
    from dvisual_i18n import install_ui
    install_ui()
    import tkinter as tk
    from tkinter import ttk,messagebox
    def theme(window):
        window.configure(bg='#20242b')
        window.option_add('*Text.background','#181d23')
        window.option_add('*Text.foreground','#ecf1fa')
        window.option_add('*Text.insertBackground','#ecf1fa')
        style=ttk.Style(window)
        style.theme_use('clam')
        style.configure('.',background='#20242b',foreground='#edf2fa',fieldbackground='#303844',font=('Segoe UI',10))
        style.configure('TButton',background='#364962',padding=(8,5))
        style.configure('Treeview',foreground='#edf2fa',background='#252b34',fieldbackground='#252b34',rowheight=25)
        for name in ('TButton','TCheckbutton','TRadiobutton','TCombobox','TSpinbox','TEntry','Toolbutton','Treeview.Heading'):
            style.map(name,background=[('active','#466181'),('selected','#405675')],fieldbackground=[('readonly','#303844')],foreground=[('disabled','#98a6b8'),('active','#ffffff')])
        window.option_add('*TCombobox*Listbox.background','#303844')
        window.option_add('*TCombobox*Listbox.foreground','#ffffff')
        icon=tk.PhotoImage(master=window,width=34,height=34)
        icon.put('#20242b',to=(0,0,34,34))
        for stroke in TOOLS[key][2].split(';'):
            coords=list(map(int,stroke.split()))
            for i in range(0,len(coords)-2,2):
                x,y,a,b=coords[i:i+4]
                steps=max(1,abs(a-x),abs(b-y))
                for n in range(steps+1):
                    u,v=round(x+(a-x)*n/steps),round(y+(b-y)*n/steps)
                    icon.put('#91c5ff',to=(u,v,u+2,v+2))
        window.iconphoto(True,icon)
        window._edie_icon=icon
    class Window(tk.Tk):
        def __init__(self,*a,**kw):
            super().__init__(*a,**kw)
            theme(self)
        def report_callback_exception(self,cls,value,tb):
            traceback.print_exception(cls,value,tb)
            messagebox.showerror('EDIE',str(value),parent=self)
    if not getattr(tk,'_DV_QT',False):
        tk.Tk=Window
    if integrated:
        from studio_ui import open_editor
        win=tk.Tk()
        open_editor(win,key,root if game and (root/'project.godot').is_file() else None,state)
        win.mainloop()
        return ""
    if key=='duplicates':
        win=Window();win.withdraw()
        return quarantine(root,lambda detail:messagebox.askyesno('Apartar duplicados',detail,parent=win))
    if key=='round_editor':
        from round_editor import RoundEditor
        win=Window();win.withdraw()
        editor=RoundEditor(win,root)
        win.wait_window(editor)
        win.destroy()
    elif key=='hud_editor':
        import hud_editor
        hud_editor.main(str(root))
    else:
        importlib.import_module(key).main()
    return ''

def quarantine(game,confirm):
    from Borrar_trajes_duplicados import analizar
    extra,orphans,keep=analizar(str(game))
    paths=[]
    labels=[]
    for t,reason in extra:
        labels.append(Path(t['ruta']).name+' · '+reason)
        paths.extend(Path(x) for x in (t['ruta'],t['ruta']+'.import',t['ruta']+'.uid',t['tex_dir']) if Path(x).exists())
    paths.extend(map(Path,orphans))
    labels.extend(Path(x).name+' · sin traje' for x in orphans)
    if not paths:return 'No se encontraron duplicados.'
    for p in paths:
        if p.is_symlink() or not p.resolve().is_relative_to(game.resolve()):raise ValueError('Ruta no segura '+str(p))
    if not confirm('Se moverán a una carpeta de recuperación.\n\n'+'\n'.join(labels)+'\n\n¿Continuar?'):return ''
    dest=Path(tempfile.mkdtemp(dir=game,prefix='.edie-trajes-'))
    (dest/'.gdignore').touch()
    moved=[]
    try:
        for p in paths:
            p.rename(dest/p.name)
            moved.append(p)
    except Exception:
        for p in reversed(moved):(dest/p.name).rename(p)
        raise
    return f'Recuperación · {dest}\nPara restaurar, devuelve el contenido a assets/modelos/ropa.'

if __name__=='__main__':
    key,path,game,*args=sys.argv[1:]
    result=Path(path)
    if args[-1:]==['--child']:args.pop()
    try:
        msg=execute(key,result,game,args)
        outcome=[True,msg]
    except (Exception,SystemExit) as exc:
        if isinstance(exc,SystemExit) and result.exists():raise
        traceback.print_exc()
        outcome=[False,str(exc)+'\nRegistro · '+str(result.parent/'edie.log')]
    result.write_text(json.dumps(outcome),encoding='utf8')
    sys.exit(0 if outcome[0] else 1)
