"""ND3 contracts T15–T17; no unrelated module suites."""
import copy,hashlib,json,os,tempfile,unittest,sys
from pathlib import Path
from unittest.mock import patch
from npc_drawer.core.storage import Project
from npc_drawer.core.errors import NDError,Job
from npc_drawer.core.safeio import canonical
from npc_drawer.ui.session import Session
from npc_drawer.exporters.package import export_bundle,read_bundle,subset
from npc_drawer.behavior.models import node,route
ROOT=Path(__file__).resolve().parents[1]
class ND3(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.tmp=Path(self.t.name)
        self.p=Project.unpack(ROOT/"fixtures/nd2/warehouse.dvworld.zip",self.tmp/"map.dvworld")
        self.s=Session(self.p);self.ids=json.loads((ROOT/"fixtures/nd2/ids.json").read_text())
    def test_T15_revision_cancel_failure_and_recover(self):
        s=self.s;p=self.p;before=p.token()
        rid=s.add_route("ND3 edit",[[2.5,0,5.5],[3.5,0,5.5]],self.ids["lower"],snap=True)
        j=Job();j.cancel()
        with self.assertRaises(NDError):s.save(j)
        self.assertEqual(before,p.token())
        import npc_drawer.core.storage as st
        real=st.atomic_write
        def diskfull(path,data):
            if Path(path).name=="manifest.json":raise OSError("simulated disk full")
            return real(path,data)
        with patch.object(st,"atomic_write",diskfull):
            with self.assertRaises(OSError):s.save()
        self.assertEqual(p.token(),before);self.assertTrue(s.dirty)
        rev=s.save();self.assertFalse(s.dirty);self.assertIn(rid,[r["id"] for r in p.load().data["routes"]])
        p.restore(1,p.token());self.assertNotIn(rid,[r["id"] for r in p.load().data["routes"]])
        self.assertTrue(p.recover())
        with self.assertRaises(NDError):s.save()
    def test_T15_snapshot_edit_during_save_and_zone_undo(self):
        s=self.s;d=s.snapshot();g=s.generation;id=s.brush("Nueva",[(1,1),(2,2)],self.ids["lower"],.5)
        rev=s.save_snapshot(d,s.token,Job());s.saved(g,rev)
        self.assertTrue(s.dirty);self.assertFalse(any(z["id"]==id for z in self.p.load().data["zones"]))
        self.assertTrue(s.undo());self.assertTrue(s.undo(True));s.save();self.assertTrue(any(z["id"]==id for z in self.p.load().data["zones"]))
    def test_T15_calibrate_after_import_and_undo(self):
        s=Session.create(ROOT/"fixtures/map.png",self.tmp/"raster.dvworld")
        self.assertEqual(s.doc.data["units"],"map_unit")
        s.calibrate_planar(.5,30,[2,0,-3])
        self.assertEqual(s.doc.data["units"],"meter")
        self.assertTrue(s.undo());self.assertEqual(s.doc.data["units"],"map_unit")
        self.assertTrue(s.undo(True));self.assertEqual(s.doc.data["units"],"meter")
        s.save();self.assertEqual(s.project.load().data["transform"],s.doc.data["transform"])
    def test_T15_subset_dependencies(self):
        d=subset(self.s.doc,[self.ids["group"]]);d.validate()
        self.assertEqual([self.ids["group"]],[g["id"] for g in d.data["population_groups"]])
        self.assertIn(self.ids["small"],[p["id"] for p in d.data["profiles"]])
        self.assertIn(self.ids["route"],[r["id"] for r in d.data["routes"]])
        self.assertIn(self.ids["spawn"],[z["id"] for z in d.data["zones"]])
    def test_T16_roundtrip_schema_hash_diff_and_production_block(self):
        d=self.s.doc;path=self.tmp/"export";manifest=export_bundle(d,path,selected=[self.ids["group"]])
        a,payloads=read_bundle(path);self.assertEqual(a["transform"],d.data["transform"])
        rr=next(r for r in a["routes"] if r["id"]==self.ids["route"])
        old=next(r for r in d.data["routes"] if r["id"]==rr["id"])
        self.assertEqual(rr,old)
        self.assertEqual(manifest["mode"],"draft")
        from jsonschema import Draft202012Validator
        Draft202012Validator(json.loads((ROOT/"schemas/dvnav.schema.json").read_text())).validate(a)
        self.s.behavior("rename",lambda:self.s.routes.metadata(rr["id"],{"name":"Changed"}))
        export_bundle(d,self.tmp/"new-export",selected=[self.ids["group"]],previous=path)
        changes=json.loads((self.tmp/"new-export/changes.json").read_text())
        self.assertIn(rr["id"],changes["modified"])
        (path/"routes.json").write_text("[]")
        with self.assertRaises(NDError):read_bundle(path)
        # Route crosses disconnected island.
        s=self.ids["lower"];b=self.ids["island"];r=route("Disconnected",[node([2.5,0,5.5],s),node([25.5,0,2.5],b)],profile_ids=[self.ids["small"]])
        self.s.add("routes",r)
        with self.assertRaises(NDError):export_bundle(d,self.tmp/"bad",selected=[r["id"]],production=True,accept_warnings=True)
        self.assertFalse((self.tmp/"bad").exists())
        j=Job();j.cancel()
        with self.assertRaises(NDError):export_bundle(d,self.tmp/"cancelled",job=j)
        self.assertFalse((self.tmp/"cancelled").exists())
    def test_T17_registration_migration_launch(self):
        sys.path.insert(0,str(ROOT.parent))
        import launcher
        from workspace.model import Store
        from workspace.custom import defaults
        p=self.tmp/"workspace.json";old=defaults();old["studio_order"].remove("npc");old["tiles"].pop("npc");old["tiles"]["motion"]["accent"]="#123456";old["font_scale"]=125
        p.write_text(json.dumps({"schema":2,"theme":"graphite","layout":old}))
        s=Store(p);self.assertEqual(s.state["layout"]["tiles"]["motion"]["accent"],"#123456")
        self.assertEqual(s.state["layout"]["font_scale"],125)
        self.assertEqual(s.state["layout"]["studio_order"][-1],"npc");s.save()
        self.assertEqual(Store(p).state,s.state)
        a,cwd,env=launcher.launch_spec("npc","posix");self.assertEqual(a[-2:],["-m","npc_drawer.ui"])
        self.assertEqual(cwd,ROOT);self.assertEqual([Path(part) for part in env["PYTHONPATH"].split(os.pathsep)],[ROOT.parent,ROOT/"src"])
        a,cwd,env=launcher.launch_spec("npc","nt");self.assertEqual(a[-1],"ABRIR_EDITOR.bat");self.assertTrue((cwd/a[-1]).exists())
        self.assertEqual(set(launcher.MODULES), {"character","motion","animation","facial","optimization","asset","folder_optimizer","npc","voice"})
if __name__=="__main__":unittest.main()
