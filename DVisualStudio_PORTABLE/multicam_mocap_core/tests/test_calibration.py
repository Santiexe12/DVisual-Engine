"""Criterios C.9: calibración sobre vídeo sintético, caso degenerado y montaje distinto."""
import json

import numpy as np
import pytest

from mocap_core.calibration import pattern as pattern_mod
from mocap_core.errors import MocapError
from synthetic import calibration_videos


def calibrate(core, folder, vary=True, sync=None):
    paths, pattern, ref, other = calibration_videos(folder, vary)
    sid = core.import_videos(paths)["session_id"]
    core.wait_job(core.start_job(sid, "sync", sync or {"offsets_s": {"cam1": 0.0}}), 60)
    job = core.start_job(sid, "calibrate", {"pattern": str(pattern), "overrides": {"sample_interval_s": 0.1333, "vertical_time_s": 0.0}})
    return sid, core.wait_job(job, 240), ref, other


def test_known_geometry_is_recovered(core, tmp_path):
    sid, status, ref, other = calibrate(core, tmp_path)
    assert status["state"] == "succeeded", status["error"]
    data = json.loads(open(status["result"]["path"]).read())
    a, b = data["cameras"]["cam0"], data["cameras"]["cam1"]
    assert a["K"][0][0] == pytest.approx(ref.K[0, 0], rel=0.01) and b["K"][0][0] == pytest.approx(other.K[0, 0], rel=0.01)
    center = np.array(b["center_ref"])
    print("centro", center, other.center, status["result"])
    assert np.linalg.norm(center - other.center) < 0.005  # 5 mm con 28 cm de separación
    angle = np.degrees(np.arccos((np.trace(np.array(b["R_cam_from_ref"]).T @ other.R) - 1) / 2))
    assert angle < 0.4
    assert status["result"]["pairs"]["cam0-cam1"]["holdout"]["distance_error_pct"]["median_abs"] < 0.5
    assert np.linalg.norm(data["vertical_ref"]) == pytest.approx(1)
    core.revoke_calibration(sid)
    assert "calibration" not in core.inspect_session(sid)["stages"]


def test_repeated_frontal_view_is_rejected(core, tmp_path):
    sid, status, *_ = calibrate(core, tmp_path, vary=False)
    assert status["state"] == "failed" and status["error"]["code"] == "CALIBRATION_INVALID"
    path = core.inspect_session(sid)["path"]
    assert not json.loads(open(f"{path}/calibration/report.json").read())["valid"]
    assert "calibration" not in core.inspect_session(sid)["stages"]


def test_unmeasured_pattern_is_refused(tmp_path):
    pattern_mod.write_files(pattern_mod.make(), tmp_path)
    with pytest.raises(MocapError, match="PATTERN_NOT_MEASURED"):
        pattern_mod.load(tmp_path / "pattern.json")
    pattern_mod.set_measure(tmp_path / "pattern.json", 23.4)
    assert pattern_mod.load(tmp_path / "pattern.json")["square_length_m"] == pytest.approx(0.0234)
