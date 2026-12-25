"""Tanda E: orquestador (caché, reanudación, bloqueos, cancelación), recuperación, configuración y tomas largas.

Usa el detector simulado de test_tracking; no demuestra nada sobre la inferencia.
"""
import os
import signal
import subprocess
import sys
import threading
import time

import numpy as np
import pytest

from mocap_core import configio
from mocap_core.api import MocapCore
from mocap_core.config import load_config
from mocap_core.export import blender_runner
from mocap_core.tracking.adapters.base import PoseDetection
from test_tracking import SIZE, Fake


class Posed(Fake):
    """El mismo guion, con coordenadas "world" plausibles (actor de frente) para reconstruir."""

    def detect(self, rgb, t_ms):
        found = super().detect(rgb, t_ms)
        if found and isinstance(found[0], PoseDetection):
            world = np.zeros((33, 3), np.float32)
            for left, x, y in ((11, .18, -.45), (13, .28, -.22), (15, .22, -.02), (23, .10, 0), (25, .12, .40),
                               (27, .12, .80)):
                world[left], world[left + 1] = (x, y, 0), (-x, y, 0)
            world[0] = (0, -.65, -.08)
            found[0].world = world
        return found


@pytest.fixture
def take(tmp_path):
    import cv2
    paths = []
    for name in ("a.avi", "b.avi"):
        writer = cv2.VideoWriter(str(tmp_path / name), cv2.VideoWriter_fourcc(*"MJPG"), 30, SIZE)
        for i in range(45):
            writer.write(np.full((480, 640, 3), i, np.uint8))
        writer.release()
        paths.append(tmp_path / name)

    def build(fake):
        core = MocapCore(tmp_path / "s", tracking_factory=fake.factory())
        return core, core.import_videos(paths)["session_id"]

    return build


def go(core, sid, **options):
    status = core.wait_job(core.run_pipeline(sid, options), 180)
    return status, {k: v["status"] for k, v in status["result"].get("stages", {}).items()}


def test_end_to_end_cache_resume_and_config_change(take, tmp_path):
    fake = Posed()
    core, sid = take(fake)
    events = []
    core.subscribe_events(events.append)
    status, stages = go(core, sid, format="canonical", output_dir=str(tmp_path / "out"))
    assert status["state"] in ("succeeded", "partial"), status
    assert stages["tracking"] == stages["reconstruction"] == "done"
    assert stages["calibration"] == stages["instrument"] == stages["retarget"] == "skipped"
    assert status["result"]["stages"]["reconstruction"]["metric"] is False
    assert (tmp_path / "out" / "full_take.motion.npz").is_file()
    with np.load(tmp_path / "out" / "full_take.motion.npz", allow_pickle=False) as motion:
        assert np.isfinite(motion["local_quat_xyzw"]).all() and len(motion["frame_interpolated"]) > 30
    assert sum(e["event"] == "job.terminal" for e in events) == 1
    frames = fake.calls

    _, again = go(core, sid)  # recuerda formato y carpeta
    assert again["tracking"] == again["reconstruction"] == again["export"] == "cached" and fake.calls == frames

    _, changed = go(core, sid, config={"reconstruction": {"cutoff_body_hz": 3.0}})
    assert changed["tracking"] == "cached" and changed["reconstruction"] == changed["export"] == "done"
    assert fake.calls == frames

    _, resumed = go(core, sid, from_stage="export")
    assert resumed["reconstruction"] == "cached" and resumed["export"] == "done"
    assert core.validate_session(sid)["valid"]


def test_missing_model_blocks_only_dependents(take, tmp_path):
    core, sid = take(Posed())
    real = MocapCore(tmp_path / "s")
    status, stages = go(real, sid, config={"tracking": {"model_dir": str(tmp_path / "vacio")}}, format="canonical")
    assert status["state"] == "blocked", status
    assert stages["sync"] == "partial" and stages["tracking"] == "blocked"  # importada: sync sin referencia
    assert stages["reconstruction"] == stages["export"] == "blocked"


def test_without_rig_or_blender_falls_back_to_canonical(take, monkeypatch, tmp_path):
    core, sid = take(Posed())
    monkeypatch.setenv("MOCAP_BLENDER", "/no/existe")
    monkeypatch.setenv("PATH", "")
    rig = tmp_path / "rig.fbx"
    rig.write_bytes(b"x")
    profile = tmp_path / "p.json"
    profile.write_text((__import__("pathlib").Path(__file__).parents[1] / "configs" / "retarget_mixamo.json")
                       .read_text("utf-8"), "utf-8")
    status, stages = go(core, sid, rig=str(rig), rig_profile=str(profile))
    assert status["state"] == "partial" and stages["retarget"] == "blocked", status
    assert status["result"]["stages"]["export"]["format"] == "canonical"


def test_cancel_keeps_finished_work(take):
    gate = threading.Event()
    core, sid = take(Posed(gate))
    job = core.run_pipeline(sid, {"format": "canonical"})
    while "sync" not in core.inspect_session(sid)["stages"]:
        time.sleep(0.02)
    core.cancel_job(job)
    gate.set()
    assert core.wait_job(job, 30)["state"] == "canceled"
    stages = core.inspect_session(sid)["stages"]
    assert "capture" in stages and "sync" in stages and "tracking" not in stages
    assert core.validate_session(sid)["valid"]


@pytest.mark.skipif(blender_runner.find() is None, reason="Blender no disponible")
def test_video_to_fbx_with_generated_rig(take):
    from pathlib import Path
    core, sid = take(Posed())
    status, stages = go(core, sid, test_rig=True,
                        rig_profile=str(Path(__file__).parents[1] / "configs" / "retarget_mixamo.json"))
    assert stages["retarget"] == stages["export"] == "done", status
    assert status["result"]["stages"]["export"]["clips"]["full_take"]["files"][0].endswith(".fbx")


def test_long_take_uses_disk_blocks_and_per_camera_stride(take, tmp_path):
    core, sid = take(Posed())
    core.wait_job(core.start_job(sid, "track", {}), 60)
    plain = core.get_landmarks(sid, "cam0")
    core.tracking_factory = Posed().factory(model="otro")
    status = core.wait_job(core.start_job(sid, "track", {"overrides": {
        "block_frames": 30, "cameras": {"cam1": {"frame_stride": 3}}}}), 60)
    assert status["state"] == "succeeded", status
    blocked = core.get_landmarks(sid, "cam0")
    for name in plain:
        assert np.array_equal(plain[name], blocked[name], equal_nan=plain[name].dtype.kind == "f"), name
    assert int((core.get_landmarks(sid, "cam1")["frame_status"] != 2).sum()) == 15
    folder = core._session(sid).dir
    assert not list((folder / "tmp").glob("*"))
    with np.load(folder / "tracking" / "cam0.hand_detections.npz", allow_pickle=False) as raw:
        assert len(raw["frame_index"]) > 45


def test_config_roundtrip(tmp_path):
    config = load_config({"tracking": {"cameras": {"cam0": {"mirrored": True, "actor_hint": [0.5, 0.4]}}}},)
    configio.write_config(config, tmp_path / "c.toml")
    assert load_config(tmp_path / "c.toml") == config


def test_recover_killed_recording(tmp_path):
    config = tmp_path / "c.toml"
    config.write_text("[capture]\nwidth = 1280\nheight = 720\nmin_free_disk_mb = 1\n", "utf-8")
    process = subprocess.Popen([sys.executable, "-m", "mocap_core.cli", "capture", "--config", str(config),
                                "--camera", "synthetic:name=a", "--out", str(tmp_path / "s"), "--duration", "60"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 30
        sidecar = None
        while time.monotonic() < deadline:
            sidecar = next((tmp_path / "s").glob("*/capture/cam0.partial.csv"), None)
            if sidecar and len(sidecar.read_text("utf-8").splitlines()) > 45:
                break
            time.sleep(0.1)
        core = MocapCore(tmp_path / "s")
        session = sidecar.parents[1]
        with pytest.raises(Exception, match="SESSION_BUSY"):  # el grabador sigue vivo
            core.recover(session)
    finally:
        process.send_signal(signal.SIGKILL if os.name != "nt" else signal.SIGTERM)
        process.wait(10)
    result = core.recover(session)
    assert result["state"] == "partial", result
    assert core.validate_session(session)["valid"]
    assert (session / "capture" / "cam0.partial.avi").is_file()  # lo original no se borra
    assert core.wait_job(core.start_job(session, "sync"), 30)["state"] == "succeeded"
