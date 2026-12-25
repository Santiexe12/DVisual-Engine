"""Pose del instrumento: manual, por puntos, por observaciones en dos cámaras o por marcadores ArUco."""
from __future__ import annotations

import cv2
import numpy as np

from ..calibration.pattern import DICTIONARIES
from ..errors import MocapError
from ..reconstruction.orientation import similarity, slerp, to_matrix, to_quat
from ..reconstruction.stereo import CameraModel, triangulate
from .geometry import Instrument, pose_from_axes


def _err(message: str, code: str = "INSTRUMENT_POSE_INVALID", **context) -> MocapError:
    return MocapError(code, message, stage="instrument", recoverable=True, context=context)


def local_points(instrument: Instrument) -> dict[str, np.ndarray]:
    points = {"nut": instrument.nut, "bridge": instrument.bridge}
    for x, end in ((0.0, "nut"), (instrument.length, "bridge")):
        for string in (1, 6):
            points[f"{end}_string_{string}"] = instrument.string_point(string, x)
    points |= {k: np.asarray(v, float) for k, v in instrument.profile.get("control_points", {}).items()}
    return points


def rigid_fit(names: list[str], observed: np.ndarray, instrument: Instrument, max_residual_m: float) -> tuple[np.ndarray, float]:
    known = local_points(instrument)
    if missing := [n for n in names if n not in known]:
        raise _err(f"Puntos no definidos en el perfil: {missing}")
    local = np.array([known[n] for n in names])
    if len(names) < 3 or np.linalg.svd(local - local.mean(0), compute_uv=False)[1] < 0.01:
        raise _err("Se necesitan al menos 3 puntos no alineados")
    _, r, t = similarity(local, observed, 1.0)
    residual = float(np.sqrt(((local @ r.T + t - observed) ** 2).sum(axis=1).mean()))
    if residual > max_residual_m:
        raise _err(f"El ajuste rígido deja {residual * 1000:.0f} mm: revise puntos, calibración o dimensiones")
    matrix = np.eye(4)
    matrix[:3, :3], matrix[:3, 3] = r, t
    return matrix, residual


def from_observations(items: list[dict], cams: dict[str, CameraModel], to_canonical: np.ndarray,
                      instrument: Instrument, max_residual_m: float) -> tuple[np.ndarray, float]:
    """Puntos marcados a mano (píxeles, imagen sin espejo) en dos o más cámaras calibradas."""
    ids = sorted({i["camera_id"] for i in items})
    if len(ids) < 2 or not set(ids) <= set(cams):
        raise _err("Las observaciones requieren dos cámaras calibradas")
    names = sorted({i["point"] for i in items})
    px = np.full((len(names), len(ids), 2), np.nan)
    for item in items:
        px[names.index(item["point"]), ids.index(item["camera_id"])] = item["px"]
    result = triangulate(px, np.isfinite(px).all(axis=2), [cams[i] for i in ids], 15.0, 2.0)
    ok = result["ok"]
    world = result["xyz"][ok] @ to_canonical[:3, :3].T + to_canonical[:3, 3]
    return rigid_fit([n for n, k in zip(names, ok) if k], world, instrument, max_residual_m)


def track_markers(session, instrument: Instrument, cams: dict, pairs: dict, mirrored: dict, times: np.ndarray,
                  to_canonical: np.ndarray, max_residual_m: float, job) -> dict[int, np.ndarray]:
    """marker_layout del perfil: [{dictionary, id, corners_local:[[x,y,z]*4]}] -> pose por cuadro."""
    layout = instrument.profile["marker_layout"]
    known = {(m["dictionary"], m["id"]): np.asarray(m["corners_local"], float) for m in layout}
    detectors = {d: cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(DICTIONARIES[d]))
                 for d in {m["dictionary"] for m in layout}}
    ids = pairs["camera_ids"].tolist()
    row_of = {int(t): i for i, t in enumerate(times)}
    seen: dict[int, dict] = {}
    for c, cid in enumerate(ids):
        camera = next(k for k in session.data["cameras"] if k["camera_id"] == cid)
        wanted = {int(f): row_of[int(t)] for f, t in zip(pairs["frame_index"][:, c], pairs["times_ns"])
                  if f >= 0 and int(t) in row_of}
        cap = cv2.VideoCapture(str(session.path(camera["video"])))
        cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
        try:
            for frame in range(max(wanted, default=-1) + 1):
                if job.cancel_event.is_set():
                    raise _err("Cancelado", "CANCELLED")
                if not cap.grab():
                    break
                if frame not in wanted:
                    continue
                gray = cv2.cvtColor(cap.retrieve()[1], cv2.COLOR_BGR2GRAY)
                gray = cv2.flip(gray, 1) if mirrored[cid] else gray
                for name, detector in detectors.items():
                    corners, found, _ = detector.detectMarkers(gray)
                    for quad, marker in zip(corners, [] if found is None else found.ravel()):
                        if (name, int(marker)) in known:
                            seen.setdefault(wanted[frame], {}).setdefault((name, int(marker)), {})[c] = quad.reshape(4, 2)
        finally:
            cap.release()
    models, poses = [cams[c] for c in ids], {}
    for row, markers in seen.items():
        local, px = [], []
        for key, views in markers.items():
            if len(views) >= 2:
                block = np.full((4, len(ids), 2), np.nan)
                for c, quad in views.items():
                    block[:, c] = quad
                px.append(block)
                local.append(known[key])
        if not px:
            continue
        px, local = np.vstack(px), np.vstack(local)
        result = triangulate(px, np.isfinite(px).all(axis=2), models, 6.0, 2.0)
        ok = result["ok"]
        if ok.sum() < 4:
            continue
        world = result["xyz"][ok] @ to_canonical[:3, :3].T + to_canonical[:3, 3]
        _, r, t = similarity(local[ok], world, 1.0)
        if np.sqrt(((local[ok] @ r.T + t - world) ** 2).sum(1).mean()) <= max_residual_m:
            poses[row] = np.eye(4)
            poses[row][:3, :3], poses[row][:3, 3] = r, t
    return poses


def trajectory(times: np.ndarray, keys: list[dict], parents: dict[str, tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    """keys: [{t, parent, matrix}] ordenadas. Interpola solo entre claves del mismo padre."""
    t = times / 1e9
    out = np.tile(np.eye(4), (len(t), 1, 1))
    stamps = [k["t"] for k in keys]
    for f, now in enumerate(t):
        i = max(0, int(np.searchsorted(stamps, now, side="right")) - 1)
        a = keys[i]
        matrix = a["matrix"]
        if i + 1 < len(keys) and now > a["t"] and keys[i + 1]["parent"] == a["parent"]:
            b = keys[i + 1]
            w = (now - a["t"]) / max(b["t"] - a["t"], 1e-9)
            matrix = np.eye(4)
            matrix[:3, :3] = to_matrix(slerp(to_quat(a["matrix"][:3, :3]), to_quat(b["matrix"][:3, :3]), w))
            matrix[:3, 3] = (1 - w) * a["matrix"][:3, 3] + w * b["matrix"][:3, 3]
        if a["parent"] != "world":
            glob, pos = parents[a["parent"]]
            base = np.eye(4)
            base[:3, :3], base[:3, 3] = glob[f], pos[f]
            matrix = base @ matrix
        out[f] = matrix
    return out


def default_pose(instrument: Instrument) -> dict | None:
    pose = instrument.profile.get("default_pose")
    if not pose:
        return None
    return {"t": 0.0, "parent": pose["parent"], "matrix": pose_from_axes(pose["nut"], pose["bridge"], pose["normal"], instrument)}
