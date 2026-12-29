"""Developer smoke: run one existing controller with actual Qt offscreen."""
from pathlib import Path
import os,sys,traceback,tempfile,runpy
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
if len(sys.argv)<2:raise SystemExit("module")
name=sys.argv[1]
tmp=tempfile.TemporaryDirectory();os.environ["LOCALAPPDATA"]=tmp.name
from qtui import activate
activate()
from qtui import bridge
from qtui.binding import W,C
import tkinter as tk
errs=[]
from tkinter import messagebox
def fail(*args,**kw): raise RuntimeError(str(args))
messagebox.showerror=fail

def report(e):
    errs.append(repr(e));traceback.print_exception(type(e),e,e.__traceback__)
bridge.report=report
def settle():
    import time
    end=time.monotonic()+.4
    while time.monotonic()<end:bridge.app().processEvents();time.sleep(.01)
def finish(w):
    settle();print(name,"widgets",len(w.q.findChildren(W.QWidget)),"errors",errs)
    if w.winfo_exists():
        print(w.geometry())
        w.q.grab().save(str(Path(os.environ.get("DV_SMOKE_PATH",tmp.name))/(name+".png")))
        w.destroy()
    if errs:raise SystemExit(1)
if name=="workspace":
    from workspace.ui import Workspace
    from workspace.model import Store
    class Ctrl:
        def active(self):return None
        def open(self,key):return True
    w=tk.Tk();a=Workspace(w,Ctrl(),Store(Path(tmp.name)/"workspace.json"));w.geometry("1280x760")
    settle()
    dlg=w._mode_dialog;dlg.q.grab().save(str(Path(tmp.name)/'mode.png'))
    dlg.choices['amateur'].invoke();settle()
    a.open_settings();settle();a.settings_win.q.grab().save(str(Path(tmp.name)/'settings.png'))
    a.settings_win.destroy();finish(w)
else:
    paths={"voice":("voice_core.ui",root,"App"),"asset":("asset_core.app",root,"App"),"folder_optimizer":("folder_optimizer.ui.app",root,"App"),"npc":("npc_drawer.ui.app",root/"npc_drawer/src","Editor"),"optimization":("optimization_core.editor.app",root/"optimization_core/src","App"),"motion":("dvisual_motion",root/"multicam_mocap_core","App"),"animation":("mocap_core.animation.editor.ui",root/"multicam_mocap_core/src","Editor"),"facial":("mocap_core.facial.editor.ui",root/"multicam_mocap_core/src","App"),"character":("dvisual_character",root/"character_core","App")}
    mod,path,klass=paths[name];sys.path.insert(0,str(path));sys.path.insert(0,str(path/"src"));import importlib,inspect
    m=importlib.import_module(mod);K=getattr(m,klass);print("signature",inspect.signature(K))
    w=tk.Tk()
    if name=="character":
        from character_core.api import CharacterCore
        print(inspect.signature(CharacterCore))
        o=K(w,CharacterCore())
    elif name=="motion":
        class PresentationOnly:
            def subscribe_events(self,fn):return None
        print("Motion: presentation-only; camera runtime unavailable")
        o=K(w,PresentationOnly())
    else:o=K(w)
    w.q.setMinimumSize(0,0);w.geometry("1360x800");settle()
    h=w._dv_shelf
    from workspace.amateur import example,save_mode,stage
    h.run("sample")
    for i in range(5):settle()
    if name=='optimization':
        for z in range(18):
            if o.plan:break
            settle()
        print(o.active,o.phase.cget('text'),o.jobs.busy)
    print("stage",stage(name,o))
    assert stage(name,o)>0
    for _,_,cmd in __import__("workspace.amateur",fromlist=["ACTIONS"]).ACTIONS[name]:
        assert cmd.startswith("@") or callable(getattr(o,cmd))
    if name=='folder_optimizer':assert o.analysis and o.analysis.complete
    if name=='optimization':assert o.plan
    w.q.grab().save(str(Path(tmp.name)/(name+"-am.png")))
    save_mode(h.look.home,"pro");h.switch("pro");settle()
    assert h.mode=="pro"
    finish(w)
