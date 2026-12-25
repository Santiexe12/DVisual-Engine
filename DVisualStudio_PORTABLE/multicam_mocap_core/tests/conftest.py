import csv

import cv2
import numpy as np
import pytest

from mocap_core.api import MocapCore
from mocap_core.capture.recorder import CSV_FIELDS

SMALL = {"width": 160, "height": 120, "min_free_disk_mb": 1, "open_timeout_s": 5.0}


@pytest.fixture
def core(tmp_path):
    return MocapCore(tmp_path / "sessions")


@pytest.fixture
def events(core):
    collected = []
    core.subscribe_events(collected.append)
    return collected


def record(core, cameras, **capture):
    session = core.create_session({"capture": {**SMALL, **capture}, "cameras": cameras})
    status = core.wait_job(core.start_recording(session["session_id"]), 30)
    return session, status


def make_video(path, frames, fps):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*("MJPG" if path.suffix == ".avi" else "mp4v")),
                             fps, (160, 120))
    for i in range(frames):
        image = np.zeros((120, 160, 3), np.uint8)
        image[20:40, (i * 4) % 140:(i * 4) % 140 + 20] = 255
        writer.write(image)
    writer.release()
    return path
