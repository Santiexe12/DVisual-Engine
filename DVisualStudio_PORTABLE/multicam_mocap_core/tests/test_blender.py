"""Criterio D.5.4: exportación real y reimportación. Requiere Blender (PATH o MOCAP_BLENDER)."""
import json

import numpy as np
import pytest

from mocap_core.errors import MocapError
from mocap_core.export import blender_runner
from mocap_core.export.engine import make_test_rig
from test_instrument import PROFILE as GUITAR
from test_reconstruction import build, run
from test_retarget import PROFILE

pytestmark = pytest.mark.skipif(blender_runner.find() is None, reason="Blender no disponible")


@pytest.fixture(scope="module")
def scene(tmp_path_factory):
    folder = tmp_path_factory.mktemp("d")
    core, session, options = build(folder, offset=False)
    run(core, session, "reconstruct", **options)
    make_test_rig(folder / "rig.fbx")
    make_test_rig(folder / "a_pose.blend", arm_drop_deg=40, height=1.05)
    return core, session, folder


def export(core, session, clip, **options):
    status = core.wait_job(core.start_job(session.dir, "export", {"clip_id": clip, "profile": PROFILE, **options}), 300)
    path = session.dir / "exports" / f"{clip}.report.json"
    return status, json.loads(path.read_text()) if path.exists() else None


def test_fbx_roundtrip_two_clips_and_original_untouched(scene):
    core, session, folder = scene
    before = (folder / "rig.fbx").read_bytes()
    core.set_clip(session.dir, {"clip_id": "idle", "type": "idle_seated", "start_s": 0.5, "end_s": 1.5, "loop": True, "loop_blend_s": 0.2})
    core.set_clip(session.dir, {"clip_id": "arms", "start_s": 0.2, "end_s": 2.2, "fps": 24, "root_mode": "root_motion"})
    for clip, frames in (("idle", 30), ("arms", 49)):
        status, report = export(core, session, clip, rig=str(folder / "rig.fbx"), output_dir=str(folder / "salida"))
        assert status["state"] == "succeeded", status
        print(clip, report["validation"])
        assert report["frames"] == frames and report["validation"]["moving_bones"] > 45
        assert (folder / "salida" / f"{clip}.fbx").stat().st_size > 10000
    assert (folder / "rig.fbx").read_bytes() == before
    assert {"export:idle", "export:arms"} <= set(session.stages)
    assert not list((session.dir / "exports").glob(".tmp_*"))


def test_contact_clip_is_solved_with_the_rig_hands(scene):
    core, session, folder = scene
    events = [{"type": "chord_hold", "start_s": 0.8, "end_s": 1.4, "chord": "Am", "use_reference": True},
              {"type": "pluck", "time_s": 1.71, "hand": "right", "finger": "index", "string": 2}]
    core.wait_job(core.start_job(session.dir, "instrument", {
        "annotations": {"schema_version": "1.0", "events": events}, "profile": GUITAR,
        "overrides": {"max_correction_m": 0.6, "hand_rotation_max_deg": 180}}), 120)
    assert "export:idle" not in session.stages  # cambiar contactos invalida lo exportado
    core.set_clip(session.dir, {"clip_id": "chord_am", "type": "chord_Am", "start_s": 0.5, "end_s": 2.0})
    status, report = export(core, session, "chord_am", rig=str(folder / "a_pose.blend"), overrides={"save_blend": True})
    print(report and (report["validation"], [(c["finger"], c["residual_mm"]) for c in report["contacts"]]))
    assert status["state"] == "succeeded", (status, report and report["contacts"])
    assert len(report["contacts"]) == 4 and report["contacts_unmet"] == 0
    meta = json.loads((session.dir / "exports" / "chord_am.motion.json").read_text())
    assert meta["origin"] == "captured_corrected" and meta["events"][0]["frame"] == 36
    # la yema medida en el archivo final está sobre la cuerda, no solo en el solver
    from mocap_core.instrument.geometry import Instrument
    from mocap_core.reconstruction.orientation import to_matrix
    with np.load(session.dir / "exports" / "chord_am.motion.npz") as z:
        f = 18
        axes = np.array(meta["rig"]["axes_canonical_to_blender"])
        bones = z["rig_bones"].tolist()
        tip = z["rig_heads_world_m"][f, bones.index(meta["rig"]["mapping"]["left_index_tip"])]
        hips = z["rig_heads_world_m"][f, bones.index(meta["rig"]["mapping"]["hips"])]
        string = to_matrix(z["instrument_quat_xyzw"][f]) @ Instrument(GUITAR).press_point(2, 1) + z["instrument_position_m"][f]
        assert np.linalg.norm((tip - hips) @ axes - string) < 0.006
    assert (session.dir / "exports" / "chord_am.blend").exists()


def test_glb_canonical_and_failures(scene, monkeypatch):
    core, session, folder = scene
    core.set_clip(session.dir, {"clip_id": "short", "start_s": 0.2, "end_s": 0.8})
    status, report = export(core, session, "short", rig=str(folder / "rig.fbx"), overrides={"format": "glb"})
    assert status["state"] in ("succeeded", "partial"), status
    print(report["validation"])
    job = core.start_job(session.dir, "export", {"clip_id": "short"})
    core.cancel_job(job)
    assert core.wait_job(job, 60)["state"] == "canceled"
    (folder / "malo.fbx").write_bytes(b"no soy un fbx")
    status = core.wait_job(core.start_job(session.dir, "retarget", {"rig": str(folder / "malo.fbx"), "profile": PROFILE}), 60)
    assert status["state"] == "failed"
    monkeypatch.setenv("MOCAP_BLENDER", "/no/existe")
    status, _ = export(core, session, "short", rig=str(folder / "rig.fbx"))
    assert status["state"] == "blocked" and status["error"]["code"] == "BLENDER_MISSING"
    status, report = export(core, session, "short", overrides={"format": "canonical"})
    assert status["state"] == "succeeded" and report["frames"] == 19
    with pytest.raises(MocapError):
        core.remove_clip(session.dir, "nada")
