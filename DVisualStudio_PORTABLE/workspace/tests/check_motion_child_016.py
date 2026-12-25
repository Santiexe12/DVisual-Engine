import os,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'multicam_mocap_core'),str(ROOT/'multicam_mocap_core/src')]
with tempfile.TemporaryDirectory() as temp:
    os.environ["LOCALAPPDATA"]=temp;os.environ["DV_GUIDED_UI"]="0";os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from qtui import activate
    activate()
    import tkinter as tk
    from qtui import bridge
    from mocap_core.api import MocapCore
    from dvisual_motion import App
    root=tk.Tk();core=MocapCore(Path(temp)/"sessions");motion=App(root,core)
    info=core.create_session({});motion.set_session(info)
    errors=[];done=[];bridge.report=lambda e:errors.append(repr(e))
    before=motion.session
    def run():
        try:
            motion.open_animation();win=motion.animation_window
            assert win and win.winfo_exists()
            assert win.q.parentWidget() is root.q
            win.q.close()
            assert motion.animation_window is None and motion.session==before and root.winfo_exists()
            done.append(True)
        except BaseException as e:errors.append(repr(e))
        finally:root.destroy()
    root.after(200,run);root.mainloop();assert done and not errors,errors
    print("PASS native Motion/Animation owner and original session")
