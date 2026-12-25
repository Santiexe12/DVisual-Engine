"""Detección del patrón, selección de vistas informativas y calibración por cámara."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

FLAGS = cv2.CALIB_FIX_K3  # k1, k2, p1, p2: suficiente en webcams y estable con pocas vistas


@dataclass
class View:
    row: int               # fila de sync (tiempo común)
    ids: np.ndarray        # [N]
    px: np.ndarray         # [N,2]
    motion_px: float       # desplazamiento por cuadro


def detect(detector, gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    corners, ids, _, _ = detector.detectBoard(gray)
    if ids is None or len(ids) == 0:
        return np.empty(0, int), np.empty((0, 2), np.float32)
    return ids.ravel().astype(int), corners.reshape(-1, 2)


def well_spread(points: np.ndarray, minimum: int = 6) -> bool:
    """Suficientes esquinas y no colineales."""
    if len(points) < minimum:
        return False
    singular = np.linalg.svd(points - points.mean(axis=0), compute_uv=False)
    return bool(singular[1] > 0.15 * singular[0])


def descriptor(view: View, size: tuple[int, int], grid: np.ndarray) -> np.ndarray:
    """Posición, escala y perspectiva: dos vistas parecidas aportan casi lo mismo."""
    h, _ = cv2.findHomography(grid[view.ids].astype(np.float32), view.px.astype(np.float32))
    if h is None:
        return np.zeros(6)
    h = h / h[2, 2]
    extent = np.ptp(grid, axis=0).max()
    center = view.px.mean(axis=0) / size
    area = np.sqrt(abs(np.linalg.det(h[:2, :2]))) * extent / size[0]
    return np.array([*center, 1.5 * area, 3 * h[2, 0] * extent, 3 * h[2, 1] * extent,
                     0.5 * np.arctan2(h[1, 0], h[0, 0]) / np.pi])


def select(views: list, features: np.ndarray, limit: int) -> list[int]:
    """Muestreo voraz del punto más lejano."""
    if len(views) <= limit:
        return list(range(len(views)))
    chosen = [int(np.argmin(np.linalg.norm(features - features.mean(axis=0), axis=1)))]
    distance = np.linalg.norm(features - features[chosen[0]], axis=1)
    while len(chosen) < limit:
        chosen.append(int(np.argmax(distance)))
        distance = np.minimum(distance, np.linalg.norm(features - features[chosen[-1]], axis=1))
    return sorted(chosen)


def calibrate(views: list[View], object_points: np.ndarray, size: tuple[int, int]) -> dict:
    kept = list(views)
    for attempt in range(2):
        obj = [object_points[v.ids].astype(np.float32) for v in kept]
        img = [v.px.astype(np.float32) for v in kept]
        rms, k, d, rvecs, tvecs, std, _, errors = cv2.calibrateCameraExtended(obj, img, size, None, None, flags=FLAGS)
        errors = errors.ravel()
        good = errors <= max(1.0, 2.5 * np.median(errors))
        if attempt or good.all() or good.sum() < 8:
            break
        kept = [v for v, g in zip(kept, good) if g]
    normals = np.array([cv2.Rodrigues(r)[0][:, 2] for r in rvecs])
    tilt = float(np.degrees(np.arccos(np.clip(normals @ normals.T, -1, 1))).max())
    depths = np.array([float(np.linalg.norm(t)) for t in tvecs])
    points = np.vstack([v.px for v in kept]) / size
    cells = np.unique((np.clip(points, 0, 0.9999) * 4).astype(int) @ np.array([1, 4]))
    return {"K": k, "D": d.ravel()[:5], "rms_px": float(rms), "views": len(kept), "discarded_views": len(views) - len(kept),
            "view_error_px": {"median": float(np.median(errors)), "max": float(errors.max())},
            "focal_std_px": [float(v) for v in std.ravel()[:2]], "coverage": len(cells) / 16,
            "tilt_range_deg": tilt, "depth_ratio": float(depths.max() / depths.min())}
