"""Rotaciones: matrices [...,3,3] y cuaterniones [x,y,z,w]."""
from __future__ import annotations

import numpy as np


def unit(v: np.ndarray, eps: float = 1e-9) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > eps, v / n, np.nan)


def basis(primary: np.ndarray, secondary: np.ndarray) -> np.ndarray:
    """Columnas ortonormales diestras: primaria, secundaria ortogonalizada y su producto."""
    x = unit(primary)
    y = unit(secondary - (secondary * x).sum(axis=-1, keepdims=True) * x, 1e-6)
    return np.stack([x, y, np.cross(x, y)], axis=-1)


def align(primary, secondary, rest_primary, rest_secondary) -> np.ndarray:
    return basis(primary, secondary) @ basis(np.asarray(rest_primary, float), np.asarray(rest_secondary, float)).T


def to_quat(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, float)
    t = np.stack([1 + m[..., 0, 0] - m[..., 1, 1] - m[..., 2, 2], 1 - m[..., 0, 0] + m[..., 1, 1] - m[..., 2, 2],
                  1 - m[..., 0, 0] - m[..., 1, 1] + m[..., 2, 2], 1 + m[..., 0, 0] + m[..., 1, 1] + m[..., 2, 2]], -1)
    a, b, c = m[..., 2, 1] - m[..., 1, 2], m[..., 0, 2] - m[..., 2, 0], m[..., 1, 0] - m[..., 0, 1]
    d, e, f = m[..., 0, 1] + m[..., 1, 0], m[..., 0, 2] + m[..., 2, 0], m[..., 1, 2] + m[..., 2, 1]
    options = np.stack([np.stack([t[..., 0], d, e, a], -1), np.stack([d, t[..., 1], f, b], -1),
                        np.stack([e, f, t[..., 2], c], -1), np.stack([a, b, c, t[..., 3]], -1)], -2)
    pick = np.argmax(t, axis=-1)[..., None, None]
    q = np.take_along_axis(options, np.broadcast_to(pick, (*pick.shape[:-1], 4)), axis=-2)[..., 0, :]
    return q / np.linalg.norm(q, axis=-1, keepdims=True)


def to_matrix(q: np.ndarray) -> np.ndarray:
    x, y, z, w = np.moveaxis(np.asarray(q, float), -1, 0)
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1),
                     np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1),
                     np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1)], -2)


def slerp(a: np.ndarray, b: np.ndarray, t) -> np.ndarray:
    a, b = np.asarray(a, float), np.asarray(b, float)
    t = np.asarray(t, float)[..., None]
    dot = (a * b).sum(axis=-1, keepdims=True)
    b = np.where(dot < 0, -b, b)
    theta = np.arccos(np.clip(np.abs(dot), 0, 1))
    s = np.sin(theta)
    with np.errstate(invalid="ignore", divide="ignore"):
        q = np.where(s > 1e-6, (np.sin((1 - t) * theta) * a + np.sin(t * theta) * b) / s, (1 - t) * a + t * b)
    return q / np.linalg.norm(q, axis=-1, keepdims=True)


def blend(a: np.ndarray, b: np.ndarray, t) -> np.ndarray:
    return to_matrix(slerp(to_quat(a), to_quat(b), t))


def continuous(q: np.ndarray) -> np.ndarray:
    """Evita saltos q / -q a lo largo del primer eje."""
    sign = np.ones(q.shape[:-1])
    if len(q) > 1:
        sign[1:] = np.cumprod(np.where((q[1:] * q[:-1]).sum(axis=-1) < 0, -1, 1), axis=0)
    return q * sign[..., None]


def axis_angle(axis: np.ndarray, angle: float) -> np.ndarray:
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * k @ k


def limit_swing(m: np.ndarray, axis: np.ndarray, max_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Limita cuánto se aparta el hueso (axis) de su dirección de reposo, conservando el giro propio."""
    direction = m @ axis
    angle = np.arccos(np.clip(direction @ axis, -1, 1))
    over = angle > np.radians(max_deg)
    result = m.copy()
    for i in np.flatnonzero(over):
        hinge = np.cross(direction[i], axis)
        norm = np.linalg.norm(hinge)
        if norm > 1e-6:
            result[i] = axis_angle(hinge / norm, angle[i] - np.radians(max_deg)) @ m[i]
    return result, over


def similarity(source: np.ndarray, target: np.ndarray, scale: float | None = None) -> tuple[float, np.ndarray, np.ndarray]:
    """target ~ s * R @ source + t (Umeyama). scale fija la escala."""
    ms, mt = source.mean(axis=0), target.mean(axis=0)
    a, b = source - ms, target - mt
    u, d, vt = np.linalg.svd(b.T @ a)
    sign = np.diag([1, 1, np.sign(np.linalg.det(u @ vt))])
    r = u @ sign @ vt
    if scale is None:
        scale = float((d * np.diag(sign)).sum() / max((a ** 2).sum(), 1e-12))
    return scale, r, mt - scale * r @ ms
