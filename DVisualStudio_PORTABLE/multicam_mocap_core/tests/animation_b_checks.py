"""Prueba focal de B. Python, Blender real, GL real; --ui abre ventana Tk si DISPLAY está disponible."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import numpy as np

from animation_a_checks import make_pose
from mocap_core.animation.project import AnimationProject
from mocap_core.animation.data import save_npz,load_npz
from mocap_core.animation.editor.controller import EditorBackend,FrameClock,JobRunner
from mocap_core.animation.editor.mesh import AssetCache,build_scene
from mocap_core.animation.editor.gl import Renderer,Camera,ray_mesh
from mocap_core.animation.editor.timeline_view import spans
from mocap_core.export import engine,blender_runner
from mocap_core.reconstruction.skeleton import INDEX
from mocap_core.reconstruction.orientation import axis_angle,to_quat
from mocap_core.errors import MocapError


def make_project(folder):
    root=Path(folder);asset=root/"Personaje prueba {A} á.fbx"
    engine.make_test_rig(asset,arm_drop_deg=25)
    p=AnimationProject.create(root/"proyecto á","b")
    raw=make_pose(61);q=raw["local_quat_xyzw"].copy()
    for i in range(len(q)):q[i,INDEX["left_arm"]]=to_quat(axis_angle(np.array([0.,0.,1.]),-.35*i/60))
    raw["local_quat_xyzw"]=q;raw.pop("positions_m");raw.pop("global_quat_xyzw")
    source=root/"toma á.npz";save_npz(source,raw); p.import_take("take",source,origin="synthetic")
    p.create_clip("walk","take",name="Movimiento",tags=["prueba"])
    p.inspect_target(asset)
    prop=root/"objeto á.obj";prop.write_text("v -0.08 -0.05 -0.04\nv 0.08 -0.05 -0.04\nv 0 0.10 -0.04\nv 0 0 0.10\nf 1 2 3\nf 1 4 2\nf 2 4 3\nf 3 4 1\n")
    p.set_prop("walk","obj",[{"time_s":0.,"position_m":[.52,.28,.15],"quat_xyzw":[0,0,0,1]},
        {"time_s":2.,"position_m":[.56,.28,.15],"quat_xyzw":[0,0,0,1]}],mesh=prop)
    p.add_contact("walk",{"id":"contact","object_id":"obj","effector":"left_hand","anchor_m":[0,0,0],
        "start_s":.2,"end_s":.9,"blend_s":.08,"weight":1.,"priority":10})
    p.add_marker("walk","marca",.5)
    return p


def headless(p,folder):
    cache=AssetCache();snap=p.snapshot()
    scene=build_scene(p,snap,"walk",cache)
    assert scene.rig_mesh and scene.rig_mesh.groups,scene.warnings
    assert "obj" in scene.prop_meshes,scene.warnings
    assert cache.extractions==2
    mesh=scene.rig_mesh
    a=scene.geometry(0)[0][1].vertices.copy(); b=scene.geometry(30)[0][1].vertices.copy()
    assert np.max(abs(a-b))>.001
    assert scene.pose["editor_local_quat_xyzw"].shape==scene.pose["local_quat_xyzw"].shape
    r=Renderer();cam=Camera();cam.fit(scene.bounds(0))
    w,h=640,420;start=time.perf_counter()
    first=r.draw(scene,0,cam,w,h,read=True); last=r.draw(scene,30,cam,w,h,read=True)
    assert np.mean(abs(first.astype(float)-last.astype(float)))>.04
    # Side-by-side render calls use the same buffers while camera moves, no extraction.
    start=time.perf_counter()
    for i in range(30):
        cam.orbit(1,0);r.draw(scene,i,cam,w,h,read=True)
    elapsed=time.perf_counter()-start
    metrics={"gl":r.version,"device":r.device,"resolution":[w,h],"vertices":len(mesh.vertices),"triangles":len(mesh.triangles),
             "fps_software_loop":30/elapsed,"draw_ms":elapsed/30*1000,"frame_pixels_differ":True}
    r.close()
    cam.fit(scene.bounds(10))
    prop=scene.geometry(10)[1][1]
    origin=prop.vertices.mean(0)+np.array([0.,0.,1.]);distance=ray_mesh(origin,np.array([0.,0.,-1.]),prop.vertices,prop.triangles)
    assert distance is not None
    # Not a new extraction when only clip metadata/revision changes.
    p.duplicate("walk","copy");p.transform("copy","trim",start_s=.2,end_s=1.8)
    p.split("copy",.8,"left","right");p.join("left","right","join",fade_s=.10)
    assert len(spans(p.snapshot()["clips"]["join"]["timeline"],p.snapshot()["takes"]))==2
    p.undo();assert "join" not in p.snapshot()["clips"];p.redo()
    try:
        p.guard_revision(snap["revision"]);p.add_marker("walk","stale",.3)
        raise AssertionError("Guardia de revisión no actuó")
    except MocapError as e:assert e.code=="REVISION_CHANGED"
    p=AnimationProject(p.root); scene2=build_scene(p,p.snapshot(),"walk",cache)
    assert cache.extractions==2
    assert np.allclose(scene2.pose["rig_heads_world_m"],scene.pose["rig_heads_world_m"])
    result=EditorBackend().export(p.root,p.snapshot()["revision"],"walk",scene2.report["fingerprint"],Path(folder)/"export","glb")
    exported=load_npz(Path(folder)/"export"/"walk.motion.npz")
    assert np.array_equal(scene2.pose["rig_heads_world_m"],exported["rig_heads_world_m"])
    assert np.array_equal(scene2.pose["prop_obj_matrix"],exported["prop_obj_matrix"])
    metrics["export_validation"]=result["report"]["validation"]
    metrics["preview_export_exact"]=True
    metrics["asset_extractions"]=cache.extractions
    c=FrameClock();c.load(scene2.times,False,30);c.play(now=0)
    assert c.tick(.55)==16 and c.tick(1.1)==33 and c.tick(8)==60 and not c.running
    c.load(scene2.times,True,30);c.play(now=0);assert c.tick(2.2)==5
    j=JobRunner();j.start(lambda cancelled,progress:wait_cancel(cancelled))
    j.cancel();deadline=time.monotonic()+3
    while not (out:=j.poll()) and time.monotonic()<deadline:time.sleep(.01)
    assert out==(True,"cancelled")
    return metrics


def wait_cancel(cancelled):
    while not cancelled():time.sleep(.005)
    return "cancelled"


def ui_test(p,folder):
    import tkinter as tk
    from mocap_core.animation.editor.ui import Editor
    from tkinter import messagebox
    # Noninteractively capture any unexpected messagebox rather than block.
    problems=[]
    messagebox.showerror=lambda title,msg,**k:problems.append(msg)
    messagebox.showwarning=lambda title,msg,**k:problems.append(msg)
    host=tk.Tk();host.withdraw()  # Motion owns the default interpreter
    window=tk.Tk();window.geometry("1340x820")
    app=Editor(window,initial_project=p.root)
    def until_done():
        deadline=time.monotonic()+60
        while app.runner.active and time.monotonic()<deadline:window.update();time.sleep(.01)
        assert not app.runner.active
        window.update()
        assert not problems,problems
        assert app.state and not app.state.error,app.state.error
    until_done()
    assert app.viewport.renderer is not None,app.viewport.failure
    assert app.v["time"]._tk is window.tk and app.viewport.status._tk is window.tk
    assert app.play_button.winfo_ismapped() and app.play_button.winfo_width()>50
    assert app.tree.winfo_width()>100 and app.tabs.winfo_width()>200
    app.seek(12);window.update();assert app.clock.frame==12
    app.select_joint("left_arm");app.v["delta_z"].set("10");app.add_key(False);until_done()
    assert any(x["kind"]=="keyframes" for x in app.clip()["operations"])
    app.undo();until_done()
    app.redo();until_done()
    app.timeline.set_range(.1,1.1);app.trim_selected();until_done()
    assert len(app.state.scene.times)==31
    app.toggle();start=time.monotonic()
    while time.monotonic()-start<.65:window.update();time.sleep(.005)
    app.toggle();window.update()
    assert app.clock.frame>0
    app.viewport.fit("left_hand");app.viewport.camera.orbit(10,-4);app.viewport.request();window.update()
    app.viewport.fit("body");window.update()
    output=app.viewport.diagnostic()
    output["ui_frame"]=app.clock.frame;output["ui_geometry"]=window.geometry()
    if os.getenv("DVISUAL_SCREENSHOT"):
        from PIL import ImageGrab
        window.update_idletasks();time.sleep(.15);window.update()
        try:ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).save(os.environ["DVISUAL_SCREENSHOT"])
        except Exception as e:output["screenshot_error"]=str(e)
    app.finish_close();host.destroy()
    p=AnimationProject(p.root);assert p.snapshot()["clips"]["walk"]["timeline"]["kind"]=="trim"
    return output


def main():
    ap=argparse.ArgumentParser();ap.add_argument("--ui",action="store_true");ap.add_argument("--ui-only",action="store_true");args=ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="DVisual B {prueba} á ") as folder:
        p=make_project(folder)
        metrics={} if args.ui_only else headless(p,folder)
        if args.ui or args.ui_only:metrics["ui"]=ui_test(p,folder)
        print(json.dumps(metrics,indent=2,ensure_ascii=False))
if __name__=="__main__":main()
