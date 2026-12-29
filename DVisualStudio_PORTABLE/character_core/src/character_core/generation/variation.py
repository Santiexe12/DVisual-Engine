"""Variación reproducible con semilla y límites moderados. No mueve todos los objetivos a la vez."""
from __future__ import annotations

import random

from ..errors import CoreError
from .controls import CONTROLS, GROUPS

_HEADS = [c for c in CONTROLS if c.startswith("head_") and CONTROLS[c]["min"] == 0.0]


def randomize(current: dict, seed: int, strength: float = 0.6, groups: list[str] | None = None) -> dict:
    """Devuelve solo los cambios. La misma semilla, fuerza y grupos producen los mismos valores."""
    if not 0.0 < strength <= 1.0:
        raise CoreError("INVALID_INPUT", "strength debe estar en (0, 1]")
    groups = groups or GROUPS
    if set(groups) - set(GROUPS):
        raise CoreError("INVALID_INPUT", f"Grupos disponibles: {', '.join(GROUPS)}")
    rng = random.Random(f"{seed}:{strength}")
    head = rng.choice(_HEADS) if rng.random() < 0.5 else None
    changes = {}
    for cid, control in CONTROLS.items():
        if control.get("catalog_version"):continue  # preserve prior seeds and authored asymmetry
        # el generador se consume igual aunque se filtren grupos
        a, b = rng.random(), rng.random()
        if control["category"] not in groups:
            continue
        backend = control["backend"]
        if cid == "apparent_age":
            value = 0.5 + a * 0.4 * strength
        elif cid == "body_shape":
            value = 0.5 + (0.5 if a < 0.5 else -0.5) * (0.4 + 0.6 * b) * strength
        elif cid.startswith("shape_"):
            value = 0.33 + (a - 0.33) * strength
        elif "material" in backend:
            value = control["default"] + (a - control["default"]) * strength
        elif "macro" in backend:
            value = 0.5 + (a - 0.5) * 0.7 * strength
        elif cid in _HEADS:
            value = 0.6 * strength * b if cid == head else 0.0
        else:
            value = (a * 2 - 1) * 0.6 * strength if b < 0.4 else 0.0
        changes[cid] = round(min(control["max"], max(control["min"], value)), 4)
    return changes
