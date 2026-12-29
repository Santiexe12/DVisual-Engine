"""D'Visual Face Map entry point for source and portable builds."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT),str(ROOT/"multicam_mocap_core/src"),str(ROOT/"character_core/src")]
if __name__=="__main__":
    try:
        from qtui import add_site
        add_site()
        from mocap_core.face_mapping.__main__ import main
        main()
    except ImportError as exc:
        from tkinter import messagebox
        messagebox.showerror("Face Map",f"Prepare Motion / Qt 6 / Character · {exc}")
        raise
