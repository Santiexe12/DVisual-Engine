"""Etapa de calibración: vídeo del patrón -> cameras.json (solo si es válida) + report.json."""
from __future__ import annotations

import itertools
import uuid
from pathlib import Path

import cv2
import numpy as np

from .. import SCHEMA_VERSION
from ..errors import MocapError
from ..jobs import utc_now
from ..paths import read_json, sha256_file, sha256_json, write_json
from ..reconstruction.stereo import CameraModel
from ..schema import validate
from . import extrinsics, intrinsics, pattern as pattern_mod, validator

CONVENTION = ("X_cam = R_cam_from_ref @ X_ref + t (metros); eje de cámara x derecha, y abajo, z hacia la escena; "
              "ref = cámara de referencia; centro de píxel en coordenadas enteras; imagen sin espejo")


def _err(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="calibration", recoverable=True, context=context)


def setup_of(session, camera: dict, mirrored: bool) -> dict:
    """Lo que debe coincidir para reutilizar la calibración en otra toma."""
    report = read_json(session.dir / "capture" / "capture_report.json")["cameras"][camera["camera_id"]]
    negotiated = report.get("negotiated", {})
    return {"device_id": camera["device_id"], "backend": negotiated.get("backend"), "width": camera["width"],
            "height": camera["height"], "mirrored": mirrored}


def _scan(session, cameras, pairs, cfg, mirrored, detector, job) -> dict[str, list[intrinsics.View]]:
    ids = pairs["camera_ids"].tolist()
    times = pairs["times_ns"]
    allowed = np.ones(len(times), bool)
    if cfg["start_s"] or cfg["end_s"]:
        t = (times - times[0]) / 1e9
        allowed = (t >= cfg["start_s"]) & (t < (cfg["end_s"] or np.inf))
    step = max(1, round(cfg["sample_interval_s"] * 1e9 / max(1.0, float(np.median(np.diff(times))))))
    rows = [r for r in range(0, len(times), step) if allowed[r]]
    found: dict[str, list] = {}
    for number, camera in enumerate(cameras):
        cid = camera["camera_id"]
        column = pairs["frame_index"][:, ids.index(cid)]
        wanted = {int(column[r]): r for r in rows if column[r] >= 0}
        cap = cv2.VideoCapture(str(session.path(camera["video"])))
        cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
        views, pending = [], None
        try:
            for frame_index in range(max(wanted, default=-1) + 2):
                if job.cancel_event.is_set():
                    raise _err("CANCELLED", "Calibración cancelada")
                if not cap.grab():
                    break
                if frame_index not in wanted and pending is None:
                    continue
                gray = cv2.cvtColor(cap.retrieve()[1], cv2.COLOR_BGR2GRAY)
                if mirrored[cid]:
                    gray = cv2.flip(gray, 1)
                found_ids, px = intrinsics.detect(detector, gray)
                if pending is not None:  # cuadro siguiente: mide cuánto se mueve el patrón
                    _, a, b = np.intersect1d(pending.ids, found_ids, return_indices=True)
                    if len(a):
                        pending.motion_px = float(np.median(np.linalg.norm(pending.px[a] - px[b], axis=1)))
                    views.append(pending)
                    pending = None
                if frame_index in wanted and intrinsics.well_spread(px):
                    pending = intrinsics.View(wanted[frame_index], found_ids, px, float("inf"))
            if pending is not None:
                views.append(pending)
        finally:
            cap.release()
        found[cid] = views
        job.emit("job.progress", "CALIBRATION_SCAN", f"{cid}: {len(views)} vistas del patrón",
                 progress={"completed": number + 1, "total": len(cameras), "unit": "cameras"})
    return found


def run_calibration(session, pattern_path: str | Path, config: dict, mirrored: dict[str, bool], job) -> dict:
    cfg = config
    pattern = pattern_mod.load(pattern_path)
    cameras = [c for c in session.data["cameras"] if c["status"] in ("ok", "partial") and c["video"]]
    if len(cameras) < 2:
        raise _err("CALIBRATION_INVALID", "Se necesitan dos cámaras; con una use mono_estimated")
    if not session.outputs_valid("sync"):
        raise _err("INSUFFICIENT_SYNC", "Sincronice la sesión antes de calibrar")
    alignment = read_json(session.dir / "sync" / "alignment.json")
    if not alignment["triangulation_eligible"]:
        raise _err("INSUFFICIENT_SYNC", "Los pares son solo aproximados: use marcas u offset")
    fingerprint = sha256_json({"v": "calib-1", "pattern": pattern, "cfg": cfg, "mirrored": mirrored,
                               "sync": sha256_file(session.dir / "sync" / "pairs.npz"),
                               "video": [sha256_file(session.path(c["video"])) for c in cameras]})
    if session.stages.get("calibration", {}).get("fingerprint") == fingerprint and session.outputs_valid("calibration"):
        job.emit("job.progress", "CACHE_HIT", "Calibración vigente reutilizada")
        return read_json(session.dir / "calibration" / "cameras.json")
    session.invalidate("calibration")
    folder = session.dir / "calibration"
    folder.mkdir(exist_ok=True)
    (folder / "cameras.json").unlink(missing_ok=True)
    with np.load(session.dir / "sync" / "pairs.npz", allow_pickle=False) as archive:
        pairs = {k: archive[k] for k in archive.files}
    charuco = pattern_mod.board(pattern)
    object_points = np.asarray(charuco.getChessboardCorners(), float)
    found = _scan(session, cameras, pairs, cfg, mirrored, cv2.aruco.CharucoDetector(charuco), job)

    ids = [c["camera_id"] for c in cameras]
    sizes = {c["camera_id"]: (c["width"], c["height"]) for c in cameras}
    reasons, warnings, solved = [], [], {}
    for cid in ids:
        still = [v for v in found[cid] if v.motion_px <= cfg["max_motion_px"]]
        if len(still) < cfg["min_views"]:
            reasons.append(f"{cid}: {len(still)} vistas nítidas y quietas de {len(found[cid])} detectadas; "
                           f"mínimo {cfg['min_views']}")
            continue
        features = np.array([intrinsics.descriptor(v, sizes[cid], object_points[:, :2]) for v in still])
        chosen = [still[i] for i in intrinsics.select(still, features, cfg["max_views"])]
        solved[cid] = intrinsics.calibrate(chosen, object_points, sizes[cid])
        reasons += validator.judge_camera(cid, solved[cid], sizes[cid], cfg)
    edges, checks = {}, {}
    for a, b in itertools.combinations([c for c in ids if c in solved], 2):
        by_row = {v.row: v for v in found[b] if v.motion_px <= cfg["max_motion_px"]}
        shared = [extrinsics.common_points(v, by_row[v.row]) for v in found[a]
                  if v.row in by_row and v.motion_px <= cfg["max_motion_px"]]
        shared = [s for s in shared if intrinsics.well_spread(s[1]) and intrinsics.well_spread(s[2])]
        if len(shared) < cfg["min_common_views"]:
            continue
        reserved = shared[2::4]  # uno de cada cuatro no participa en el ajuste
        fit = [s for i, s in enumerate(shared) if i % 4 != 2]
        fit = [fit[i] for i in np.unique(np.linspace(0, len(fit) - 1, min(len(fit), cfg["max_views"])).astype(int))]
        edges[a, b] = extrinsics.stereo(fit, object_points, solved[a], solved[b], sizes[a])
        models = [CameraModel(solved[a]["K"], solved[a]["D"], np.eye(3), np.zeros(3)),
                  CameraModel(solved[b]["K"], solved[b]["D"], edges[a, b]["R"], edges[a, b]["t"])]
        checks[a, b] = validator.holdout(reserved, object_points, *models)
        reasons += validator.judge_pair(f"{a}-{b}", edges[a, b], checks[a, b], cfg)
    reference = alignment["reference_camera"]
    poses = extrinsics.chain(reference, edges)
    for cid in ids:
        if cid in solved and cid not in poses:
            reasons.append(f"{cid}: menos de {cfg['min_common_views']} vistas compartidas con otra cámara")

    vertical = None
    if cfg["vertical_time_s"] >= 0 and reference in solved:
        t = (pairs["times_ns"] - pairs["times_ns"][0]) / 1e9
        near = [v for v in found[reference] if abs(t[v.row] - cfg["vertical_time_s"]) <= 0.5]
        if near:
            view = min(near, key=lambda v: abs(t[v.row] - cfg["vertical_time_s"]))
            ok, rvec, _ = cv2.solvePnP(object_points[view.ids], view.px.astype(float), solved[reference]["K"],
                                       solved[reference]["D"])
            vertical = (-cv2.Rodrigues(rvec)[0][:, 1]).tolist() if ok else None  # y del tablero apunta abajo
        if vertical is None:
            warnings.append("No se ve el patrón en vertical_time_s: vertical sin definir")
    capture = read_json(session.dir / "capture" / "capture_report.json")["cameras"]
    for cid in ids:
        controls = capture[cid].get("negotiated", {}).get("controls", {})
        if controls.get("autofocus_off", {}).get("state") != "confirmed":
            warnings.append(f"{cid}: autofoco no confirmado como bloqueado; si reenfoca, la calibración deja de valer")

    def plain(item):
        return {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in item.items()}

    report = {"schema_version": SCHEMA_VERSION, "valid": not reasons, "reasons": reasons, "warnings": warnings,
              "thresholds": cfg, "pattern": pattern,
              "views_detected": {c: len(found[c]) for c in ids}, "intrinsics": {c: plain(s) for c, s in solved.items()},
              "pairs": {f"{a}-{b}": {**plain(e), "baseline_m": float(np.linalg.norm(e["t"])),
                                     "holdout": checks[a, b]} for (a, b), e in edges.items()},
              "note": "Mide la geometría del patrón, no la exactitud de los landmarks de dedos."}
    write_json(folder / "report.json", report)
    write_json(folder / "pattern.json", pattern)
    for message in warnings:
        job.warn("CALIBRATION_WARNING", message)
    if reasons:
        raise _err("CALIBRATION_INVALID", "; ".join(reasons)[:600], report="calibration/report.json")
    result = {"schema_version": SCHEMA_VERSION, "calibration_id": str(uuid.uuid4()), "created_utc": utc_now(),
              "valid": True, "revoked": False, "unit": "m", "convention": CONVENTION, "reference_camera": reference,
              "vertical_ref": vertical, "cameras": {}}
    for camera in cameras:
        cid = camera["camera_id"]
        r, t = poses[cid]
        result["cameras"][cid] = {"K": solved[cid]["K"].tolist(), "D": solved[cid]["D"].tolist(),
                                  "R_cam_from_ref": r.tolist(), "t_cam_from_ref": t.tolist(),
                                  "center_ref": (-r.T @ t).tolist(), "rms_px": solved[cid]["rms_px"],
                                  "setup": setup_of(session, camera, mirrored[cid])}
    check_geometry(result)
    write_json(folder / "cameras.json", result)
    session.publish_stage("calibration", "succeeded", [f"calibration/{n}.json" for n in ("cameras", "report", "pattern")],
                          fingerprint=fingerprint, parameters=cfg, calibration_id=result["calibration_id"])
    return result


def check_geometry(calibration: dict) -> None:
    validate(calibration, "calibration")
    for cid, cam in calibration["cameras"].items():
        r, k = np.array(cam["R_cam_from_ref"]), np.array(cam["K"])
        if not np.allclose(r @ r.T, np.eye(3), atol=1e-5) or np.linalg.det(r) < 0.99 or min(k[0, 0], k[1, 1]) <= 0:
            raise _err("CALIBRATION_INVALID", f"{cid}: matrices no válidas")


def load_calibration(path: Path) -> dict:
    calibration = read_json(path)
    check_geometry(calibration)
    if calibration["revoked"] or not calibration["valid"]:
        raise _err("CALIBRATION_INVALID", "La calibración fue invalidada")
    return calibration


def models_for(calibration: dict, session, cameras: list[dict], mirrored: dict[str, bool],
               accept_setup: bool) -> dict[str, CameraModel]:
    """Comprueba que la calibración corresponde al montaje de esta sesión."""
    result = {}
    for camera in cameras:
        cid = camera["camera_id"]
        if cid not in calibration["cameras"]:
            raise _err("CALIBRATION_MISMATCH", f"La calibración no incluye {cid}")
        cam = calibration["cameras"][cid]
        now = setup_of(session, camera, mirrored[cid])
        different = [k for k in now if now[k] != cam["setup"][k]]
        fatal = {"width", "height", "mirrored"} & set(different)
        if fatal or (different and not accept_setup):
            raise _err("CALIBRATION_MISMATCH", f"{cid}: cambió {', '.join(sorted(different))}; recalibre")
        if camera["device_id"] is None and not accept_setup:
            raise _err("CALIBRATION_MISMATCH", "Los vídeos importados no identifican la cámara: confirme el montaje "
                       "con accept_setup (--accept-setup)")
        result[cid] = CameraModel(np.array(cam["K"]), np.array(cam["D"]), np.array(cam["R_cam_from_ref"]),
                                  np.array(cam["t_cam_from_ref"]))
    return result
