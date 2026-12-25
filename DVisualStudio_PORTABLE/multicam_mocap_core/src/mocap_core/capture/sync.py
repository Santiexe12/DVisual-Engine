"""Alineación temporal y emparejamiento uno a uno, sin inventar pares."""
from __future__ import annotations

import bisect
import csv
from pathlib import Path

import numpy as np

from .. import SCHEMA_VERSION
from ..errors import MocapError
from ..paths import atomic_open, read_json, sha256_file, sha256_json, write_json
from ..schema import validate

ALGORITHM = "sync-1"
MAX_DRIFT = 0.005          # |escala-1| máximo admisible (5000 ppm)
MIN_DRIFT_MARKERS = 3
MIN_DRIFT_SPAN_S = 10.0


def _err(message: str, code: str = "INSUFFICIENT_SYNC", **context) -> MocapError:
    return MocapError(code, message, stage="sync", recoverable=True, context=context)


def load_times(path: Path) -> np.ndarray:
    """t_relative_ns por índice de cuadro del contenedor; valida correspondencia y monotonía."""
    times = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if int(row["frame_index"]) != len(times):
                raise _err("Índices de cuadro no contiguos en el sidecar", "FILE_CORRUPT", file=path.name)
            times.append(int(row["t_relative_ns"]))
    result = np.asarray(times, np.int64)
    if len(result) > 1 and np.any(np.diff(result) <= 0):
        raise _err("Timestamps no monotónicos", "FILE_CORRUPT", file=path.name)
    return result


def fit_markers(cam_times: np.ndarray, ref_times: np.ndarray) -> tuple[float, int, float, bool]:
    """ref = escala*cam + offset. La deriva solo se corrige con evidencia suficiente."""
    offset = float(np.median(ref_times - cam_times))
    scale, corrected = 1.0, False
    if len(cam_times) >= MIN_DRIFT_MARKERS and np.ptp(cam_times) >= MIN_DRIFT_SPAN_S * 1e9:
        centered = cam_times - cam_times.mean()
        slope = float(np.dot(centered, ref_times - ref_times.mean()) / np.dot(centered, centered))
        if abs(slope - 1) <= MAX_DRIFT:
            scale, corrected = slope, True
            offset = float(ref_times.mean() - slope * cam_times.mean())
    residual = float(np.max(np.abs(ref_times - (scale * cam_times + offset)))) / 1e6
    return scale, round(offset), residual, corrected


def nearest_unused(times: list[int], t: float, start: int, tolerance: float, next_t: float | None) -> int:
    """Índice >= start más cercano a t dentro de la tolerancia; lo cede si encaja mejor en next_t."""
    pos = bisect.bisect_left(times, t, lo=start)
    candidates = [i for i in (pos - 1, pos) if start <= i < len(times)]
    if not candidates:
        return -1
    best = min(candidates, key=lambda i: abs(times[i] - t))
    if abs(times[best] - t) > tolerance:
        return -1
    if next_t is not None and abs(times[best] - next_t) < abs(times[best] - t):
        return -1
    return best


def build_pairs(aligned: list[np.ndarray], reference: int, target_fps: float, max_skew_ns: int,
                timeline: str) -> dict[str, np.ndarray]:
    lists = [a.tolist() for a in aligned]
    ref = lists[reference]
    period = 1e9 / target_fps
    start, end = min(t[0] for t in lists), max(t[-1] for t in lists)
    ticks: list[tuple[int, int]] = []  # (tiempo, índice de referencia o -1)
    if timeline == "grid":
        grid = [round(start + k * period) for k in range(int((end - start) / period + 0.5) + 1)]
        cursor = 0
        for k, t in enumerate(grid):
            following = grid[k + 1] if k + 1 < len(grid) else None
            found = nearest_unused(ref, t, cursor, period / 2 + 1, following)
            cursor = found + 1 if found >= 0 else cursor
            ticks.append((t, found))
    else:
        # Cuadros de la referencia, diezmados si es más rápida que target_fps; fuera de su
        # intervalo se extiende con la rejilla para no ocultar huecos.
        # El periodo es el de la referencia si es más lenta que target_fps (no fabrica huecos); solo
        # se diezma si es claramente más rápida, para no perder cuadros por jitter de llegada.
        interval = float(np.median(np.diff(ref))) if len(ref) > 1 else period
        decimate = interval < 0.8 * period
        period = period if decimate else max(period, interval)
        head = [round(ref[0] - k * period) for k in range(int((ref[0] - start) / period), 0, -1)]
        ticks = [(t, -1) for t in head]
        due = ref[0]
        for i, t in enumerate(ref):
            if not decimate or t >= due - period * 0.25:
                if ticks and i and t - ticks[-1][0] > period * 1.5:  # hueco en la referencia
                    missing = round((t - ticks[-1][0]) / period) - 1
                    base = ticks[-1][0]
                    ticks += [(round(base + k * period), -1) for k in range(1, missing + 1)]
                ticks.append((t, i))
                due = max(due + period, t + period * 0.5)
        tail = int((end - ref[-1]) / period)
        ticks += [(round(ref[-1] + k * period), -1) for k in range(1, tail + 1)]
    count, cameras = len(ticks), len(lists)
    index = np.full((count, cameras), -1, np.int32)
    cursors = [0] * cameras
    for row, (tick, ref_index) in enumerate(ticks):
        index[row, reference] = ref_index
        anchor = ref[ref_index] if ref_index >= 0 else tick
        next_anchor = None
        if row + 1 < count:
            next_tick, next_ref = ticks[row + 1]
            next_anchor = ref[next_ref] if next_ref >= 0 else next_tick
        chosen = {reference: anchor} if ref_index >= 0 else {}
        for cam, times in enumerate(lists):
            if cam == reference:
                continue
            found = nearest_unused(times, anchor, cursors[cam], max_skew_ns, next_anchor)
            # con 3+ cámaras el desfase se limita entre todas, no solo contra la referencia
            if found >= 0 and all(abs(times[found] - other) <= max_skew_ns for other in chosen.values()):
                index[row, cam] = found
                chosen[cam] = times[found]
                cursors[cam] = found + 1
    frame_time = np.full((count, cameras), -1, np.int64)
    present = index >= 0
    for cam, times in enumerate(aligned):
        frame_time[present[:, cam], cam] = times[index[present[:, cam], cam]]
    valid = present.all(axis=1)
    skew = np.full(count, -1, np.int64)
    if valid.any():
        skew[valid] = frame_time[valid].max(axis=1) - frame_time[valid].min(axis=1)
    return {"times_ns": np.asarray([t for t, _ in ticks], np.int64), "frame_index": index,
            "frame_time_ns": frame_time, "skew_ns": skew, "pair_valid": valid & (cameras > 1)}


def _gaps(times: np.ndarray) -> int:
    if len(times) < 3:
        return 0
    intervals = np.diff(times)
    return int(np.sum(intervals > 1.5 * np.median(intervals)))


def run_sync(session, method: str | None = None, offsets_s: dict[str, float] | None = None,
             overrides: dict | None = None, job=None) -> dict:
    data = session.data
    cfg = {**session.config["sync"], **(overrides or {})}
    if cfg["timeline"] not in ("reference", "grid") or not 1 <= cfg["target_fps"] <= 240 \
            or not 0 <= cfg["max_pair_skew_ms"] <= 1000:
        raise _err("Parámetros de sincronización inválidos", "CONFIG_INVALID")
    cameras = [c for c in data["cameras"] if c["status"] in ("ok", "partial") and c["timestamps"] and c["frames"]]
    if not cameras:
        raise _err("No hay cámaras con datos utilizables")
    ids = [c["camera_id"] for c in cameras]
    marks_path = session.dir / "sync" / "marks.json"
    marks = read_json(marks_path)["marks"] if marks_path.exists() else []
    offsets_s = dict(offsets_s or {})
    if unknown := set(offsets_s) - set(ids):
        raise _err(f"Cámaras desconocidas en offsets: {sorted(unknown)}", "CONFIG_INVALID")
    single = len(cameras) == 1
    if method is None:
        method = "offset" if offsets_s else ("markers" if marks else "timestamps")
    if single:
        method = "single_camera"
    elif method not in ("timestamps", "offset", "markers"):
        raise _err(f"Método desconocido: {method}", "CONFIG_INVALID")
    reference = cfg["reference_camera"] if cfg["reference_camera"] in ids else ids[0]

    inputs = {c["camera_id"]: [sha256_file(session.path(c["video"])), sha256_file(session.path(c["timestamps"]))]
              for c in cameras}
    fingerprint = sha256_json({"algorithm": ALGORITHM, "inputs": inputs, "config": cfg, "method": method,
                               "offsets": offsets_s, "marks": marks, "kind": data["kind"]})
    if session.stages.get("sync", {}).get("fingerprint") == fingerprint and session.outputs_valid("sync"):
        report = read_json(session.dir / "sync" / "alignment.json")
        if job:
            job.emit("job.progress", "CACHE_HIT", "Sincronización vigente reutilizada")
        return report
    session.invalidate("sync")

    times = {c["camera_id"]: load_times(session.path(c["timestamps"])) for c in cameras}
    transform = {cid: {"scale": 1.0, "offset_ns": 0, "drift_corrected": False, "residual_max_ms": None}
                 for cid in ids}
    limitations: list[str] = []
    if method == "single_camera":
        evidence, eligible = "not_applicable", False
        limitations.append("Una sola cámara: no hay pares ni triangulación")
    elif method == "offset":
        if set(ids) - {reference} - set(offsets_s):
            raise _err("Falta el offset de alguna cámara no de referencia", "CONFIG_INVALID")
        for cid, value in offsets_s.items():
            transform[cid]["offset_ns"] = round(value * 1e9)
        evidence, eligible = "user_offset", True
        limitations.append("Offset declarado por el usuario, no verificado por el programa; sin corrección de deriva")
    elif method == "markers":
        by_camera = {cid: {m["label"]: int(times[cid][m["frame_index"]]) for m in marks
                           if m["camera_id"] == cid and 0 <= m["frame_index"] < len(times[cid])} for cid in ids}
        for cid in ids:
            if cid == reference:
                continue
            labels = sorted(set(by_camera[cid]) & set(by_camera[reference]))
            if not labels:
                raise _err(f"Ninguna marca común entre {reference} y {cid}")
            scale, offset, residual, corrected = fit_markers(
                np.asarray([by_camera[cid][k] for k in labels], float),
                np.asarray([by_camera[reference][k] for k in labels], float))
            transform[cid] = {"scale": scale, "offset_ns": offset, "drift_corrected": corrected,
                              "residual_max_ms": round(residual, 3)}
            if residual > cfg["max_pair_skew_ms"]:
                raise _err(f"Las marcas de {cid} son incoherentes (residuo {residual:.1f} ms)", camera_id=cid)
        evidence, eligible = "manual_marker", True
        limitations.append("Precisión de una marca visual limitada por el periodo de cuadro")
    else:
        if data["kind"] == "live":
            evidence, eligible = "shared_host_clock", True
            limitations.append("Timestamps de llegada: la latencia de cada cámara no está medida y no hay genlock; "
                               "una marca visual permite comprobarla")
        else:
            evidence, eligible = "none", False
            limitations.append("Vídeos importados sin reloj común: se supone inicio simultáneo. Pares "
                               "APROXIMADOS; use marcas u offset manual")

    aligned = {cid: np.round(transform[cid]["scale"] * times[cid] + transform[cid]["offset_ns"]).astype(np.int64)
               for cid in ids}
    pairs = build_pairs([aligned[c] for c in ids], ids.index(reference), float(cfg["target_fps"]),
                        round(cfg["max_pair_skew_ms"] * 1e6), cfg["timeline"])
    total, matched = len(pairs["times_ns"]), int(pairs["pair_valid"].sum())
    fraction = matched / total if total else 0.0
    if not single:
        if matched == 0:
            raise _err("Ningún par temporalmente compatible", max_pair_skew_ms=cfg["max_pair_skew_ms"])
        if not cfg["allow_partial_pairs"] and matched != total:
            raise _err("Hay pares incompletos y allow_partial_pairs=false", matched=matched, total=total)
    if not eligible:
        pairs["pair_approximate"] = pairs["pair_valid"].copy()
        pairs["pair_valid"] = np.zeros_like(pairs["pair_valid"])
    else:
        pairs["pair_approximate"] = np.zeros_like(pairs["pair_valid"])
    valid = int(pairs["pair_valid"].sum())
    skews = pairs["skew_ns"][pairs["skew_ns"] >= 0] / 1e6
    report_cameras = {}
    for column, cid in enumerate(ids):
        t = times[cid]
        span = (t[-1] - t[0]) / 1e9 if len(t) > 1 else 0.0
        report_cameras[cid] = {**transform[cid], "frames": len(t),
                               "used_frames": int((pairs["frame_index"][:, column] >= 0).sum()),
                               "duration_s": round(float(span), 3),
                               "effective_fps": round(float((len(t) - 1) / span), 3) if span else None,
                               "gaps": _gaps(t)}
    report = {"schema_version": SCHEMA_VERSION, "method": method, "evidence": evidence,
              "triangulation_eligible": eligible and not single and fraction > 0,
              "reference_camera": reference, "timeline": cfg["timeline"],
              "max_pair_skew_ms": float(cfg["max_pair_skew_ms"]), "target_fps": float(cfg["target_fps"]),
              "cameras": report_cameras,
              "pairs": {"total": total, "matched_fraction": round(fraction, 4), "valid": valid,
                        "approximate": int(pairs["pair_approximate"].sum()),
                        "valid_fraction": round(valid / total, 4) if total else 0.0,
                        "skew_ms": None if single or not len(skews) else {
                            "median": round(float(np.median(skews)), 3),
                            "p95": round(float(np.percentile(skews, 95)), 3),
                            "max": round(float(skews.max()), 3)}},
              "limitations": limitations, "fingerprint": fingerprint}
    validate(report, "alignment")
    if job and job.cancel_event.is_set():
        raise MocapError("CANCELLED", "Sincronización cancelada", stage="sync")
    with atomic_open(session.dir / "sync" / "pairs.npz", "wb") as fh:
        np.savez(fh, camera_ids=np.asarray(ids), **pairs)
    write_json(session.dir / "sync" / "alignment.json", report)
    session.publish_stage("sync", "succeeded", ["sync/alignment.json", "sync/pairs.npz"],
                          fingerprint=fingerprint, parameters=cfg, method=method)
    return report
