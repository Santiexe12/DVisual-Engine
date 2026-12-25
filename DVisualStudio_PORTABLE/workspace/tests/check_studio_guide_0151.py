"""Use a real studio process/event loop; no library scan or external jobs."""
import os,sys,tempfile,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
with tempfile.TemporaryDirectory() as tmp:
    os.environ["LOCALAPPDATA"]=tmp;os.environ["DV_GUIDED_UI"]="1"
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from qtui import activate
    activate()
    from qtui import bridge
    from qtui.binding import C
    import tkinter as tk
    from asset_core.app import App
    from workspace.guide import Progress
    root=tk.Tk();studio=App(root);errors=[];done=[]
    bridge.report=lambda exc:errors.append(repr(exc))
    def guard(fn):
        try:fn()
        except BaseException:traceback.print_exc();errors.append("failure");root.destroy()
    def finish():
        tour=root._dv_tour
        assert tour.win.winfo_exists() and tour.key=="asset"
        assert bridge.app().activeModalWidget() is None
        for _ in tour.cards:tour.next.q.click()
        assert Progress(studio.look.home).seen("asset")
        assert not tour.win.winfo_exists()
        C.QTimer.singleShot(250,lambda:guard(after))
    def after():
        assert root.winfo_exists() and root.q.isVisible()
        studio.query.set("fixture")
        assert studio.query.get()=="fixture"
        root.event_generate("<F1>")
        assert root._dv_tour.win.winfo_exists()
        root._dv_tour.win.q.close()
        assert root.winfo_exists()
        done.append(True)
        root.q.close()
    C.QTimer.singleShot(1000,lambda:guard(finish))
    C.QTimer.singleShot(5000,lambda:(errors.append("timeout"),root.destroy()) if not done else None)
    root.mainloop()
    assert done and not errors,(done,errors)
    print("PASS Asset Studio actual event loop: first-run completion, editing afterward, F1 replay, explicit close")
