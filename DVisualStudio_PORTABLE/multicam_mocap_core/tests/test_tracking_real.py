"""Inferencia real. Requiere modelos instalados (MOCAP_MODELS) y, para las manos, fotografías del
repositorio oficial google-ai-edge/mediapipe (MOCAP_TEST_IMAGES = .../gesture_recognizer/testdata/raw_data).
Las fotos muestran personas reales: no se redistribuyen con el proyecto.
"""
import json
import os
from pathlib import Path

import cv2
import numpy as np
import pytest

from mocap_core.api import MocapCore
from mocap_core.tracking import models

pytest.importorskip("mediapipe")
pytestmark = pytest.mark.skipif(not all(v["available"] for v in models.status(models.model_dir()).values()),
                                reason="modelos no instalados")

# Lado anatómico de la mano levantada, anotado mirando cada foto (sin espejo).
HANDS = {"four/06aa70cc-a12a-4b1e-85cf-e54d44c19a3a.jpg": 0, "four/077fa4bf-a99e-496b-b895-709afc614eec.jpg": 1,
         "four/07a5a144-c635-4441-aedb-5c8e9da79aac.jpg": 1, "rock/026fd791-8f64-4fae-8cb0-0e01dc4362ce.jpg": 1}


def track(tmp_path, image, frames=4, **overrides):
    video = tmp_path / "v.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 30, image.shape[1::-1])
    for _ in range(frames):
        writer.write(image)
    writer.release()
    core = MocapCore(tmp_path / "s")
    sid = core.import_videos([video])["session_id"]
    status = core.wait_job(core.start_job(sid, "track", {"overrides": overrides}), 120)
    assert status["state"] == "succeeded", status
    return core, sid, core.get_landmarks(sid, "cam0")


def test_pose_on_real_photo(tmp_path):
    data_module = pytest.importorskip("skimage.data")
    _, _, data = track(tmp_path, data_module.astronaut()[:, :, ::-1])
    assert data["body_xy"].shape == (4, 33, 2) and data["body_valid"][:, [0, 11, 12]].all()
    nose, left_shoulder, right_shoulder = data["body_xy"][3, [0, 11, 12]]
    assert nose == pytest.approx([0.44, 0.26], abs=0.05)
    assert left_shoulder[0] > nose[0] > right_shoulder[0]  # su izquierda está a la derecha de la imagen
    assert np.isfinite(data["body_world_model"]).all()


def test_blank_video_has_no_false_data(tmp_path):
    _, _, data = track(tmp_path, np.full((480, 640, 3), 90, np.uint8))
    assert (data["frame_status"] == 1).all()
    assert np.isnan(data["body_xy"]).all() and not data["hands_valid"].any()


@pytest.mark.parametrize("name,side", HANDS.items())
def test_anatomical_side_on_real_hands(tmp_path, name, side):
    root = os.environ.get("MOCAP_TEST_IMAGES")
    if not root:
        pytest.skip("MOCAP_TEST_IMAGES no definido")
    image = cv2.imread(str(Path(root) / name))
    (tmp_path / "a").mkdir()
    core, sid, data = track(tmp_path / "a", image)
    assert data["hands_valid"][:, side].all()
    wrist = data["hands_xy"][3, side, 0]
    assert np.linalg.norm(wrist - data["body_xy"][3, 15 + side]) < 0.08
    path = Path(core.inspect_session(sid)["path"]) / "tracking" / "quality.json"
    handedness = json.loads(path.read_text("utf-8"))["cameras"]["cam0"]["handedness"]
    assert handedness["label_disagrees_with_wrist"] == 0
    # el mismo cuadro en espejo, declarado como tal, produce el mismo resultado físico
    (tmp_path / "b").mkdir()
    _, _, mirrored = track(tmp_path / "b", cv2.flip(image, 1), cameras={"cam0": {"mirrored": True}})
    assert mirrored["hands_valid"][:, side].all()
    assert mirrored["hands_xy"][3, side, 0] == pytest.approx(wrist, abs=0.02)
