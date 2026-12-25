"""Estimación desde los priors 3D del modelo de una cámara. Nunca es triangulación."""
from __future__ import annotations

import numpy as np

from .orientation import similarity

BODY, HANDS = slice(0, 33), (slice(33, 54), slice(54, 75))
WRISTS, HIPS, SHOULDERS = (15, 16), [23, 24], [11, 12]
CAMERA_TO_CANONICAL = np.diag([1.0, -1.0, -1.0])  # x der., y abajo, z escena -> x der., y arriba, z a cámara
ARM_TO_HEIGHT = 0.186 + 0.146  # brazo + antebrazo respecto a la estatura (Drillis y Contini)


def usable_body(data: dict) -> np.ndarray:
    """Válidos más las caderas predichas (suelen quedar tras el instrumento)."""
    use = data["body_valid"].copy()
    torso = data["body_valid"][:, SHOULDERS].all(axis=1)
    use[:, HIPS] |= torso[:, None] & np.isfinite(data["body_world_model"][:, HIPS, 0])
    return use


def scale_factor(data: dict, cfg: dict) -> tuple[float, str]:
    world, valid = data["body_world_model"].astype(float), data["body_valid"]

    def length(a, b):
        ok = valid[:, a] & valid[:, b]
        return float(np.median(np.linalg.norm(world[ok, a] - world[ok, b], axis=1))) if ok.any() else np.nan

    if cfg["shoulder_width_m"]:
        value = cfg["shoulder_width_m"] / length(11, 12)
        source = "shoulder_width"
    elif cfg["actor_height_m"]:
        arms = [length(11, 13) + length(13, 15), length(12, 14) + length(14, 16)]
        arms = [a for a in arms if np.isfinite(a)]
        value = cfg["actor_height_m"] * ARM_TO_HEIGHT / np.mean(arms) if arms else np.nan
        source = "height_anthropometric"
    else:
        return 1.0, "model_prior"
    return (float(value), source) if np.isfinite(value) and 0.3 < value < 3 else (1.0, "model_prior")


def points(data: dict, size: tuple[int, int], factor: float, root_mode: str) -> tuple[np.ndarray, np.ndarray]:
    """[F,75,3] en ejes canónicos alineados con la cámara, y máscara de baja visibilidad."""
    frames = len(data["times_ns"])
    out = np.full((frames, 75, 3), np.nan)
    use = usable_body(data)
    out[:, BODY] = np.where(use[..., None], data["body_world_model"] @ CAMERA_TO_CANONICAL.T * factor, np.nan)
    if root_mode == "estimated":
        out[:, BODY] += _lateral_motion(data, size, factor)[:, None]
    for side in (0, 1):
        hand = data["hands_world_model"][:, side].astype(float)
        relative = (hand - hand[:, :1]) @ CAMERA_TO_CANONICAL.T * factor
        ok = data["hands_valid"][:, side]
        out[:, HANDS[side]] = np.where(ok[..., None], relative + out[:, WRISTS[side], None], np.nan)
    low = np.zeros((frames, 75), bool)
    low[:, BODY] = use & ~data["body_valid"]
    return out, low


def _lateral_motion(data: dict, size: tuple[int, int], factor: float) -> np.ndarray:
    """Traslación paralela a la imagen; la profundidad del cuerpo se supone constante."""
    px = data["body_xy"].astype(float) * size
    world = data["body_world_model"].astype(float) * factor
    use = data["body_valid"]
    offset = np.full((len(px), 2), np.nan)
    ratio = np.full(len(px), np.nan)
    for f in range(len(px)):
        ok = use[f]
        if ok.sum() < 4:
            continue
        a, b = world[f, ok, :2], px[f, ok]
        ratio[f] = np.sqrt(((b - b.mean(0)) ** 2).sum() / max(((a - a.mean(0)) ** 2).sum(), 1e-9))
        offset[f] = b.mean(0) - ratio[f] * a.mean(0)  # posición en imagen del origen del modelo
    good = np.isfinite(ratio)
    out = np.zeros((len(px), 3))
    if good.any():
        moved = (offset - np.nanmedian(offset, axis=0)) / np.nanmedian(ratio)
        for k, sign in ((0, 1), (1, -1)):
            out[:, k] = sign * np.interp(np.arange(len(px)), np.flatnonzero(good), moved[good, k])
    return out


def coverage(data: dict) -> float:
    processed = data["frame_status"] != 2
    if not processed.any():
        return 0.0
    arms = data["body_valid"][:, 11:17].mean(axis=1)[processed].mean()
    hands = data["hands_valid"][:, :, 0].mean(axis=1)[processed].mean()
    return float(0.5 * arms + 0.5 * hands)


def relative_rotation(primary: np.ndarray, secondary: np.ndarray) -> tuple[np.ndarray, float, int]:
    """Rotación constante secundaria -> primaria por Procrustes de puntos corporales comunes [F,33,3]."""
    ok = np.isfinite(primary[..., 0]) & np.isfinite(secondary[..., 0])
    rows = np.flatnonzero(ok.sum(axis=1) >= 5)
    a, b = [], []
    for f in rows:
        s, p = secondary[f, ok[f]], primary[f, ok[f]]
        a.append(s - s.mean(0))
        b.append(p - p.mean(0))
    if len(rows) < 5:
        return np.eye(3), float("nan"), len(rows)
    a, b = np.vstack(a), np.vstack(b)
    _, r, _ = similarity(a, b, 1.0)
    return r, float(np.sqrt(((a @ r.T - b) ** 2).sum(axis=1).mean())), len(rows)
