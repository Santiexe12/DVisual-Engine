"""Criterios A.5.1, A.5.3, A.5.4 y A.5.6 con fuentes sintéticas."""
import json
import time

import cv2
import numpy as np
import pytest

from conftest import SMALL, record
from mocap_core.capture import devices as devices_mod
from mocap_core.capture.backend import SyntheticSource
from mocap_core.errors import MocapError
from mocap_core.schema import validate


def terminal(events, job_id):
    return [e for e in events if e["job_id"] == job_id and e["event"] == "job.terminal"]


def test_two_cameras_record_sync_validate(core, events):
    session, status = record(core, ["synthetic:name=a", "synthetic:name=b,offset_ms=4"], max_duration_s=1.2,
                             preview_fps=10)
    assert status["state"] in ("succeeded", "partial"), status
    sid = session["session_id"]
    info = core.inspect_session(sid)
    for camera in info["cameras"]:
        assert camera["video"].endswith(f"{camera['camera_id']}.avi") and camera["frames"] > 20
    sync = core.wait_job(core.start_job(sid, "sync"), 30)
    assert sync["state"] == "succeeded" and sync["result"]["evidence"] == "shared_host_clock"
    assert sync["result"]["pairs"]["valid_fraction"] > 0.8
    assert core.validate_session(sid) == {"session_id": sid, "valid": True, "state": info["state"], "problems": []}
    with np.load(f"{session['path']}/sync/pairs.npz", allow_pickle=False) as pairs:
        assert pairs["skew_ns"].max() <= 16.7e6
    assert core.get_previews(sid)["cam0"].shape[1] == 160
    for event in events:
        validate(event, "job_event")
    assert len(terminal(events, status["job_id"])) == 1
    # caché reutilizada y detección de alteración
    again = core.start_job(sid, "sync")
    core.wait_job(again, 30)
    assert any(e["job_id"] == again and e["message_code"] == "CACHE_HIT" for e in events)
    with open(f"{session['path']}/capture/cam1.timestamps.csv", "a") as fh:
        fh.write("\n")
    assert not core.validate_session(sid)["valid"]


def test_single_camera_and_stop_then_no_overwrite(core):
    session = core.create_session({"capture": SMALL, "cameras": ["synthetic:"]})
    sid = session["session_id"]
    core.start_recording(sid)
    time.sleep(0.6)
    status = core.stop_recording(sid, 30)
    assert status["state"] == "succeeded" and status["result"]["cameras"]["cam0"]["frames_written"] > 5
    sync = core.wait_job(core.start_job(sid, "sync"), 30)
    assert sync["result"]["method"] == "single_camera" and not sync["result"]["triangulation_eligible"]
    with pytest.raises(MocapError, match="SESSION_STATE"):
        core.start_recording(sid)


@pytest.fixture
def sources(monkeypatch):
    created = []

    class Tracked(SyntheticSource):
        def __init__(self, *args):
            super().__init__(*args)
            created.append(self)

    monkeypatch.setattr(devices_mod, "SyntheticSource", Tracked)
    return created


@pytest.mark.parametrize("fault", ["fail_after=8", "stall_after=8"])
def test_one_camera_dies_other_survives(core, sources, fault):
    session, status = record(core, ["synthetic:name=a", f"synthetic:name=b,{fault}"], max_duration_s=1.5,
                             stall_timeout_s=0.3)
    assert status["state"] == "partial"
    cameras = {c["camera_id"]: c for c in core.inspect_session(session["session_id"])["cameras"]}
    assert cameras["cam0"]["frames"] > 30 and cameras["cam1"]["status"] == "partial"
    assert cameras["cam1"]["frames"] == 8
    assert sources[0].released
    assert sources[1].released is (fault.startswith("fail"))  # lectura colgada: se declara
    report = json.loads(open(f"{session['path']}/capture/capture_report.json").read())
    assert report["cameras"]["cam1"]["error"]["code"] == "DEVICE_DISCONNECTED"
    assert core.validate_session(session["session_id"])["valid"]


def test_cancel_keeps_partial_unpublished(core, sources, events):
    session = core.create_session({"capture": SMALL, "cameras": ["synthetic:name=a", "synthetic:name=b"]})
    sid = session["session_id"]
    job = core.start_recording(sid)
    time.sleep(0.6)
    core.cancel_job(job)
    assert core.wait_job(job, 30)["state"] == "canceled"
    info = core.inspect_session(sid)
    assert info["state"] == "canceled" and "capture" not in info["stages"]
    assert all(c["video"].endswith(".partial.avi") for c in info["cameras"])
    assert all(s.released for s in sources) and len(terminal(events, job)) == 1


def test_slow_writer_drops_are_recorded(core, monkeypatch):
    real = cv2.VideoWriter

    class Slow:
        def __init__(self, *args):
            self.inner = real(*args)

        def write(self, frame):
            time.sleep(0.08)
            self.inner.write(frame)

        def __getattr__(self, name):
            return getattr(self.inner, name)

    monkeypatch.setattr(cv2, "VideoWriter", Slow)
    session, status = record(core, ["synthetic:"], max_duration_s=1.0, max_queue_frames_per_camera=2)
    camera = status["result"]["cameras"]["cam0"]
    assert status["state"] == "partial" and camera["frames_dropped"] > 5
    rows = open(f"{session['path']}/capture/cam0.dropped.csv").read().splitlines()
    assert len(rows) - 1 == camera["frames_dropped"]
    assert core.validate_session(session["session_id"])["valid"]


def test_open_failure_policies(core, monkeypatch):
    def broken(self):
        if "name=bad" in self.device_id:
            raise MocapError("DEVICE_OPEN_FAILED", "ocupada", stage="capture")
        return original(self)

    original = SyntheticSource.open
    monkeypatch.setattr(SyntheticSource, "open", broken)
    cameras = ["synthetic:name=ok", "synthetic:name=bad"]
    _, status = record(core, cameras, max_duration_s=0.5)
    assert status["state"] == "partial"
    session, status = record(core, cameras, max_duration_s=0.5, on_camera_failure="abort")
    assert status["state"] == "failed" and status["error"]["code"] == "DEVICE_OPEN_FAILED"
    assert core.inspect_session(session["session_id"])["state"] == "failed"


def test_disk_check(core):
    _, status = record(core, ["synthetic:"], min_free_disk_mb=10_000_000)
    assert status["state"] == "failed" and status["error"]["code"] == "OUT_OF_DISK"


def test_missing_device_is_never_substituted():
    path = "\\\\?\\usb#vid_1&pid_2#abc#{%s}\\global"
    present = [devices_mod._device("msmf", 0, "c", path % "e5323777"),
               devices_mod._device("dshow", 0, "c", path % "65e8773d")]
    present[0]["device_id"], present[1]["device_id"] = "msmf:aaa", "dshow:bbb"
    with pytest.raises(MocapError, match="DEVICE_NOT_FOUND"):
        devices_mod.resolve("msmf:zzz", present)
    with pytest.raises(MocapError, match="DEVICE_DUPLICATE"):
        devices_mod.check_distinct(["msmf:aaa", "dshow:bbb"], present)
    assert devices_mod.probe_device("synthetic:fps=30", {**SMALL, "fps": 30, "fourcc": "MJPG"})["measured_fps"] > 25


def test_late_open_and_unverified_video_are_not_published(core, monkeypatch):
    original = SyntheticSource.open

    def slow(self):
        if "name=late" in self.device_id:
            time.sleep(1.0)
        return original(self)

    monkeypatch.setattr(SyntheticSource, "open", slow)
    session, status = record(core, ["synthetic:name=ok", "synthetic:name=late"], open_timeout_s=0.5,
                             max_duration_s=1.0)
    assert status["state"] == "partial" and status["result"]["cameras"]["cam1"]["frames_written"] == 0
    monkeypatch.setattr("mocap_core.capture.recorder.count_frames", lambda path: (0, False))
    session, status = record(core, ["synthetic:"], max_duration_s=0.3)
    info = core.inspect_session(session["session_id"])
    assert status["state"] == "failed" and info["cameras"][0]["video"].endswith(".partial.avi")
    assert "capture" not in info["stages"]
