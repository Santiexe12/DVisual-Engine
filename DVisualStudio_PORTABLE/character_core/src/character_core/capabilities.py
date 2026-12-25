"""Diagnóstico del entorno y contrato de capacidades. Sin telemetría ni red."""
from __future__ import annotations

import os
import platform
import shutil
import tempfile
from pathlib import Path

from . import API_VERSION, SCHEMA_VERSION, __version__
from .backend.discovery import LOCK, check_mpfb, find_runtime
from .backend.runner import run_worker
from .errors import CoreError
from .export import profiles
from .generation import wardrobe
from .paths import data_home

AVAILABLE = ("create_project", "open_project", "list_controls", "create_human", "set_controls", "measure_character",
             "verify_project", "job_status", "cancel_job", "set_height", "randomize", "reset", "revert", "set_rig",
             "set_expression", "set_pose", "list_assets", "import_asset", "import_asset_pack", "attach_asset",
             "remove_asset", "save_preset", "apply_preset", "get_rig", "list_parts", "list_roles", "classify_parts",
             "set_part_override", "define_region", "remove_region", "list_materials", "import_material", "install_pack",
             "apply_material", "remove_material", "import_character", "get_preview", "list_export_profiles", "analyze_character",
             "optimize_character", "export_character", "clean_cache", "package_project", "export_diagnostics",
             "translations")
NEEDS_BACKEND = {"create_human", "set_controls", "verify_project", "set_height", "randomize", "reset", "revert",
                 "set_rig", "set_expression", "set_pose", "attach_asset", "remove_asset", "apply_preset",
                 "classify_parts", "define_region", "remove_region", "apply_material", "remove_material",
                 "import_character", "get_preview", "analyze_character", "optimize_character", "export_character"}
SYSTEM_PACK = "makehuman-system-assets"


def doctor(config: dict, probe: bool = True, root: Path | None = None) -> dict:
    """probe=True crea de verdad un humano en segundo plano (tarda unos segundos)."""
    runtime = find_runtime(config)
    mpfb = check_mpfb(full=True)
    suggestions = []
    if runtime["status"] != "ok":
        suggestions.append("Instale Blender 4.5 LTS (blender.org) o indique backend.blender_executable")
    if mpfb["status"] != "ok":
        suggestions.append("Ejecute `character-core setup` (descarga MPFB2 fijado, unos 46 MB)")
    backend = {"status": "not_checked"}
    if runtime["status"] == "ok" and mpfb["status"] == "ok" and probe:
        try:
            with tempfile.TemporaryDirectory(prefix="cc_probe_") as tmp:
                data = run_worker(runtime, {"op": "probe"}, Path(tmp), min(config["backend"]["timeout_s"], 180))
            backend = {"status": "ok", **data}
        except CoreError as exc:
            status = "incompatible" if exc.code == "BACKEND_INCOMPATIBLE" else "installed_but_failed"
            backend = {"status": status, "error": exc.to_dict()}
            suggestions.append("MPFB2 no funcionó en este Blender; use una versión probada")
    root = Path(root or config["project"]["output_root"]).resolve()
    existing = next(p for p in (root, *root.parents) if p.exists())
    try:
        with tempfile.TemporaryFile(dir=existing):
            writable = True
    except OSError:
        writable = False
        suggestions.append("Elija una carpeta de proyectos con permiso de escritura")
    free = shutil.disk_usage(existing).free
    ready = runtime["status"] == "ok" and mpfb["status"] == "ok" and backend["status"] in ("ok", "not_checked") \
        and writable
    available = {record["slot"] for record, _ in wardrobe.catalog().values()}
    wardrobe_status = {"assets": len(wardrobe.catalog()), "slots_available": sorted(available),
                       "slots_missing": [s for s in ("hair", "upper", "lower", "full_body", "footwear")
                                         if s not in available]}
    if wardrobe_status["slots_missing"]:
        wardrobe_status["pack"] = SYSTEM_PACK
        suggestions.append(f"Para ropa, pelo y pieles CC0: `pack-install {SYSTEM_PACK}` (descarga unos 281 MB)")
    return {
        "ready": ready,
        "wardrobe": wardrobe_status,
        "versions": {"core": __version__, "api": API_VERSION, "schema": SCHEMA_VERSION},
        "python": platform.python_version(), "os": platform.platform(),
        "blender": runtime, "tested_blender": LOCK["blender"]["tested"], "mpfb": mpfb, "backend": backend,
        "data_home": str(data_home()), "output_root_writable": writable, "free_disk_mb": int(free / 1e6),
        "export": {"formats": list(profiles.FORMATS), "unavailable": profiles.UNAVAILABLE,
                   "khronos_validator": bool(os.environ.get("CHARACTER_CORE_GLTF_VALIDATOR"))},
        "capabilities": capabilities(ready), "suggestions": suggestions,
    }


def capabilities(ready: bool) -> dict:
    result = {name: {"status": "available" if ready or name not in NEEDS_BACKEND else "DEPENDENCY_MISSING"}
              for name in AVAILABLE}
    return result
