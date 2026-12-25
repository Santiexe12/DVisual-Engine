"""ND2 acceptance: real ND1 imported geometry and small synthetic data."""
import copy,math,json,os,subprocess,sys,tempfile,time,random,unittest
from pathlib import Path
from collections import Counter
from npc_drawer.core.models import MapDocument,uid
from npc_drawer.core.errors import NDError,Job
from npc_drawer.core.storage import Project,reconcile
from npc_drawer.core.safeio import canonical
from npc_drawer.importers.registry import import_map
from npc_drawer.behavior.models import *
from npc_drawer.behavior.routes import RouteEditor,index_routes,route_report,next_node,export_routes,import_routes
from npc_drawer.behavior.geometry import Region,paint_mask
from npc_drawer.behavior.conditions import evaluate,registry,validate_condition
from npc_drawer.behavior.schedules import choose,conflicts
from npc_drawer.behavior.population import generate,ZoneSampler
from npc_drawer.behavior.reservations import ReservationPool
from npc_drawer.behavior.simulation import Simulation
from npc_drawer.navigation.planner import NavigationProvider,PathQueue
from npc_drawer.navigation.types import PathRequest,Status
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"fixtures/nd2"))
from fixture import build,rect_geom
class ND2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base,cls.ids=build()
    @classmethod
    def tearDownClass(cls):cls.base.close()
    def setUp(self):
        self.doc=MapDocument(copy.deepcopy(self.base.data),dict(self.base.payloads),self.base.limits);self.d=self.doc.data;self.ids=self.__class__.ids
    def nav(self):
        n=NavigationProvider(self.doc);n.update({"alarm":False});return n
    def q(self,n,a,b,s="lower",e=None,p="small",partial=True,portal=None):
        return n.query(PathRequest(tuple(a),tuple(b),self.ids[s],self.ids[e or s],self.ids[p],n.state.revision,allow_partial=partial,required_portal=portal))
    def test_T07_edit_shared_undo_split_merge_and_csv(self):
        id=self.ids["route"];ed=RouteEditor(self.doc);before=copy.deepcopy(self.d["routes"][0]);nids=[n["id"] for n in before["nodes"]]
        self.assertGreaterEqual(len(index_routes(self.d)[id]),4)
        ed.reorder(id,nids[::-1]);self.assertEqual([n["id"] for n in self.d["routes"][0]["nodes"]],nids[::-1]);self.assertTrue(ed.history.undo());self.assertEqual(self.d["routes"][0],before)
        ed.patch_nodes(id,[nids[1]],{"wait":2,"action_enter":"work"});self.assertEqual(self.d["routes"][0]["nodes"][1]["wait"],2);ed.history.undo()
        with self.assertRaises(NDError):ed.split(id,1)
        new=ed.split(id,1,"expand_lists");self.assertIn(new,self.d["agents"][0]["route_ids"]);self.assertEqual(len(self.d["routes"][0]["nodes"]),2)
        ed.merge(id,new,True);self.assertNotIn(new,self.d["agents"][0]["route_ids"]);self.assertEqual(len(self.d["routes"][0]["nodes"]),4);ed.history.undo();ed.history.undo()
        self.assertEqual(self.d["routes"][0],before);self.assertEqual(self.d["agents"][0]["route_ids"],[id]);ed.history.redo();ed.history.undo()
        copy_id=ed.duplicate(id);duplicate=next(r for r in self.d["routes"] if r["id"]==copy_id);self.assertTrue(set(nids).isdisjoint(n["id"] for n in duplicate["nodes"]))
        raw=export_routes(self.doc,"json",[id]);imported=import_routes(self.doc,raw);self.assertEqual(len(imported),1)
        csvraw=export_routes(self.doc,"csv",[id]);imported=import_routes(self.doc,csvraw,"csv");self.assertEqual(len(imported),1);self.doc.validate()
        with self.assertRaises(NDError):ed.delete(id,False)
        self.assertTrue(ed.history.report()["bytes"]<64*1024**2)
    def test_T07_snap_simplify_preserves_stop_and_transactions(self):
        ed=RouteEditor(self.doc);nav=self.nav();sid=self.ids["lower"]
        ns=[node([2.5,0,2.5],sid),node([3.5,0,2.5],sid,wait=1),node([4.5,.1,2.5],sid),node([5.5,0,2.5],sid)]
        rid=ed.add(route("free path",ns));report=ed.snap(rid,[ns[2]["id"]],nav,self.ids["small"],.2);self.assertAlmostEqual(report[0]["distance"],.1)
        result=ed.simplify(rid,.05,nav,self.ids["small"]);self.assertTrue(result["changed"]);r=next(r for r in self.d["routes"] if r["id"]==rid);self.assertIn(ns[1]["id"],[n["id"] for n in r["nodes"]])
        ed.history.undo();self.assertEqual(len(next(r for r in self.d["routes"] if r["id"]==rid)["nodes"]),4)
        moving=ed.freehand("traço",[[2.5,0,2.5],[6.5,0,2.5]],sid,provider=nav,profile_id=self.ids["small"])
        self.assertEqual(len(next(r for r in self.d["routes"] if r["id"]==moving)["nodes"]),2)
    def test_T08_wall_gap_profile_radius_no_corner_cut(self):
        n=self.nav();a=(2.5,0,2.5);b=(16.5,0,2.5)
        ok=self.q(n,a,b);self.assertEqual(ok.status,Status.OK);self.assertFalse(n.segment_valid(a,b,self.ids["lower"],self.ids["small"]))
        for x,y in zip(ok.waypoints,ok.waypoints[1:]):self.assertTrue(n.segment_valid(x.position,y.position,x.surface_id,self.ids["small"]))
        for w in ok.waypoints:
            if 9<=w.position[0]<10:self.assertTrue(5<=w.position[2]<=6)
        partial=self.q(n,a,b,p="large");self.assertEqual(partial.status,Status.PARTIAL);self.assertNotEqual(partial.waypoints[-1].position,b)
        self.assertEqual(self.q(n,a,b,p="large",partial=False).status,Status.UNREACHABLE)
        g=self.d["nav_grids"][0];g["cells"]=[[1,1,0,3,"land"],[2,2,0,3,"land"]];n=self.nav()
        self.assertNotEqual(self.q(n,(1.5,0,1.5),(2.5,0,2.5),partial=False).status,Status.OK)
    def test_T08_mesh_corridor_geometry_and_clearance(self):
        n=self.nav();r=self.q(n,(33.5,0,1.5),(38.5,0,1.5),"mesh_l");self.assertEqual(r.status,Status.OK,r.reason)
        self.assertGreater(r.length,5);self.assertFalse(n.segment_valid((33.5,0,1.5),(38.5,0,1.5),self.ids["mesh_l"],self.ids["small"]))
        for a,b in zip(r.waypoints,r.waypoints[1:]):self.assertTrue(n.segment_valid(a.position,b.position,a.surface_id,self.ids["small"]), (a,b))
    def test_T09_island_bridge_portal_revision(self):
        n=self.nav();a=(6.5,0,5.5);b=(12.5,3,5.5);oldreq=PathRequest(a,b,self.ids["lower"],self.ids["bridge"],self.ids["small"],n.state.revision)
        yes=n.query(oldreq);self.assertEqual(yes.status,Status.OK);self.assertEqual([w.portal_id for w in yes.waypoints if w.portal_id],[self.ids["door"]])
        n.update(portals={self.ids["door"]:False});self.assertEqual(n.query(oldreq).status,Status.STALE)
        self.assertEqual(self.q(n,a,b,"lower","bridge").status,Status.UNREACHABLE)
        self.assertEqual(self.q(n,(2.5,0,2.5),(25.5,0,1.5),"lower","island").status,Status.UNREACHABLE)
        n.update(portals={self.ids["door"]:True});self.assertEqual(self.q(n,a,b,"lower","bridge").status,Status.OK)
        # Same XZ but different floor, no implicit crossing without link.
        n.update(portals={self.ids["door"]:False});self.assertEqual(self.q(n,(7.5,0,5.5),(7.5,3,5.5),"lower","bridge").status,Status.UNREACHABLE)
    def test_T09_simulation_portal_actual_crossing(self):
        self.d["agents"][0]["route_ids"]=[self.ids["bridge_route"]];self.d["agents"][0]["position"]=[6.5,0,5.5]
        self.d["agents"]=self.d["agents"][:1];sim=Simulation(self.doc,seed=7);sim.set_portal(self.ids["door"],False);r=sim.run(2.)
        self.assertEqual(r["agents"][0]["surface_id"],self.ids["lower"]);self.assertEqual(r["metrics"].get("portals_crossed",0),0)
        sim.set_portal(self.ids["door"],True);r=sim.run(8.)
        self.assertEqual(r["metrics"].get("portals_crossed",0),1);self.assertEqual(r["agents"][0]["surface_id"],self.ids["bridge"]);self.assertGreaterEqual(r["agents"][0]["position"][1],2.99)
    def test_T10_zone_dynamic_population_and_weighted_branch(self):
        n=self.nav();a=(2.5,0,5.5);b=(15.5,0,5.5)
        self.assertEqual(self.q(n,a,b).status,Status.OK);n.update({"alarm":True});self.assertNotEqual(self.q(n,a,b).status,Status.OK)
        n.update({"alarm":False});report=generate(self.doc,n,self.ids["group"],seed=24,commit=False);again=generate(self.doc,n,self.ids["group"],seed=24,commit=False)
        self.assertEqual(report,again);g=report["groups"][0];self.assertEqual(g["generated"],4);self.assertEqual(g["unassigned_home"],2);self.assertEqual(g["unassigned_work"],3)
        old=copy.deepcopy(self.d["agents"]);generate(self.doc,n,self.ids["group"],seed=24);self.assertEqual(self.d["agents"][:2],old)
        nids=[node([x,0,5.5],self.ids["lower"]) for x in (2.5,3.5,4.5)]
        r=route("weighted",nids,"weighted_patrol");r["segments"].append(segment(nids[0]["id"],nids[2]["id"],weight=8,condition={"key":"alarm","op":"eq","value":False}))
        def choices(seed):
            rng=random.Random(seed);return [next_node(r,nids[0]["id"],1,rng,{"alarm":False},registry())[0] for _ in range(60)]
        self.assertEqual(choices(9),choices(9));self.assertGreater(choices(9).count(nids[2]["id"]),choices(9).count(nids[1]["id"]))
        self.assertEqual(next_node(r,nids[0]["id"],1,random.Random(9),{"alarm":True},registry())[0],nids[1]["id"])
        mask=paint_mask([(1,1),(3,1)],.5,.6);reg=Region(mask);self.assertTrue(reg.contains((2,1)));self.assertFalse(reg.contains((8,8)))
        edited=paint_mask([(2,1)],.5,.6,erase=True,previous=mask);self.assertFalse(Region(edited).contains((2,1)))
        with self.assertRaises(NDError):Region({"type":"polygon","outer":[[0,0],[2,2],[0,2],[2,0]]})
    def test_T11_schedule_midnight_dsl_priority_and_resume(self):
        sc=self.d["schedules"][0];keys=registry();ctx={"alarm":False}
        self.assertEqual(choose(sc,23*3600,ctx,keys)["target_type"],"route");self.assertEqual(choose(sc,86400+1800,ctx,keys)["target_type"],"route")
        self.assertEqual(choose(sc,86400+3600,ctx,keys)["target_type"],"interaction");self.assertIsNone(choose(sc,86400+3*3600,ctx,keys));self.assertEqual(len(conflicts(sc)),1)
        self.assertIsNone(evaluate({"key":"alarm","op":"eq","value":True},{},keys));self.assertFalse(evaluate({"all":[False,{"key":"alarm","op":"eq","value":True}]},{},keys))
        with self.assertRaises(NDError):validate_condition({"exec":"os.system('x')"},keys)
        self.d["agents"]=self.d["agents"][:1];sim=Simulation(self.doc,seed=8);sim.run(1.5)
        sim.set_context({"alarm":True});sim.run(2.);self.assertTrue(any(e["event"]=="event_start" for e in sim.timeline));self.assertEqual(sim.states[self.ids["a"]].intent[0],"event")
        sim.set_context({"alarm":False});r=sim.run(3.);self.assertTrue(any(e["event"]=="task_resumed" for e in r["timeline"]));self.assertEqual(sim.states[self.ids["a"]].intent[0],"default")
        p=sim.states[self.ids["a"]].position;sim.skip_time(86400+123);self.assertEqual(sim.states[self.ids["a"]].position,p)
    def test_T12_reservation_fairness_timeout_and_interaction_sim(self):
        pool=ReservationPool(1,2.,.5)
        self.assertEqual(pool.request("a",0),"GRANTED");self.assertEqual(pool.request("b",0),"QUEUED");self.assertEqual(pool.request("c",0),"QUEUED")
        pool.release("a",.1);self.assertEqual(pool.status("b",.3),"QUEUED");self.assertEqual(pool.status("b",.6),"GRANTED");self.assertEqual(pool.status("c",2.1),"EXPIRED");self.assertEqual(pool.max_occupancy,1)
        for a in self.d["agents"]:
            a["route_ids"]=[];a["interaction_id"]=self.ids["seat"];a["position"]=[3.5,0,6.5]
        sim=Simulation(self.doc,seed=2);r=sim.run(3.)
        self.assertEqual(r["metrics"].get("interactions_completed"),2);self.assertEqual(r["interactions"][self.ids["seat"]]["peak_occupied"],1);self.assertGreaterEqual(r["metrics"].get("interaction_queued",0),1)
    def test_T12_no_access_no_teleport_uncalibrated(self):
        p=self.d["profiles"][0];p["fallback"]="disable"
        a=self.d["agents"][0];r=route("island",[node([25.5,0,1.5],self.ids["island"]),node([26.5,0,1.5],self.ids["island"])]);self.d["routes"].append(r);a["route_ids"]=[r["id"]];self.d["agents"]=[a]
        sim=Simulation(self.doc,5);res=sim.run(2.);self.assertEqual(res["agents"][0]["position"],tuple(a["position"]));self.assertEqual(res["agents"][0]["surface_id"],a["surface_id"]);self.assertEqual(res["agents"][0]["state"],"INACTIVE")
        # Uncalibrated real ND1 map preserves route intent, no metric qualification.
        visual=import_map(ROOT/"fixtures/map.png")
        from npc_drawer.spatial.masks import manual_polygon
        l=manual_polygon(visual,[[0,0],[5,0],[5,5],[0,5]],"walkable");init(visual);sid=l["surface_ids"][0];prof=profile();visual.data["profiles"]=[prof]
        rr=route("intent",[node([1,0,1],sid),node([2,0,2],sid)]);visual.data["routes"]=[rr]
        nav=NavigationProvider(visual);report=route_report(visual,rr,prof["id"],nav);self.assertFalse(report["valid"]);self.assertIsNone(report["duration_s"]);visual.close()
    def test_T13_queue_seed_snapshot_and_cancellation(self):
        nav=self.nav();q=PathQueue(nav,max_pending=1,max_waiters=2,queries_per_tick=1)
        req=PathRequest((2.5,0,5.5),(6.5,0,5.5),self.ids["lower"],self.ids["lower"],self.ids["small"],nav.state.revision)
        self.assertTrue(q.request("a",req));self.assertTrue(q.request("b",req));self.assertFalse(q.request("c",req));self.assertEqual(len(q.pending),1)
        rs=q.step();self.assertEqual(rs["a"],rs["b"]);self.assertEqual(nav.query_count,1)
        a=Simulation(self.doc,19);b=Simulation(self.doc,19);ra=a.run(2.);rb=b.run(2.);self.assertEqual(ra["agents"],rb["agents"]);self.assertEqual(ra["timeline"],rb["timeline"])
        snap=a.snapshot();r1=a.run(1.);a.restore(snap);r2=a.run(1.);self.assertEqual(r1["agents"],r2["agents"]);self.assertEqual(r1["timeline"],r2["timeline"])
        job=Job();job.progress=lambda phase,n,t:job.cancel() if phase=="simulate" else None
        sim=Simulation(self.doc,2,job=job);res=sim.run(1.);self.assertTrue(res["cancelled"]);self.assertEqual(res["pending_paths"],0)
        self.assertEqual(nav.query(req,job).status,Status.CANCELLED)
    def test_T08_navmesh_area_tags_and_roof_clearance(self):
        # ND1 neutral fixture actually contains one polygon with area 2.
        d=import_map(ROOT/"fixtures/map.dvmap");init(d)
        permitted=profile("area2",radius=.08,area_tags=["area:2"]);denied=profile("area9",radius=.08,area_tags=["area:9"])
        d.data["profiles"]=[permitted,denied];d.validate();nav=NavigationProvider(d);sid=d.data["surfaces"][0]["id"]
        self.assertEqual(nav.query(PathRequest((.25,0,.25),(.75,0,.75),sid,sid,permitted["id"],nav.state.revision)).status,Status.OK)
        self.assertNotEqual(nav.query(PathRequest((.25,0,.25),(.75,0,.75),sid,sid,denied["id"],nav.state.revision)).status,Status.OK);d.close()
        # A low ceiling must exclude a tall agent even where horizontal clearance exists.
        for cell in self.d["nav_grids"][0]["cells"]:
            if cell[:2]==[5,5]:cell[3]=.5
        nav=self.nav();self.assertIsNone(nav.snap((5.5,0,5.5),self.ids["lower"],self.ids["small"],.01))
    def test_T10_behavior_reimport_and_virtualization(self):
        new=import_map(ROOT/"fixtures/nd2/warehouse.dvmap")
        reconcile(self.doc,new)
        self.assertEqual(new.data["agents"],self.doc.data["agents"]);self.assertEqual(new.data["population_groups"],self.doc.data["population_groups"])
        self.assertEqual(new.data["nav_grids"],self.doc.data["nav_grids"]);self.assertEqual(new.data["portals"],self.doc.data["portals"])
        new.close()
        sim=Simulation(self.doc,3,interest_center=(0,0),interest_radius=1.);r=sim.run(.5)
        self.assertEqual(r["virtualized"],2);self.assertEqual(r["navigation"]["queries"],0);self.assertEqual(r["population_unassigned"],4)
        sim.interest_radius=100.;r=sim.run(.5);self.assertEqual(r["virtualized"],0);self.assertEqual(r["active"],2)
    def test_CLI_nd2_project_neutral_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);p=Project(root/"project.dvworld");p.save(self.doc);context=root/"context.json";context.write_text('{"alarm":false}')
            def cli(*args):
                out=subprocess.run([sys.executable,"-m","npc_drawer",*map(str,args)],capture_output=True,text=True,timeout=30)
                self.assertEqual(out.returncode,0,out.stderr);return json.loads(out.stdout)
            self.assertTrue(cli("route","validate",p.root,"--route-id",self.ids["route"],"--profile",self.ids["small"],"--context",context)["valid"])
            path=root/"routes.json";cli("route","export",p.root,path);cli("route","import",p.root,path)
            cli("behavior","export",p.root,root/"behavior.json");self.assertTrue((root/"behavior.json").exists())
            addon=profile("CLI new profile");bundle=root/"addition.json";bundle.write_bytes(canonical({"schema":"dvbehavior","schema_version":1,"units":"meter","profiles":[addon]}))
            self.assertEqual(cli("behavior","apply",p.root,bundle)["counts"]["profiles"],4)
            res=cli("population","generate",p.root,"--seed",9,"--output",root/"population.json");self.assertEqual(res["total_generated"],4)
            report=cli("simulate",p.root,"--seed",9,"--duration",1,"--output",root/"sim.json");self.assertEqual(report["configured"],6);self.assertTrue(json.loads((root/"sim.json").read_text())["timeline"])
            self.assertEqual(cli("diagnostics","--project",p.root)["stage"],"ND2")
            out=root/"neutral";cli("export-neutral-map",p.root,out)
            from npc_drawer.exporters.neutral import read_neutral_map
            d,_=read_neutral_map(out);self.assertEqual(d["stage"],"ND2_behavior_preview");self.assertEqual(len(d["agents"]),6)
            self.assertEqual(d["routes"],p.load().data["routes"])
if __name__=="__main__":unittest.main(verbosity=2)
