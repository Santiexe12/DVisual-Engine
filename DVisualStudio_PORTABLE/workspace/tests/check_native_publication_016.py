import tempfile,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/"multicam_mocap_core/src"),str(ROOT/"multicam_mocap_core/tests"),str(ROOT/"npc_drawer/src")]
from workspace.project_hub.registry import Registry
from workspace.project_hub.native_export import generate
from workspace.project_hub.publication import plan,publish,verify_package
from mocap_core.animation import AnimationProject
from mocap_core.animation.data import save_npz,load_npz
from animation_a_checks import make_pose
from npc_drawer.core.storage import Project as NPC
from npc_drawer.exporters.neutral import read_neutral_map
class Checks(unittest.TestCase):
    def test_animation_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);r=Registry.create_project(root,"Animation");p=AnimationProject.create(root/"a","fixture")
            path=root/"input.npz";save_npz(path,make_pose(31));p.import_take("take",path);p.create_clip("clip","take")
            n=r.register_native_project(0,"animation",p.root,managed=True)
            x=generate(r,n["id"],"canonical",root/"native","clip")
            dest=root/"package";q=plan(r,[(x["resource_id"],1)],"Godot",dest,True);d=publish(r,q["plan_id"])
            self.assertEqual(d,verify_package(dest));self.assertEqual(len(d["items"][0]["files"]),2)
            rel=next(f["path"] for f in d["items"][0]["files"] if f["role"]=="primary")
            self.assertAlmostEqual(float(load_npz(dest/rel)["times_s"][-1]),1.0)
    def test_native_npc_geometry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);r=Registry.create_project(root,"NPC")
            p=NPC.unpack(ROOT/"npc_drawer/fixtures/nd2/warehouse.dvworld.zip",root/"map.dvworld")
            n=r.register_native_project(0,"npc",p.root,managed=True)
            x=generate(r,n["id"],"neutral",root/"native")
            dest=root/"package";q=plan(r,[(x["resource_id"],1)],"Godot",dest,True);d=publish(r,q["plan_id"])
            primary=next(f["path"] for f in d["items"][0]["files"] if f["role"]=="primary")
            data,payload=read_neutral_map((dest/primary).parent)
            self.assertTrue(data["layers"]);self.assertTrue(payload)
if __name__=="__main__":unittest.main(verbosity=2)
