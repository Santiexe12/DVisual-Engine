"""Authorized real fixtures: NPC and Asset/Optimization/Animation secondary paths."""
import sys,tempfile,subprocess,shutil,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/"npc_drawer/src"),str(ROOT/"optimization_core/src"),str(ROOT/"multicam_mocap_core/src")]
from workspace.project_hub.registry import Registry
from workspace.project_hub.handoffs import Handoffs,execute
from npc_drawer.core.storage import Project as NPC
from npc_drawer.exporters.neutral import export_neutral_map
from optimization_core.core import Project as Optimization
class Checks(unittest.TestCase):
    def test_npc_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);r=Registry.create_project(root,"NPC")
            p=NPC.unpack(ROOT/"npc_drawer/fixtures/nd2/warehouse.dvworld.zip",root/"map.dvworld")
            n=r.register_native_project(0,"npc",p.root,managed=True)
            self.assertTrue(n["native_id"])
            r.register_resource(1,"npc_world",p.root/"manifest.json")
            dest=root/"neutral";export_neutral_map(p.load(),dest)
            rec=r.register_resource(2,"npc_bundle",dest/"map.json")
            self.assertGreater(len(rec["file_set"]),2)
            r.resolve_resource(rec["resource_id"],1)
    @unittest.skipUnless(shutil.which("blender"),"Blender no disponible")
    def test_asset_inspection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);r=Registry.create_project(root,"Asset")
            src=root/"rig.glb"
            subprocess.run(["blender","-b","-t","2","--python",str(ROOT/"multicam_mocap_core/tests/facial_fixture_blender.py"),"--",str(src)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT,timeout=90)
            p=Optimization.create(root/"optimization")
            n=r.register_native_project(0,"optimization",p.root,managed=True)
            x=r.register_resource(1,"asset",src);h=Handoffs(r).create(x["resource_id"],1,"optimization",n["id"])
            d=execute(r,h["request_id"],"optimization");self.assertEqual(d["state"],"completed",d)
            self.assertIn(d["result"]["native_id"],p.snapshot()["sources"])
            x=r.register_resource(2,"animation_clip",src);h=Handoffs(r).create(x["resource_id"],1,"asset")
            d=execute(r,h["request_id"],"asset");self.assertEqual(d["state"],"completed",d)
            self.assertEqual(d["result"]["native_id"],str(src))
if __name__=="__main__":unittest.main(verbosity=2)
