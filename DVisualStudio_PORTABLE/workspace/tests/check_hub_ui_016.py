"""Live Qt event loop with real registry, no engine or external resources."""
import os,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
with tempfile.TemporaryDirectory() as temp:
    os.environ["LOCALAPPDATA"]=temp;os.environ["DV_GUIDED_UI"]="0";os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from qtui import activate
    activate()
    import tkinter as tk
    from qtui import bridge
    from workspace.project_hub.registry import Registry,set_active_project
    from workspace.ui import Workspace
    from launcher import ModuleLauncher
    from workspace.model import Store
    p=Path(temp)/"project";p.mkdir();reg=Registry.create_project(p,"Prueba interfaz");set_active_project(reg)
    root=tk.Tk();ws=Workspace(root,ModuleLauncher(),Store(Path(temp)/"ws.json"))
    errors=[];done=[];bridge.report=lambda e:errors.append(repr(e))
    def run():
        try:
            ws.navigate("projects");ws.open_project_hub();h=ws.hub
            assert h.registry.open_project()["display_name"]=="Prueba interfaz"
            assert h.w.winfo_exists()
            h.w.destroy();done.append(1)
        except BaseException as e:errors.append(repr(e))
        finally:root.destroy()
    root.after(200,run);root.mainloop();assert done and not errors,errors
    print("PASS Project Hub in live Qt event loop")
