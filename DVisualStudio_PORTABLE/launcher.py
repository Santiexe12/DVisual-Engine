"""D'Visual Engine Beta 0.31.0 — workspace local de nueve módulos."""
import os
import sys
import subprocess
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox

ROOT = Path(__file__).resolve().parent
BG, PANEL, FG, MUTED, ACCENT = '#11151e', '#202b3b', '#e7eef8', '#a5b5cb', '#56a9ff'
MODULES = {
    "voice": (".", "Voice", "Síntesis CPU local, voces y diálogos.", "voice_core/ABRIR_VOICE.bat", ("-m", "voice_core")),
    "npc": ("npc_drawer", "NPC Drawer", "Diseña rutas, zonas, horarios y población.", "ABRIR_EDITOR.bat", ("-m", "npc_drawer.ui")),
    "folder_optimizer": (".", "Folder Optimizer", "Organiza archivos y proyectos con planes reversibles.", "ABRIR_FOLDER_OPTIMIZER_GUI.bat", ("-m", "folder_optimizer.ui")),
    "asset": (".", "Asset", "Analiza y organiza bibliotecas de recursos.", "asset_core/ABRIR_ASSET.bat", ("-m", "asset_core.app")),
    "character": ("character_core", "Character",
                  "Crea y modifica personajes en vivo. Ropa, materiales y exportación.",
                  "ABRIR_CHARACTER.bat", ("dvisual_character.py",)),
    "motion": ("multicam_mocap_core", "Motion",
               "Captura cuerpo y manos con cámaras. Reconstruye el movimiento.",
               "REPARAR_Y_ABRIR.bat", ("dvisual_motion.py",)),
    "animation": ("multicam_mocap_core", "Animation",
                  "Transfiere, corrige y edita animaciones en un visor 3D.",
                  "ABRIR_ANIMATION.bat", ("-m", "mocap_core.animation.editor.ui")),
    "facial": ("multicam_mocap_core", "Facial",
               "Captura expresiones, edita voz y anima el rostro.",
               "ABRIR_FACIAL.bat", ("-m", "mocap_core.facial.editor.ui")),
    "optimization": ("optimization_core", "Optimization",
                     "Reduce geometría, texturas y materiales. Genera LOD para móvil y PC.",
                     "ABRIR_OPTIMIZATION.bat", ("-m", "optimization_core.editor.app")),
}


def launch_spec(module, platform=None):
    """Resolver la entrada sin modificar variables de otros módulos."""
    folder, _, _, bat, py = MODULES[module]
    cwd = ROOT / folder
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT),str(cwd if module in ("asset","folder_optimizer","voice") else cwd / "src"))), PYTHONNOUSERSITE="1")
    if (platform or os.name) == "nt":
        bat_cwd = ROOT if module == "optimization" else cwd
        entry = bat_cwd / bat
        if not entry.is_file():
            raise FileNotFoundError(entry)
        return ["cmd.exe", "/d", "/c", bat], bat_cwd, env
    if py[0] == "-m":
        return [sys.executable, *py], cwd, env
    entry = cwd / py[0]
    if not entry.is_file():
        raise FileNotFoundError(entry)
    return [sys.executable, str(entry)], cwd, env


class ModuleLauncher:
    """Los IDs de módulos son distintos aunque varios compartan venv."""
    def __init__(self, spawn=subprocess.Popen):
        self.processes = {}
        self.spawn = spawn

    def active(self):
        return next((module for module, proc in self.processes.items()
                     if proc.poll() is None), None)

    def open(self, module, handoff=None, native=None):
        active = self.active()
        if active is not None:
            return False
        from bundled_runtime import active
        if os.name == "nt" or active() or handoff or native:
            argv,cwd,env=[sys.executable,str(ROOT/"desktop_manager.py"),"--module",module],ROOT,dict(os.environ)
        else:argv,cwd,env=launch_spec(module)
        from dvisual_i18n import language
        env["DV_LANGUAGE"]=language()
        from workspace.project_hub.workflow import limits
        limits(env)
        if handoff:env["DV_HANDOFF_ID"]=handoff
        if native:env["DV_NATIVE_PROJECT"]=native
        extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        self.processes[module] = self.spawn(argv, cwd=cwd, env=env, **extra)
        return True


def main():
    # Optional when this core is distributed independently of DVisual Engine.
    from pathlib import Path as _LocalePath
    import sys as _locale_sys
    _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
    if _locale_root is not None:
        if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
        from dvisual_i18n import install_ui
        install_ui()
    # Complete rollback before the workspace or individual studios import updated files.
    try:
        from desktop.internal_update import recover
        recover(ROOT)
    except (OSError, ValueError, TypeError) as error:
        from tkinter import messagebox
        window=tk.Tk()
        window.withdraw()
        messagebox.showerror("DVisual Engine", "Actualización / Update: "+str(error),parent=window)
        window.destroy()
        return
    from workspace.ui import Workspace
    classic_windows=os.name=="nt" and not getattr(tk,"_DV_QT",False)
    if os.name=="nt":
        from desktop.win_identity import safe_process_identity,safe_bind_tk
        safe_process_identity()
    w = tk.Tk()
    if classic_windows:w.withdraw()
    def report(typ,value,tb):
        import traceback
        from pathlib import Path
        log=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"DVisualDesktop"/"logs"/"ui-errors.log"
        log.parent.mkdir(parents=True,exist_ok=True)
        with log.open("a",encoding="utf8") as f:f.write("".join(traceback.format_exception(typ,value,tb)))
        from tkinter import messagebox
        messagebox.showerror("DVisual Engine",str(value)+"\nRegistro: "+str(log),parent=w)
    w.report_callback_exception=report
    controller=ModuleLauncher()
    Workspace(w, controller)
    if sys.platform.startswith("linux") and os.environ.pop("DV_OPEN_DIAGNOSTIC","")=="1" and hasattr(controller,"tools"):
        w.after_idle(lambda:controller.tools(w))
    if classic_windows:
        safe_bind_tk(w)
        w.deiconify()
        w.after_idle(lambda:safe_bind_tk(w))
    w.mainloop()


if __name__ == "__main__":
    main()
