"""Triangulación multivista con lente, consenso, quiralidad y ángulo."""
from __future__ import annotations

import itertools
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class CameraModel:
    K: np.ndarray
    D: np.ndarray
    R: np.ndarray  # cámara <- mundo
    t: np.ndarray

    @property
    def center(self) -> np.ndarray:
        return -self.R.T @ self.t

    def project(self, xyz: np.ndarray) -> np.ndarray:
        flat = np.nan_to_num(xyz.reshape(-1, 3))
        if not len(flat):
            return np.empty((*xyz.shape[:-1], 2))
        px = cv2.projectPoints(flat, cv2.Rodrigues(self.R)[0], self.t, self.K, self.D)[0].reshape(-1, 2)
        px[~np.isfinite(xyz.reshape(-1, 3)).all(axis=1)] = np.nan
        return px.reshape(*xyz.shape[:-1], 2)

    def normalize(self, px: np.ndarray) -> np.ndarray:
        """Píxeles distorsionados -> coordenadas normalizadas (K ya eliminada)."""
        flat = np.nan_to_num(px.reshape(-1, 1, 2).astype(float))
        if not len(flat):
            return px.astype(float)
        criteria = (cv2.TERM_CRITERIA_COUNT + cv2.TERM_CRITERIA_EPS, 40, 1e-10)
        return cv2.undistortPointsIter(flat, self.K, self.D, None, None, criteria).reshape(px.shape)


def _solve(norm: np.ndarray, use: np.ndarray, cams: list[CameraModel]) -> np.ndarray:
    """DLT por SVD y tres pasos de Gauss-Newton sobre el error en píxeles."""
    count = len(norm)
    a = np.zeros((count, 2 * len(cams), 4))
    for c, cam in enumerate(cams):
        p = np.column_stack([cam.R, cam.t])
        weight = use[:, c, None]
        a[:, 2 * c] = weight * (norm[:, c, :1] * p[2] - p[0])
        a[:, 2 * c + 1] = weight * (norm[:, c, 1:] * p[2] - p[1])
    h = np.linalg.svd(a)[2][:, -1]
    with np.errstate(divide="ignore", invalid="ignore"):
        xyz = np.where(np.abs(h[:, 3:]) > 1e-9, h[:, :3] / h[:, 3:], np.nan)
    for _ in range(3):
        jtj = np.tile(np.eye(3) * 1e-9, (count, 1, 1))
        jtr = np.zeros((count, 3))
        for c, cam in enumerate(cams):
            local = xyz @ cam.R.T + cam.t
            z = np.where(np.abs(local[:, 2]) > 1e-6, local[:, 2], np.nan)
            residual = (norm[:, c] - local[:, :2] / z[:, None]) * cam.K[0, 0] * use[:, c, None]
            for axis in (0, 1):
                j = (cam.R[axis] - (local[:, axis] / z)[:, None] * cam.R[2]) / z[:, None] * cam.K[0, 0] * use[:, c, None]
                jtj += j[:, :, None] * j[:, None, :]
                jtr += j * residual[:, axis, None]
        ok = np.isfinite(jtj).all(axis=(1, 2)) & np.isfinite(jtr).all(axis=1)
        step = np.zeros_like(xyz)
        step[ok] = np.linalg.solve(jtj[ok], jtr[ok, :, None])[..., 0]
        xyz = xyz + np.clip(step, -0.5, 0.5)
    return xyz


def _errors(xyz: np.ndarray, px: np.ndarray, cams: list[CameraModel]) -> tuple[np.ndarray, np.ndarray]:
    error = np.stack([np.linalg.norm(cam.project(xyz) - px[:, c], axis=1) for c, cam in enumerate(cams)], axis=1)
    depth = np.stack([(xyz @ cam.R.T + cam.t)[:, 2] for cam in cams], axis=1)
    return error, depth


def triangulate(px: np.ndarray, valid: np.ndarray, cams: list[CameraModel], max_error_px=np.inf,
                min_angle_deg: float = 0.0, depth_range=(0.05, 20.0)) -> dict:
    """px [N,C,2] en imagen original; max_error_px escalar o [N]. Con 3+ cámaras, consenso por pares."""
    count, views = valid.shape
    limit = np.broadcast_to(max_error_px, (count,))
    valid = valid & np.isfinite(px).all(axis=2)
    norm = np.stack([cam.normalize(px[:, c]) for c, cam in enumerate(cams)], axis=1)
    xyz, used = np.full((count, 3), np.nan), np.zeros_like(valid)
    if views == 2:
        used = valid & valid.all(axis=1, keepdims=True)
    else:
        best_count, best_error = np.zeros(count, int), np.full(count, np.inf)
        for a, b in itertools.combinations(range(views), 2):
            rows = np.flatnonzero(valid[:, a] & valid[:, b])
            if not len(rows):
                continue
            use = np.zeros((len(rows), views))
            use[:, [a, b]] = 1
            candidate = _solve(norm[rows], use, cams)
            error, depth = _errors(candidate, px[rows], cams)
            inlier = valid[rows] & (error <= limit[rows, None]) & (depth > 0)
            total = np.where(inlier, error, 0).sum(axis=1)
            better = (inlier.sum(axis=1) > best_count[rows]) | \
                ((inlier.sum(axis=1) == best_count[rows]) & (total < best_error[rows]))
            better &= inlier.sum(axis=1) >= 2
            chosen = rows[better]
            used[chosen], best_count[chosen], best_error[chosen] = inlier[better], inlier[better].sum(axis=1), total[better]
    rows = np.flatnonzero(used.sum(axis=1) >= 2)
    error = np.full((count, views), np.nan)
    angle = np.full(count, np.nan)
    reason = np.zeros(count, np.uint8)  # 0 aceptado/no evaluado, 1 residuo, 2 ángulo, 3 profundidad
    if len(rows):
        xyz[rows] = _solve(norm[rows], used[rows].astype(float), cams)
        error[rows], depth = _errors(xyz[rows], px[rows], cams)
        rays = np.stack([xyz[rows] - cam.center for cam in cams], axis=1)
        rays /= np.linalg.norm(rays, axis=2, keepdims=True)
        widest = np.zeros(len(rows))
        for a, b in itertools.combinations(range(views), 2):
            both = used[rows, a] & used[rows, b]
            value = np.degrees(np.arccos(np.clip((rays[:, a] * rays[:, b]).sum(axis=1), -1, 1)))
            widest = np.where(both, np.fmax(widest, value), widest)
        angle[rows] = widest
        bad_depth = (used[rows] & ~((depth > depth_range[0]) & (depth < depth_range[1]))).any(axis=1)
        worst = np.where(used[rows], error[rows], 0).max(axis=1)
        reason[rows] = np.where(bad_depth, 3, np.where(~(worst <= limit[rows]), 1, np.where(widest < min_angle_deg, 2, 0)))
    good = (used.sum(axis=1) >= 2) & (reason == 0) & np.isfinite(xyz).all(axis=1)
    xyz[~good] = np.nan
    return {"xyz": xyz, "ok": good, "used": used & good[:, None], "error_px": error, "angle_deg": angle, "reason": reason}
