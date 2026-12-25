"""D'Visual Qt presentation runtime. It never replaces project/engine modules."""
from __future__ import annotations
import os, sys
from pathlib import Path
def qt_site():
    home=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"DVisualDesktop"/"envs"/"qt-ui"
    return home/"Lib"/"site-packages" if os.name=="nt" else home/"lib"/f"python{sys.version_info.major}.{sys.version_info.minor}"/"site-packages"
_dll_dirs=[]
def add_site():
    # Installed builds must never load Qt from an older global environment.
    try:
        from bundled_runtime import active
        if active():return
    except ImportError:pass
    p=qt_site()
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0,str(p))
        if os.name=="nt" and hasattr(os,"add_dll_directory"):
            for folder in (p/"PySide6",p/"shiboken6"):
                if folder.is_dir():_dll_dirs.append(os.add_dll_directory(str(folder)))
def activate():
    """Activate only within the selected UI process, before UI imports."""
    if os.environ.get("DV_UI_ENGINE","").lower() in ("tk","classic"):return False
    add_site()
    from . import bridge
    bridge.install()
    return True
