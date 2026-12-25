"""Contrasta el archivo exportado, leído de nuevo, con lo que se pidió exportar."""
from __future__ import annotations

import numpy as np

from ..errors import MocapError


def compare(expected: dict, reply: dict, measured: dict, rig: dict, clip_frames: int, fps: float, fmt: str) -> dict:
    """FBX conserva los ejes de cada hueso; glTF los redefine, así que allí solo se comparan posiciones."""
    names = expected["names"]
    found = measured["names"].tolist()
    problems = []
    if missing := [n for n in names if n not in found]:
        problems.append(f"faltan huesos: {missing[:5]}")
    if extra := [n for n in found if n not in names]:
        problems.append(f"huesos añadidos: {extra[:5]}")
    parents = {b["name"]: b["parent"] for b in rig["bones"]}
    if not problems and any(parents[b["name"]] != b["parent"] for b in reply["bones"]):
        problems.append("cambió la jerarquía")
    result = {"format": fmt, "bones": len(found), "duration_s": round(reply["duration_s"], 5), "curves": reply["curves"]}
    if not problems:
        order = [found.index(n) for n in names]
        heads, turns = measured["heads"][:, order], measured["rotations"][:, order]
        if not np.isfinite(heads).all():
            problems.append("valores no finitos")
        position = np.linalg.norm(heads - expected["heads_world"], axis=2)
        result["position_error_mm"] = {"median": round(float(np.median(position)) * 1000, 4), "max": round(float(position.max()) * 1000, 4)}
        if position.max() > 0.002:
            f, b = np.unravel_index(int(position.argmax()), position.shape)
            problems.append(f"posición desviada {position.max() * 1000:.1f} mm en {names[b]}, cuadro {f}")
        if fmt == "fbx":
            cosine = (np.einsum("fbij,fbij->fb", turns, expected["rotations_world"]) - 1) / 2
            angle = np.degrees(np.arccos(np.clip(cosine, -1, 1)))
            result["rotation_error_deg_max"] = round(float(angle.max()), 4)
            if angle.max() > 0.5:
                problems.append(f"orientación desviada {angle.max():.2f}°")
            world = np.array(reply["matrix_world"])
            rest = {b["name"]: world @ np.array(b["matrix_local"]) for b in reply["bones"]}
            before = np.array(rig["matrix_world"])
            shift = max(np.linalg.norm(rest[b["name"]][:3, 3] - (before @ np.array(b["matrix_local"]))[:3, 3]) for b in rig["bones"])
            result["rest_pose_shift_mm"] = round(float(shift) * 1000, 4)
            if shift > 0.001:
                problems.append("cambió la pose de reposo")
        moving = np.ptp(heads, axis=0).max(axis=1) > 1e-4
        result["moving_bones"] = int(moving.sum())
    if abs(reply["duration_s"] - (clip_frames - 1) / fps) > 0.6 / fps:
        problems.append(f"duración {reply['duration_s']:.3f} s, esperada {(clip_frames - 1) / fps:.3f} s")
    if reply["actions"] != 1:
        problems.append(f"contiene {reply['actions']} animaciones")
    if problems:
        raise MocapError("EXPORT_INVALID", f"El {fmt} exportado no coincide: " + "; ".join(problems), stage="export", context=result)
    return result
