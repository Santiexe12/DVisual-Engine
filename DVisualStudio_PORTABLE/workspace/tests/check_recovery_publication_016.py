"""B targeted tests with real Voice, NPC, native package and local process lease."""
import sys,os,unittest,tempfile,wave,struct,subprocess,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/"npc_drawer/src"),str(ROOT/"multicam_mocap_core/src")]
from workspace.project_hub.registry import Registry
from workspace.project_hub.storage import HubError,fingerprint,atomic
from workspace.project_hub.ledger import Ledger,NativeSession
from workspace.project_hub.recovery import verify_candidate
from workspace.project_hub.publication import plan,publish,verify_package,compatibility
from workspace.project_hub.native_export import voice_export
from voice_core.project import Project
from npc_drawer.core.models import MapDocument
from npc_drawer.exporters.neutral import export_neutral_map
from PIL import Image
class Checks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.r=Registry.create_project(self.root,"B fixture")
    def tearDown(self):self.temp.cleanup()
    def voice(self):
        p=Project();v=p.add_voice("Narrador","spanish","lola");row=p.add_line(v["id"],"Fixture")
        fixture=self.root/"fixture.wav"
        with wave.open(str(fixture),"wb") as w:
            w.setparams((1,2,24000,0,"NONE","not compressed"));w.writeframes(struct.pack("<h",500)*2400)
        p.commit(row["id"],p.revision(row),{"file":fixture})
        path=p.save_as(self.root/"voice.dvvoice");p.close();return Path(path)
    def test_native_voice_publish(self):
        root=self.voice();n=self.r.register_native_project(self.r.open_project()["revision"],"voice",root,managed=True)
        r=voice_export(self.r,n["id"],self.root/"voice_export",concat=True)
        self.assertEqual(r["metadata"]["frames"],2400);self.assertEqual(r["metadata"]["rate"],24000)
        dest=self.root/"published";p=plan(self.r,[(r["resource_id"],1)],"Godot",dest,True)
        d=publish(self.r,p["plan_id"]);self.assertEqual(verify_package(dest),d)
        primary=next(m for m in d["items"][0]["files"] if m["role"]=="primary")
        with wave.open(str(dest/primary["path"]),"rb") as w:self.assertEqual((w.getframerate(),w.getnframes()),(24000,2400))
        self.assertEqual(publish(self.r,p["plan_id"]),d)
        self.assertEqual(len(Ledger(self.r).list("jobs")),2)
        (dest/primary["path"]).write_bytes(b"damaged")
        with self.assertRaises(HubError):verify_package(dest)
    def test_cancel_stale_and_conflict(self):
        path=self.root/"image.png";Image.new("RGB",(2,2)).save(path);r=self.r.register_resource(0,"asset",path)
        dest=self.root/"publish";p=plan(self.r,[(r["resource_id"],1)],"Godot",dest,True)
        with self.assertRaises(HubError):publish(self.r,p["plan_id"],lambda:True)
        self.assertFalse(dest.exists())
        self.assertFalse(list(self.root.glob(".dv-publish-*")))
        path.write_bytes(b"changed")
        with self.assertRaises(HubError):publish(self.r,p["plan_id"])
        self.assertFalse(dest.exists());self.assertEqual(Ledger(self.r).list("jobs")[0]["state"],"failed")
        dest.mkdir();(dest/"keep").write_text("keep")
        with self.assertRaises(HubError):publish(self.r,p["plan_id"])
        self.assertEqual((dest/"keep").read_text(),"keep")
    def test_checkpoint_interruption(self):
        p=self.voice();n=self.r.register_native_project(0,"voice",p,managed=True)
        # Real subprocess exits without close; its OS lock is released, not a heartbeat guess.
        code="from workspace.project_hub.registry import Registry;from workspace.project_hub.ledger import NativeSession;import sys,os; s=NativeSession(Registry(sys.argv[1]),'voice',sys.argv[2]);os._exit(0)"
        subprocess.run([sys.executable,"-c",code,str(self.root),str(p)],check=True,env=dict(os.environ,PYTHONPATH=str(ROOT),PYTHONDONTWRITEBYTECODE="1"))
        l=Ledger(self.r);rows=l.interrupted();self.assertEqual(len(rows),1)
        receipt=verify_candidate(rows[0]);self.assertEqual(receipt["path"],str(p))
        self.assertEqual(l.dismiss(rows[0])["state"],"dismissed")
        self.assertFalse(l.interrupted())
    def test_npc_neutral(self):
        doc=MapDocument();dest=self.root/"npc"
        export_neutral_map(doc,dest)
        r=self.r.register_resource(0,"npc_bundle",dest/"map.json")
        self.assertTrue(compatibility(r,"Godot")[0]);self.assertIn("neutrales",compatibility(r,"Unity")[1])
        p=plan(self.r,[(r["resource_id"],1)],"Godot",self.root/"published",True)
        result=publish(self.r,p["plan_id"]);self.assertEqual(result["target"],"Godot")
if __name__=="__main__":unittest.main(verbosity=2)
