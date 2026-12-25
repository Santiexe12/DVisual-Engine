"""Escena de geometría conocida: cámaras con distorsión, actor articulado y vídeo de calibración."""
import csv

import cv2
import numpy as np

from mocap_core.calibration import pattern as pattern_mod
from mocap_core.capture.recorder import CSV_FIELDS
from mocap_core.config import load_config
from mocap_core.paths import write_json
from mocap_core.reconstruction.orientation import axis_angle
from mocap_core.reconstruction.stereo import CameraModel
from mocap_core.session import Session
from mocap_core.tracking import landmark_store as store

SIZE = (1280, 720)
X, Y, Z = np.eye(3)
UPPER, FORE, PHALANX = 0.28, 0.25, (0.045, 0.028, 0.022)


def look_at(eye, target, focal=950.0, size=SIZE, dist=(0.08, -0.15, 0.001, -0.0008, 0.0)):
    z = np.subtract(target, eye) / np.linalg.norm(np.subtract(target, eye))
    x = np.cross(z, Y)
    x /= np.linalg.norm(x)
    r = np.stack([x, np.cross(z, x), z])
    k = np.array([[focal, 0, size[0] / 2 - 8], [0, focal * 1.01, size[1] / 2 + 5], [0, 0, 1.0]])
    return CameraModel(k, np.array(dist), r, -r @ np.asarray(eye, float))


def cameras():
    return {"cam0": look_at((-0.6, 0.5, 1.5), (0, 0.25, 0)), "cam1": look_at((0.7, 0.45, 1.4), (0, 0.25, 0), 900.0)}


def actor(t):
    """75 puntos en metros; +X izquierda del actor, +Y arriba, +Z frente."""
    p = np.zeros((75, 3))
    p[23], p[24], p[11], p[12] = (0.1, 0, 0), (-0.1, 0, 0), (0.18, 0.46, 0), (-0.18, 0.46, 0)
    p[7], p[8], p[0] = (0.07, 0.68, 0), (-0.07, 0.68, 0), (0, 0.655, 0.1)
    for i in (1, 2, 3, 9):
        p[i] = (0.03, 0.69, 0.08)
    for i in (4, 5, 6, 10):
        p[i] = (-0.03, 0.69, 0.08)
    for side, s in ((0, 1), (1, -1)):
        swing = 0.35 * np.sin(2 * np.pi * (0.6 + 0.9 * side) * t)
        upper = axis_angle(X, -0.5 - 0.2 * swing) @ axis_angle(Z, -s * 1.1) @ (X * s)
        fore = axis_angle(Y, -s * (1.0 + swing)) @ axis_angle(X, -0.25) @ upper
        elbow = p[11 + side] + UPPER * upper
        wrist = elbow + FORE * fore
        p[13 + side], p[15 + side] = elbow, wrist
        reach = axis_angle(Y, -s * 0.2) @ fore
        across = np.cross(reach, axis_angle(reach, 0.4 * swing) @ np.cross(Y, reach)) * s
        across /= np.linalg.norm(across)
        down = np.cross(across, reach) * -s
        h = np.zeros((21, 3))
        h[0] = wrist
        for f, (forward, lateral) in enumerate(((0.025, 0.03), (0.09, 0.025), (0.092, 0.0), (0.086, -0.02), (0.078, -0.038))):
            point = wrist + forward * reach + lateral * across
            h[1 + 4 * f] = point
            curl = 0.3 + 0.25 * np.sin(2 * np.pi * 2.0 * t + f)
            for k in range(3):
                angle = curl * (k + 1)
                axis = reach if f else (reach + 1.2 * across) / np.linalg.norm(reach + 1.2 * across)
                point = point + PHALANX[k] * (np.cos(angle) * axis + np.sin(angle) * down)
                h[2 + 4 * f + k] = point
        p[33 + 21 * side:54 + 21 * side] = h
        for i, k in ((17, 17), (19, 5), (21, 2)):
            p[i + side] = h[k]
        p[25 + side] = p[23 + side] + (0.05 * s, 0.02, 0.42)
        p[27 + side] = p[25 + side] + (0, -0.41, 0.02)
        p[29 + side], p[31 + side] = p[27 + side] + (0, -0.05, -0.04), p[27 + side] + (0.01 * s, -0.06, 0.14)
    return p


def track(cam, times_s, size=SIZE, noise=0.0, seed=0, model_scale=1.07):
    rng = np.random.default_rng(seed)
    data = store.empty((np.asarray(times_s) * 1e9).round().astype(np.int64))
    truth = np.array([actor(t) for t in times_s])
    xy = (cam.project(truth) + rng.normal(0, noise, (*truth.shape[:2], 2)) + 0.5) / size
    data["frame_status"][:] = 0
    data["body_xy"][:], data["hands_xy"][:] = xy[:, :33], xy[:, 33:].reshape(-1, 2, 21, 2)
    data["body_valid"][:], data["hands_valid"][:] = True, True
    data["body_visibility"][:] = 1
    root = truth[:, [23, 24]].mean(axis=1, keepdims=True)
    data["body_world_model"][:] = (truth[:, :33] - root) @ cam.R.T * model_scale
    hands = truth[:, 33:].reshape(-1, 2, 21, 3)
    data["hands_world_model"][:] = (hands - hands.mean(axis=2, keepdims=True)) @ cam.R.T * model_scale
    return data


def make_session(root, tracks, size=SIZE, kind="live"):
    """Sesión con seguimiento publicado sin pasar por inferencia."""
    session = Session.create(root, load_config({}), kind)
    entries, report, meta = [], {}, {}
    (session.dir / "tracking").mkdir()
    for cid, data in tracks.items():
        (session.dir / "capture" / f"{cid}.avi").write_bytes(cid.encode())
        with open(session.dir / "capture" / f"{cid}.timestamps.csv", "w", newline="") as fh:
            rows = csv.writer(fh)
            rows.writerow(CSV_FIELDS)
            rows.writerows([cid, i, t, t, "", *size, 1, "ok", "host_arrival", 0] for i, t in enumerate(data["times_ns"].tolist()))
        entries.append({"camera_id": cid, "device_id": f"dev:{cid}" if kind == "live" else None, "status": "ok",
                        "video": f"capture/{cid}.avi", "timestamps": f"capture/{cid}.timestamps.csv",
                        "frames": len(data["times_ns"]), "width": size[0], "height": size[1], "nominal_fps": 30.0,
                        "timestamp_source": "host_arrival"})
        report[cid] = {"status": "ok", "frames_written": 1, "verified": True, "negotiated": {"backend": "synthetic"}}
        store.save(session.dir / "tracking" / f"{cid}.landmarks.npz", data)
        meta[cid] = {"width": size[0], "height": size[1], "mirrored": False}
    write_json(session.dir / "capture" / "capture_report.json", {"cameras": report})
    write_json(session.dir / "tracking" / "metadata.json", {"cameras": meta})
    session.update(cameras=entries, state="ready")
    session.publish_stage("tracking", "succeeded", ["tracking/metadata.json", *(f"tracking/{c}.landmarks.npz" for c in tracks)])
    return session


def calibration_dict(cams, vertical=None):
    ref = cams["cam0"]
    out = {"schema_version": "1.0", "calibration_id": "t", "created_utc": "t", "valid": True, "revoked": False, "unit": "m",
           "convention": "t", "reference_camera": "cam0", "vertical_ref": vertical, "cameras": {}}
    for cid, cam in cams.items():
        r = cam.R @ ref.R.T
        t = cam.t - r @ ref.t
        out["cameras"][cid] = {"K": cam.K.tolist(), "D": cam.D.tolist(), "R_cam_from_ref": r.tolist(),
                               "t_cam_from_ref": t.tolist(), "center_ref": (-r.T @ t).tolist(), "rms_px": 0.0,
                               "setup": {"device_id": f"dev:{cid}", "backend": "synthetic", "width": SIZE[0],
                                         "height": SIZE[1], "mirrored": False}}
    return out


# --- vídeo de calibración ------------------------------------------------------
def board_poses(count, vary=True):
    """Poses del tablero en ejes de la cámara de referencia (R, t del centro)."""
    rng = np.random.default_rng(4)
    for i in range(count):
        if not vary:
            yield np.eye(3), np.array([0.05, 0.0, 0.9])
            continue
        tilt = axis_angle(X, rng.uniform(-0.6, 0.6)) @ axis_angle(Y, rng.uniform(-0.45, 0.75)) @ axis_angle(Z, rng.uniform(-0.4, 0.4))
        z = rng.uniform(0.6, 1.0)
        yield tilt, np.array([((i % 4) - 1.4) * 0.2 * z, ((i // 4) % 3 - 1) * 0.16 * z, z])


def render_board(image, pattern, r, t, cam, size):
    """Imagen del tablero vista por una cámara con distorsión."""
    square, px = pattern["square_length_m"], pattern["square_px"]
    u, v = np.meshgrid(np.arange(size[0]), np.arange(size[1]))
    pix = np.stack([u, v], -1).reshape(-1, 1, 2).astype(np.float64)
    rays = np.concatenate([cv2.undistortPoints(pix, cam.K, cam.D).reshape(-1, 2), np.ones((pix.shape[0], 1))], 1)
    r_cam, t_cam = cam.R @ r, cam.R @ t + cam.t
    n = r_cam[:, 2]
    depth = (n @ t_cam) / (rays @ n)
    local = (rays * depth[:, None] - t_cam) @ r_cam  # origen: esquina superior izquierda del tablero
    maps = (local[:, :2] / square * px + px / 2 - 0.5).astype(np.float32).reshape(size[1], size[0], 2)
    return cv2.remap(image, maps, None, cv2.INTER_LINEAR, borderValue=90)


def calibration_videos(folder, vary=True, count=26, hold=4, size=(960, 540)):
    pattern = pattern_mod.make(7, 5, square_px=60)
    pattern.update(square_length_m=0.036, square_measured=True)
    write_json(folder / "pattern.json", pattern)
    image = cv2.GaussianBlur(pattern_mod.render(pattern), (3, 3), 0)
    focal = 0.8 * size[0]
    k = np.array([[focal, 0, size[0] / 2 + 6], [0, focal, size[1] / 2 - 4], [0, 0, 1.0]])
    ref = CameraModel(k, np.array([0.06, -0.1, 0, 0, 0.0]), np.eye(3), np.zeros(3))
    r = axis_angle(Y, -0.32)
    other = CameraModel(k * np.array([[1.04, 1, 1], [1, 1.04, 1], [1, 1, 1]]), np.array([0.03, -0.06, 0, 0, 0.0]),
                        r, -r @ np.array([0.28, 0.02, 0.04]))
    center = np.array([pattern["cols"], pattern["rows"], 0]) * pattern["square_length_m"] / 2
    paths = []
    poses = list(board_poses(count, vary))
    for name, cam in (("a", ref), ("b", other)):
        path = folder / f"{name}.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, size)
        for rot, t in poses:
            frame = cv2.cvtColor(render_board(image, pattern, rot, t - rot @ center, cam, size), cv2.COLOR_GRAY2BGR)
            for _ in range(hold):
                writer.write(frame)
        writer.release()
        paths.append(path)
    return paths, folder / "pattern.json", ref, other
