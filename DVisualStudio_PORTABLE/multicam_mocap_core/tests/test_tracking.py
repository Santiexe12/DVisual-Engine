"""Asociación, lateralidad, ROI, ausencias, caché y cancelación con un adaptador simulado.

No demuestran nada sobre la inferencia; eso está en test_tracking_real.py.
"""
import threading

import numpy as np
import pytest

from conftest import make_video
from mocap_core.api import MocapCore
from mocap_core.config import load_config
from mocap_core.tracking import association as assoc
from mocap_core.tracking import engine
from mocap_core.tracking import landmark_store as store
from mocap_core.tracking.adapters.base import HandDetection, PoseDetection

SIZE = (640, 480)
CFG = load_config()["tracking"]


def pose(cx=320, left_wrist=(420, 300), right_wrist=(220, 300), visibility=1.0):
    px = np.full((33, 2), (cx, 100.0))
    px[11], px[12] = (cx + 60, 180), (cx - 60, 180)
    px[23], px[24] = (cx + 40, 340), (cx - 40, 340)
    px[13], px[14] = (cx + 90, 260), (cx - 90, 260)
    px[15], px[16] = left_wrist, right_wrist
    vis = np.full(33, visibility, np.float32)
    return PoseDetection((px / SIZE).astype(np.float32), np.zeros(33, np.float32), np.zeros((33, 3), np.float32),
                         vis, vis.copy())


def hand(wrist, label, score=0.95, source="full"):
    px = np.array(wrist, float) + np.linspace(0, 30, 21)[:, None] * np.array([0.3, -1.0])
    return HandDetection((px / SIZE).astype(np.float32), np.zeros(21, np.float32),
                         np.zeros((21, 3), np.float32), label, score, source)


def side_x(result, side):
    return result[side][0].xy[0, 0] * SIZE[0] if result[side] else None


def test_wrist_wins_over_wrong_label_and_single_hand_is_kept():
    h = assoc.HandAssociator(SIZE, True, True)
    both = h.assign([hand((222, 298), "Left"), hand((418, 302), "Right")], pose(), True, 0.0)
    assert side_x(both, 0) == pytest.approx(418) and side_x(both, 1) == pytest.approx(222)
    h.commit(both, 0.0)
    assert h.label_disagree == 2  # la inversión queda contada, no se intercambia
    only = h.assign([hand((221, 300), "Right")], pose(), True, 0.033)
    assert only[0] is None and side_x(only, 1) == pytest.approx(221)


def test_crossed_hands_follow_continuity():
    h = assoc.HandAssociator(SIZE, True, True)
    h.commit(h.assign([hand((345, 300), "Left"), hand((295, 300), "Right")],
                      pose(left_wrist=(345, 300), right_wrist=(295, 300)), True, 0.0), 0.0)
    result = h.assign([hand((340, 300), "Right", 0.5), hand((300, 300), "Left", 0.5)],
                      pose(left_wrist=(320, 300), right_wrist=(320, 300)), True, 0.033)
    assert side_x(result, 0) == pytest.approx(340) and side_x(result, 1) == pytest.approx(300)


def test_no_stealing_other_persons_hand_and_label_only_rule():
    h = assoc.HandAssociator(SIZE, True, True)
    hidden = pose(visibility=1.0)
    hidden.visibility[[15, 16]] = 0.0
    far = [hand((60, 60), "Left")]
    assert h.assign(far, pose(), True, 0.0) == [None, None]
    assert h.assign(far, hidden, True, 0.0) == [None, None]
    alone = h.assign(far, None, False, 0.0)
    assert alone[0][1] == assoc.ASSIGN_LABEL and alone[1] is None
    assert assoc.HandAssociator(SIZE, True, False).assign(far, None, False, 0.0) == [None, None]


def test_actor_identity_is_not_swapped():
    selector = assoc.ActorSelector(SIZE)
    assert selector.update([pose(320)], 0.0) == (0, False)
    assert selector.update([pose(560), pose(325)], 0.033) == (1, False)
    assert selector.update([pose(80)], 0.066) == (-1, True)  # solo queda otra persona
    assert selector.update([pose(330)], 0.1) == (0, False)


def test_roi_coordinates_return_to_full_frame():
    roi = (100, 50, 200, 160)
    det = hand((0, 0), "Left")
    det.xy = np.full((21, 2), (0.5, 0.25), np.float32)
    det.z = np.full(21, 0.1, np.float32)
    assoc.crop_to_frame(det, roi, SIZE)
    assert det.xy[0] * SIZE == pytest.approx([200, 90])
    assert det.z[0] == pytest.approx(0.1 * 200 / 640)
    x, y, w, h = assoc.wrist_roi(pose(left_wrist=(630, 470)), 0, SIZE)
    assert x >= 0 and y >= 0 and x + w <= 640 and y + h <= 480


class Fake:
    """Guion por cuadro. La mano derecha solo aparece en el recorte."""

    def __init__(self, gate: threading.Event | None = None):
        self.row, self.calls, self.created, self.gate, self.seen = -1, 0, 0, gate, []

    def factory(self, verified=True, model="m1"):
        def make(cfg):
            def create():
                self.created += 1
                self.row = -1
                return self, self
            return create, {"sdk": "fake", "models": {"id": model}}, verified
        return make

    def detect(self, rgb, t_ms):
        if t_ms in self.seen[-1:]:  # la segunda llamada del cuadro es la de manos
            return [] if self.row == 2 else [hand((420, 300), "Left")]
        self.seen.append(t_ms)
        self.row += 1
        self.calls += 1
        if self.gate:
            self.gate.wait(5)
        return [] if self.row == 2 else [pose()]

    def detect_crop(self, rgb):
        self.crop_shape = rgb.shape
        if self.row == 2:
            return []
        det = hand((0, 0), "Right")
        x, y, w, h = assoc.wrist_roi(pose(), 1, SIZE)
        det.xy = ((np.array([220, 300]) - (x, y)) / (w, h) + np.zeros((21, 2))).astype(np.float32)
        return [det]

    def close(self):
        pass


@pytest.fixture
def imported(tmp_path):
    import cv2
    path = tmp_path / "a.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, SIZE)
    for _ in range(6):
        writer.write(np.zeros((480, 640, 3), np.uint8))
    writer.release()

    def build(fake, **factory):
        core = MocapCore(tmp_path / "s", tracking_factory=fake.factory(**factory))
        return core, core.import_videos([path])["session_id"]

    return build


def run(core, sid, **overrides):
    return core.wait_job(core.start_job(sid, "track", {"overrides": overrides}), 30)


def test_pipeline_masks_cache_and_invalidation(imported):
    fake = Fake()
    core, sid = imported(fake)
    status = run(core, sid)
    assert status["state"] == "succeeded", status
    data = core.get_landmarks(sid, "cam0")
    assert data["frame_status"].tolist() == [0, 0, store.FRAME_NO_PERSON, 0, 0, 0]
    assert np.isnan(data["body_xy"][2]).all() and not data["body_valid"][2].any()
    assert np.isnan(data["hands_xy"][2]).all() and not data["hands_valid"][2].any()
    assert data["hands_valid"][[0, 1, 3]].all()
    assert np.all(data["provenance_flags"][0, 54:] & store.FROM_ROI)
    assert data["hands_xy"][0, 1, 0] * SIZE == pytest.approx([220, 300], abs=0.01)
    assert np.all(np.diff(data["times_ns"]) > 0)
    assert core.validate_session(sid)["valid"]

    assert run(core, sid)["result"]["cameras"]["cam0"]["cached"] and fake.calls == 6
    assert run(core, sid, hand_roi="off")["result"]["cameras"]["cam0"]["right_hand"] == 0
    assert fake.calls == 12
    core.tracking_factory = fake.factory(model="m2")
    assert not run(core, sid)["result"]["cameras"]["cam0"]["cached"] and fake.calls == 18


def test_stride_and_mirror_metadata(imported):
    core, sid = imported(Fake())
    status = run(core, sid, frame_stride=2, cameras={"cam0": {"mirrored": True}}, save_debug_overlay=True)
    assert status["state"] == "succeeded", status
    data = core.get_landmarks(sid, "cam0")
    assert data["frame_status"][1::2].tolist() == [store.FRAME_SKIPPED] * 3
    info = core.inspect_session(sid)
    assert any(o["path"].endswith("cam0.overlay.avi") for o in info["stages"]["tracking"]["outputs"])
    assert info["stages"]["tracking"]["parameters"]["cameras"]["cam0"]["mirrored"]


def test_cancel_publishes_nothing_and_missing_model_is_explicit(imported, tmp_path):
    gate = threading.Event()
    core, sid = imported(Fake(gate))
    job = core.start_job(sid, "tracking")
    core.cancel_job(job)
    gate.set()
    assert core.wait_job(job, 30)["state"] == "canceled"
    assert "tracking" not in core.inspect_session(sid)["stages"]
    real = MocapCore(tmp_path / "s")
    status = run(real, sid, model_dir=str(tmp_path / "empty"))
    assert status["state"] == "failed" and status["error"]["code"] == "MODEL_MISSING"
