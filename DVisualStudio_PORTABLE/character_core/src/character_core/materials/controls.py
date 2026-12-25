"""Controles cotidianos y avanzados de un material: qué admite cada uno y su traducción física."""
from __future__ import annotations

import math
import re

from ..classification import SKIN_ROLES
from ..errors import CoreError
from .library import ROUGHNESS

ORIGINAL = "original"
LABELS = {"color": ("Color", "Color"), "color_mode": ("Modo de color", "Color mode"), "gloss": ("Brillo", "Gloss"),
          "relief": ("Relieve", "Relief"), "detail_size_cm": ("Tamaño del detalle", "Detail size"),
          "transparency": ("Transparencia", "Transparency"), "alpha_mode": ("Modo alfa", "Alpha mode"),
          "roughness": ("Rugosidad", "Roughness"), "metallic": ("Metálico", "Metallic"),
          "normal_strength": ("Fuerza de normales", "Normal strength"), "wear": ("Desgaste", "Wear"),
          "dirt": ("Suciedad", "Dirt")}


def describe(spec: dict, locale: str = "es") -> list[dict]:
    """Solo se marca disponible lo que cambia de verdad el material construido."""
    maps, skin, tileable = set(spec["maps"]), spec["category"] == "skin", spec["uv_mode"] == "tileable"
    column = 0 if locale == "es" else 1

    def item(name, kind, available=True, reason=None, level="simple", **extra):
        return {"id": name, "label": LABELS[name][column], "type": kind, "level": level, "available": available,
                **({"reason": reason} if not available else {}), **extra}
    no_normal, no_map = "el material no tiene mapa de normales", "el material no tiene máscara para ello"
    return [
        item("color", "color", default=None),
        item("color_mode", "choice", "base_color" in maps, "sin textura de color, el color es directo",
             options=["tint", "recolor"], default="tint"),
        item("gloss", "number", min=0, max=100, default=None),
        item("relief", "number", "normal" in maps, no_normal, min=0, max=200, default=100),
        item("detail_size_cm", "number", tileable, "solo para texturas repetibles", min=0.5, max=300,
             default=round(spec["tile_size_m"] * 100, 2) if tileable else None),
        item("transparency", "number", not skin, "no se aplica a la piel", min=0, max=95, default=0),
        item("alpha_mode", "choice", bool(maps & {"base_color", "opacity"}) and not skin,
             "requiere una textura con recorte", level="advanced", options=["OPAQUE", "MASK", "BLEND"],
             default=spec["alpha_mode"]),
        item("roughness", "number", "roughness" not in maps, "la define su mapa; use gloss", level="advanced",
             min=0, max=1, default=spec["roughness"]),
        item("metallic", "number", "metallic" not in maps, "lo define su mapa", level="advanced", min=0, max=1,
             default=spec["metallic"]),
        item("normal_strength", "number", "normal" in maps, no_normal, level="advanced", min=0, max=2, default=1),
        item("wear", "number", False, no_map), item("dirt", "number", False, no_map)]


def validate(spec: dict, values: dict) -> dict:
    """Controles admitidos por este material. None elimina el valor."""
    offered = {c["id"]: c for c in describe(spec)}
    clean = {}
    for name, value in values.items():
        control = offered.get(name)
        if control is None:
            raise CoreError("CONTROL_INVALID", f"Control de material desconocido: {name}", ", ".join(offered))
        if value is None:
            continue
        if not control["available"]:
            raise CoreError("CONTROL_INVALID", f"{control['label']} no disponible: {control['reason']}")
        if control["type"] == "color":
            if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise CoreError("CONTROL_INVALID", "El color debe ser #rrggbb")
        elif control["type"] == "choice":
            if value not in control["options"]:
                raise CoreError("CONTROL_INVALID", f"{name}: {', '.join(control['options'])}")
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                or not control["min"] <= value <= control["max"]:
            raise CoreError("CONTROL_INVALID", f"{name} debe estar entre {control['min']} y {control['max']}")
        clean[name] = value
    if "gloss" in clean and "roughness" in clean:
        raise CoreError("CONTROL_INVALID", "gloss y roughness controlan lo mismo; use uno")
    if clean.get("color_mode") == "recolor" and "color" not in clean:
        raise CoreError("CONTROL_INVALID", "recolor necesita un color")
    return clean


def srgb_to_linear(value: str) -> list[float]:
    channels = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [round(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4, 6) for c in channels]


def resolve(spec: dict, values: dict) -> dict:
    """Valores físicos para el worker."""
    low, high = ROUGHNESS[spec["category"]]
    target = None
    if "gloss" in values:
        target = high - (high - low) * values["gloss"] / 100
    elif "roughness" in values:
        target = values["roughness"]
    return {"color": srgb_to_linear(values["color"]) if "color" in values else None,
            "color_mode": values.get("color_mode", "tint"),
            "roughness_target": target, "roughness_range": [low, high] if "gloss" in values else [0.0, 1.0],
            "metallic": values.get("metallic"),
            "normal_strength": values.get("normal_strength", 1.0) * values.get("relief", 100) / 100,
            "tile_size_m": values["detail_size_cm"] / 100 if "detail_size_cm" in values else spec.get("tile_size_m"),
            "opacity": 1 - values.get("transparency", 0) / 100, "alpha_mode": values.get("alpha_mode")}


def check_uv(spec: dict, part: dict, parametric_body: bool) -> None:
    """Impide poner una textura donde sus UV no corresponden."""
    mode = spec["uv_mode"]
    skin_part = parametric_body and bool({part["part_id"], part["parent_id"]} & {"p-body", "p-head", "p-hands"})
    if mode == "human_uv" and not skin_part:
        raise CoreError("UV_INCOMPATIBLE", "Esa piel solo encaja en las UV del cuerpo de MakeHuman")
    if mode == "eye_uv" and not (part["role"] == "eyes" and part.get("declared_uv") == "eye_uv"):
        raise CoreError("UV_INCOMPATIBLE", "Ese material solo encaja en los ojos de MakeHuman")
    if mode == "tileable" and (skin_part or part["role"] in SKIN_ROLES | {"eyes", "teeth", "tongue"}):
        raise CoreError("UV_INCOMPATIBLE", "Una textura repetible no sirve para piel, ojos o boca",
                        "Use un material de piel (human_uv), uno paramétrico u 'original' con controles")
