"""Focused UI regression for Alpha .15: actual desktop controllers, no external workloads."""
from __future__ import annotations
import importlib,os,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
key=sys.argv[1] if len(sys.argv)>1 else "home"
with tempfile.TemporaryDirectory() as temp:
    os.environ["LOCALAPPDATA"]=temp
    os.environ["DV_GUIDED_UI"]="0"
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from qtui import activate
    activate()
    from qtui import bridge
    from qtui.binding import W
    import tkinter as tk
    from workspace.model import Store
    errors=[];bridge.report=lambda e:errors.append(repr(e))
    def settle(n=.35):
        end=time.monotonic()+n
        while time.monotonic()<end:
            bridge.app().processEvents();time.sleep(.006)
    def children(w):
        for ch in w.winfo_children():
            yield ch;yield from children(ch)
    def capture(root,name):
        out=os.environ.get("DV_HUD_CAPTURES")
        if out:root.q.grab().save(str(Path(out)/(name+".png")))
    if key=="home":
        from workspace.ui import Workspace,INFO
        from workspace.board import matching_keys
        from workspace.guide import Progress
        class Controller:
            def __init__(self):self.opened=[];self.running=None
            def active(self):return self.running
            def open(self,k):self.opened.append(k);self.running=k;return True
        root=tk.Tk();ctrl=Controller();store=Store(Path(temp)/"workspace.json");app=Workspace(root,ctrl,store)
        root.geometry("1280x800");settle()
        assert len(app.buttons)==10 and len(app.side_launch)==9
        capture(root,"home-wide")
        app.navigate("studios");settle();assert len(app.buttons)==9
        app.filter_category("motion");settle();assert len(app.buttons)==2
        app.query.set("captura");settle();assert len(app.buttons)==1
        assert matching_keys(store.state["layout"],INFO,"all","camara")==["motion"]
        assert matching_keys(store.state["layout"],INFO,"all","cuarentena")==["folder_optimizer"]
        app.reset_filters();settle();assert len(app.buttons)==9
        capture(root,"studios")
        app.query.set("not a studio");settle();assert not app.buttons
        app.reset_filters();settle()
        app.buttons[0].q.click();settle();assert ctrl.opened==["character"] and all(b.cget("state")=="disabled" for b in app.buttons)
        ctrl.running=None;app.update_status();assert all(b.cget("state")=="normal" for b in app.buttons)
        folder=Path(temp)/"Game";folder.mkdir();(folder/"fixture.txt").write_text("keep");store.add_project(folder)
        app.navigate("projects");settle();capture(root,"projects")
        assert (folder/"fixture.txt").read_text()=="keep"
        app.open_settings();settle();assert app.settings_win.winfo_exists();app.settings_win.destroy()
        app.navigate("home");root.geometry("840x590");settle();assert app.columns==2;capture(root,"home-small")
        # Keep custom fonts, colors, spans, backgrounds and hidden tiles.
        layout=store.state["layout"];layout["font_scale"]=125;layout["columns"]=3;layout["tiles"]["character"]["span"]=2;layout["tiles"]["voice"]["visible"]=False
        from workspace.wallpaper import alpha_png
        layout["wallpaper"]=store.assets.put(alpha_png(128,72,"#22364b",1),"png")
        store.set_theme("light_studio");app.render_shell();settle()
        app.navigate("studios");settle()
        assert len(app.buttons)==8 and len(app.side_launch)==9 and app.viewport.find_withtag("wallpaper_image")
        app.query.set("voice");settle();assert len(app.buttons)==1
        app.reset_filters();app.navigate("home");settle();capture(root,"custom-small")
        assert store.state["layout"]["tiles"]["character"]["span"]==2
        app.guide("home");settle();assert root._dv_tour.win.winfo_exists();root._dv_tour.finish(True);assert Progress(store.path.parent).seen("home")
        print("PASS home navigation, filters, launch guard, project, settings, 840/1280, custom wallpaper and 125%, guide")
    else:
        paths={"character":("character_core","dvisual_character","App"),
               "motion":("multicam_mocap_core","dvisual_motion","App"),
               "animation":("multicam_mocap_core","mocap_core.animation.editor.ui","Editor"),
               "facial":("multicam_mocap_core","mocap_core.facial.editor.ui","App"),
               "optimization":("optimization_core","optimization_core.editor.app","App"),
               "asset":(".","asset_core.app","App"),"folder_optimizer":(".","folder_optimizer.ui.app","App"),
               "npc":("npc_drawer","npc_drawer.ui.app","Editor"),"voice":(".","voice_core.ui","App")}
        folder,mod,klass=paths[key];sys.path[:0]=[str(ROOT/folder),str(ROOT/folder/"src")]
        from workspace.amateur import save_mode
        save_mode(Path(temp)/"DVisualDesktop","pro")
        K=getattr(importlib.import_module(mod),klass);root=tk.Tk()
        if key=="character":
            from character_core.api import CharacterCore
            app=K(root,CharacterCore())
        elif key=="motion":
            class NoCamera:
                def subscribe_events(self,fn):return None
            app=K(root,NoCamera())
        else:app=K(root)
        root.q.setMinimumSize(0,0)
        shelves=[]
        for geometry,label in (("1280x800","wide"),("900x590","small")):
            root.geometry(geometry);settle(.45)
            shelves=[v for v in children(root) if hasattr(v,"_dv_command_area")]
            assert shelves,key
            for v in shelves:
                area=v._dv_command_area;needed=v.winfo_reqwidth()
                assert area.isVisible() and v.q.isVisible() and area.height()>=30,(key,area.height())
                assert v.winfo_width()>=min(needed,area.viewport().width())-3,(key,needed,v.winfo_width(),area.viewport().width())
                btns=[b for b in v.winfo_children() if isinstance(b,tk.Button)]
                assert btns and all(b.q.isVisible() and b.q.width()>2 and b.q.height()>2 for b in btns),(key,"hidden buttons")
                # Require that a control is physically visible inside the viewport.
                bar=area.horizontalScrollBar()
                if needed>area.viewport().width()+3:
                    assert bar.maximum()>0,(key,needed,area.viewport().width())
                    bar.setValue(bar.maximum());settle(.025);assert bar.value()==bar.maximum()
                    bar.setValue(0)
            capture(root,key+"-"+label)
        guides=[v for v in children(root) if isinstance(v,tk.Button) and v.cget("text")=="Guía · F1"]
        assert len(guides)==1
        guides[0].q.click();settle();assert root._dv_tour.win.winfo_exists();root._dv_tour.finish(True)
        print("PASS",key,len(shelves),"responsive command shelves and guide")
    assert not errors,errors
    root.destroy()
