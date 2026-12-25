"""Proceso Blender real. La paridad nativa requiere MPFB2 2.0.18 instalado."""
import os
import shutil
import subprocess
import time
from pathlib import Path
import numpy as np
import pytest
from character_core.backend.live_runner import LiveRunner
from character_core.backend.discovery import find_runtime
from character_core.config import load_config
from character_core.errors import CoreError

@pytest.fixture
def runtime():
    result=find_runtime(load_config())
    if result["status"]!="ok":pytest.skip("Blender no disponible")
    return {**result,"threads":2}

def test_real_resident_snapshots_and_crash(runtime,tmp_path):
    if runtime["kind"]!="blender":pytest.skip("Prueba de instantánea usa ejecutable Blender")
    project=tmp_path/"ácc USER}"
    for rev in (1,2):
        path=project/"revisions"/str(rev)/"character.blend"
        path.parent.mkdir(parents=True)
        script=f'import bpy; bpy.context.object.location.x={rev}; bpy.ops.wm.save_as_mainfile(filepath={str(path)!r})'
        subprocess.run([runtime["path"],"--background","--factory-startup","--disable-autoexec",
                        "--python-expr",script],check=True,capture_output=True,timeout=60)
    start=time.perf_counter()
    worker=LiveRunner(runtime,project,timeout=30)
    folder=worker.folder
    try:
        pid=worker.process.pid
        snap=lambda rev: worker.request("snapshot",rev,{"blend":str(project/"revisions"/str(rev)/"character.blend")})
        a=snap(1); cold=time.perf_counter()-start
        times=[]
        for _ in range(6):
            start=time.perf_counter(); b=snap(2);times.append(time.perf_counter()-start)
        assert worker.process.pid==pid
        assert a[0]==b[0]
        np.testing.assert_allclose(b[1]["positions"]-a[1]["positions"],np.tile([1,0,0],(len(a[1]["positions"]),1)),atol=1e-6)
        print(f"Blender PID único: frío {cold:.3f}s; instantánea caliente p50={np.median(times):.4f}s p95={np.percentile(times,95):.4f}s (cubo, no humano)")
        if os.name=="posix" and Path(f"/proc/{pid}/status").exists():
            print(next(line for line in Path(f"/proc/{pid}/status").read_text().splitlines() if line.startswith("VmRSS:")))
        proc=worker.process
        proc.kill();proc.wait()
        with pytest.raises(Exception):snap(2)
    finally:worker.close()
    assert not folder.exists()

def run(core,jid):
    status=core.wait_job(jid,600)
    assert status["state"]=="succeeded",status["error"]
    return status

def test_mpfb_parity_and_save(backend,core,tmp_path):
    project=tmp_path/"native USER} á"
    core.create_project(project)
    run(core,core.create_human(project))
    runtime=core._backend()
    worker=LiveRunner(runtime,project,timeout=180)
    try:
        base=worker.request("snapshot",1,{"blend":core.live_snapshot(project,1)})[1]["positions"]
        samples=[
          {"muscle":0,"build":0,"height":0,"nose_size":-1,"shoulder_width":-1},
          {"muscle":1,"build":1,"height":1,"nose_size":1,"shoulder_width":1},
          {"muscle":.5,"build":.5,"height":.5,"nose_size":.5,"shoulder_width":.5},
          {"muscle":.5,"build":.5,"height":.5,"nose_size":-1,"shoulder_width":-1},
          {"muscle":.5,"build":.5,"height":.5,"nose_size":0,"shoulder_width":0}]
        # Todas las ediciones viven sobre la MISMA revisión y el mismo objeto residente.
        previews=[];times=[]
        for changes in samples:
            start=time.perf_counter()
            response=worker.request("update",1,core.prepare_live(project,changes,1))
            times.append(time.perf_counter()-start)
            previews.append(response[1]["positions"].copy())
        print("MPFB: borradores macro/lineales (s):", [round(t,4) for t in times])
        for changes,preview in zip(samples,previews):
            revision=core.open_project(project)["revision"]
            run(core,core.commit_live(project,changes,revision))
            after=worker.request("snapshot",revision+1,{"blend":core.live_snapshot(project,revision+1)})[1]["positions"]
            assert preview.shape==after.shape
            error=float(np.linalg.norm(preview-after,axis=1).max())
            print(f"Paridad {revision+1}: {error:.8f} m")
            assert error<=.001
        assert np.linalg.norm(base-after,axis=1).max()<=.001
        revision=core.open_project(project)["revision"]
        kwargs={"height_changed":True,"height":1.75}
        draft=worker.request("update",revision,core.prepare_live(project,{},revision,**kwargs))[1]["positions"]
        run(core,core.commit_live(project,{},revision,**kwargs))
        committed=worker.request("snapshot",revision+1,{"blend":core.live_snapshot(project,revision+1)})[1]["positions"]
        assert np.linalg.norm(draft-committed,axis=1).max()<=.001
        assert abs(core.measure_character(project)["measurements"]["height_m"]-1.75)<=.01
        assert core.verify_project(project)["valid"]
        with pytest.raises(CoreError,match="REVISION_CONFLICT"):core.commit_live(project,{"build":.2},revision)
    finally:worker.close()

def test_real_timeout_releases_worker(runtime,tmp_path):
    project=tmp_path/"timeout"
    worker=LiveRunner(runtime,project,timeout=.001)
    proc=worker.process;folder=worker.folder
    try:
        with pytest.raises((TimeoutError,RuntimeError,ValueError),match="tiempo|instantánea|Instantánea"):
            worker.request("snapshot",1,{"blend":str(project/"revisions/1/character.blend")})
    finally:worker.close()
    assert proc.poll() is not None and not folder.exists()

def test_live_benchmark_and_cloth(backend,core,tmp_path,monkeypatch):
    """Métricas reales de humano, prenda MHClO, PID y paridad con revisión."""
    from character_core.backend import discovery
    profile=discovery.profile_dir()
    monkeypatch.setattr(discovery,"profile_dir",lambda:profile)
    monkeypatch.setenv("CHARACTER_CORE_HOME",str(tmp_path/"home"))
    core.config["backend"]["threads"]=2
    project=tmp_path/"bench"
    core.create_project(project)
    run(core,core.create_human(project))
    start=time.perf_counter()
    worker=LiveRunner(core._backend(),project,timeout=90)
    try:
        worker.request("snapshot",1,{"blend":core.live_snapshot(project,1)})
        print(f"Humano frío (inicio + snapshot): {time.perf_counter()-start:.3f}s")
        worker.request("update",1,core.prepare_live(project,{"nose_size":.2},1))
        for key,values in (("nose_size",np.linspace(-.9,.9,12)),("muscle",np.linspace(.05,.95,12))):
            times=[]
            for value in values:
                start=time.perf_counter()
                worker.request("update",1,core.prepare_live(project,{key:float(value)},1))
                times.append(time.perf_counter()-start)
            print(f"{key}: n={len(times)} P50={np.median(times)*1000:.1f}ms P95={np.percentile(times,95)*1000:.1f}ms")
        pid=worker.process.pid
        if os.name=="posix" and Path(f"/proc/{pid}/status").exists():
            print("Humano residente:",next(line for line in Path(f"/proc/{pid}/status").read_text().splitlines() if line.startswith("VmRSS:")))
        sock=core.import_asset(Path(__file__).parent/"data"/"socks"/"better_socks_low.mhclo")["asset"]["id"]
        run(core,core.attach_asset(project,sock))
        worker.request("snapshot",2,{"blend":core.live_snapshot(project,2)})
        times=[]
        for value in (.2,.5,.8):
            start=time.perf_counter()
            frame=worker.request("update",2,core.prepare_live(project,{"build":value},2))[1]["positions"].copy()
            times.append(time.perf_counter()-start)
        print(f"MHClO calcetines: n=3 P50={np.median(times)*1000:.1f}ms P95={np.percentile(times,95)*1000:.1f}ms")
        assert worker.process.pid==pid
        run(core,core.commit_live(project,{"build":.8},2))
        after=worker.request("snapshot",3,{"blend":core.live_snapshot(project,3)})[1]["positions"]
        assert frame.shape==after.shape
        error=float(np.linalg.norm(frame-after,axis=1).max())
        print(f"Paridad vestida: {error:.8f} m")
        assert error<=.001
        assert core.verify_project(project)["valid"]
    finally:worker.close()
