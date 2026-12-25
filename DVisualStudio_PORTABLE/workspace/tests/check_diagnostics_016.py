import os,sys,tempfile,unittest,threading,types
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from workspace.project_hub.storage import HubError,fingerprint,atomic
from workspace.project_hub.diagnostics import inspect,_run,repair_intent
class Checks(unittest.TestCase):
    def test_manifest_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"native.py";p.write_text("a=1")
            atomic(root/"SUITE_MANIFEST.json",{"native.py":fingerprint(p)["sha256"]})
            mgr=types.SimpleNamespace(ROOT=root)
            self.assertEqual(inspect("suite",mgr,True)[0]["status"],"READY")
            p.write_text("changed")
            self.assertEqual(inspect("suite",mgr,True)[0]["status"],"BLOCKED")
            with self.assertRaises(HubError):inspect("suite",mgr,True,lambda:True)
    def test_timeout_actual_process(self):
        with self.assertRaises(HubError) as cm:_run([sys.executable,"-c","import time; time.sleep(10)"],ROOT,os.environ,None,.25)
        self.assertEqual(cm.exception.code,"TIMEOUT")
        with self.assertRaises(HubError) as cm:_run([sys.executable,"-c","import time; time.sleep(10)"],ROOT,os.environ,lambda:True)
        self.assertEqual(cm.exception.code,"CANCELLED")
    def test_repair_no_implicit_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);mgr=types.SimpleNamespace(ROOT=root,lock_for=lambda _:root/"lock")
            for scope,consent in (("voice",True),("animation",False),("animation",True)):
                with self.assertRaises(HubError):repair_intent(scope,mgr,consent)
            (root/"wheelhouse").mkdir()
            self.assertTrue(repair_intent("animation",mgr,True)["offline"])
if __name__=="__main__":unittest.main(verbosity=2)
