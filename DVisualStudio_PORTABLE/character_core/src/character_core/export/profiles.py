"""Perfiles orientativos por destino. Son presupuestos de partida, no mediciones de rendimiento."""
from __future__ import annotations

from ..errors import CoreError

# triángulos y materiales: [mínimo, máximo] del conjunto visible en LOD0; textura: lado máximo por mapa en píxeles
PROFILES = {
    "mobile_light": {"labels": {"es": "Móvil ligero", "en": "Light mobile"}, "triangles": [8000, 15000],
                     "max_texture": 512, "materials": [2, 5], "max_influences": 4, "lods": [0.5, 0.25],
                     "hidden_body": "remove_in_export", "atlas": True, "jpeg_quality": 90},
    "mobile_balanced": {"labels": {"es": "Móvil equilibrado", "en": "Balanced mobile"}, "triangles": [15000, 30000],
                        "max_texture": 1024, "materials": [3, 8], "max_influences": 4, "lods": [0.5, 0.25],
                        "hidden_body": "remove_in_export", "atlas": False, "jpeg_quality": 90},
    "pc_balanced": {"labels": {"es": "PC equilibrado", "en": "Balanced PC"}, "triangles": [30000, 60000],
                    "max_texture": 2048, "materials": [4, 12], "max_influences": 4, "lods": [0.5, 0.25],
                    "hidden_body": "remove_in_export", "atlas": False, "jpeg_quality": 95},
    "pc_high": {"labels": {"es": "PC alta calidad", "en": "High-quality PC"}, "triangles": [60000, 120000],
                "max_texture": 4096, "materials": None, "max_influences": 8, "lods": [],
                "hidden_body": "remove_in_export", "atlas": False, "jpeg_quality": None},
    "cinematic": {"labels": {"es": "Cinemático", "en": "Cinematic"}, "triangles": None, "max_texture": None,
                  "materials": None, "max_influences": None, "lods": [], "hidden_body": "keep_for_customization",
                  "atlas": False, "jpeg_quality": None}}
COMMON = {"protect_face": True, "morphs": True, "morphs_last_lod": False, "strict_budget": False}
EXPORT_DEFAULTS = {"lod_layout": "files", "pose_clips": False, "overwrite": False}
FORMATS = {"glb": "GLB autocontenido con esqueleto, pesos y morphs",
           "gltf": "glTF con BIN y texturas aparte", "fbx": "FBX con esqueleto, pesos y morphs; materiales simplificados",
           "obj": "malla estática en reposo con MTL; sin esqueleto ni morphs",
           "blend": "copia editable de la revisión, sin optimizar"}
UNAVAILABLE = {"mhm": "MPFB2 no ofrece una escritura .mhm fiel de este proyecto; no se simula"}


def describe(locale: str = "es") -> dict:
    return {"profiles": [{"id": k, "label": v["labels"].get(locale, v["labels"]["en"]),
                          **{f: x for f, x in v.items() if f != "labels"}, **COMMON} for k, v in PROFILES.items()],
            "units": {"triangles": "triángulos en LOD0, todo el personaje visible", "max_texture": "píxeles por lado",
                      "lods": "fracción de triángulos respecto a LOD0"},
            "required_attributes": ["POSITION", "NORMAL", "TEXCOORD_0", "JOINTS_0", "WEIGHTS_0"],
            "export_options": EXPORT_DEFAULTS, "formats": FORMATS, "unavailable_formats": UNAVAILABLE}


def _number(value, low, high, whole=True) -> bool:
    return not isinstance(value, bool) and isinstance(value, int if whole else (int, float)) and low <= value <= high


def resolve(profile: str, options: dict | None = None) -> dict:
    """Perfil con las opciones del usuario ya comprobadas."""
    if profile not in PROFILES:
        raise CoreError("INVALID_INPUT", f"Perfil desconocido: {profile}", ", ".join(PROFILES))
    result = {**{k: v for k, v in PROFILES[profile].items() if k != "labels"}, **COMMON}
    options = dict(options or {})
    if unknown := set(options) - set(result):
        raise CoreError("INVALID_INPUT", f"Opciones de perfil desconocidas: {sorted(unknown)}", ", ".join(result))
    result.update(options)
    triangles, materials = result["triangles"], result["materials"]
    valid = {
        "triangles": triangles is None or isinstance(triangles, (list, tuple)) and len(triangles) == 2
        and all(_number(v, 100, 5_000_000) for v in triangles) and triangles[0] <= triangles[1],
        "materials": materials is None or isinstance(materials, (list, tuple)) and len(materials) == 2
        and all(_number(v, 1, 200) for v in materials) and materials[0] <= materials[1],
        "max_texture": result["max_texture"] is None or _number(result["max_texture"], 64, 8192),
        "max_influences": result["max_influences"] is None or _number(result["max_influences"], 1, 16),
        "lods": isinstance(result["lods"], (list, tuple)) and len(result["lods"]) <= 4
        and all(_number(v, 0.02, 0.95, whole=False) for v in result["lods"])
        and list(result["lods"]) == sorted(set(result["lods"]), reverse=True),
        "hidden_body": result["hidden_body"] in ("remove_in_export", "keep_for_customization"),
        "jpeg_quality": result["jpeg_quality"] is None or _number(result["jpeg_quality"], 50, 100),
        **{k: isinstance(result[k], bool) for k in ("atlas", *COMMON)}}
    if wrong := [k for k, ok in valid.items() if not ok]:
        raise CoreError("INVALID_INPUT", f"Valores no válidos en: {', '.join(wrong)}")
    return {"id": profile, **result}


def budget(profile: dict, audit: dict) -> list[dict]:
    """Compara LOD0 con las metas del perfil. Quedar por debajo del mínimo no es un fallo."""
    checks = []

    def check(name, value, limit):
        if limit is not None:
            checks.append({"item": name, "value": value, "limit": limit, "met": value <= limit})
    check("triangles", audit["triangles"], profile["triangles"] and profile["triangles"][1])
    check("materials", audit["materials"], profile["materials"] and profile["materials"][1])
    check("max_texture", max([max(t["size"]) for t in audit["textures"]], default=0), profile["max_texture"])
    check("max_influences", audit["skin"]["max_influences"], profile["max_influences"])
    return checks
