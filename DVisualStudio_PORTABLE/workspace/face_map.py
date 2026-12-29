"""Isolated window so the engine never takes ownership of another studio's event loop."""
import os,subprocess,sys
from pathlib import Path

def launch(ref=None):
    from dvisual_i18n import language
    from tkinter import messagebox
    root=Path(__file__).resolve().parents[1]
    home=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"DVisualDesktop"
    exe=home/"envs"/"tracking"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    try:
        import bundled_runtime
        if bundled_runtime.active():exe=bundled_runtime.python()
        if not Path(exe).is_file():exe=sys.executable
        args=[str(exe),str(root/"face_map_studio.py")]
        if ref:args.extend(["--character",str(ref)])
        return subprocess.Popen(args,cwd=root,env=dict(os.environ,DV_LANGUAGE=language(),PYTHONDONTWRITEBYTECODE="1"),
                                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except Exception as exc:messagebox.showerror("Face Map",str(exc))
