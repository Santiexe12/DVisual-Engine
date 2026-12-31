"""Desktop adapter shared by Windows and Linux; packaged runtimes are immutable."""
from __future__ import annotations
import hashlib,json,os,subprocess,sys,threading,queue,traceback,datetime,time
from pathlib import Path
import bundled_runtime as bundle
if __name__=="__main__" and os.name=="nt":
    from desktop.win_identity import safe_process_identity
    safe_process_identity()
# Presentation runtime is selected before importing any UI. Keep recovery mode.
QT_ACTIVE=False
QT_ERROR=""
if __name__=="__main__" and os.environ.get("DV_UI_ENGINE","auto").lower() not in ("tk","classic"):
    try:
        from qtui import activate
        QT_ACTIVE=activate()
    except (ImportError,OSError,RuntimeError) as e:
        QT_ERROR=str(e)
import tkinter as tk
from tkinter import messagebox,ttk
import launcher
if __name__=="__main__":
    from dvisual_i18n import install_ui
    install_ui()
ROOT=Path(__file__).resolve().parent
if __name__=="__main__":os.environ["DV_GUIDED_UI"]="1"
LOCAL=Path(os.environ.get("LOCALAPPDATA",Path.home()))
HOME=LOCAL/"DVisualDesktop"
HOME.mkdir(parents=True,exist_ok=True)
LOG=HOME/"logs";LOG.mkdir(exist_ok=True)
FLAGS=getattr(subprocess,"CREATE_NO_WINDOW",0)
# GUI entry may run via pythonw; use its console sibling for private workers and probes.
PYTHON=Path(sys.executable)
if os.name=="nt" and PYTHON.name.lower()=="pythonw.exe" and PYTHON.with_name("python.exe").is_file():PYTHON=PYTHON.with_name("python.exe")
PYTHON=str(bundle.python() if bundle.active() else PYTHON)
with (LOG/"ui-engine.log").open("a",encoding="utf-8") as _log:
    _log.write(datetime.datetime.now().isoformat(timespec="seconds")+" Qt="+str(QT_ACTIVE)+" "+QT_ERROR+"\n")
def ui_args(py,args,classic=False):
    return [str(py),str(ROOT/"qtui/run_studio.py"),*args] if QT_ACTIVE and not classic else [str(py),*args]
SPECS={
"voice":(".",None,"import voice_core.ui","stdlib"),
"npc":("npc_drawer",None,"import numpy,PIL;assert numpy.__version__.split('.')[0]=='2' and (10,4)<=tuple(map(int,PIL.__version__.split('.')[:2]))<(14,0);import npc_drawer.ui.app","npc"),
"folder_optimizer":(".",None,"import folder_optimizer.ui.app","stdlib"),
"asset":(".",None,"import asset_core.app","stdlib"),
"character":("character_core","requirements.lock","import numpy,jsonschema;from character_core.api import CharacterCore;from character_core.live.viewport import Viewport", "character"),
"motion":("multicam_mocap_core","requirements-tracking.lock","import numpy,jsonschema,cv2,mediapipe,cv2_enumerate_cameras;from mocap_core.api import MocapCore","tracking"),
"animation":("multicam_mocap_core","requirements-animation.lock","import numpy,jsonschema;from mocap_core.animation.editor.ui import Editor","light"),
"facial":("multicam_mocap_core","requirements-animation.lock","import numpy,jsonschema;import mocap_core.facial.editor.ui","light"),
"optimization":("optimization_core",None,"import numpy,jsonschema;import optimization_core.editor.app","light"),
}
def env_for(folder):
    base=bundle.env() if bundle.active() and sys.platform.startswith("linux") else dict(os.environ)
    # Offscreen is a developer/test override, not a mode selected for the desktop.
    if sys.platform.startswith("linux") and "QT_QPA_PLATFORM" in os.environ:base["QT_QPA_PLATFORM"]=os.environ["QT_QPA_PLATFORM"]
    from dvisual_i18n import language
    return dict(base,DV_LANGUAGE=language(),PYTHONPATH=os.pathsep.join(dict.fromkeys((str(ROOT),str(ROOT if folder=="." else ROOT/folder/"src")))),PYTHONNOUSERSITE="1",PYTHONDONTWRITEBYTECODE="1",PYTHONUTF8="1")
def interpreter(path):
    return path/"Scripts"/"python.exe" if os.name=="nt" else path/"bin"/"python"
def candidates(name):
    if bundle.active():return [bundle.python()]
    folder,lock,probe,group=SPECS[name]
    if name=="voice":return [Path(PYTHON)]
    prev=[LOCAL/"DVisualStudio"/"character-venv",LOCAL/"mocap-core"/"venv"]
    if name!="character":prev.reverse()
    if name=="npc":
        explicit=[Path(os.environ["DV_NPC_PYTHON"])] if os.environ.get("DV_NPC_PYTHON") else []
        private=[HOME/"envs"/x for x in ("npc","character","tracking","light")]
        return list(dict.fromkeys([*explicit,*[interpreter(x) for x in private+prev],Path(PYTHON)]))
    private=[HOME/"envs"/group]
    repaired=HOME/"envs"/(group+"-repair-current.json")
    if repaired.is_file():
        try:
            candidate=json.loads(repaired.read_text(encoding="utf8"))["candidate"]
            if isinstance(candidate,str) and candidate.startswith(group+"-repair-") and Path(candidate).name==candidate:private.insert(0,HOME/"envs"/candidate)
        except (OSError,ValueError,KeyError):pass
    if name=="facial":private.insert(0,HOME/"envs"/"tracking")
    return list(dict.fromkeys([*[interpreter(x) for x in private],*[interpreter(x) for x in prev],Path(PYTHON)]))
def npc_log(message):
    # Capture diagnostic details even if no editor process could start.
    with (LOG/"npc-startup.log").open("a",encoding="utf-8",errors="replace") as f:
        f.write(datetime.datetime.now().isoformat(timespec="seconds")+" "+str(message)+"\n")
def probe_process(args,cancel=None,timeout=45,**kwargs):
    if cancel is None:
        return subprocess.run(args,timeout=timeout,**kwargs)
    if cancel.is_set():raise InterruptedError("Comprobación cancelada")
    deadline=time.monotonic()+timeout
    with subprocess.Popen(args,**kwargs) as proc:
        try:
            while True:
                if cancel.is_set():raise InterruptedError("Comprobación cancelada")
                remaining=deadline-time.monotonic()
                if remaining<=0:raise subprocess.TimeoutExpired(args,timeout)
                try:
                    out,err=proc.communicate(timeout=min(.25,remaining))
                    return subprocess.CompletedProcess(args,proc.returncode,out,err)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

def check(name,exe,cancel=None,timeout=45):
    if not exe.is_file():
        if name=="npc":npc_log("No encontrado: "+str(exe))
        return False
    folder,_,probe,_=SPECS[name]
    try:
        version="sys.version_info >= (3,11)" if name=="npc" else "sys.version_info[:2]==(3,11)"
        args=[str(exe),"-c","import sys,struct,tkinter;assert "+version+" and struct.calcsize('P')==8;"+probe]
        if name=="npc":
            npc_log("Comprobando: "+str(exe))
            result=probe_process(args,cancel,timeout,cwd=ROOT/folder,env=env_for(folder),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=FLAGS)
            npc_log("Resultado "+str(result.returncode)+": "+(result.stdout or b"").decode("utf-8",errors="replace"))
        else:
            result=probe_process(args,cancel,timeout,cwd=ROOT/folder,env=env_for(folder),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=FLAGS)
        return result.returncode==0
    except InterruptedError:raise
    except (OSError,subprocess.TimeoutExpired) as e:
        if name=="npc":npc_log(str(e))
        return False
def ready(name,cancel=None):
    if cancel is None:
        return next((p for p in candidates(name) if check(name,p)),None)
    deadline=time.monotonic()+90
    for p in candidates(name):
        if cancel.is_set():raise InterruptedError("Comprobación cancelada")
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError("La comprobación del entorno agotó el tiempo disponible.")
        if check(name,p,cancel,min(45,remaining)):return p
    return None
def lock_for(name):
    folder,lock,_,_=SPECS[name]
    return ROOT/folder/lock if lock else ROOT/"multicam_mocap_core"/"requirements-animation.lock"
def prepare(name,offline=False,repair=False):
    if bundle.active():
        if check(name,bundle.python()):return bundle.python()
        raise RuntimeError("No se pudo cargar un componente incluido. Abre Diagnóstico y reparación para restaurar esta instalación.")
    if name=="npc":
        py=ready(name)
        if py:return py
        raise RuntimeError("NPC Drawer necesita Python >=3.11 x64 con Tk, NumPy 2.x y Pillow 10.4–13.x. Consulta npc_drawer/README.md. No descarga dependencias.")
    if name in ("asset","folder_optimizer","voice"):
        if check(name,Path(PYTHON)):return Path(PYTHON)
        raise RuntimeError("Este módulo requiere Python 3.11 x64 con Tk. No necesita paquetes adicionales.")
    group=SPECS[name][3];base=HOME/"envs"/group
    if repair:
        import uuid
        base=base.with_name(group+"-repair-"+uuid.uuid4().hex)
    base.parent.mkdir(exist_ok=True)
    py=interpreter(base)
    log=LOG/(group+".log")
    with log.open("a",encoding="utf-8") as f:
        def run(args):
            subprocess.run([str(a) for a in args],stdout=f,stderr=subprocess.STDOUT,check=True,creationflags=FLAGS,timeout=300,env={k:v for k,v in os.environ.items() if k not in ("PYTHONPATH","PYTHONHOME")})
        if not py.is_file():
            run([PYTHON,"-m","venv",base])
        args=[py,"-m","pip","--isolated","install","--require-hashes","--only-binary=:all:","--disable-pip-version-check","-r",lock_for(name)]
        if repair:args.extend(["--force-reinstall"])
        if offline:args.extend(["--no-index","--find-links",ROOT/"wheelhouse"])
        else:args.extend(["--index-url","https://pypi.org/simple"])
        run(args)
    if not check(name,py):raise RuntimeError("Dependencias incompletas. Consulta "+str(log))
    if repair:
        from workspace.project_hub.storage import atomic
        atomic(HOME/"envs"/(group+"-repair-current.json"),{"candidate":base.name})
    return py
def verify_files():
    m=json.loads((ROOT/"SUITE_MANIFEST.json").read_text(encoding="utf-8"))
    bad=[n for n,h in m.items() if not (ROOT/n).is_file() or hashlib.sha256((ROOT/n).read_bytes()).hexdigest()!=h]
    if bundle.active():bad.extend(bundle.verify())
    return bad
def run_editor(args,cwd,env,stdout,stderr,creationflags):
    from workspace.project_hub.ledger import NativeSession
    from workspace.project_hub.registry import active_project
    from workspace.project_hub.storage import resolve
    session=None;native=env.get("DV_NATIVE_PROJECT");studio=env.get("DV_STUDIO_ID")
    if native and studio:
        try:
            r=active_project()
            if r and any(n["studio_id"]==studio and n["mode"]=="managed" and str(resolve(r.root,n["location"]))==native for n in r.open_project()["native_projects"]):
                session=NativeSession(r,studio,native)
                env=dict(env,DV_MANAGED_NATIVE=native)
        except (ValueError,OSError) as e:
            stdout.write("Checkpoint no iniciado: "+str(e)+"\n");stdout.flush()
    if session is None:return subprocess.run(args,cwd=cwd,env=env,stdout=stdout,stderr=stderr,creationflags=creationflags)
    proc=None
    try:
        proc=subprocess.Popen(args,cwd=cwd,env=env,stdout=stdout,stderr=stderr,creationflags=creationflags)
        session.attach_child(proc.pid)
        while proc.poll() is None:
            try:proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                try:session.checkpoint()
                except (ValueError,OSError) as e:stdout.write("Checkpoint no confirmado: "+str(e)+"\n");stdout.flush()
        return subprocess.CompletedProcess(args,proc.returncode)
    finally:
        try:session.close(normal=proc is not None and proc.returncode==0)
        except (ValueError,OSError) as e:stdout.write("Sesión no confirmada: "+str(e)+"\n");stdout.flush()

def module_worker(name,repair=False):
    os.environ["DV_STUDIO_ID"]=name
    if name=="voice":
        # The UI uses desktop Python; runtime preparation is exclusively inside Voice.
        args=("-m","voice_core")
        with (LOG/"voice-editor.log").open("a",encoding="utf-8") as f:
            rc=run_editor(ui_args(PYTHON,args),cwd=ROOT,env=env_for("."),stdout=f,stderr=subprocess.STDOUT,creationflags=FLAGS).returncode
        if rc:
            w=tk.Tk();w.withdraw()
            if QT_ACTIVE and messagebox.askyesno("Voice Studio","Error en Qt. ¿Abrir en modo clásico?\n"+str(LOG/"voice-editor.log"),parent=w):
                with (LOG/"voice-editor.log").open("a",encoding="utf-8") as f:
                    run_editor([PYTHON,*args],cwd=ROOT,env=dict(env_for("."),DV_UI_ENGINE="classic"),stdout=f,stderr=subprocess.STDOUT,creationflags=FLAGS)
            elif not QT_ACTIVE:messagebox.showerror("Voice Studio","Consulta "+str(LOG/"voice-editor.log"),parent=w)
            w.destroy()
        return
    if name=="folder_optimizer":
        # FO uses the interpreter already selected by Desktop; never pip/venv/network.
        if repair:
            w=tk.Tk();w.withdraw();messagebox.showinfo("Folder Optimizer","No necesita dependencias adicionales. Usa Diagnóstico y reparación si no se abre.",parent=w);w.destroy();return
        with (LOG/"folder_optimizer-editor.log").open("a",encoding="utf-8") as f:
            rc=run_editor(ui_args(PYTHON,("-m","folder_optimizer.ui")),cwd=ROOT,env=env_for("."),stdout=f,stderr=subprocess.STDOUT,creationflags=FLAGS).returncode
        if rc:
            w=tk.Tk();w.withdraw()
            if QT_ACTIVE and messagebox.askyesno("Folder Optimizer","Error en Qt. ¿Abrir en modo clásico?\n"+str(LOG/"folder_optimizer-editor.log"),parent=w):
                with (LOG/"folder_optimizer-editor.log").open("a",encoding="utf-8") as f:subprocess.run([PYTHON,"-m","folder_optimizer.ui"],cwd=ROOT,env=dict(env_for("."),DV_UI_ENGINE="classic"),stdout=f,stderr=subprocess.STDOUT,creationflags=FLAGS)
            elif not QT_ACTIVE:messagebox.showerror("Folder Optimizer","Consulta el registro: "+str(LOG/"folder_optimizer-editor.log"),parent=w)
            w.destroy()
        return
    if name=="npc":npc_log("=== Inicio Alpha 0.12 / "+str(ROOT)+" ===")
    w=tk.Tk();w.title("D’Visual — "+launcher.MODULES[name][1]);w.geometry("520x195")
    if name=="npc":
        def callback_error(typ,value,tb):
            npc_log("".join(traceback.format_exception(typ,value,tb)))
            try:messagebox.showerror("NPC Drawer","Error de arranque. Consulta "+str(LOG/"npc-startup.log"),parent=w if w.winfo_exists() else None)
            except tk.TclError:
                if os.name=="nt":
                    import ctypes
                    ctypes.windll.user32.MessageBoxW(None,"Error. Consulta "+str(LOG/"npc-startup.log"),"NPC Drawer",0x10)
        w.report_callback_exception=callback_error
    label=ttk.Label(w,text="Comprobando entorno local…",wraplength=480);label.pack(padx=20,pady=22)
    bar=ttk.Progressbar(w,mode="indeterminate");bar.pack(fill="x",padx=20);bar.start()
    q=queue.Queue();cancel=threading.Event();phase="probe"
    def request_close():
        if phase=="probe":
            cancel.set()
            label.config(text="Cancelando la comprobación…")
            cancel_button.config(state="disabled")
        else:
            messagebox.showinfo("Preparación","Espera a que termine la operación.",parent=w)
    cancel_button=ttk.Button(w,text="Cancelar",command=request_close)
    cancel_button.pack(pady=10)
    w.protocol("WM_DELETE_WINDOW",request_close)
    def task():
        try:q.put(("ready",None if repair and name!="npc" else ready(name,cancel)))
        except Exception as e:q.put(("error",str(e)))
    def install(offline):
        try:q.put(("launch",prepare(name,offline,repair)))
        except Exception as e:q.put(("error",str(e)+"\n"+str(LOG)))
    def perform_handoff(value):
        folder,_,_,_,args=launcher.MODULES[name]
        token=os.environ.get("DV_HANDOFF_ID")
        if token:
            with (LOG/(name+"-handoff.log")).open("a",encoding="utf-8") as f:
                code=subprocess.run([str(value),"-m","workspace.project_hub.handoffs",token,name],cwd=ROOT/folder,env=env_for(folder),stdout=f,stderr=subprocess.STDOUT,creationflags=FLAGS).returncode
            from workspace.project_hub.registry import active_project
            from workspace.project_hub.handoffs import Handoffs
            from workspace.project_hub.storage import resolve
            reg=active_project();receipt=Handoffs(reg).get(token)
            if code or receipt["state"]!="completed":
                raise RuntimeError(str(receipt["error"] or receipt["state"]))
            if receipt["target"]:os.environ["DV_NATIVE_PROJECT"]=str(resolve(reg.root,receipt["target"]["location"]))
            elif name=="asset":
                resource,paths=reg.resolve_resource(receipt["resource"]["resource_id"],receipt["resource"]["revision"],verify=False)
                os.environ["DV_HANDOFF_ASSET"]=str(next(p for m,p in zip(resource["file_set"],paths) if m["role"]=="primary"))
    def poll():
        nonlocal phase
        try:kind,value=q.get_nowait()
        except queue.Empty:w.after(100,poll);return
        if cancel.is_set():w.destroy();return
        if kind=="ready" and value is None:
            if bundle.active():
                messagebox.showerror("Componentes", "No se pudo cargar el estudio desde el entorno incluido. Consulta los registros y usa Diagnóstico y reparación.",parent=w)
                w.destroy();return
            if name=="npc":
                messagebox.showerror("NPC Drawer","No se encontró Python con NumPy 2.x y Pillow 10.4–13.x. Consulta el registro: "+str(LOG/"npc-startup.log")+"\nNo se descargará nada.",parent=w);w.destroy();return
            offline=(ROOT/"wheelhouse").is_dir()
            question="¿Preparar los componentes del estudio usando los archivos locales?" if offline else "Este estudio necesita algunos componentes para funcionar. ¿Descargarlos en una carpeta privada de DVisual? No se modifica tu instalación general de Python."
            if not messagebox.askyesno("Dependencias",question,parent=w):w.destroy();return
            phase="install";cancel_button.config(state="disabled")
            label.config(text="Instalando dependencias verificadas por hash. Consulta el registro si falla.")
            threading.Thread(target=install,args=(offline,),daemon=True).start();w.after(100,poll);return
        if kind=="error":messagebox.showerror("Error",value,parent=w);w.destroy();return
        if repair:messagebox.showinfo("Reparación","Entorno privado comprobado.",parent=w);w.destroy();return
        folder,_,_,_,args=launcher.MODULES[name]
        if os.environ.get("DV_HANDOFF_ID") and kind!="handoff_done":
            phase="handoff";cancel_button.config(state="disabled")
            label.config(text="Ejecutando transferencia nativa…")
            def transfer():
                try:
                    perform_handoff(value)
                    q.put(("handoff_done",value))
                except Exception as e:q.put(("error",str(e)))
            threading.Thread(target=transfer,daemon=True).start();w.after(100,poll);return
        native=os.environ.get("DV_NATIVE_PROJECT")
        if native and name in ("animation","npc"):args=(*args,native)
        elif native and name in ("facial","optimization"):args=(*args,"--project",native)
        w.destroy()
        if name=="npc":npc_log("Abriendo editor con: "+str(value))
        try:
            with (LOG/(name+"-editor.log")).open("a",encoding="utf-8") as f:
                rc=run_editor(ui_args(value,args),cwd=ROOT/folder,env=env_for(folder),stdout=f,stderr=subprocess.STDOUT,creationflags=FLAGS).returncode
        except OSError as e:
            with (LOG/(name+"-editor.log")).open("a",encoding="utf-8") as f:f.write(traceback.format_exc()+"\n")
            if name=="npc":npc_log(traceback.format_exc())
            rc=1
        if name=="npc":npc_log("Editor finalizado, código: "+str(rc))
        if rc:
            win=tk.Tk();win.withdraw()
            if QT_ACTIVE and messagebox.askyesno("D’Visual","El módulo terminó con error en Qt. ¿Abrir ahora con el motor clásico?\nRegistro: "+str(LOG/(name+"-editor.log")),parent=win):
                with (LOG/(name+"-editor.log")).open("a",encoding="utf-8") as f:run_editor(ui_args(value,args,classic=True),cwd=ROOT/folder,env=dict(env_for(folder),DV_UI_ENGINE="classic"),stdout=f,stderr=subprocess.STDOUT,creationflags=FLAGS)
            elif not QT_ACTIVE:messagebox.showerror("D’Visual","El módulo terminó con error. Registro: "+str(LOG/(name+"-editor.log")),parent=win)
            win.destroy()
    threading.Thread(target=task,daemon=True).start();w.after(100,poll);w.mainloop()
class Controller(launcher.ModuleLauncher):
    def open(self,module,handoff=None,native=None):
        if self.active() is not None:return False
        from dvisual_i18n import language
        env=dict(os.environ,DV_LANGUAGE=language());env.pop("DV_HANDOFF_ID",None);env.pop("DV_NATIVE_PROJECT",None);env.pop("DV_MANAGED_NATIVE",None)
        from workspace.project_hub.workflow import limits
        limits(env)
        if handoff:env["DV_HANDOFF_ID"]=handoff
        if native:env["DV_NATIVE_PROJECT"]=native
        with (LOG/(module+"-startup.log")).open("a",encoding="utf-8") as f:
            self.processes[module]=subprocess.Popen([PYTHON,str(Path(__file__).resolve()),"--module",module],cwd=ROOT,env=env,creationflags=FLAGS,stdout=f,stderr=subprocess.STDOUT)
        return True
    def tools(self,parent):
        from workspace.project_hub.diagnostic_ui import DiagnosticWindow
        if not self.active():DiagnosticWindow(parent,self,sys.modules[__name__])
    def _legacy_tools(self,parent):
        if self.active():return
        w=tk.Toplevel(parent);w.title("Diagnóstico y reparación");w.geometry("680x400")
        out=tk.Text(w,wrap="word");out.pack(fill="both",expand=True)
        chooser=ttk.Combobox(w,values=list(SPECS),state="readonly");chooser.set("character");chooser.pack()
        def repair():
            if self.active():return
            name=chooser.get()
            with (LOG/(name+"-startup.log")).open("a",encoding="utf-8") as f:
                self.processes[name]=subprocess.Popen([PYTHON,str(Path(__file__).resolve()),"--module",name,"--repair"],cwd=ROOT,creationflags=FLAGS,stdout=f,stderr=subprocess.STDOUT)
            w.destroy()
        ttk.Button(w,text="Reparar dependencias del módulo elegido",command=repair).pack(pady=6)
        def scan():
            import shutil,glob
            bad=verify_files()
            lines=["Motor visual: "+("Qt" if QT_ACTIVE else "Clásico (Tk)"),"Integridad: "+("correcta" if not bad else "archivos dañados: "+", ".join(bad))]
            for m in SPECS:
                if m=="voice":
                    from voice_core.backend.models import python_path,available
                    lines.append("voice: UI local; runtime "+("presente (verificar en Voice)" if python_path().is_file() else "ausente")+"; español "+("en caché" if available("spanish") else "sin modelo"))
                else:lines.append(m+": "+str(ready(m) or "faltan dependencias"))
            sys.path.insert(0,str(ROOT/"character_core/src"))
            try:
                from character_core.backend.discovery import check_mpfb
                lines.append("MPFB2 (perfil DVisual): "+str(check_mpfb()))
            except Exception as e:lines.append("MPFB2: "+str(e))
            sys.path.insert(0,str(ROOT/"multicam_mocap_core/src"))
            try:
                from mocap_core.export.blender_runner import require
                lines.append("Blender: "+str(require()))
            except Exception as e:lines.append("Blender: "+str(e))
            lines.append("FFmpeg: "+str(shutil.which("ffmpeg") or "no detectado"))
            lines.append("Registros: "+str(LOG))
            result.put("\n".join(lines))
        result=queue.Queue()
        def update():
            try:out.insert("end",result.get_nowait())
            except queue.Empty:w.after(200,update)
        out.insert("end","Comprobando…\n");threading.Thread(target=scan,daemon=True).start();update()
if __name__=="__main__":
    if len(sys.argv)>2 and sys.argv[1]=="--module" and sys.argv[2] in SPECS:
        name=sys.argv[2]
        try:module_worker(name,"--repair" in sys.argv)
        except Exception:
            with (LOG/(name+"-editor.log")).open("a",encoding="utf-8") as f:f.write(traceback.format_exc()+"\n")
            if name=="npc":npc_log(traceback.format_exc())
            if os.name=="nt":
                import ctypes
                ctypes.windll.user32.MessageBoxW(None,"No se pudo abrir "+launcher.MODULES[name][1]+". Usa Diagnóstico y reparación. Consulta "+str(LOG/(name+"-editor.log")),"DVisual Engine",0x10)
            raise
    else:
        launcher.ModuleLauncher=Controller
        try:launcher.main()
        except Exception:
            with (LOG/"ui-engine.log").open("a",encoding="utf-8") as f:f.write(traceback.format_exc()+"\n")
            if QT_ACTIVE and os.name=="nt":
                import ctypes
                answer=ctypes.windll.user32.MessageBoxW(None,"No se pudo iniciar Workspace Qt. ¿Abrir en modo clásico?\nRegistro: "+str(LOG/"ui-engine.log"),"DVisual Engine",0x14)
                if answer==6:subprocess.Popen([PYTHON,str(Path(__file__).resolve())],cwd=ROOT,env=dict(os.environ,DV_UI_ENGINE="classic"),creationflags=FLAGS)
            else:
                if os.name=="nt":
                    import ctypes
                    ctypes.windll.user32.MessageBoxW(None,"No se pudo iniciar DVisual Engine. Registro: "+str(LOG/"ui-engine.log"),"DVisual Engine",0x10)
                raise
