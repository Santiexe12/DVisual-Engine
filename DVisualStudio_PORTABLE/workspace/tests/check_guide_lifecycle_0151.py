"""One real Qt event loop, verify guide closure and silent HUD routing.
No models, audio devices, installs, or user data are used."""
import os, sys, tempfile, traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
with tempfile.TemporaryDirectory() as tmp:
    os.environ["LOCALAPPDATA"]=tmp
    os.environ["DV_GUIDED_UI"]="0"
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from qtui import activate
    activate()
    from qtui import bridge
    from qtui.binding import C,W
    import tkinter as tk
    from workspace.guide import GUIDES, Progress, open_tour
    from workspace.model import Store
    from workspace.ui import Workspace
    errors=[]; bridge.report=lambda exc:errors.append(repr(exc))
    class Controller:
        active_key=None
        def active(self):return self.active_key
        def open(self,key):self.active_key=key;return True
    controller=Controller();root=tk.Tk();store=Store(Path(tmp)/"workspace.json")
    ws=Workspace(root,controller,store)
    app=bridge.app();root.geometry("1200x780")
    closed=[];app.lastWindowClosed.connect(lambda:closed.append("last"))
    done=[];signals=[];root.protocol("WM_DELETE_WINDOW",ws.close)
    class Watch(C.QObject):
        def eventFilter(self,obj,e):
            if e.type()==C.QEvent.Show and isinstance(obj,W.QWidget) and obj.isWindow() and obj.graphicsProxyWidget() is None:
                signals.append((obj.objectName(),obj.windowTitle(),isinstance(bridge.WIDGETS.get(obj.objectName()),bridge.Window)))
            return False
    watch=Watch();app.installEventFilter(watch)
    def expect_live():
        assert root.winfo_exists() and root.q.isVisible()
        assert app.activeModalWidget() is None
        assert not errors,errors
    def turn():
        expect_live()
        assert len(ws.buttons)==10
        # Normal HUD navigation, filters, query, settings, all visual.
        ws.nav["studios"].q.click()
        ws.filter_category("motion")
        app.processEvents() # Deferred redraw must run on the next Qt event turn.
        assert len(ws.buttons)==2
        ws.reset_filters();app.processEvents();ws.board.search.q.setText("captura")
        ws.open_settings();ws.settings_win.destroy()
        ws.query.set("");ws.navigate("home")
        controller.active_key="character";ws.launch("motion")
        assert "Cierra el estudio" in ws.status.cget("text")
        controller.active_key=None
        # Completing, skipping, X-closing and reopening all guides must leave
        # the same root and real running event loop intact.
        for key in GUIDES:
            callbacks=[]
            guide=open_tour(root,key,Path(tmp),ws.c,ws.guide_font,lambda:callbacks.append(1))
            app.processEvents()
            assert guide.win.q.parentWidget() is root.q and not guide.win.q.testAttribute(C.Qt.WA_QuitOnClose)
            assert guide.win.q.windowModality()==C.Qt.NonModal
            for _ in GUIDES[key][1]:guide.next.q.click()
            guide.finish(True) # double callback guard
            app.processEvents()
            assert callbacks==[1] and Progress(tmp).seen(key) and not guide.win.winfo_exists()
            expect_live()
        # Reopen and close using actual window-manager event, then use skip.
        guide=ws.guide("home");guide.win.q.close();app.processEvents();expect_live()
        assert not guide.win.winfo_exists()
        guide=ws.guide("home");guide.skip.q.click();app.processEvents();expect_live()
        # No HUD buttons rendered as fleeting standalone native windows.
        assert all(is_window for name,title,is_window in signals if name.startswith("qt")),signals
        assert not closed,closed
        C.QTimer.singleShot(80,verify_after)
    def verify_after():
        expect_live()
        ws.nav["projects"].q.click()
        assert ws.page=="projects"
        done.append(True)
        root.q.close() # ordinary window-manager close must still end mainloop
    def safe(fn):
        try:fn()
        except BaseException:
            traceback.print_exc();errors.append("assertion");root.destroy()
    actual_verify=verify_after
    verify_after=lambda:safe(actual_verify)
    C.QTimer.singleShot(200,lambda:safe(turn))
    C.QTimer.singleShot(8000,lambda:(errors.append("watchdog"),root.destroy()) if not done else None)
    root.mainloop()
    assert done and not errors,(done,errors)
    print("PASS actual mainloop: all 10 guide lifecycles, home interaction, non-modal feedback, root closes only explicitly")
