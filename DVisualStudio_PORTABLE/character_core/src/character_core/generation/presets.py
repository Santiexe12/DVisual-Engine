"""Presets ficticios y editables de personajes adultos, y presets portables en archivo."""
from __future__ import annotations

from pathlib import Path

import jsonschema

from ..errors import CoreError
from ..paths import read_json, write_json
from .controls import defaults, merge

PRESETS = {
    "neutral": {"labels": {"es": "Neutro", "en": "Neutral"}, "values": {}},
    "athletic": {"labels": {"es": "Atlético", "en": "Athletic"},
                 "values": {"muscle": 0.85, "build": 0.45, "shoulder_width": 0.3, "waist": -0.2}},
    "sturdy": {"labels": {"es": "Robusto", "en": "Sturdy"}, "values": {"build": 0.85, "muscle": 0.55, "hips": 0.2}},
    "slim": {"labels": {"es": "Delgado", "en": "Slim"}, "values": {"build": 0.2, "muscle": 0.35, "height": 0.65}},
    "senior": {"labels": {"es": "Mayor", "en": "Senior"}, "values": {"apparent_age": 0.88, "muscle": 0.35}},
    "tall_feminine": {"labels": {"es": "Alta, forma femenina", "en": "Tall, feminine shape"},
                      "values": {"body_shape": 0.1, "height": 0.75, "thigh_length": 0.2}},
    "broad_masculine": {"labels": {"es": "Ancho, forma masculina", "en": "Broad, masculine shape"},
                        "values": {"body_shape": 0.95, "shoulder_width": 0.6, "build": 0.65, "jaw_bones": 0.5}},
}

_SCHEMA = read_json(Path(__file__).parents[1] / "schemas" / "preset.schema.json")


def save_preset(path: Path, name: str, project: dict) -> dict:
    data = {"schema_version": "1.0", "kind": "character_preset", "name": name, "controls": project["controls"],
            "height_target_m": project["height_target_m"], "seed": project["seed"]}
    if Path(path).exists():
        raise CoreError("INVALID_INPUT", "El archivo de preset ya existe; no se sobrescribe")
    jsonschema.validate(data, _SCHEMA)
    write_json(Path(path), data)
    return data


def load_preset(path: Path) -> dict:
    data = read_json(Path(path), "INVALID_INPUT")
    try:
        jsonschema.validate(data, _SCHEMA)
    except jsonschema.ValidationError as exc:
        raise CoreError("INVALID_INPUT", f"Preset inválido: {exc.message}") from exc
    data["controls"] = merge(defaults(), data["controls"])
    return data
