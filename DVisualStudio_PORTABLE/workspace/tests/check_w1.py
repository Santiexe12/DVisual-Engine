"""Focused W1 smoke. Pass --gui on a host with a display."""
import os,sys,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
GUI="--gui" in sys.argv
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from workspace.model import Store,STUDIOS
import launcher
def settle(root):
    import time
    end=time.monotonic()+.18
    root.update()
    while time.monotonic()<end:
        root.update();time.sleep(.01)

class W1(unittest.TestCase):
    def test_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"workspace.json";project=root/"Proyecto á";project.mkdir();data=project/"original.txt";data.write_text("conservar")
            store=Store(p);self.assertTrue(store.add_project(project));self.assertFalse(store.add_project(project))
            store.record_launch("facial");store.record_launch("motion");store.record_launch("facial");store.set_theme("graphite")
            loaded=Store(p);self.assertEqual(loaded.state["theme"],"graphite");self.assertEqual([x["studio"] for x in loaded.state["recent_launches"]],["facial","motion"])
            self.assertEqual(loaded.state["projects"][0]["path"],str(project.resolve()));loaded.remove_project(str(project.resolve()));self.assertEqual(data.read_text(),"conservar")
            p.write_text("corrupto");loaded=Store(p);self.assertTrue(loaded.warning);loaded.set_theme("deep_ocean");self.assertEqual(len(list(root.glob("workspace.json.backup-*"))),1)
            self.assertEqual(Store(p).state["layout"]["studio_order"],list(STUDIOS))
    def test_launch(self):
        import desktop_manager as desktop
        class Proc:
            code=None
            def poll(self):return self.code
        with patch.object(desktop.subprocess,"Popen",side_effect=lambda *a,**kw:Proc()) as spawn:
            c=desktop.Controller()
            for key in STUDIOS:
                self.assertTrue(c.open(key));self.assertEqual(c.active(),key);self.assertFalse(c.open("character"))
                self.assertEqual(spawn.call_args.args[0][-2:],["--module",key])
                c.processes[key].code=0
            self.assertIsNone(c.active())
    def test_windows_entries(self):
        for key in STUDIOS:
            argv,cwd,env=launcher.launch_spec(key,"nt")
            self.assertTrue((cwd/argv[-1]).is_file());self.assertTrue(all(Path(p).is_dir() for p in env["PYTHONPATH"].split(os.pathsep)))
    @unittest.skipUnless(GUI,"Requires real Tk display")
    def test_gui(self):
        import tkinter as tk
        from workspace.ui import Workspace
        class Mock:
            def active(self):return None
            def open(self,k):return True
        with tempfile.TemporaryDirectory() as tmp:
            root=tk.Tk()
            try:
                app=Workspace(root,Mock(),Store(Path(tmp)/"state.json"));settle(root)
                self.assertEqual(len(app.buttons),len(STUDIOS)+1)
                app.navigate("studios");settle(root);self.assertEqual(len(app.buttons),len(STUDIOS))
                app.query.set("facial");settle(root);self.assertEqual(len(app.buttons),1)
                app.navigate("projects");settle(root);app.change_theme("graphite");settle(root)
                app.navigate("home");root.geometry("840x600");settle(root);self.assertEqual(app.columns,1)
            finally:root.destroy()
if __name__=="__main__":
    if "--gui" in sys.argv:
        sys.argv.remove("--gui")
    unittest.main()
