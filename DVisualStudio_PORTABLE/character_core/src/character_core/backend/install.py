"""Instalación explícita de MPFB2 fijado, en el perfil aislado. Nunca se descarga sin pedirlo."""
from __future__ import annotations

import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from ..errors import CoreError
from ..paths import tree_hash
from ..safety import check_zip
from .discovery import LOCK, check_mpfb, mpfb_dir


def _extract(archive: Path, destination: Path) -> Path:
    """Extrae solo src/mpfb, rechazando rutas peligrosas, enlaces y tamaños excesivos."""
    try:
        bundle = zipfile.ZipFile(archive)
    except (OSError, zipfile.BadZipFile) as exc:
        raise CoreError("ASSET_CORRUPT", "El archivo no es un ZIP válido", detail=str(exc)) from exc
    with bundle:
        items = bundle.infolist()
        check_zip(bundle)
        for item in items:
            parts = PurePosixPath(item.filename).parts
            if "src" not in parts[:2] or item.is_dir():
                continue
            relative = parts[parts.index("src"):]
            if relative[:2] != ("src", "mpfb"):
                continue
            target = destination.joinpath(*relative[2:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(item) as source, open(target, "wb") as out:
                shutil.copyfileobj(source, out)
    return destination


def install(source: str | Path | None = None, force: bool = False) -> dict:
    """source: ZIP de la etiqueta o carpeta src/mpfb; vacío descarga el archivo oficial de GitHub."""
    pinned = LOCK["mpfb"]
    if not force and check_mpfb(full=True)["status"] == "ok":
        return {"installed": False, "reason": "ya instalado y verificado", **check_mpfb()}
    target = mpfb_dir()
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < 3 * pinned["tree_bytes"]:
        raise CoreError("DISK_FULL", "No hay espacio para instalar MPFB2")
    with tempfile.TemporaryDirectory(dir=target.parent.parent, prefix=".install-") as tmp:
        staging = Path(tmp) / "mpfb"
        if source and Path(source).is_dir():
            shutil.copytree(source, staging, symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            archive = Path(source) if source else Path(tmp) / "mpfb.zip"
            if not source:
                try:
                    with urllib.request.urlopen(pinned["archive_url"], timeout=60) as reply, open(archive, "wb") as fh:
                        shutil.copyfileobj(reply, fh)
                except OSError as exc:
                    raise CoreError("DOWNLOAD_FAILED", "No se pudo descargar MPFB2",
                                    f"Descargue {pinned['archive_url']} y use setup --from", str(exc)) from exc
            _extract(archive, staging)
        digest, count = tree_hash(staging)
        if digest != pinned["tree_sha256"]:
            raise CoreError("ASSET_CORRUPT", f"MPFB2 no coincide con la versión fijada ({count} archivos)",
                            f"Use la etiqueta {pinned['tag']} sin modificar")
        if target.exists():
            shutil.rmtree(target)  # carpeta propia del perfil aislado
        staging.rename(target)
    return {"installed": True, **check_mpfb(full=True)}
