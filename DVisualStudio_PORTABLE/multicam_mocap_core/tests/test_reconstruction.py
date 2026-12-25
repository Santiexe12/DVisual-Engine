"""Criterios C.9 con verdad conocida: triangulación, procedencia, ausencias, filtro y esqueleto."""
import json

import numpy as np
import pytest

from mocap_core.api import MocapCore
from mocap_core.paths import write_json
from mocap_core.reconstruction import filters
from mocap_core.reconstruction.orientation import to_matrix, to_quat
from mocap_core.reconstruction.skeleton import INDEX, NAMES, PARENTS
from mocap_core.reconstruction.stereo import triangulate
from synthetic import actor, calibration_dict, cameras, look_at, make_session, track

T0 = np.arange(90) / 30
T1 = T0 + 0.009  # sin genlock: la segunda cámara ve al actor 9 ms después


def run(core, session, stage, **options):
    status = core.wait_job(core.start_job(session.dir, stage, options), 120)
    if status["state"] == "failed":
        return status, None
    with np.load(session.dir / "reconstruction" / "world.npz") as z:
        return status, {k: z[k] for k in z.files}


def build(tmp_path, change=None, cams=None, noise=1.0, offset=True, kind="live"):
    cams = cams or cameras()
    tracks = {"cam0": track(cams["cam0"], T0, noise=noise), "cam1": track(cams["cam1"], T1 if offset else T0, noise=noise, seed=1)}
    if change:
        change(tracks)
    session = make_session(tmp_path / "s", tracks, kind=kind)
    vertical = (cams["cam0"].R @ [0, 1.0, 0]).tolist()
    write_json(tmp_path / "cal.json", calibration_dict(cams, vertical))
    core = MocapCore(tmp_path / "s")
    core.wait_job(core.start_job(session.dir, "sync"), 30)
    return core, session, {"calibration": str(tmp_path / "cal.json")}


def error_mm(points, times, rows=slice(None)):
    """Error tras alinear solo el origen (el marco canónico se define desde la propia toma)."""
    truth = np.array([actor(t) for t in times / 1e9])
    d = points - truth
    d -= np.nanmedian(d[:, [23, 24]], axis=(0, 1))
    return np.linalg.norm(d, axis=2)[rows] * 1000


def test_triangulation_exact_and_degenerate():
    cams = [cameras()["cam0"], cameras()["cam1"], look_at((0, 1.2, 1.6), (0, 0.2, 0))]
    truth = actor(0.3)
    px = np.stack([c.project(truth) for c in cams], axis=1)
    ok = np.ones((75, 3), bool)
    two = triangulate(px[:, :2], ok[:, :2], cams[:2], 5, 3)
    assert two["ok"].all() and np.abs(two["xyz"] - truth).max() < 1e-5
    bad = px.copy()
    bad[:, 2] += 60  # tercera cámara equivocada: el consenso la descarta
    three = triangulate(bad, ok, cams, 5, 3)
    assert np.abs(three["xyz"] - truth).max() < 1e-5 and not three["used"][:, 2].any()
    twin = [cams[0], look_at((-0.59, 0.5, 1.5), (0, 0.25, 0))]
    flat = triangulate(np.stack([c.project(truth) for c in twin], 1), ok[:, :2], twin, 5, 3)
    assert not flat["ok"].any() and np.isnan(flat["xyz"]).all()  # ángulo insuficiente
    single = ok[:, :2].copy()
    single[:, 1] = False
    assert not triangulate(px[:, :2], single, cams[:2], 5, 3)["ok"].any()


def test_calibrated_accuracy_axes_and_bones(tmp_path):
    core, session, options = build(tmp_path)
    status, w = run(core, session, "reconstruct", **options)
    assert status["state"] == "succeeded", status
    assert status["result"]["mode"] == "multi_calibrated" and status["result"]["metric"]
    raw, smooth = error_mm(w["points_raw_m"], w["times_ns"]), error_mm(w["points_filtered_m"], w["times_ns"])
    print("mm crudo", np.nanmedian(raw), np.nanpercentile(raw, 95), "filtrado", np.nanmedian(smooth), np.nanpercentile(smooth, 95))
    # umbral de esta escena: 1 px de ruido a ~1,5 m con 9 ms de desfase entre cámaras
    assert np.nanmedian(raw) < 5 and np.nanpercentile(smooth, 95) < 15 and np.nanmedian(smooth) < np.nanmedian(raw)
    assert (w["provenance_flags"] & 1).astype(bool).mean() > 0.95
    sk = core.get_skeleton(session.dir)
    assert np.isfinite(sk["positions_m"]).all()
    assert np.linalg.norm(sk["local_quat_xyzw"], axis=2) == pytest.approx(1)
    assert ((sk["local_quat_xyzw"][1:] * sk["local_quat_xyzw"][:-1]).sum(axis=2) > 0).all()
    for j, p in enumerate(PARENTS):
        if p >= 0:
            d = np.linalg.norm(sk["positions_m"][:, j] - sk["positions_m"][:, p], axis=1)
            assert np.ptp(d) < 1e-6, NAMES[j]
    truth = np.array([actor(t) for t in w["times_ns"] / 1e9])
    shift = np.median(truth[:, [23, 24]].mean(1), axis=0)
    for name, landmark in (("left_forearm", 13), ("right_forearm", 14), ("left_hand", 15), ("right_hand", 16),
                           ("left_index_tip", 41), ("right_middle_tip", 66), ("right_leg", 26)):
        d = np.linalg.norm(sk["positions_m"][:, INDEX[name]] + shift - truth[:, landmark], axis=1) * 1000
        print(name, np.median(d))
        assert np.median(d) < 25, name


def test_occluded_hand_uses_labelled_prior_and_short_gap(tmp_path):
    def change(tracks):
        for name in ("hands_valid", "hands_xy", "hands_world_model"):
            fill = False if name == "hands_valid" else np.nan
            tracks["cam1"][name][20:50, 0] = fill   # izquierda oculta solo en cam1
            tracks["cam0"][name][60:63, 1] = fill   # derecha oculta en ambas, hueco corto
            tracks["cam1"][name][60:63, 1] = fill
            tracks["cam0"][name][70:88, 1] = fill   # hueco largo en ambas
            tracks["cam1"][name][70:88, 1] = fill
    core, session, options = build(tmp_path, change)
    _, w = run(core, session, "reconstruct", **options)
    flags, points = w["provenance_flags"], w["points_filtered_m"]
    assert (flags[25:45, 33:54] == 2).all()
    assert np.median(error_mm(points, w["times_ns"])[25:45, 33:54]) < 25
    assert (flags[61, 54:75] == 4).all()
    assert (flags[73:85, 54:75] == 0).all() and np.isnan(points[73:85, 54:75]).all()  # nada inventado ni en el origen
    assert np.isfinite(points[flags > 0]).all()
    sk = core.get_skeleton(session.dir)
    assert (sk["joint_state"][75:85, INDEX["right_index_1"]] & 8).all()  # rotación mantenida y marcada


def test_swapped_hands_or_moved_camera_are_not_triangulated(tmp_path):
    def swap(tracks):
        for name in ("hands_xy", "hands_world_model"):
            tracks["cam1"][name][30:40] = tracks["cam1"][name][30:40, ::-1].copy()
    (tmp_path / "a").mkdir()
    core, session, options = build(tmp_path / "a", swap)
    _, w = run(core, session, "reconstruct", **options)
    assert not (w["provenance_flags"][31:39, 33:] & 1).any()
    (tmp_path / "b").mkdir()
    core, session, options = build(tmp_path / "b")
    moved = {**cameras(), "cam1": look_at((0.7, 0.45, 1.4), (0, 0.6, 0), 900.0)}
    write_json(tmp_path / "b" / "cal.json", calibration_dict(moved))
    status, _ = run(core, session, "reconstruct", **options)
    assert status["state"] == "failed" and status["error"]["code"] == "CALIBRATION_MISMATCH"


def test_uncalibrated_and_mono_are_labelled(tmp_path):
    def change(tracks):
        for name in ("hands_valid", "hands_xy", "hands_world_model"):
            tracks["cam0"][name][20:50, 1] = False if name == "hands_valid" else np.nan
    core, session, _ = build(tmp_path, change)
    status, w = run(core, session, "reconstruct", overrides={"shoulder_width_m": 0.36, "primary_camera": "cam0"})
    result = status["result"]
    assert result["mode"] == "multi_uncalibrated" and result["units"] == "m_estimated" and not result["metric"]
    assert any("CALIBRATION_FALLBACK" in m for m in status["warnings"])
    assert not (w["provenance_flags"] & 1).any()
    assert (w["provenance_flags"][25:45, 54:75] == 2 | 32).all()
    assert np.nanmedian(error_mm(w["points_filtered_m"], w["times_ns"])) < 60  # inclinación de cámara sin corregir
    status, w = run(core, session, "reconstruct", overrides={"mode": "mono_estimated", "vertical": "actor", "shoulder_width_m": 0.36})
    assert status["result"]["mode"] == "mono_estimated" and np.nanmedian(error_mm(w["points_filtered_m"], w["times_ns"])) < 12
    status, _ = run(core, session, "reconstruct", overrides={"mode": "multi_calibrated"})
    assert status["error"]["code"] == "CALIBRATION_INVALID"


def test_calibration_is_bound_to_the_setup(tmp_path):
    core, session, options = build(tmp_path)
    data = calibration_dict(cameras())
    data["cameras"]["cam1"]["setup"]["device_id"] = "dev:otra"
    write_json(tmp_path / "cal.json", data)
    status, _ = run(core, session, "reconstruct", overrides={"mode": "multi_calibrated"}, **options)
    assert status["error"]["code"] == "CALIBRATION_MISMATCH"
    status, _ = run(core, session, "reconstruct", overrides={"mode": "multi_calibrated"}, accept_setup=True, **options)
    assert status["state"] == "succeeded"


def test_filter_reduces_jitter_keeps_fast_motion_and_cuts():
    times = (np.arange(240) / 30 * 1e9).astype(np.int64)
    t = times / 1e9
    truth = np.zeros((240, 2, 3))
    truth[:, 1, 0] = 0.08 * np.sin(2 * np.pi * 3 * t)  # rasgueo: 16 cm a 3 Hz
    noisy = truth + np.random.default_rng(2).normal(0, 0.003, truth.shape)
    out = filters.smooth(noisy, times, filters.segments(times), 2.5, 12.0)
    jitter = lambda x: np.abs(np.diff(x[:, 0], 2, axis=0)).mean()
    assert jitter(out) < 0.35 * jitter(noisy)
    amplitude = np.percentile(out[:, 1, 0], 98) / np.percentile(truth[:, 1, 0], 98)
    print("amplitud", amplitude)
    assert amplitude > 0.88
    assert not filters.spikes(truth, filters.segments(times), 0.12, np.ones((240, 2), bool)).any()
    jumped = truth.copy()
    jumped[100, 0] = 0.5
    assert np.argwhere(filters.spikes(jumped, filters.segments(times), 0.12, np.zeros((240, 2), bool))).tolist() == [[100, 0]]
    assert [s.start for s in filters.segments(times, [4.0])] == [0, 120]


def test_manual_edits_recompute_without_tracking(tmp_path):
    core, session, options = build(tmp_path)
    run(core, session, "reconstruct", **options)
    before = session.stages["tracking"]["completed_utc"]
    core.set_edits(session.dir, {"edits": [
        {"op": "set_point", "joint": "left_wrist", "start_s": 1.0, "end_s": 1.2, "xyz": [0.4, 0.3, 0.3]},
        {"op": "set_rotation", "joint": "head", "start_s": 1.0, "end_s": 1.2, "quaternion_xyzw": [0, 0, 0, 2]}]})
    _, w = run(core, session, "reconstruct", **options)
    rows = (w["times_ns"] >= 1.0e9) & (w["times_ns"] < 1.2e9)
    assert (w["provenance_flags"][rows, 15] == 64).all() and np.allclose(w["points_filtered_m"][rows, 15], [0.4, 0.3, 0.3])
    assert np.allclose(core.get_skeleton(session.dir)["local_quat_xyzw"][rows, INDEX["head"]], [0, 0, 0, 1])
    assert session.stages["tracking"]["completed_utc"] == before
    assert json.loads((session.dir / "reconstruction" / "quality.json").read_text())["mode"] == "multi_calibrated"


def test_quaternion_roundtrip():
    q = np.random.default_rng(0).normal(size=(500, 4))
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    back = to_quat(to_matrix(q))
    assert np.abs((q * back).sum(axis=1)) == pytest.approx(1)
