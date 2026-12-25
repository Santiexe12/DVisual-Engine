"""Huecos cortos: interpolación lineal marcada. Los largos quedan ausentes."""
from __future__ import annotations

import numpy as np


def fill_short(x: np.ndarray, times_ns: np.ndarray, parts: list[slice], max_frames: int,
               max_speed: float) -> tuple[np.ndarray, np.ndarray]:
    out, filled = x.copy(), np.zeros(x.shape[:2], bool)
    if max_frames < 1:
        return out, filled
    present = np.isfinite(x).all(axis=2)
    for part in parts:
        for j in range(x.shape[1]):
            rows = np.flatnonzero(present[part, j]) + part.start
            for a, b in zip(rows, rows[1:]):
                if not 1 < b - a <= max_frames + 1:
                    continue
                span = (times_ns[b] - times_ns[a]) / 1e9
                if np.linalg.norm(x[b, j] - x[a, j]) / span > max_speed:
                    continue
                inner = np.arange(a + 1, b)
                w = ((times_ns[inner] - times_ns[a]) / 1e9 / span)[:, None]
                out[inner, j] = (1 - w) * x[a, j] + w * x[b, j]
                filled[inner, j] = True
    return out, filled


def carry(values: np.ndarray, valid: np.ndarray, default: np.ndarray) -> np.ndarray:
    """Mantiene el último valor válido (el primero hacia atrás al inicio)."""
    if not valid.any():
        return np.broadcast_to(default, values.shape).copy()
    index = np.where(valid, np.arange(len(valid)), -1)
    index = np.maximum.accumulate(index)
    index[index < 0] = int(np.argmax(valid))
    return values[index]


def interpolate(values: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Interpolación lineal por componente a lo largo de todo el eje; requiere algún válido."""
    rows = np.flatnonzero(valid)
    grid = np.arange(len(valid))
    flat = values.reshape(len(values), -1)
    return np.stack([np.interp(grid, rows, flat[rows, k]) for k in range(flat.shape[1])], 1).reshape(values.shape)
