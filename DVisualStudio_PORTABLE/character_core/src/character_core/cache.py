"""Caché regenerable del proyecto: claves por contenido, tamaño máximo y limpieza. Nunca toca revisiones."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

GROUPS = ("stage", "preview", "optimized")


def stage_key(effective: dict, blender: str, version: str) -> str:
    """Solo lo que cambia cuerpo, esqueleto y ajuste de prendas; materiales, expresión y pose quedan fuera."""
    content = {k: effective[k] for k in ("macro", "targets", "height_target_m", "rig_profile", "semantic", "assets")}
    return hashlib.sha256(json.dumps([content, blender, version], sort_keys=True).encode()).hexdigest()[:20]


def _size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else path.stat().st_size


def entries(project_dir: Path) -> list[tuple[float, int, Path]]:
    found = []
    for group in GROUPS:
        base = Path(project_dir) / "cache" / group
        for item in base.iterdir() if base.is_dir() else []:
            found.append((item.stat().st_mtime, _size(item), item))
    return sorted(found)


def prune(project_dir: Path, max_mb: float, keep: Path | None = None) -> dict:
    """Borra lo más antiguo hasta caber en max_mb. max_mb=0 vacía la caché."""
    found = entries(project_dir)
    total, removed = sum(size for _, size, _ in found), 0
    for _, size, item in found:
        if total <= max_mb * 1e6:
            break
        if keep and item == keep:
            continue
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        else:
            item.unlink(missing_ok=True)
        total, removed = total - size, removed + 1
    return {"removed": removed, "size_mb": round(total / 1e6, 1)}
