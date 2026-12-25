"""Rutas de sesión, escritura atómica, hashes y bloqueo de sesión."""
from __future__ import annotations

import hashlib
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from .errors import MocapError


def replace(src: Path, dst: Path) -> None:
    """os.replace con reintentos: en Windows falla mientras un lector tiene abierto el destino."""
    for attempt in range(20):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)


@contextmanager
def atomic_open(path: Path, mode: str = "w"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    kwargs = {} if "b" in mode else {"encoding": "utf-8", "newline": ""}
    try:
        with open(tmp, mode, **kwargs) as fh:
            yield fh
            fh.flush()
            os.fsync(fh.fileno())
        replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_json(path: Path, data: object) -> None:
    with atomic_open(path) as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False, allow_nan=False)


def read_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise MocapError("FILE_MISSING", f"No existe {Path(path).name}", context={"path": str(path)}) from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise MocapError("FILE_CORRUPT", f"JSON ilegible: {Path(path).name}", context={"path": str(path)}) from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def sha256_json(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def safe_join(root: Path, relative: str) -> Path:
    """Resuelve una ruta del manifiesto sin permitir que salga de la sesión."""
    target = (Path(root) / relative).resolve()
    if Path(relative).is_absolute() or not target.is_relative_to(Path(root).resolve()):
        raise MocapError("UNSAFE_PATH", "Ruta fuera de la sesión", context={"path": relative})
    return target


@contextmanager
def session_lock(session_dir: Path):
    """Bloqueo exclusivo del sistema operativo: se libera solo si el proceso muere."""
    lock_path = Path(session_dir) / "logs" / "session.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+b")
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
            raise MocapError("SESSION_BUSY", "Otro trabajo está escribiendo en la sesión", recoverable=True) from exc
        yield
    finally:
        fh.close()
