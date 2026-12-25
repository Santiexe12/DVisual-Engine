"""UI acceptance. Run one key with /usr/bin/python3 (Qt5) or Python 3.11/Qt6.
Use DV_TEST_ENGINE=classic with a real display for Tk. No model downloads or edits.
"""
import os,sys,tempfile,time,importlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
key=sys.argv[1] if len(sys.argv)>1 else "home"
with tempfile.TemporaryDirectory() as directory:
    os.environ["LOCALAPPDATA"]=directory;os.environ["DV_GUIDED_UI"]="1"
    qt=os.environ.get("DV_TEST_ENGINE","qt")!="classic"
    if qt:
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from qtui import activate
        activate()
        from qtui import bridge
        errors=[]
        bridge.report=lambda exc:errors.append(repr(exc))
    import tkinter as tk
    from workspace.guide import GUIDES, Progress, open_tour
    from workspace.model import Store
    def settle(seconds=.6):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            if qt:bridge.app().processEvents()
            else:root.update()
            time.sleep(.01)
    if key=="home":
        from workspace.ui import Workspace
        class Controller:
            def active(self):return None
            def open(self,key):return False
        root=tk.Tk()
        app=Workspace(root,Controller(),Store(Path(directory)/"workspace.json"))
    else:
        paths={"character":("character_core","dvisual_character","App"),
               "motion":("multicam_mocap_core","dvisual_motion","App"),
               "animation":("multicam_mocap_core","mocap_core.animation.editor.ui","Editor"),
               "facial":("multicam_mocap_core","mocap_core.facial.editor.ui","App"),
               "optimization":("optimization_core","optimization_core.editor.app","App"),
               "asset":(".","asset_core.app","App"),"folder_optimizer":(".","folder_optimizer.ui.app","App"),
               "npc":("npc_drawer","npc_drawer.ui.app","Editor"),"voice":(".","voice_core.ui","App")}
        folder,mod,klass=paths[key];sys.path[:0]=[str(ROOT/folder),str(ROOT/folder/"src")]
        K=getattr(importlib.import_module(mod),klass)
        root=tk.Tk()
        if key=="character":
            from character_core.api import CharacterCore
            app=K(root,CharacterCore())
        elif key=="motion":
            class NoCamera:
                def subscribe_events(self,fn):return None
            app=K(root,NoCamera())
        else:app=K(root)
    settle()
    guide=root._dv_tour
    assert guide.win.winfo_exists() and guide.index==0 and guide.key==key
    assert not guide.progress.seen(key)
    guide.advance();assert guide.index==1
    guide.back();assert guide.index==0
    for _ in GUIDES[key][1]:guide.advance()
    assert guide.progress.seen(key) and not guide.win.winfo_exists()
    opened=open_tour(root,key,guide.progress.root.parent,guide.colors,guide.font)
    assert opened.index==0 and opened.win.winfo_exists()
    opened.finish(True)
    from workspace.guide import auto_tour
    auto_tour(root,key,guide.progress.root.parent,guide.colors,guide.font)
    settle()
    assert not root._dv_tour.win.winfo_exists()
    if qt:assert not errors,errors
    print(key,"PASS",len(GUIDES[key][1]),"cards; first-run, back/next, persistent, replay, skip")
    root.destroy()
