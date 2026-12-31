"""31.3 internal UI regression: theme contrast, scrolling, actions and busy state."""
import os,sys,time,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
os.environ["DV_GUIDED_UI"]="0"
from workspace.model import THEMES
from workspace.hud import button_colors,qt_stylesheet,INTERNAL_VERSION
from workspace.palette import ratio,STUDIO_ACCENTS,studio_colors

def check_colors():
    for name,theme in THEMES.items():
        for c in (theme,*[studio_colors(theme,k) for k in STUDIO_ACCENTS]):
            for bg in (c["button"],c["sidebar"],c["panel_hover"],"#ffffff","#000000"):
                b=button_colors(c,bg)
                for fg,background in (("fg","bg"),("hover_fg","hover"),("pressed_fg","pressed"),("disabled_fg","disabled")):
                    assert ratio(b[fg],b[background])>=4.5,(name,b,fg)
                assert ratio(b["focus"],b["bg"])>=3
            qss=qt_stylesheet(c)
            for selector in ("QPushButton:pressed","QCheckBox::indicator:checked","QTabBar::tab:selected","QLineEdit:focus","QScrollBar::handle","QTreeView::item:selected"):
                assert selector in qss
    assert INTERNAL_VERSION=="31.3.3"
    print("PASS palettes and interaction states")

def run_ui():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"]=tmp
        from qtui import activate,bridge
        activate()
        import tkinter as tk
        from tkinter import ttk
        from workspace.hud import command_strip
        from workspace.ui import Workspace
        from workspace.model import Store
        from workspace.amateur import save_mode
        from workspace.project_hub.registry import Registry,set_active_project
        from PIL import Image
        from qtui.binding import W
        class Controller:
            def active(self):return None
            def open(self,*a,**k):return True
        errors=[];bridge.report=lambda e:errors.append(repr(e))
        def settle(n=.30):
            end=time.monotonic()+n
            while time.monotonic()<end:
                bridge.app().processEvents();time.sleep(.005)
            assert not errors,errors
        base=Path(tmp);save_mode(base,"pro")
        p=base/"Game";p.mkdir()
        reg=Registry.create_project(p,"QA 31.3")
        src=p/"asset.png";Image.new("RGB",(4,4)).save(src)
        rec=reg.register_resource(0,"asset",src);set_active_project(reg)
        root=tk.Tk();app=Workspace(root,Controller(),Store(base/"workspace.json"))
        root.geometry("900x650");settle()
        assert INTERNAL_VERSION in root.title()
        app.open_project_hub();h=app.hub
        h.w.geometry("680x510");settle()
        assert h.registry is not None and h.title.cget("text").startswith("QA 31.3")
        assert h.tabs.q.count()==5
        strips=h.w.q.findChildren(W.QScrollArea)
        assert len(strips)>=5 and any(q.horizontalScrollBar().maximum()>0 for q in strips if q.isVisible())
        # Every action is still reachable after scrolling at compact width.
        for q in strips:
            if q.isVisible() and q.horizontalScrollBar().maximum()>0:
                assert q.viewport().height()>=q.widget().minimumHeight(),(q.height(),q.viewport().height(),q.widget().minimumHeight())
                q.horizontalScrollBar().setValue(q.horizontalScrollBar().maximum())
                settle(.03)
                assert q.horizontalScrollBar().value()==q.horizontalScrollBar().maximum()
                q.horizontalScrollBar().setValue(0)
        h.tables["resources"].selection_set(rec["resource_id"]+":1")
        h.production.editor();settle()
        editor=next(w for w in h.w.winfo_children() if isinstance(w,tk.Toplevel))
        assert any(b.text()=="Ejecutar" for b in editor.q.findChildren(W.QPushButton))
        out=os.getenv("DV_HUD_CAPTURES")
        if out:editor.q.grab().save(str(Path(out)/"production-313.png"))
        editor.destroy()
        h.run(lambda:time.sleep(.12))
        assert h.busy and all(b.cget("state")=="disabled" for b in h.controls)
        assert h.stop.cget("state")=="normal"
        settle(.45)
        assert not h.busy and all(b.cget("state")=="normal" for b in h.controls)
        if out:
            h.w.q.grab().save(str(Path(out)/"hub-313-small.png"))
            h.w.geometry("1120x700");settle()
            h.w.q.grab().save(str(Path(out)/"hub-313-wide.png"))
        h.close()
        # Native controls, including keyboard focus and disabled button behavior.
        calls=[];row=command_strip(root,app.c)
        buttons=[ttk.Button(row,text="Action "+str(i),command=lambda i=i:calls.append(i)) for i in range(18)]
        for b in buttons:b.pack(side="left")
        settle();bar=row._dv_command_area.horizontalScrollBar()
        assert bar.maximum()>0
        bar.setValue(bar.maximum());settle(.06)
        buttons[-1].invoke();assert calls==[17]
        buttons[-1].configure(state="disabled");buttons[-1].invoke();assert calls==[17]
        root.destroy()
        assert not errors
        print("PASS Hub, Production, scrolling, busy/cancel states, disabled actions")

if __name__=="__main__":
    check_colors()
    if "--qt" in sys.argv:run_ui()
