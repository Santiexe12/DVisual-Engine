"""F2 targeted integration: source clock, geometry, revisions, GL, export and cleanup."""
from __future__ import annotations
import json,os,shutil,subprocess,time,wave
from pathlib import Path
import numpy as np
import pytest
from mocap_core.facial import api,audio,edits,Project,Job
from mocap_core.facial.editor.session import Session,Jobs
from mocap_core.facial.editor.preview import nearest
from mocap_core.animation.editor.gl import Renderer,Camera

def test_edits_audio_cuts_history(tmp_path):
    p=Project.create(tmp_path/"proyecto {á}");edits.neutral_track(p,2)
    edits.assign_key(p,"jawOpen",.3,.2);edits.assign_key(p,"jawOpen",1.3,1.)
    edited=p.revision
    tr,_=api.compute(p);assert abs(tr.weights[nearest(tr.times_ns,.8e9),tr.channels.index("jawOpen")]-.6)<.03
    p.move(-1);tr2,_=api.compute(p);assert tr2.weights[nearest(tr2.times_ns,.8e9),tr2.channels.index("jawOpen")]<.1
    p.move(1);assert p.revision==edited
    cue=tmp_path/"cues.json";cue.write_text(json.dumps({"schema":1,"transcript":"a e","cues":[{"start":.1,"end":.6,"label":"A"},{"start":1.,"end":1.5,"label":"E"}]}))
    api.import_cues(p,cue)
    wav=tmp_path/"voice.wav"
    with wave.open(str(wav),"wb") as f:
        f.setparams((1,2,16000,0,"NONE","not compressed"));x=np.sin(np.arange(32000)/16000*2*np.pi*160)*15000;f.writeframes(x.astype("<i2").tobytes())
    api.import_audio(p,wav)
    api.align(p,mouth_mode="cues",audio_offset_s=.1,cuts=[[.2,.7],[1,1.5]])
    s=Session();s.open(p.root);snap=s.snapshot(Job())
    assert snap.duration==pytest.approx(1,abs=.04)
    assert snap.waveform.shape[1]==2 and snap.audio_path.is_file()
    assert snap.cues["transcript"]=="a e"
    assert edits.output_to_source(.65,[[.2,.7],[1,1.5]])==pytest.approx(1.15)
    assert snap.track.weights[:,snap.track.channels.index("viseme_E")].max()>.8
    assert snap.track.weights[:,snap.track.channels.index("jawOpen")].max()>.5
    path=snap.audio_path;s.close();assert not path.exists()
    s=Session();s.open(p.root);assert s.snapshot(Job()).revision==p.revision;s.close()

@pytest.mark.skipif(not shutil.which("blender"),reason="Blender absent")
def test_real_morph_skin_gl_roundtrip(tmp_path):
    fixture=Path(__file__).with_name("facial_fixture_blender.py")
    source=tmp_path/"rig {á}.glb"
    subprocess.run(["blender","-b","--factory-startup","--python-exit-code","5","--python",str(fixture),"--",str(source),"--bone"],check=True,stdout=subprocess.DEVNULL)
    s=Session();s.open(tmp_path/"test {á}",True);p=s.project
    api.map_target(p,source);edits.neutral_track(p,2)
    info=json.loads(p.asset(p.state()["assets"]["rig"]).read_text());body=next(k for k,v in info["clips"].items() if any(x["owner"].startswith("object:") for x in v));s.set_clip(body,Job())
    snap=s.snapshot(Job());assert snap.scene is not None,snap.warnings
    profile=snap.mapping;edits.save_mapping(p,profile)
    edits.assign_key(p,"jawOpen",0,0);edits.assign_key(p,"jawOpen",1,1);edits.assign_key(p,"jawOpen",2,0)
    snap=s.snapshot(Job());scene=snap.scene
    scene.configure(snap.track,snap.rig,snap.mapping)
    i=nearest(scene.times,1);scene.set_original(True);a=scene.geometry(i)[0][1].vertices.copy()
    scene.set_original(False);b=scene.geometry(i)[0][1].vertices.copy()
    assert np.max(abs(b-a))>.05
    a0=scene.geometry(0)[0][1].vertices.copy();a2=scene.geometry(len(scene.times)-1)[0][1].vertices.copy()
    assert np.max(abs(a2-a0))>.5
    assert s.cache.extractions==1
    r=Renderer();cam=Camera();cam.fit(scene.bounds(i,"body"));start=time.perf_counter()
    try:
        img=r.draw(scene,i,cam,320,240,bones=False,read=True)
        scene.set_original(True);img2=r.draw(scene,i,cam,320,240,bones=False,read=True)
        assert img.shape==(240,320,3) and np.any(img!=img2)
        scene.set_original(False)
        start=time.perf_counter()
        for k in range(45):r.draw(scene,k,cam,320,240,bones=False,read=True)
        elapsed=time.perf_counter()-start
        print(f"GL FPS={45/elapsed:.2f}; renderer={r.string(0x1F01)}; delta={np.max(abs(b-a)):.5f}")
    finally:r.close()
    report=api.evaluate(p);assert report["mapped_targets"]>0
    result=api.export(p,tmp_path/"out",clip=snap.clip,format="glb")
    assert result["glb"]["max_weight_error"]<=.01 and result["glb"]["max_body_matrix_error"]<=.01
    assert (tmp_path/"out"/"keys_source.json").is_file()
    print("ROUNDTRIP",json.dumps(result["glb"],ensure_ascii=False))
    rev=p.revision;s.close();s=Session();s.open(p.root);snap=s.snapshot(Job());assert snap.revision==rev and snap.scene is not None;s.close()

def test_latest_job_cancel():
    j=Jobs()
    def task(job):
        for i in range(10000):job.update("track",i,10000);job.monitor(np.zeros((12,12,3),np.uint8),{"i":i});time.sleep(.0001)
    j.start(task);time.sleep(.015);j.cancel()
    for _ in range(100):
        p,m,r=j.poll()
        if r:break
        time.sleep(.01)
    assert r[0] is False and not j.busy and "cancelado" in r[1]

def test_gui_lifecycle(tmp_path):
    import tkinter as tk
    from mocap_core.facial.editor.ui import App
    try:r=tk.Tk()
    except tk.TclError as exc:pytest.skip("Tk display unavailable: "+str(exc))
    app=App(r)
    def drain():
        limit=time.monotonic()+30
        while app.jobs.busy and time.monotonic()<limit:r.update();time.sleep(.02)
        r.update();assert not app.jobs.busy
    app.run("Nuevo",lambda j:app.session.open(tmp_path/"gui",True));drain()
    app.run("Manual",lambda j:edits.neutral_track(app.session.project,1,j));drain()
    app.seek(.4);app.toggle();r.update();app.pause()
    app.weight.set(.9);app.key(False);drain();assert app.snap.keys["keys"]
    app.undo(-1);drain();assert not app.snap.keys["keys"]
    app.undo(1);drain();assert app.snap.keys["keys"]
    app.close()
    r=tk.Tk();app=App(r);app.run("Abrir",lambda j:app.session.open(tmp_path/"gui"));drain();assert app.snap.keys["keys"];app.close()

def test_silence_and_signed_head(tmp_path):
    from mocap_core.facial.contracts import empty_track
    from mocap_core.facial import rig
    from mocap_core.facial.editor.session import waveform
    p=Project.create(tmp_path/"head");t=empty_track([0,1000000000,2000000000],("jawOpen",))
    t.head_valid[:]=True
    t.head_quat_xyzw[:,0]=np.sin(np.array([-.25,0,.25]));t.head_quat_xyzw[:,3]=np.cos(np.array([-.25,0,.25]))
    src=tmp_path/"track.npz";t.save(src);state=p.state();state["assets"]["track"]=p.put(src);p.commit(state)
    tr,_=api.compute(p);assert "headRotationX" in tr.channels
    info={"meshes":[],"armatures":[{"name":"Arm","bones":[{"name":"Head"}]}]}
    profile={"schema":1,"fingerprint":rig.fingerprint(info),"confirmed":True,"head_enabled":True,"entries":[{
        "kind":"bone","armature":"Arm","bone":"Head","axis":"Y","head":True,"verified_axis":True,"origin":"test axis",
        "channels":["headRotationX"],"combine":"max","scale":1.,"sign":1,"offset":0.,"min":-1.,"max":1.}]}
    rows=rig.evaluate_targets(tr,info,profile)
    assert rows[0]["values"][0]==pytest.approx(-.5,abs=.001) and rows[0]["values"][-1]==pytest.approx(.5,abs=.001)
    wav=tmp_path/"voice.wav"
    with wave.open(str(wav),"wb") as f:
        f.setparams((1,2,16000,0,"NONE","not compressed"));f.writeframes(np.full(32000,9000,dtype="<i2").tobytes())
    api.import_audio(p,wav);edits.save_silence(p,[[.5,1.5]])
    ses=Session();ses.open(p.root);snap=ses.snapshot(Job())
    assert snap.waveform[30:70].max()==0 and snap.waveform[5:20].max()>.1
    ses.close()

@pytest.mark.skipif(not shutil.which("blender"),reason="Blender absent")
def test_attach_separate_clip(tmp_path):
    from mocap_core.facial.editor.attach import attach_body
    fixture=Path(__file__).with_name("facial_fixture_blender.py");source=tmp_path/"Character.glb";body_path=tmp_path/"Animation.glb"
    subprocess.run(["blender","-b","--factory-startup","--python-exit-code","5","--python",str(fixture),"--",str(source),"--static"],check=True,stdout=subprocess.DEVNULL)
    subprocess.run(["blender","-b","--factory-startup","--python-exit-code","5","--python",str(fixture),"--",str(body_path)],check=True,stdout=subprocess.DEVNULL)
    s=Session();s.open(tmp_path/"project",True);p=s.project;api.map_target(p,source)
    info=api.inspect_target(body_path);body=next(k for k,v in info["clips"].items() if any(x["owner"].startswith("object:") for x in v))
    result=attach_body(p,body_path,body,Job());assert result["max_basis_error"]<=1e-4
    snap=s.snapshot(Job());assert snap.scene is not None,snap.warnings
    assert snap.clip=="DVisual_External_Body"
    assert "character_source" in p.state()["assets"] and "body_source" in p.state()["assets"]
    assert p.state()["assets"]["character_source"]["sha256"]!=p.state()["assets"]["body_source"]["sha256"]
    a=snap.scene.geometry(0)[0][1].vertices.copy();b=snap.scene.geometry(len(snap.scene.times)-1)[0][1].vertices.copy()
    assert np.max(abs(b-a))>.5;s.close()

@pytest.mark.skipif(not shutil.which("ffmpeg"),reason="FFmpeg absent")
def test_file_monitor_latest_and_release(tmp_path):
    from mocap_core.facial.editor.session import FileVideo
    pytest.importorskip("cv2")
    path=tmp_path/"video {á}.avi"
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc=size=160x120:rate=10","-t","1","-c:v","mjpeg","-threads","1",str(path)],check=True)
    v=FileVideo(path)
    try:
        v.request(0);v.request(4)
        limit=time.monotonic()+8;frame=None
        while time.monotonic()<limit:
            r=v.poll()
            if r and r[1].get("frame")==4:frame=r[0];break
            if r and "error" in r[1]:pytest.fail(r[1]["error"])
            time.sleep(.02)
        assert frame is not None and frame.shape==(120,160,3)
    finally:v.close()
    assert not v.thread.is_alive() and v.proc.poll() is not None

def test_dense_geometry_preview():
    from mocap_core.facial.editor.preview import BufferScene
    n=104;xx,yy=np.meshgrid(np.linspace(-1,1,n),np.linspace(0,2,n));v=np.stack((xx.ravel(),np.zeros(n*n),yy.ravel()),1).astype(np.float32)
    q=(np.arange((n-1)*(n-1))//(n-1)*n+np.arange((n-1)*(n-1))%(n-1)).astype(np.int32)
    tri=np.concatenate((np.stack((q,q+1,q+n),1),np.stack((q+1,q+n+1,q+n),1)))
    mesh={"name":"dense","shapes":["jawOpen"],"parent_bone":-1}
    data={"times":np.array([0.],np.float64),"rest":np.empty((0,4,4),np.float32),"pose":np.empty((1,0,4,4),np.float32),
          "arm_world":np.empty((1,0,4,4),np.float32),"object_world":np.eye(4,dtype=np.float32).reshape(1,1,4,4),
          "bone_parent":np.empty(0,np.int32),"bone_arm":np.empty(0,np.int32),
          "m0_base":v,"m0_triangles":tri,"m0_colors":np.full_like(v,.7),
          "m0_morph_offsets":np.array([0,len(v)],np.int32),"m0_morph_ids":np.arange(len(v),dtype=np.int32),
          "m0_deltas":np.stack((np.zeros(len(v)),np.sin(v[:,0]*3)*.1,np.zeros(len(v))),1).astype(np.float32),
          "m0_shape_values":np.zeros((1,1),np.float32),
          "m0_vi":np.empty(0,np.int32),"m0_bi":np.empty(0,np.int32),"m0_weights":np.empty(0,np.float32)}
    scene=BufferScene(data,{"meshes":[mesh],"arms":[],"bones":[],"warnings":[]})
    from mocap_core.facial.contracts import empty_track
    t=empty_track(np.arange(61,dtype=np.int64)*33333333,("jawOpen",));scene.configure(t)
    scene.targets[("dense","jawOpen")]=(np.linspace(0,1,61,dtype=np.float32),0.)
    r=Renderer();cam=Camera();cam.fit(scene.bounds(0,"body"));start=time.perf_counter()
    try:
        for i in range(61):r.draw(scene,i,cam,480,320,bones=False,read=True)
        fps=61/(time.perf_counter()-start)
        print(f"DENSE preview {len(v)} vertices, {len(tri)} triangles, {fps:.2f} FPS EGL readback 480x320")
    finally:r.close()
