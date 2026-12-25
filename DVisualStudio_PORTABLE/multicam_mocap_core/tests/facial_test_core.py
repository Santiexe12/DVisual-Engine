"""F1 deterministic and full roundtrip tests. No fixture weights or recordings distributed."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import numpy as np
import pytest
from mocap_core.facial import Project, Job, FacialError
from mocap_core.facial import api, audio, detector, media, rig
from mocap_core.facial.contracts import (Track,empty_track,calibrate_filter,OBSERVED,INTERPOLATED,LOST,
                                        resample,output_times)

def make_track():
    t=np.arange(61,dtype=np.int64)*33333333
    names=("eyeBlinkLeft","eyeBlinkRight","mouthSmileLeft","mouthSmileRight","jawOpen","browInnerUp","mouthClose")
    x=empty_track(t,names);x.weights[:]=.05;x.state[:]=OBSERVED;x.confidence[:]=1.
    x.weights[37:39,0]=.98;x.weights[40:42,1]=.95;x.weights[43:51,2:4]=.8;x.weights[42:51,4]=.8
    x.state[46:48]=LOST;x.weights[46:48]=0;x.confidence[46:48]=0
    x.state[53:]=LOST;x.weights[53:]=0;x.confidence[53:]=0
    x.head_valid[:]=True;x.head_quat_xyzw[::2]*=-1
    return x

def test_calibration_filter_gap_and_quat():
    x=calibrate_filter(make_track(),1.)
    assert x.weights[37,0]>.8 and x.weights[37,1]<.1
    assert x.weights[40,1]>.8
    assert (x.state[46:48]==INTERPOLATED).all()
    assert (x.state[53:]==LOST).all() and not x.weights[53:].any()
    assert np.all(np.sum(x.head_quat_xyzw[1:]*x.head_quat_xyzw[:-1],axis=1)>=0)
    y=resample(x,output_times(2_000_000_000,"30"))
    assert not y.weights[-1].any()
    assert np.all(np.isfinite(y.weights))

def test_project_version_hash_cancel(tmp_path):
    project=Project.create(tmp_path/"actuación {F1}")
    src=tmp_path/"source.wav";src.write_bytes(b"PCM")
    job=Job();ref=project.put(src,job);s=project.state();s["assets"]["voice"]=ref
    project.commit(s);rev=project.revision
    src.write_bytes(b"changed")
    assert project.asset(ref).read_bytes()==b"PCM"
    assert Project(project.root).revision==rev
    project.move(-1);assert "voice" not in project.state()["assets"];project.move(1);assert project.revision==rev
    job.cancel()
    with pytest.raises(FacialError): project.commit(s,job)
    assert project.revision==rev
    project.asset(ref).write_bytes(b"bad")
    with pytest.raises(FacialError):project.asset(ref)
    with pytest.raises(FacialError):project.asset({"path":"../x","sha256":"0"*64})
    stale=Project(project.root);project.move(-1)
    with pytest.raises(FacialError):stale.commit(s)

def test_npz_validates(tmp_path):
    p=tmp_path/"curve.npz";x=calibrate_filter(make_track(),1);x.save(p);y=Track.load(p)
    assert y.channels==x.channels and np.array_equal(x.state,y.state)
    x.weights[0,0]=np.nan
    with pytest.raises(FacialError):x.save(p)
    x=make_track();x.times_ns[1]=x.times_ns[0]
    with pytest.raises(FacialError):x.save(p)
    np.savez(p,x=np.array([object()]))
    with pytest.raises(FacialError):Track.load(p)

def test_cues_and_energy(tmp_path):
    import wave
    with wave.open(str(tmp_path/"audio.wav"),"wb") as f:
        f.setparams((1,2,16000,0,"NONE","not compressed"))
        t=np.arange(16000)/16000
        signal=np.where((t>.2)&(t<.7),np.sin(t*2*np.pi*170)*12000,0).astype("<i2")
        f.writeframes(signal.tobytes())
    t,y,d=audio.energy(tmp_path/"audio.wav")
    assert y[t<.15].max()==0 and y[(t>.3)&(t<.6)].mean()>.6
    doc={"schema":1,"transcript":"a e i o u","cues":[{"start":i*.2,"end":(i+1)*.2,"label":label} for i,label in enumerate("AEIOU")]}
    x=audio.apply_mouth(calibrate_filter(make_track(),1),"cues",.1,cue_doc=doc)
    for i,label in enumerate("AEIOU"):
        j=np.argmin(abs(x.times_ns/1e9-(i*.2+.2)))
        assert x.weights[j,x.channels.index("viseme_"+label)]>.8
    assert np.array_equal(x.weights[:,0],calibrate_filter(make_track(),1).weights[:,0])
    assert np.all(x.weights[:,[x.channels.index(c) for c in audio.VISEMES]].sum(axis=1)<=1.000001)
    bad={"schema":1,"cues":[{"start":1,"end":2,"label":"A"},{"start":1.5,"end":3,"label":"E"}]}
    with pytest.raises(FacialError):audio.validate_cues(bad)

def test_mapping_ambiguity_and_minimum():
    def shape(name):return {"name":name,"min":0.,"max":1.,"max_delta":.1}
    info={"meshes":[{"name":"a","shapes":[shape("blink"),shape("smile"),shape("mouth_open"),shape("surprise"),shape("frown"),shape("eyeBlinkLeft")]},
                    {"name":"b","shapes":[shape("eyeBlinkLeft")]}],"armatures":[]}
    p=rig.propose(info,make_track().channels)
    assert any(x["channel"]=="eyeBlinkLeft" for x in p["ambiguous"])
    assert any(e["shape"]=="blink" and len(e["channels"])==2 for e in p["entries"])
    assert not any(e["shape"]=="mouth_open" and any(c.startswith("viseme") for c in e["channels"]) for e in p["entries"])
    p["confirmed"]=True;rig.validate_profile(p,info,make_track().channels)
    info["meshes"][0]["name"]="changed"
    with pytest.raises(FacialError):rig.validate_profile(p,info,make_track().channels)

def test_vfr(tmp_path):
    if not shutil.which("ffmpeg"):pytest.skip("FFmpeg absent")
    # Local synthetic images, variable frame durations, exact PTS independent of average FPS.
    for i in range(4):
        (tmp_path/f"{i}.ppm").write_bytes(b"P6\n16 16\n255\n"+bytes([i*60,0,0])*256)
    (tmp_path/"list.txt").write_text("".join(f"file '{i}.ppm'\nduration {d}\n" for i,d in enumerate([.04,.12,.08,.20]))+"file '3.ppm'\n")
    subprocess.run(["ffmpeg","-v","error","-f","concat","-safe","1","-i",str(tmp_path/"list.txt"),"-vsync","vfr","-c:v","libx264","-pix_fmt","yuv420p",str(tmp_path/"vfr.mp4")],check=True)
    ts,meta=media.probe(tmp_path/"vfr.mp4")
    assert len(set(np.diff(ts)))>1 and ts[0]==0
    decoded=list(media.frames(tmp_path/"vfr.mp4",ts,meta,32,32,Job()))
    assert [a for a,_ in decoded]==list(ts)

def test_real_landmarker(tmp_path):
    fixture=os.getenv("FACIAL_REAL_FIXTURES")
    if not fixture: pytest.skip("No authorized photo/model supplied")
    fixture=Path(fixture);import cv2
    frame=cv2.imread(str(fixture/"astronaut.png"))
    with detector.Detector(fixture/"models") as d:
        scores,lm,q,confidence,flags=d.infer(frame,0)
    with detector.Detector(fixture/"models") as d:
        mirrored=cv2.flip(frame,1)
        scores2,*_=d.infer(mirrored,0,True)
    assert len(scores)==52 and lm.shape==(478,3) and abs(np.linalg.norm(q)-1)<1e-4 and confidence==1
    assert max(abs(scores[k]-scores2[k]) for k in scores)<1e-6
    result,raw=detector.track_video(fixture/"photo.mp4",fixture/"models")
    print("REAL repeated still:",result.metadata["inference_fps_measured"],len(result.times_ns),len(result.channels))
    assert len(result.channels)==52 and len(result.times_ns)>30
    # Model fingerprint change is detected.
    dest=tmp_path/"model";shutil.copytree(fixture/"models",dest)
    with open(dest/"face_landmarker.task","r+b") as f:f.write(b"BAD")
    with pytest.raises(FacialError):detector.verify_model(dest)

def test_combined_glb(tmp_path):
    if not shutil.which("blender"):pytest.skip("Blender absent")
    source=tmp_path/"rig {á}.glb"
    fixture=Path(__file__).with_name("facial_fixture_blender.py")
    subprocess.run(["blender","-b","--factory-startup","--python-exit-code","5","--python",str(fixture),"--",str(source)],
                   stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT,check=True)
    from mocap_core.paths import sha256_file
    original=sha256_file(source)
    project=Project.create(tmp_path/"proyecto {á}")
    t=calibrate_filter(make_track(),1.);p=tmp_path/"synthetic.npz";t.save(p)
    state=project.state();state["assets"]["track"]=project.put(p);project.commit(state)
    proposal=api.map_target(project,source,accept=True)
    assert proposal["coverage"]["eyes"]["mapped"]==2
    api.evaluate(project)
    state=project.state();info=json.loads(project.asset(state["assets"]["rig"]).read_text())
    print("rig clips",info["clips"])
    out=tmp_path/"export {á}"
    rep=api.export(project,out,clip=next(iter(info["clips"])),duration="match",format="fbx")
    assert "fbx" in rep and (rep["fbx"]["ok"] or rep["fbx"]["fallback"].startswith("performance.glb"))
    print("FBX verification",rep["fbx"])
    print("roundtrip",json.dumps(rep["glb"],ensure_ascii=False))
    assert sha256_file(source)==original
    assert rep["glb"]["max_weight_error"]<=.01 and rep["glb"]["max_body_matrix_error"]<=.01
    assert rep["glb"]["duration_error_s"]<=1/30
    assert any(d["max_weighted_delta"]>.02 for d in rep["glb"]["deformation"].values())
    assert (out/"curves.npz").is_file() and (out/"performance.glb").is_file()

def test_real_voice(tmp_path):
    fixture=os.getenv("FACIAL_REAL_FIXTURES")
    if not fixture or not (Path(fixture)/"librivox.ogg").is_file():pytest.skip("No authorized speech fixture")
    original=Path(fixture)/"librivox.ogg"; project=Project.create(tmp_path/"audio")
    from mocap_core.paths import sha256_file
    before=sha256_file(original)
    result=api.import_audio(project,original)
    assert result["duration_s"]>10 and sha256_file(original)==before
    audio_path=project.asset(project.state()["assets"]["pcm"])
    ts,values,duration=audio.energy(audio_path)
    assert values.max()>.5 and (values<.04).any()
    api.align(project,mouth_mode="energy",audio_offset_s=.25,fps="30000/1001",cuts=[[0,1],[2,3]])
    rep=api.evaluate(project);assert rep["frames"]==61
    out=tmp_path/"audio_export";api.export(project,out,format="canonical")
    import wave
    with wave.open(str(out/"audio_aligned.wav"),"rb") as f:
        assert abs(f.getnframes()/f.getframerate()-rep["duration_s"])<=1/16000
        assert not any(f.readframes(3000)) # explicit leading offset silence
    curves=Track.load(out/"curves.npz");assert "jawOpen" in curves.channels and "eyeBlinkLeft" not in curves.channels
    print("REAL authorized speech PCM duration",duration,"energy peak",float(values.max()),"aligned duration",rep["duration_s"])

def test_real_character_and_native(tmp_path):
    fixtures=os.getenv("FACIAL_REAL_FIXTURES")
    if not fixtures:pytest.skip("No Character fixture")
    fixture=Path(fixtures)
    original=fixture/"character_export"/"character.glb"; extended=fixture/"native_facial"/"facial_native.glb"
    if not original.is_file() or not extended.is_file():pytest.skip("No MPFB/Character native fixture")
    from mocap_core.paths import sha256_file
    project=Project.create(tmp_path/"char")
    # All five real legacy Character compound morphs receive independent source curves.
    names=("eyeBlinkLeft","eyeBlinkRight","mouthSmileLeft","mouthSmileRight","jawOpen","browInnerUp",
           "browDownLeft","browDownRight","mouthFrownLeft","mouthFrownRight","eyeWideLeft",
           "eyeWideRight","mouthPucker","browOuterUpLeft","browOuterUpRight")
    t=empty_track(output_times(2_000_000_000,30),names);t.state[:]=OBSERVED;t.confidence[:]=1
    for i,name in enumerate(names): t.weights[8+i%10:17+i%10,i]=.6
    path=tmp_path/"performance.npz";t.save(path);s=project.state();s["assets"]["track"]=project.put(path);project.commit(s)
    sha=sha256_file(original)
    profile=api.map_target(project,original,accept=True)
    assert {e["shape"] for e in profile["entries"]}=={"smile","surprise","frown","blink","mouth_open"}
    api.evaluate(project)
    report=api.export(project,tmp_path/"char_out")["glb"]
    assert sha256_file(original)==sha and report["max_weight_error"]<=.01 and len(report["deformation"])==5
    print("REAL Character roundtrip",json.dumps(report))
    profile=api.map_target(project,extended,accept=True)
    assert {"eyeBlinkLeft","eyeBlinkRight","jawOpen","mouthPucker"}<={e["shape"] for e in profile["entries"]}
    native=json.loads((fixture/"native_facial"/"native_profile.json").read_text())
    assert len(native["channels"])==15 and native["base_alignment_error_m"]<2e-5
    api.evaluate(project);report=api.export(project,tmp_path/"native_out")["glb"]
    print("REAL native facial roundtrip",json.dumps(report))
    assert report["max_weight_error"]<=.01

def test_capture_cancel_and_mock_release(tmp_path,monkeypatch):
    project=Project.create(tmp_path/"camera")
    job=Job();job.cancel()
    with pytest.raises(FacialError):media.capture(project,"fake:one",1,job)
    assert not project.state()["assets"]
    from mocap_core.capture import devices
    class Fake:
        released=False
        def open(self):return {}
        def read(self):
            return np.zeros((120,160,3),np.uint8),None
        def release(self):self.released=True
    camera=Fake();monkeypatch.setattr(devices,"make_source",lambda *a,**k:camera)
    j=Job(monitor=lambda *_:j.cancel())
    folder=tmp_path/"mock";folder.mkdir()
    with pytest.raises(FacialError):media._record_camera(folder,"mock",1,j,160,120,24)
    assert camera.released
    assert not project.state()["assets"]

def test_model_invalid_and_decoder_cancel(tmp_path):
    project=Project.create(tmp_path/"cancel")
    with pytest.raises(FacialError):detector.install_model(tmp_path/"missing.task",tmp_path/"model",provenance="official",license_note="local")
    job=Job();job.cancel()
    with pytest.raises(FacialError):media.run_local(["ffmpeg","-version"],job)
    assert project.state()["assets"]=={}

def test_distinct_viseme_glb_and_offsets(tmp_path):
    if not shutil.which("blender"):pytest.skip("Blender absent")
    source=tmp_path/"rig.glb";fixture=Path(__file__).with_name("facial_fixture_blender.py")
    subprocess.run(["blender","-b","--factory-startup","--python-exit-code","5","--python",str(fixture),"--",str(source)],
                   stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT,check=True)
    project=Project.create(tmp_path/"cues")
    x=calibrate_filter(make_track(),1);p=tmp_path/"track.npz";x.save(p)
    s=project.state();s["assets"]["track"]=project.put(p);project.commit(s)
    doc={"schema":1,"transcript":"a e i o u m f s","cues":[{"start":i*.20,"end":(i+1)*.20,"label":label,
                "confidence":1.,"origin":"manual test"} for i,label in enumerate(("A","E","I","O","U","MBP","FV","S"))]}
    p=tmp_path/"cues.json";p.write_text(json.dumps(doc));api.import_cues(project,p)
    api.align(project,mouth_mode="cues",audio_offset_s=.1)
    api.map_target(project,source,accept=True)
    rep=api.evaluate(project)
    assert not rep["unmapped_active_voice_channels"]
    info=json.loads(project.asset(project.state()["assets"]["rig"]).read_text())
    out=tmp_path/"render";rep=api.export(project,out,clip="BodyRig")["glb"]
    vals={k:v for k,v in rep["deformation"].items() if "/viseme_" in k}
    assert len(vals)==8 and all(v["roundtrip_evaluated_vertex_delta"]>.02 for v in vals.values())
    assert rep["max_weight_error"]<=.01
    assert abs(json.loads((out/"cues_aligned.json").read_text())["cues"][0]["start"]-.1)<1e-8
    print("Distinct viseme roundtrip",len(vals),"max weight error",rep["max_weight_error"])

def test_manual_verified_bone(tmp_path):
    if not shutil.which("blender"):pytest.skip("Blender absent")
    source=tmp_path/"bone.glb"
    subprocess.run(["blender","-b","--factory-startup","--python-exit-code","5","--python",str(Path(__file__).with_name("facial_fixture_blender.py")),"--",str(source),"--bone"],
                   stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT,check=True)
    p=Project.create(tmp_path/"bone_project")
    track=calibrate_filter(make_track(),1)
    path=tmp_path/"track.npz";track.save(path);s=p.state();s["assets"]["track"]=p.put(path);p.commit(s)
    profile=api.map_target(p,source)
    profile["entries"]=[e for e in profile["entries"] if e["shape"]!="jawOpen"]
    profile["entries"].append({"kind":"bone","armature":"BodyRig","bone":"JawControl","axis":"X",
                               "verified_axis":True,"channels":["jawOpen"],"combine":"max","scale":.35,
                               "sign":1,"offset":0.,"min":0.,"max":.4,"origin":"fixture local X, radian range","head":False})
    profile["confirmed"]=True
    path=tmp_path/"profile.json";path.write_text(json.dumps(profile));api.map_target(p,profile=path)
    api.evaluate(p)
    result=api.export(p,tmp_path/"bone_export",clip="BodyRig")["glb"]
    assert result["max_body_matrix_error"]<=.01
    print("Verified explicit local-axis facial bone roundtrip",result["max_body_matrix_error"])
