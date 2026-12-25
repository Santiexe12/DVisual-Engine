"""One real Tk session, synthetic fixtures only; dialog answers supplied deterministically."""
import os,sys,time,tempfile,json,statistics,math
from pathlib import Path
import tkinter as tk
from unittest.mock import patch
from npc_drawer.ui.app import Editor
from npc_drawer.ui.session import Session
from npc_drawer.core.storage import Project
from npc_drawer.behavior.models import node,route,agent
from npc_drawer.exporters.package import read_bundle,export_bundle
from npc_drawer.spatial.masks import manual_polygon
from npc_drawer.core.errors import Job
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
def run():
 import faulthandler
 faulthandler.dump_traceback_later(20,repeat=True)
 def error(*args,**kwargs):raise AssertionError(args)
 patch("tkinter.messagebox.showerror",side_effect=error).start()
 print("Tk session starting",flush=True)
 with tempfile.TemporaryDirectory() as t:
    tmp=Path(t);r=tk.Tk();r.geometry("1366x768");app=Editor(r,tmp/"home");r.geometry("1366x768")
    errors=[]
    r.report_callback_exception=lambda *x:errors.append(x)
    def pump(seconds=.1):
        end=time.monotonic()+seconds
        while time.monotonic()<end:r.update();time.sleep(.005)
        if errors:raise AssertionError(errors)
    def wait():
        end=time.monotonic()+15
        while (app.worker.busy or app.preview_worker.busy or app.render_job) and time.monotonic()<end:pump(.03)
        assert not app.worker.busy and not app.preview_worker.busy and not app.render_job
    # Actual raster import and calibration; no mesh assumed. Draw manual surface on that raster.
    s=Session.create(ROOT/"fixtures/map.png",tmp/"raster.dvworld",{"scale":.25,"units":"meter","origin":[0,0,0]})
    app.set_session(s);print("raster loaded",flush=True);pump();wait();assert app.photo is not None and s.doc.data["units"]=="meter"
    app.tool.set("Área transitable");app.points=[(0,0),(4,0),(4,4),(0,4)]
    with patch("tkinter.simpledialog.askfloat",return_value=0):app.finish()
    print("manual area added",flush=True);pump();wait();assert len(s.doc.data["surfaces"])==1 and app.sid
    app.tool.set("Polilínea")
    for X,Z in [(1,1),(2,1),(3,1)]:
        x,y=app.screen(X,Z);app.canvas.event_generate("<ButtonPress-1>",x=int(x),y=int(y));app.canvas.event_generate("<ButtonRelease-1>",x=int(x),y=int(y));pump(.02)
    with patch("tkinter.simpledialog.askstring",return_value="Ruta visual"):app.finish()
    print("route drawn",flush=True);pump();rid=app.active_route;assert rid and len(s.doc.data["routes"][0]["nodes"])==3
    rr=s.doc.data["routes"][0];ids=[n["id"] for n in rr["nodes"]];app.nodes.selection_set(ids[1]);pump();app.reorder(-1);pump();assert s.doc.data["routes"][0]["nodes"][0]["id"]==ids[1]
    app.undo();pump();assert s.doc.data["routes"][0]["nodes"][0]["id"]==ids[0]
    app.undo(True);pump();assert s.doc.data["routes"][0]["nodes"][0]["id"]==ids[1]
    app.query.set("Ruta visual");pump(.3);assert app.library.exists(rid)
    app.query.set("");pump(.3);app.selected={rid};app.duplicate();pump();assert len(s.doc.data["routes"])==2
    app.tool.set("Pincel zona");app.tab.set("Zonas");app.points=[(1,1),(2,2)]
    with patch("tkinter.simpledialog.askfloat",return_value=.6),patch("tkinter.simpledialog.askstring",return_value="Zona pintada"):app.finish()
    pump();assert len(s.doc.data["zones"])==1
    app.save();wait();assert not s.dirty;assert len(Project(s.project.root).load().data["routes"])==2
    print("T14 raster calibrated, manual surface, real canvas clicks, node table reorder, undo/redo, search, duplicate, paint, save: OK",flush=True)
    # Open full two-floor fixture; simulation and schedule drag operate on actual data.
    p=Project.unpack(ROOT/"fixtures/nd2/warehouse.dvworld.zip",tmp/"warehouse.dvworld");s=Session(p);app.set_session(s);pump();wait()
    ids=json.loads((ROOT/"fixtures/nd2/ids.json").read_text());app.sid=ids["lower"];app.refresh();app.schedule_render();wait()
    app.tab.set("Grupos");app.selected={ids["group"]};app.inspect();app.generate_population();wait();assert any(a.get("group_id")==ids["group"] for a in s.doc.data["agents"])
    app.seed.set("7");app.tick();wait();assert app.sim_report["tick"]==1;app.tick();wait();assert app.sim_report["tick"]==2
    app.clock.set("3600");app.seek();assert app.sim_report["game_seconds"]==3600
    app.draw_timeline();assert app.blocks
    b=app.blocks[0];start=next(e for e in s.doc.data["schedules"][0]["entries"] if e["id"]==b[5])["start"]
    from types import SimpleNamespace
    app.timeline_press(SimpleNamespace(x=(b[0]+b[2])/2,y=b[1]+4));app.timeline_release(SimpleNamespace(x=(b[0]+b[2])/2+900*b[6],y=b[1]+4))
    assert next(e for e in s.doc.data["schedules"][0]["entries"] if e["id"]==b[5])["start"]==(start+900)%86400
    app.validate();wait();assert app.reports;app.save();wait();m=export_bundle(s.doc,tmp/"export",selected=[ids["group"]]);d,_=read_bundle(tmp/"export");assert d["population_groups"][0]["id"]==ids["group"] and d["routes"]
    # Theme + lower resolution, keyboard zoom anchor.
    app.look.store.set_theme("light_studio");app.look.reload();app.look.style(r);app.c=app.look.c;r.geometry("1024x600");pump();wait()
    before=app.world(100,100);app.zoom(100,100,1);pump();wait();assert math.dist(before,app.world(100,100))<=1/app.scale
    app.toggle_panels();pump();wait();app.toggle_panels();pump();wait()
    print("T14 warehouse simulation, population, timeline, resize, theme, zoom, panels, T15 export subset: OK",flush=True)
    if "--recheck" in sys.argv:
        # Targeted recheck after canvas reuse, theme/heatmap and calibration change.
        app.heat.set(True);app.draw();pump()
        assert app.canvas.winfo_width()>250
        app.s.dirty=False;app.close();faulthandler.cancel_dump_traceback_later()
        print("Targeted UI recheck: OK",flush=True)
        return
    # Benchmark once, 10k segments, all in actual model; 1k list rows.
    # Generate 1000 routes each 11 nodes, distributed beyond viewport for culling.
    from npc_drawer.behavior.models import route,node
    src=s.doc.data;pid=ids["small"];sid=ids["bench"]
    routes=[route(f"Benchmark {i:04}",[node([float(i%100)+j*.08,0,30.+(i//100)*4],sid) for j in range(11)],profile_ids=[pid]) for i in range(1000)]
    src["routes"].extend(routes);app.sid=sid;app.build_index();app.tab.set("Rutas");app.query.set("Benchmark");pump(.3);assert len(app.library.get_children())==100
    app.scale=16.;app.ox=-300;app.oy=-470;app.draw();r.update_idletasks()
    timings=[]
    for i in range(40):
        st=time.perf_counter();app.ox=-300+i*2;app.draw();r.update_idletasks();timings.append((time.perf_counter()-st)*1000)
    result={"stage":"ND3","segments":10000,"listed":1000,"page":len(app.library.get_children()),"iterations":len(timings),"p50_ms":statistics.median(timings),"p95_ms":float(np.percentile(timings,95)),"max_ms":max(timings),"viewport":[app.canvas.winfo_width(),app.canvas.winfo_height()],"scope":"canvas pan overlays, Tk update_idletasks, partially visible fixture; background rendered asynchronously","tk":tk.TkVersion,"python":sys.version,"platform":sys.platform}
    print("BENCHMARK "+json.dumps(result),flush=True)
    assert not errors
    app.s.dirty=False;app.close();faulthandler.cancel_dump_traceback_later()
if __name__=="__main__":run()
