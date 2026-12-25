"""Configuración TOML opcional. Solo las claves que esta tanda usa de verdad."""
from __future__ import annotations

import copy
import tomllib
from pathlib import Path

from .errors import CoreError
from .safety import LIMITS

DEFAULTS = {"project": {"output_root": "projects", "locale": "es"},
            "backend": {"blender_executable": "", "bpy_python": "", "timeout_s": 600.0, "threads": 0},
            "cache": {"max_mb": 1024},
            "live": {"texture_limit": 512, "timeout_s": 90.0, "settle_ms": 550, "coalesce_ms": 35},
            "limits": dict(LIMITS),
            "generation": {"seed": 42},
            "classification": {"min_high_score": 0.85, "min_high_margin": 0.20, "min_medium_score": 0.55},
            "privacy": {"telemetry": False, "remote_processing": False}}


def load_config(path: str | Path | None = None) -> dict:
    config = copy.deepcopy(DEFAULTS)
    if path is None:
        return config
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise CoreError("INVALID_INPUT", f"Configuración ilegible: {exc}") from exc
    for section, values in data.items():
        if section not in config or not isinstance(values, dict) or set(values) - set(config[section]):
            raise CoreError("INVALID_INPUT", f"Sección o clave desconocida en [{section}]")
        for key, value in values.items():
            kind = type(config[section][key])
            if not isinstance(value, (int, float) if kind is float else kind):
                raise CoreError("INVALID_INPUT", f"Tipo incorrecto en {section}.{key}")
            config[section][key] = value
    live = config["live"]
    if not (64 <= live["texture_limit"] <= 1024 and 5 <= live["timeout_s"] <= 600 and
            300 <= live["settle_ms"] <= 3000 and 30 <= live["coalesce_ms"] <= 80):
        raise CoreError("INVALID_INPUT", "Configuración live fuera de límites")
    if config["privacy"] != DEFAULTS["privacy"]:
        raise CoreError("INVALID_INPUT", "No existe telemetría ni procesamiento remoto que activar")
    if config["backend"]["threads"] < 0 or config["cache"]["max_mb"] < 0 or any(v <= 0 for v in config["limits"].values()):
        raise CoreError("INVALID_INPUT", "threads y cache.max_mb no pueden ser negativos; los límites deben ser positivos")
    return config
