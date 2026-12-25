"""Smoke real de Tk + contexto GL + núcleo. Requiere pantalla y MPFB2."""
import sys
import time
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).parents[1]))
from dvisual_character import App
import tkinter as tk
from tkinter import messagebox,filedialog,simpledialog

def run(core,jid):
    state=core.wait_job(jid,600)
    assert state["state"]=="succeeded",state.get("error")
    return state

def wait(root,predicate,seconds=120):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        root.update()
        if predicate():return
        time.sleep(.015)
    raise AssertionError("Timeout en smoke Tk")

def test_live_window_real(backend,core,tmp_path,monkeypatch):
    try:root=tk.Tk()
    except tk.TclError:pytest.skip("Sin pantalla Tk")
    # Solo automatiza los diálogos; backend, malla, GL y escritura son reales.
    errors=[]
    monkeypatch.setattr(messagebox,"showerror",lambda *args:errors.append(args))
    monkeypatch.setattr(messagebox,"showinfo",lambda *args:errors.append(args))
    monkeypatch.setattr(messagebox,"askyesno",lambda *args:True)
    project=tmp_path/"UI USER} á"
    core.config["backend"]["threads"]=2
    core.create_project(project)
    run(core,core.create_human(project))
    app=App(root,core)
    app.set_project(str(project))
    try:
        wait(root,lambda:app.viewport.frame is not None or app.live_disabled or bool(errors))
        if app.live_disabled:pytest.fail("No se inició GL: "+app.log.get("1.0","end"))
        assert not errors
        initial=app.viewport.frame["positions"].copy()
        # Mide dibujo de malla real (Mesa software en pantalla virtual si se usa).
        times=[]
        for i in range(20):
            app.viewport.yaw+=2
            start=time.perf_counter();app.viewport._draw();times.append(time.perf_counter()-start)
        print(f"OpenGL dibujo: p50={np.median(times)*1000:.2f}ms p95={np.percentile(times,95)*1000:.2f}ms")
        assert not app.live_disabled
        if app.viewport.fbo_api:
            app.viewport.scale=.75;app.viewport._draw()
            assert app.viewport.fbo_size is not None
            app.viewport.scale=1.;app.viewport._draw()
        app.viewport.press(SimpleNamespace(x=100,y=100));app.viewport.drag(SimpleNamespace(x=160,y=125),False)
        app.viewport.zoom(1);app.viewport.drag(SimpleNamespace(x=180,y=140),True)
        app.fit("head");root.update()
        app.slider("muscle",.85)
        wait(root,lambda:app.draft.displayed==app.draft.seq and app.viewport.frame is not None and
             not np.array_equal(initial,app.viewport.frame["positions"]))
        wait(root,lambda:app.draft.saving is not None)
        # Editar mientras se confirma una revisión; no se pierden entradas nuevas.
        app.slider("muscle",.75)
        app.slider("nose_size",.35)
        reports=[]
        app.report=reports.append
        monkeypatch.setattr(filedialog,"askdirectory",lambda **_:str(tmp_path))
        monkeypatch.setattr(simpledialog,"askstring",lambda *a,**kw:"export UI")
        app.barrier(app.export)
        wait(root,lambda:bool(reports) or bool(errors),seconds=180)
        assert reports,errors
        confirmed=core.open_project(project)
        assert confirmed["controls"]["muscle"]==.75 and confirmed["controls"]["nose_size"]==.35
        assert reports[0]["metrics"]["revision"]==confirmed["revision"]
        assert not app.draft.dirty
        wait(root,lambda:app.draft.displayed==app.draft.seq)
        app.pose.set(next(k for k,v in app.poses.items() if v=="arm_flex"))
        app.barrier(app.set_pose)
        wait(root,lambda:not app.busy and core.open_project(project)["pose"]=="arm_flex")
        wait(root,lambda:app.draft.displayed==app.draft.seq)
        from character_core.generation import wardrobe
        eye=next(x.name for x in wardrobe.STARTER.iterdir() if x.name.startswith("low-poly"))
        app.barrier(lambda:app.change("Vista de ropa",lambda p:core.attach_asset(p,eye,"eyes")))
        wait(root,lambda:not app.busy and bool(app.attachmap))
        wait(root,lambda:app.draft.displayed==app.draft.seq)
        # Ropa/accesorio y pose siguen en el borrador de forma; coteja instantánea real.
        app.slider("nose_size",-.2)
        start=time.perf_counter()
        wait(root,lambda:app.draft.displayed==app.draft.seq)
        posed=app.viewport.frame["positions"].copy()
        print(f"Actualización vestida/pose (UI): {time.perf_counter()-start:.3f}s")
        wait(root,lambda:not app.draft.dirty and app.draft.saving is None)
        app.set_project(str(project))
        wait(root,lambda:not app.busy and app.viewport.frame is not None and app.draft.displayed==app.draft.seq)
        assert posed.shape==app.viewport.frame["positions"].shape
        assert np.linalg.norm(posed-app.viewport.frame["positions"],axis=1).max()<=.001
        body=next(k for k,v in app.partmap.items() if v["part_id"]=="p-body")
        app.part.set(body);app.sync_material()
        app.barrier(app.materials)
        wait(root,lambda:not app.busy and bool(app.matmap))
        app.material.set("Material original")
        app.color.set("#986f56")
        wait(root,lambda:not app.busy and core.open_project(project)["material_assignments"].get("p-body",{}).get("controls",{}).get("color")=="#986f56")
        wait(root,lambda:app.draft.displayed==app.draft.seq)
        assert not errors
        latest=core.open_project(project)
        assert latest["rig_profile"]=="game_engine" and latest["pose"]=="arm_flex"
        app.set_project(str(project))
        wait(root,lambda:not app.busy and app.viewport.frame is not None and app.draft.displayed==app.draft.seq)
        assert app.draft.values["nose_size"]==-.2
        external=tmp_path/"externo"
        imported=core.import_character(Path(__file__).parent/"data"/"models"/"named.glb",external)
        run(core,imported["job_id"])
        app.set_project(str(external))
        wait(root,lambda:not app.busy and app.viewport.frame is not None and app.draft.displayed==app.draft.seq)
        assert app.external and not app.shape_widgets and app.viewport.frame is not None
        assert not errors
    finally:
        app.close()
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            try:root.update()
            except tk.TclError:break
            if not app.live_client.thread.is_alive():break
            time.sleep(.02)
        if app.live_client.thread.is_alive():app.live_client.stop()

def test_compatibility_auto_png(backend,core,tmp_path,monkeypatch):
    """Fallo de GL inyectado explícitamente; Blender/Cycles y commit son reales."""
    try:root=tk.Tk()
    except tk.TclError:pytest.skip("Sin pantalla Tk")
    errors=[]
    monkeypatch.setattr(messagebox,"showerror",lambda *args:errors.append(args))
    core.config["backend"]["threads"]=2
    project=tmp_path/"compat USER} á"
    core.create_project(project)
    run(core,core.create_human(project))
    app=App(root,core)
    def fail_gl():raise RuntimeError("GL simulado no disponible")
    monkeypatch.setattr(app.viewport,"initialize",fail_gl)
    app.set_project(str(project))
    try:
        wait(root,lambda:app.live_disabled and app.photo is not None and not app.busy or bool(errors))
        assert not errors
        first=app.photo
        app.slider("nose_size",.4)
        wait(root,lambda:app.rev==2 and not app.busy and app.photo is not first or bool(errors))
        assert not errors and app.photo is not first
        assert core.open_project(project)["controls"]["nose_size"]==.4
        assert "Modo de compatibilidad" in app.status.get()
    finally:
        app.close()
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            try:root.update()
            except tk.TclError:break
            if not app.live_client.thread.is_alive():break
            time.sleep(.02)
