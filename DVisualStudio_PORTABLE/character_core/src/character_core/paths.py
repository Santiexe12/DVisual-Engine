"""Escritura atómica, hashes, bloqueo por proyecto y carpeta de datos del programa."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
from pathlib import Path

from .errors import CoreError


def data_home() -> Path:
    if value := os.environ.get("CHARACTER_CORE_HOME"):
        return Path(value).resolve()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "character_core"
    return Path.home() / ".character_core"


def write_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2, allow_nan=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)


def read_json(path: Path, code: str = "PROJECT_CORRUPT"):
    try:
        return json.loads(Path(path).read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise CoreError(code, f"No se puede leer {Path(path).name}", detail=str(exc)) from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_hash(root: Path) -> tuple[str, int]:
    """Huella de una carpeta por ruta relativa y contenido; ignora bytecode."""
    root = Path(root)
    names = sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    digest = hashlib.sha256()
    for name in names:
        digest.update(name.encode() + b"\0" + bytes.fromhex(sha256_file(root / name)))
    return digest.hexdigest(), len(names)


@contextlib.contextmanager
def project_lock(directory: Path):
    """Bloqueo exclusivo del sistema operativo; se libera solo si el proceso muere."""
    fh = open(Path(directory) / ".lock", "a+b")
    try:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise CoreError("PROJECT_BUSY", "Otro trabajo está modificando el proyecto",
                            "Espere a que termine o cancélelo") from exc
        yield
    finally:
        fh.close()
