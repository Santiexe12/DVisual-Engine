"""Copia aislada de un personaje externo y de los archivos que declara, sin salir de su carpeta."""
from __future__ import annotations

import shutil
from pathlib import Path
from urllib.parse import unquote

from .errors import CoreError
from .generation.wardrobe import check_image, lines, reference
from .safety import LIMITS, gltf_uris

FORMATS = (".glb", ".gltf", ".fbx", ".obj")


def _declared(path: Path) -> tuple[list[str], list[str]]:
    """Archivos que el modelo necesita y archivos opcionales (texturas), como rutas relativas."""
    if path.suffix.lower() in (".gltf", ".glb"):
        buffers, images = gltf_uris(path)
        return [unquote(u) for u in buffers], [unquote(u) for u in images]
    if path.suffix.lower() == ".obj":
        optional = []
        with open(path, encoding="utf-8", errors="replace") as fh:
            libraries = [line.split(None, 1)[1].strip() for line in fh if line.startswith("mtllib ")]
        for name in libraries:
            optional.append(name)
            material = reference(path.parent, name, path.parent)
            if material.is_file():
                for line in lines(material):
                    words = line.split()
                    if words and words[0].lower().startswith(("map_", "bump", "norm", "disp")):
                        optional.append(words[-1])
        return [], optional
    return [], []


def copy_model(path: Path, destination: Path) -> dict:
    """Devuelve {file, files, missing}. Los originales no se tocan."""
    path = Path(path).resolve()
    if not path.is_file() or path.suffix.lower() not in FORMATS:
        raise CoreError("INVALID_INPUT", f"Indique un archivo {', '.join(FORMATS)} que exista")
    if path.suffix.lower() == ".glb" and path.open("rb").read(4) != b"glTF":
        raise CoreError("ASSET_CORRUPT", "No es un GLB")
    needed, optional = _declared(path)
    chosen, missing = {path.name: path}, []
    for name in [*needed, *dict.fromkeys(optional)]:
        source = reference(path.parent, name, path.parent)
        if source.is_file():
            chosen[source.relative_to(path.parent).as_posix()] = source
        elif name in needed:
            raise CoreError("ASSET_CORRUPT", f"Falta un archivo del modelo: {name}")
        else:
            missing.append(name)
    if sum(f.stat().st_size for f in chosen.values()) > LIMITS["max_model_mb"] * 1e6:
        raise CoreError("ASSET_CORRUPT", f"Modelo demasiado grande (máximo {LIMITS['max_model_mb']} MB)")
    for source in chosen.values():
        if source.suffix.lower() in (".png", ".jpg", ".jpeg"):
            check_image(source)
    for relative, source in chosen.items():
        target = Path(destination) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return {"file": path.name, "files": sorted(chosen), "missing": missing}
