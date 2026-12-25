"""Definición de clips y remuestreo. No se fabrican clips: todos son un rango de una toma existente.

Convención: intervalo [start_s, end_s]. Sin bucle se incluye el cuadro final (N = duración*fps + 1).
En bucle se omite, porque equivale al primero (N = duración*fps).
"""
from __future__ import annotations

import re

import numpy as np

from ..errors import MocapError
from ..reconstruction.orientation import continuous, slerp

TYPES = ["take_instrument", "sit_adjust", "idle_seated", "pluck_1", "pluck_2", "pluck_3", "pluck_4", "pluck_5", "pluck_6",
         "strum_down", "strum_up", "finish_release", "store_instrument", "full_take", "other"]


def _err(message: str, code: str = "CLIP_INVALID") -> MocapError:
    return MocapError(code, message, stage="export", recoverable=True)


def fps_ratio(fps: float) -> tuple[int, float]:
    """Tasa racional como la expresa Blender (fps, base): 29.97 -> (30, 1.001)."""
    if not 1 <= fps <= 240:
        raise _err(f"FPS fuera de rango: {fps}")
    whole = round(fps)
    if abs(fps - whole) < 1e-6:
        return whole, 1.0
    if abs(fps - whole / 1.001) < 0.01:
        return whole, 1.001
    raise _err("Use FPS enteros o 23.976, 29.97, 59.94")


def check(clip: dict, duration_s: float) -> dict:
    clip = {"loop": False, "root_mode": "in_place", "loop_blend_s": 0.3, "fps": 30.0, "type": "other", "notes": "", **clip}
    unknown = set(clip) - {"clip_id", "type", "start_s", "end_s", "fps", "loop", "loop_blend_s", "root_mode", "notes"}
    if unknown:
        raise _err(f"Campos desconocidos: {sorted(unknown)}")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", str(clip.get("clip_id", ""))) or \
            re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", clip["clip_id"]):
        raise _err("clip_id: letras sin tilde, números, guion y guion bajo (máx. 64)")
    kind = str(clip["type"])
    if kind not in TYPES and not re.fullmatch(r"chord_[A-G][#b]?\w{0,6}|transition_\w{1,8}_\w{1,8}", kind):
        raise _err(f"Tipo desconocido: {kind}. Use {', '.join(TYPES)}, chord_<acorde> o transition_<de>_<a>")
    if clip["root_mode"] not in ("in_place", "root_motion"):
        raise _err("root_mode debe ser in_place o root_motion")
    fps_ratio(float(clip["fps"]))
    start, end = float(clip["start_s"]), float(clip["end_s"])
    if not 0 <= start < end or end > duration_s + 1.5 / clip["fps"]:
        raise _err(f"El rango {start}-{end} s no está dentro de la toma (0-{duration_s:.3f} s)")
    if (end - start) * clip["fps"] < 2:
        raise _err("El clip necesita al menos dos intervalos")
    if clip["loop"] and not 0 <= clip["loop_blend_s"] <= (end - start) / 2:
        raise _err("loop_blend_s no puede superar la mitad del clip")
    return clip


def frame_times(clip: dict) -> np.ndarray:
    numerator, base = fps_ratio(float(clip["fps"]))
    fps = numerator / base
    count = round((clip["end_s"] - clip["start_s"]) * fps) + (0 if clip["loop"] else 1)
    return clip["start_s"] + np.arange(count) / fps


class Sampler:
    def __init__(self, times_s: np.ndarray, quats: np.ndarray, root: np.ndarray, state: np.ndarray):
        self.t, self.q, self.root, self.state = times_s, quats, root, state

    def weights(self, at: np.ndarray):
        at = np.clip(at, self.t[0], self.t[-1])
        after = np.clip(np.searchsorted(self.t, at, side="left"), 1, len(self.t) - 1)
        before = after - 1
        return before, after, (at - self.t[before]) / (self.t[after] - self.t[before])

    def __call__(self, at: np.ndarray):
        a, b, w = self.weights(at)
        q = slerp(self.q[a], self.q[b], np.broadcast_to(w[:, None], (len(at), self.q.shape[1])))
        root = (1 - w)[:, None] * self.root[a] + w[:, None] * self.root[b]
        return continuous(q), root, self.state[np.where(w > 0.5, b, a)]


def sample(sampler: Sampler, clip: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict]:
    at = frame_times(clip)
    q, root, state = sampler(at)
    info = {}
    if clip["loop"] and clip["loop_blend_s"] > 0:
        begin = clip["end_s"] - clip["loop_blend_s"]
        rows = np.flatnonzero(at > begin)
        u = (at[rows] - begin) / clip["loop_blend_s"]
        u = u * u * (3 - 2 * u)
        # se funde con lo grabado justo antes del inicio; si no existe, con la pose inicial
        lead_q, lead_root, _ = sampler(np.maximum(at[rows] - (clip["end_s"] - clip["start_s"]), sampler.t[0]))
        q[rows] = slerp(q[rows], lead_q, np.broadcast_to(u[:, None], q[rows].shape[:2]))
        root[rows] = (1 - u)[:, None] * root[rows] + u[:, None] * lead_root
        q = continuous(q)
        info["loop_blend_from_s"] = round(float(begin), 4)
    if clip["loop"]:
        dot = np.abs((q[-1] * q[0]).sum(axis=-1)).clip(0, 1)
        info["loop_seam_max_deg"] = round(float(np.degrees(2 * np.arccos(dot)).max()), 2)
    return at, q, root, state, info
