"""Atípicos y suavizado adaptativo de fase cero con dt real."""
from __future__ import annotations

import numpy as np


def segments(times_ns: np.ndarray, cuts_s: list[float] = ()) -> list[slice]:
    """Tramos sin discontinuidades de reloj ni cortes declarados: nada se filtra a través de ellos."""
    if len(times_ns) < 2:
        return [slice(0, len(times_ns))]
    dt = np.diff(times_ns)
    breaks = set((np.flatnonzero(dt > max(3.5 * np.median(dt), 0.25e9)) + 1).tolist())
    t = (times_ns - times_ns[0]) / 1e9
    breaks |= {int(np.searchsorted(t, c)) for c in cuts_s if 0 < c <= t[-1]}
    edges = [0, *sorted(breaks - {0}), len(times_ns)]
    return [slice(a, b) for a, b in zip(edges, edges[1:]) if b > a]


def _one_euro(x: np.ndarray, dt: np.ndarray, cutoff: float, beta: float) -> np.ndarray:
    """x [F,J,3] con NaN = ausente; el estado se reinicia tras una ausencia."""
    out = x.copy()
    prev, speed = x[0].copy(), np.zeros(x.shape[1])
    for f in range(1, len(x)):
        step = max(dt[f - 1], 1e-4)
        fresh = ~np.isfinite(prev[:, 0])
        velocity = np.linalg.norm(x[f] - prev, axis=1) / step
        d_alpha = 1 / (1 + 1 / (2 * np.pi * 1.5 * step))
        speed = np.where(np.isfinite(velocity), d_alpha * velocity + (1 - d_alpha) * speed, 0.0)
        alpha = 1 / (1 + 1 / (2 * np.pi * (cutoff + beta * speed) * step))
        value = alpha[:, None] * x[f] + (1 - alpha[:, None]) * prev
        out[f] = np.where(fresh[:, None], x[f], value)
        prev = out[f]
    return out


def smooth(x: np.ndarray, times_ns: np.ndarray, parts: list[slice], cutoff: float, beta: float) -> np.ndarray:
    """Media de pasada directa e inversa: sin retraso, porque el proceso es offline."""
    out = x.copy()
    for part in parts:
        if part.stop - part.start < 3:
            continue
        dt = np.diff(times_ns[part]) / 1e9
        forward = _one_euro(x[part], dt, cutoff, beta)
        backward = _one_euro(x[part][::-1], dt[::-1], cutoff, beta)[::-1]
        out[part] = (forward + backward) / 2
    return out


def spikes(x: np.ndarray, parts: list[slice], threshold_m: float, suspicious: np.ndarray) -> np.ndarray:
    """Salto aislado de un cuadro que vuelve al sitio. Un movimiento rápido real no se rechaza solo
    por velocidad: hace falta evidencia débil del punto o un salto tres veces mayor."""
    bad = np.zeros(x.shape[:2], bool)
    for part in parts:
        p = x[part]
        if len(p) < 3:
            continue
        before, after = np.linalg.norm(p[1:-1] - p[:-2], axis=2), np.linalg.norm(p[2:] - p[1:-1], axis=2)
        across = np.linalg.norm(p[2:] - p[:-2], axis=2)
        jump = np.fmin(before, after)
        with np.errstate(invalid="ignore"):
            hit = (across < 0.4 * jump) & ((jump > 3 * threshold_m) | ((jump > threshold_m) & suspicious[part][1:-1]))
        bad[part.start + 1:part.stop - 1] |= hit
    return bad
