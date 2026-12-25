"""Real native contracts; no camera, TTS inference or simulated Blender output."""
import sys,tempfile,unittest,wave,struct,os,subprocess,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'multicam_mocap_core/src'),str(ROOT/'multicam_mocap_core/tests')]
from workspace.project_hub.storage import HubError,fingerprint,decode,lock,local,atomic
from workspace.project_hub.registry import Registry
from workspace.project_hub.handoffs import Handoffs,execute
from animation_a_checks import make_pose
from mocap_core.animation import AnimationProject
from mocap_core.animation.data import save_npz
from mocap_core.facial import Project as Facial
from voice_core.project import Project as Voice
from voice_core.export import export

class HubChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.r=Registry.create_project(self.root,"Fixture")
    def tearDown(self):self.tmp.cleanup()
    def rev(self):return self.r.open_project()["revision"]
    def test_motion(self):
        p=AnimationProject.create(self.root/"animation","fixture")
        n=self.r.register_native_project(self.rev(),"animation",p.root,managed=True)
        src=self.root/"take.npz";save_npz(src,make_pose(31))
        res=self.r.register_resource(self.rev(),"motion_take",src)
        h=Handoffs(self.r).create(res["resource_id"],1,"animation",n["id"])
        d=execute(self.r,h["request_id"],"animation");self.assertEqual(d["state"],"completed",d)
        self.assertIn(d["result"]["native_id"],p.snapshot()["clips"])
        with self.assertRaises(HubError):execute(self.r,h["request_id"],"animation")
    def test_voice_exact(self):
        p=Facial.create(self.root/"facial")
        n=self.r.register_native_project(self.rev(),"facial",p.root,managed=True)
        src=self.root/"pcm.wav"
        with wave.open(str(src),"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(struct.pack("<h",500)*2400)
        v=Voice();voice=v.add_voice("Narrador","spanish","lola");line=v.add_line(voice["id"],"Fixture");v.commit(line["id"],v.revision(line),{"file":src})
        dest=self.root/"export";m=export(v,dest);v.close()
        wav=dest/m["lines"][0]["path"]
        res=self.r.register_resource(self.rev(),"voice_audio",wav)
        h=Handoffs(self.r).create(res["resource_id"],1,"facial",n["id"])
        d=execute(self.r,h["request_id"],"facial");self.assertEqual(d["state"],"completed",d)
        pp=Facial(p.root);pcm=pp.asset(pp.state()["assets"]["pcm"])
        self.assertEqual(fingerprint(pcm),fingerprint(wav));self.assertEqual(d["result"]["frames"],2400)
    @unittest.skipUnless(shutil.which("blender"),"Blender no disponible")
    def test_rig_native(self):
        src=self.root/"rig.glb"
        subprocess.run(["blender","-b","-t","2","--python",str(ROOT/"multicam_mocap_core/tests/facial_fixture_blender.py"),"--",str(src),"--static"],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT,timeout=90)
        self.assertTrue(src.is_file())
        p=AnimationProject.create(self.root/"animation","fixture")
        f=Facial.create(self.root/"facial")
        rec=self.r.register_resource(self.rev(),"character_rig",src)
        before=fingerprint(src)
        for name,project in (("animation",p),("facial",f)):
            link=self.r.register_native_project(self.rev(),name,project.root,managed=True)
            h=Handoffs(self.r).create(rec["resource_id"],1,name,link["id"])
            d=execute(self.r,h["request_id"],name)
            self.assertEqual(d["state"],"completed",d)
            self.assertTrue(d["result"]["native_id"])
        self.assertEqual(fingerprint(src),before)
        self.assertTrue(p.snapshot()["target"]["rig"]["bones"])
        state=Facial(f.root).state();self.assertIn("mapping",state["assets"])
    def test_relink_and_move(self):
        from PIL import Image
        a=self.root/"asset.png";Image.new("RGB",(2,2)).save(a)
        rec=self.r.register_resource(self.rev(),"asset",a);b=self.root/"relocated.png";a.rename(b)
        with self.assertRaises(HubError):self.r.resolve_resource(rec["resource_id"],1)
        self.r.relink_resource(self.rev(),rec["resource_id"],1,b)
        self.assertEqual(self.r.resolve_resource(rec["resource_id"],1)[1],[b])
        original=self.r.document.path.read_bytes()
        with self.assertRaises(HubError):atomic(self.r.document.path,{"schema":"future"},self.r.document.validator)
        self.assertEqual(original,self.r.document.path.read_bytes())
        if os.name!="nt":
            link=self.root/"link";link.symlink_to(b)
            with self.assertRaises(HubError):local(link)
        with self.assertRaises(HubError):local(str(self.root)+"/../escape")
    def test_interruption(self):
        p=AnimationProject.create(self.root/"animation","fixture")
        n=self.r.register_native_project(self.rev(),"animation",p.root,managed=True)
        src=self.root/"take.npz";save_npz(src,make_pose(31))
        rec=self.r.register_resource(self.rev(),"motion_take",src);hs=Handoffs(self.r)
        h=hs.create(rec["resource_id"],1,"animation",n["id"])
        h=hs.transition(h["request_id"],h["revision"],"accepted")
        h=hs.transition(h["request_id"],h["revision"],"running")
        self.assertEqual(hs.list()[0]["state"],"needs_review")
        with self.assertRaises(HubError):execute(self.r,h["request_id"],"animation")
        self.assertFalse(p.snapshot()["clips"])
    def test_conflict(self):
        a=self.root/"asset.png";a.write_bytes(b"fixture")
        rev=self.rev();rec=self.r.register_resource(rev,"asset",a)
        with self.assertRaises(HubError):self.r.register_resource(rev,"asset",a)
        a.write_bytes(b"changed")
        with self.assertRaises(HubError):self.r.resolve_resource(rec["resource_id"],1)
        with self.assertRaises(HubError):decode(b'{"a":1,"a":2}')
if __name__=="__main__":unittest.main(verbosity=2)
