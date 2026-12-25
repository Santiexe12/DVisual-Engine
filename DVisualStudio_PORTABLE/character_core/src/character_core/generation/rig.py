"""Perfiles de esqueleto reales de MPFB2, nombres semánticos, poses de prueba y validación de rig.json."""
from __future__ import annotations

import math

from ..errors import CoreError

PROFILES = {"game_engine": {"labels": {"es": "Videojuego (ligero)", "en": "Game engine (light)"}},
            "default": {"labels": {"es": "Detallado (con rostro y dedos de pie)", "en": "Detailed"}}}


def _semantic() -> dict:
    game = {"root": "Root", "hips": "pelvis", "spine": "spine_01", "chest": "spine_03", "neck": "neck_01",
            "head": "head"}
    full = {"root": "root", "hips": "root", "spine": "spine05", "chest": "spine02", "neck": "neck01", "head": "head",
            "jaw": "jaw"}
    for side, low in (("L", "l"), ("R", "r")):
        for key, g, d in (("clavicle", "clavicle", "clavicle"), ("upper_arm", "upperarm", "upperarm01"),
                          ("forearm", "lowerarm", "lowerarm01"), ("hand", "hand", "wrist"),
                          ("thigh", "thigh", "upperleg01"), ("shin", "calf", "lowerleg01"), ("foot", "foot", "foot"),
                          ("toes", "ball", "toe1-1")):
            game[f"{key}.{side}"] = f"{g}_{low}"
            full[f"{key}.{side}"] = f"{d}.{side}"
        for number, finger in enumerate(("thumb", "index", "middle", "ring", "pinky"), 1):
            for joint in (1, 2, 3):
                game[f"{finger}.{joint}.{side}"] = f"{finger}_0{joint}_{low}"
                full[f"{finger}.{joint}.{side}"] = f"finger{number}-{joint}.{side}"
    return {"game_engine": game, "default": full}


SEMANTIC = _semantic()

# rotaciones en ejes del mundo (grados) alrededor del origen de cada hueso; "curl" cierra los dedos
POSES = {
    "rest": {"labels": {"es": "Reposo", "en": "Rest"}, "rotations": {}},
    "arm_flex": {"labels": {"es": "Codos flexionados", "en": "Elbows bent"},
                 "rotations": {"forearm.L": [-80, 0, 0], "forearm.R": [-80, 0, 0]}},
    "knee_bend": {"labels": {"es": "Rodillas flexionadas", "en": "Knees bent"},
                  "rotations": {"thigh.L": [-35, 0, 0], "thigh.R": [-35, 0, 0], "shin.L": [70, 0, 0],
                                "shin.R": [70, 0, 0]}},
    "hand_fist": {"labels": {"es": "Manos cerradas", "en": "Fists"}, "rotations": {}, "curl": 60},
}


def validate_rig(rig: dict, profile: str) -> None:
    bones = {b["name"]: b for b in rig["bones"]}
    if len(bones) != len(rig["bones"]) or not bones:
        raise CoreError("RIG_INCOMPLETE", "Huesos duplicados o esqueleto vacío")
    for bone in rig["bones"]:
        seen, current = set(), bone
        while current["parent"] is not None:
            if current["name"] in seen or current["parent"] not in bones:
                raise CoreError("RIG_INCOMPLETE", f"Jerarquía inválida en {bone['name']}")
            seen.add(current["name"])
            current = bones[current["parent"]]
        values = [v for row in bone["rest_local"] + bone["rest_global"] for v in row] + [bone["length"]]
        if not all(math.isfinite(v) for v in values):
            raise CoreError("RIG_INCOMPLETE", f"Matriz no finita en {bone['name']}")
    required = ["hips", "spine", "neck", "head"] + [f"{k}.{s}" for k in
                ("clavicle", "upper_arm", "forearm", "hand", "thigh", "shin", "foot") for s in "LR"]
    missing = [r for r in required if SEMANTIC[profile].get(r) not in bones]
    if missing:
        raise CoreError("RIG_INCOMPLETE", f"Faltan huesos: {', '.join(missing)}")
    weights = rig["weights"]
    if weights["negative"] or weights["max_sum_error"] > 1e-3:
        raise CoreError("RIG_INCOMPLETE", "Pesos negativos o sin normalizar")
