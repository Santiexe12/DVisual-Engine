"""Localiza Blender (o un intérprete con `bpy`) y comprueba la instalación aislada de MPFB2."""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
from pathlib import Path

from ..paths import data_home, read_json, tree_hash

LOCK = read_json(Path(__file__).parents[1] / "upstream.lock.json")["backend"]
WORKER = Path(__file__).parents[1] / "workers" / "blender_entry.py"
COMMON = (r"C:\Program Files\Blender Foundation\Blender *\blender.exe", "/usr/bin/blender", "/snap/bin/blender",
          "/opt/blender*/blender", "/Applications/Blender.app/Contents/MacOS/Blender")


def version_tuple(text: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", text)[:3])


def profile_dir() -> Path:
    return data_home() / "blender_profile"


def mpfb_dir() -> Path:
    return profile_dir() / "extensions" / "user_default" / "mpfb"


def environment() -> dict:
    """Perfil de Blender propio del programa: no toca la configuración ni los complementos del usuario."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env["BLENDER_USER_RESOURCES"] = str(profile_dir())
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def command(runtime: dict, request: Path) -> list[str]:
    if runtime["kind"] == "bpy":
        return [runtime["path"], "-I", "-B", "-u", str(WORKER), "--", str(request)]
    threads = ["--threads", str(runtime["threads"])] if runtime.get("threads") else []
    return [runtime["path"], "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", *threads,
            "--python", str(WORKER), "--", str(request)]


def _version_of(kind: str, path: str) -> str:
    argv = [path, "-I", "-c", "import bpy; print('Blender', bpy.app.version_string, flush=True); "
            "import os; os._exit(0)"] if kind == "bpy" else [path, "--version"]
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=60, env=environment(),
                             stdin=subprocess.DEVNULL, errors="replace", creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    found = re.search(r"Blender (\d+\.\d+\.\d+)", out)
    return found[1] if found else ""


def candidates(config: dict) -> list[tuple[str, str, str]]:
    """(origen, tipo, ruta) por orden de preferencia; una elección explícita excluye el resto."""
    backend = config["backend"]
    for source, kind, value in (("config", "blender", backend["blender_executable"]),
                                ("config", "bpy", backend["bpy_python"]),
                                ("env", "blender", os.environ.get("CHARACTER_CORE_BLENDER", "")),
                                ("env", "bpy", os.environ.get("CHARACTER_CORE_BPY_PYTHON", ""))):
        if value:
            return [(source, kind, value)]
    paths = [("path", shutil.which("blender"))] + [("common", p) for pattern in COMMON for p in glob.glob(pattern)]
    seen, found = set(), []
    for source, path in paths:
        if path and Path(path).is_file() and os.path.realpath(path) not in seen:
            seen.add(os.path.realpath(path))
            found.append((source, "blender", path))
    return found


def find_runtime(config: dict) -> dict:
    """{status: ok|not_installed|incompatible|installed_but_failed, kind, path, version, found}"""
    found = [{"source": s, "kind": k, "path": p, "version": _version_of(k, p)} for s, k, p in candidates(config)]
    if not found:
        return {"status": "not_installed", "found": []}
    minimum = version_tuple(LOCK["blender"]["minimum"])
    usable = [f for f in found if f["version"] and version_tuple(f["version"]) >= minimum]
    if not usable:
        status = "incompatible" if any(f["version"] for f in found) else "installed_but_failed"
        if len(found) == 1 and not Path(found[0]["path"]).exists():
            status = "not_installed"
        return {"status": status, "found": found}
    # versión probada primero; si no, la más reciente
    tested = LOCK["blender"]["tested"]
    best = max(usable, key=lambda f: (f["version"] in tested, version_tuple(f["version"])))
    return {"status": "ok", **best, "found": found}


def check_mpfb(full: bool = False) -> dict:
    target = mpfb_dir()
    base = target / "data" / "3dobjs" / "base.obj"
    if not base.is_file():
        return {"status": "not_installed", "path": str(target)}
    if full:
        digest, count = tree_hash(target)
        if digest != LOCK["mpfb"]["tree_sha256"]:
            return {"status": "incompatible", "path": str(target), "files": count,
                    "reason": "el contenido no coincide con la versión fijada"}
    return {"status": "ok", "path": str(target), "version": LOCK["mpfb"]["version"], "verified": full}
