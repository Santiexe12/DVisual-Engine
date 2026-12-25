"""Validación de archivos ajenos y ocultación de rutas. No es un sandbox: no aísla del sistema operativo."""
from __future__ import annotations

import json
import re
import struct
import zipfile
from pathlib import Path, PurePosixPath

from .errors import CoreError

# Se pueden ajustar en la sección [limits] de la configuración.
LIMITS = {"max_zip_entries": 50_000, "max_zip_total_mb": 1500, "max_zip_entry_mb": 600, "max_image_side": 8192,
          "max_model_mb": 500}
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)


def check_zip(bundle: zipfile.ZipFile) -> None:
    """Valida TODAS las entradas antes de escribir ninguna."""
    items = bundle.infolist()
    if len(items) > LIMITS["max_zip_entries"] or sum(i.file_size for i in items) > LIMITS["max_zip_total_mb"] * 1e6:
        raise CoreError("ASSET_CORRUPT", "ZIP con demasiadas entradas o demasiado grande")
    seen: dict[str, bool] = {}
    for item in items:
        name = item.filename
        parts = PurePosixPath(name).parts
        kind = (item.external_attr >> 16) & 0o170000
        if not parts or name.startswith("/") or "\\" in name or ".." in parts or kind not in (0, 0o100000, 0o040000) \
                or any(":" in p or p.endswith((".", " ")) or _RESERVED.match(p) for p in parts):
            raise CoreError("ASSET_CORRUPT", f"Entrada no permitida en el ZIP: {name!r}")
        if item.file_size > LIMITS["max_zip_entry_mb"] * 1e6:
            raise CoreError("ASSET_CORRUPT", f"Entrada demasiado grande: {name!r}")
        key = "/".join(parts).casefold()  # en Windows dos nombres así serían el mismo archivo
        if key in seen and not (item.is_dir() and seen[key]):
            raise CoreError("ASSET_CORRUPT", f"Entradas que colisionan: {name!r}")
        seen[key] = item.is_dir()


def safe_unzip(archive: Path, destination: Path) -> None:
    try:
        bundle = zipfile.ZipFile(archive)
    except (OSError, zipfile.BadZipFile) as exc:
        raise CoreError("ASSET_CORRUPT", "No es un ZIP válido", detail=str(exc)) from exc
    with bundle:
        check_zip(bundle)
        try:
            bundle.extractall(destination)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:  # CRC, cifrado o compresión rara
            raise CoreError("ASSET_CORRUPT", "El ZIP está dañado o cifrado", detail=str(exc)) from exc


def gltf_json(path: Path) -> dict:
    """Parte JSON de un .gltf o .glb."""
    try:
        with open(path, "rb") as fh:
            if Path(path).suffix.lower() == ".glb":
                magic, _, _, length, kind = struct.unpack("<4sIII4s", fh.read(20))
                if magic != b"glTF" or kind != b"JSON" or length > 100_000_000:
                    raise ValueError("cabecera GLB no válida")
                data = json.loads(fh.read(length))
            else:
                data = json.loads(fh.read(100_000_000))
        if not isinstance(data, dict):
            raise ValueError("no es un objeto")
        return data
    except (OSError, ValueError, struct.error) as exc:
        raise CoreError("ASSET_CORRUPT", "El archivo glTF/GLB no es válido", detail=str(exc)) from exc


def gltf_uris(path: Path) -> tuple[list[str], list[str]]:
    """(buffers, imágenes) externos declarados. Rechaza enlaces remotos y esquemas que no sean data:."""
    data = gltf_json(path)
    found = []
    try:
        for section in ("buffers", "images"):
            uris = [e["uri"] for e in data.get(section, []) if "uri" in e]
            external = [u for u in uris if not u.startswith("data:")]
            if bad := next((u for u in external if _SCHEME.match(u) or u.startswith("//")), None):
                raise CoreError("ASSET_CORRUPT", f"Enlace remoto o esquema no permitido: {bad[:80]}")
            found.append(external)
    except (TypeError, AttributeError, KeyError) as exc:
        raise CoreError("ASSET_CORRUPT", "El glTF tiene una estructura no válida", detail=str(exc)) from exc
    return found[0], found[1]


def redact(text: str, *folders) -> str:
    """Sustituye rutas privadas (proyecto, datos del programa, carpeta personal y temporales) por etiquetas."""
    import tempfile
    from .paths import data_home
    known = [(Path(f), "<proyecto>") for f in folders if f]
    known += [(data_home(), "<datos>"), (Path(tempfile.gettempdir()), "<temp>"), (Path.home(), "<usuario>")]
    for folder, label in sorted(known, key=lambda k: -len(str(k[0]))):
        value = str(folder)
        if len(value) > 3:
            for form in (value, value.replace("\\", "/"), value.replace("\\", "\\\\")):
                text = text.replace(form, label)
    return text
