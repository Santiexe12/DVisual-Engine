"""Pose relativa entre cámaras: X_cam = R @ X_ref + t, en metros."""
from __future__ import annotations

import cv2
import numpy as np

from .intrinsics import View


def common_points(a: View, b: View) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ids, ia, ib = np.intersect1d(a.ids, b.ids, return_indices=True)
    return ids, a.px[ia], b.px[ib]


def stereo(pairs: list[tuple], object_points: np.ndarray, a: dict, b: dict, size) -> dict:
    obj = [object_points[ids].astype(np.float32) for ids, _, _ in pairs]
    img_a = [pa.astype(np.float32) for _, pa, _ in pairs]
    img_b = [pb.astype(np.float32) for _, _, pb in pairs]
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 200, 1e-8)
    rms, _, _, _, _, r, t, _, _ = cv2.stereoCalibrate(obj, img_a, img_b, a["K"], a["D"], b["K"], b["D"], size,
                                                      flags=cv2.CALIB_FIX_INTRINSIC, criteria=criteria)
    return {"R": r, "t": t.ravel(), "rms_px": float(rms), "pairs": len(pairs)}


def chain(reference: str, edges: dict[tuple[str, str], dict]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Compone poses desde la referencia por el camino con más pares comunes."""
    poses = {reference: (np.eye(3), np.zeros(3))}
    while True:
        options = [(e["pairs"], a, b, e) for (a, b), e in edges.items() if (a in poses) != (b in poses)]
        if not options:
            return poses
        _, a, b, edge = max(options, key=lambda o: o[0])
        r, t = edge["R"], edge["t"]
        if a in poses:
            ra, ta = poses[a]
            poses[b] = (r @ ra, r @ ta + t)
        else:
            rb, tb = poses[b]
            poses[a] = (r.T @ rb, r.T @ (tb - t))
