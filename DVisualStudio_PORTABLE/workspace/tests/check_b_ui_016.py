"""Real Qt5 event loop, B project tabs and diagnostic result, native publish via UI worker."""
import os,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
with tempfile.TemporaryDirectory() as tmp:
    os.environ["LOCALAPPDATA"]=tmp;os.environ["DV_GUIDED_UI"]="0";os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from qtui import activate
    activate()
    from qtui import bridge
    import tkinter as tk
    from workspace.project_hub.registry import Registry,set_active_project
    from workspace.project_hub.publication import plan,publish
    from workspace.project_hub.diagnostic_ui import DiagnosticWindow
    from workspace.ui import Workspace
    from launcher import ModuleLauncher
    import desktop_manager
    from workspace.model import Store
    from PIL import Image
    base=Path(tmp);p=base/"project";p.mkdir();reg=Registry.create_project(p,"B interfaz");set_active_project(reg)
    image=p/"fixture.png";Image.new("RGB",(2,2)).save(image);resource=reg.register_resource(0,"asset",image)
    root=tk.Tk();ctl=ModuleLauncher();ws=Workspace(root,ctl,Store(base/"ws.json"))
    done=[];errors=[];bridge.report=lambda e:errors.append(repr(e))
    def start():
        try:
            ws.navigate("projects");ws.open_project_hub();h=ws.hub
            assert h.ext.recovery[0].winfo_exists() and h.ext.jobs[0].winfo_exists()
            diag=DiagnosticWindow(root,ctl,desktop_manager);diag.start(False)
            def work():
                q=plan(reg,[(resource["resource_id"],1)],"Godot",p/"package",True)
                return publish(reg,q["plan_id"])
            h.run(work,lambda _:verify(h,diag))
        except Exception as e:errors.append(repr(e));root.destroy()
    def verify(h,d):
        if d.busy:root.after(100,lambda:verify(h,d));return
        try:
            assert d.rows and d.rows[0]["status"]=="READY",d.rows
            assert (p/"package/package_manifest.json").is_file()
            assert h.ext.jobs[0].get_children()
            h.close();d.close();done.append(True)
        except Exception as e:errors.append(repr(e))
        finally:root.destroy()
    root.after(200,start);root.after(8000,lambda:root.destroy());root.mainloop()
    assert done and not errors,(done,errors)
    print("PASS B tabs, responsive publication worker and scoped diagnostic in real Qt event loop")
