"""Métricas de calidad por cámara y overlay de inspección opcional."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from . import landmark_store as store

GROUPS = {"head": range(0, 11), "torso": (11, 12, 23, 24), "arms": range(13, 17), "legs": range(25, 33)}
BODY_EDGES = ((11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24), (23, 25),
              (25, 27), (24, 26), (26, 28), (0, 11), (0, 12))
HAND_EDGES = tuple((0 if i % 4 == 1 else i - 1, i) for i in range(1, 21)) + ((5, 9), (9, 13), (13, 17))


def intervals(missing: np.ndarray, times_ns: np.ndarray, limit: int = 200) -> list[dict]:
    """Tramos [start_s, end_s] (ambos cuadros incluidos) donde missing es True."""
    edges = np.flatnonzero(np.diff(np.concatenate([[False], missing, [False]]).astype(np.int8)))
    return [{"start_s": round(float(times_ns[a]) / 1e9, 4), "end_s": round(float(times_ns[b - 1]) / 1e9, 4),
             "frames": int(b - a)} for a, b in zip(edges[::2], edges[1::2])][:limit]


def camera_quality(data: dict, size: tuple[int, int], inference_ms: list[float]) -> dict:
    status, times = data["frame_status"], data["times_ns"]
    processed = status != store.FRAME_SKIPPED
    total = int(processed.sum())
    ratio = lambda values: round(float(values.sum()) / total, 4) if total else 0.0
    px = data["body_xy"] * np.array(size, np.float32)
    shoulder = np.linalg.norm(px[:, 11] - px[:, 12], axis=1)
    scale = float(np.nanmedian(shoulder)) if np.isfinite(shoulder).any() else 0.0
    hands = {}
    for side, name in enumerate(("left", "right")):
        present = data["hands_valid"][:, side].any(axis=1)
        wrist = data["hands_xy"][:, side, 0] * np.array(size, np.float32)
        step = np.linalg.norm(np.diff(wrist, axis=0), axis=1)
        jumps = int(np.sum(step > 0.75 * scale)) if scale else 0
        hands[name] = {"detected_fraction": ratio(present), "discontinuities": jumps,
                       "missing_intervals": intervals(processed & ~present, times),
                       "range_px": [round(float(v), 1) for v in np.nanmax(wrist, 0) - np.nanmin(wrist, 0)]
                       if np.isfinite(wrist).any() else None}
    ms = np.asarray(inference_ms) if inference_ms else None
    return {"frames": len(times), "processed": total,
            "no_person": int((status == store.FRAME_NO_PERSON).sum()),
            "ambiguous_actor": int((status == store.FRAME_AMBIGUOUS).sum()),
            "body_valid_fraction": {g: ratio(data["body_valid"][:, list(ix)].mean(axis=1)[processed])
                                    for g, ix in GROUPS.items()},
            "hands": hands,
            "roi_hand_observations": int(((data["provenance_flags"][:, [33, 54]] & store.FROM_ROI) > 0).sum()),
            "inference_ms": None if ms is None else {"mean": round(float(ms.mean()), 2),
                                                     "p95": round(float(np.percentile(ms, 95)), 2)}}


def draw(frame: np.ndarray, data: dict, row: int) -> np.ndarray:
    height, width = frame.shape[:2]
    size = np.array([width, height], np.float32)

    def skeleton(points, valid, edges, color):
        for a, b in edges:
            if valid[a] and valid[b]:
                cv2.line(frame, (points[a] * size).astype(int).tolist(), (points[b] * size).astype(int).tolist(),
                         color, 2, cv2.LINE_AA)
        for i in np.flatnonzero(valid):
            cv2.circle(frame, (points[i] * size).astype(int).tolist(), 2, color, -1)

    skeleton(data["body_xy"][row], data["body_valid"][row], BODY_EDGES, (0, 255, 255))
    for side, (label, color) in enumerate((("L", (0, 255, 0)), ("R", (0, 0, 255)))):
        valid = data["hands_valid"][row, side]
        skeleton(data["hands_xy"][row, side], valid, HAND_EDGES, color)
        if valid[0]:
            cv2.putText(frame, label, (data["hands_xy"][row, side, 0] * size).astype(int).tolist(),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
    return frame


def render_overlay(video: Path, data: dict, target: Path, every: int, fps: float, mirrored: bool) -> None:
    """Se dibuja sobre la imagen sin espejo, la misma en la que están las coordenadas."""
    cap = cv2.VideoCapture(str(video))
    cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
    partial = target.with_name(target.stem + ".partial.avi")
    writer = None
    try:
        for row in range(len(data["times_ns"])):
            ok, frame = cap.read()
            if not ok:
                break
            if row % every:
                continue
            frame = draw(cv2.flip(frame, 1) if mirrored else frame.copy(), data, row)
            if writer is None:
                writer = cv2.VideoWriter(str(partial), cv2.VideoWriter_fourcc(*"MJPG"), max(1.0, fps / every),
                                         (frame.shape[1], frame.shape[0]))
            writer.write(frame)
    finally:
        cap.release()
        if writer is not None:
            writer.release()
            partial.replace(target)
