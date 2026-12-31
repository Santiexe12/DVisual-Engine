"""Real event-loop regressions for mode changes and safe idle layout updates."""
import os,sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
os.environ["DV_GUIDED_UI"]="0"
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(LOCALAPPDATA=tmp,XDG_DATA_HOME=tmp)
    from qtui import activate,bridge
    assert activate()
    from qtui.binding import C,W
    import tkinter as tk
    from workspace.amateur import choose,read_mode
    root=tk.Tk()
    root.geometry("1000x720")
    root.q.show()
    app=bridge.app()
    fired=[]
    root.after(0,lambda:fired.append("timer"))
    root.update_idletasks()
    assert not fired,"idle layout flush reentered an application timer"
    app.processEvents()
    assert fired==["timer"]
    home=Path(tmp)
    for i in range(4):
        for mode in ("amateur","pro"):
            choose(root,home,lambda m:fired.append(m))
            dialog=root._mode_dialog
            dialog.choices[mode].q.click()
            root.update_idletasks()
            assert not dialog.winfo_exists() and root.winfo_exists()
            app.processEvents()
            assert fired[-1]==mode and read_mode(home)==mode
            assert app.activeModalWidget() is None and root.q.isEnabled()
    child=tk.Toplevel(root);child.destroy()
    assert child.after(0,lambda:fired.append("dead")) is None
    start=time.monotonic();root.wait_window(child)
    assert time.monotonic()-start<.3
    from workspace.update_ui import UpdateAction
    from unittest.mock import patch
    class Controller:
        def active(self):return None
    class Workspace:
        controller=Controller()
        def __init__(self):self.root=root
    win=tk.Toplevel(root);button=tk.Button(win,text="Check");status=tk.Label(win,text="")
    button.pack();status.pack()
    update=UpdateAction(Workspace(),Path(tmp))
    def slow_check(path,cancel):
        assert cancel.wait(3)
        raise InterruptedError("cancelled")
    with patch("workspace.update_ui.internal_update.check",slow_check):
        update.start(win,button,status)
        assert update.busy
        button.q.click()
        end=time.monotonic()+3
        while update.busy and time.monotonic()<end:
            app.processEvents();time.sleep(.01)
        assert not update.busy
        assert root.winfo_exists() and win.winfo_exists()
    win.destroy()
    root.destroy()
    print("PASS idle layout isolation, 8 mode selections, no modal lock, dead widget, wait_window, update cancellation")
