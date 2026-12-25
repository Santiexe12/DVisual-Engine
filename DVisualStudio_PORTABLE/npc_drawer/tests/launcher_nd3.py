"""Real Tk launcher -> actual NPC editor process in an isolated workspace."""
import os,tempfile,time,sys
from pathlib import Path
import tkinter as tk
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import launcher
from workspace.ui import Workspace
from workspace.model import Store,STUDIOS
def run():
 with tempfile.TemporaryDirectory() as t:
    os.environ["LOCALAPPDATA"]=t
    root=tk.Tk();ctl=launcher.ModuleLauncher();store=Store(Path(t)/"workspace.json");w=Workspace(root,ctl,store)
    root.update();assert len(w.side_launch)==len(STUDIOS)==8
    w.launch("npc");root.update()
    assert ctl.active()=="npc";p=ctl.processes["npc"]
    try:
        time.sleep(2);root.update();assert p.poll() is None
        assert store.state["recent_launches"][0]["studio"]=="npc"
        print("T17 real launcher rendered 8 modules, opened NPC Drawer child, recorded launch in isolated workspace: OK")
    finally:
        p.terminate();p.wait(timeout=10);root.destroy()
if __name__=="__main__":run()
