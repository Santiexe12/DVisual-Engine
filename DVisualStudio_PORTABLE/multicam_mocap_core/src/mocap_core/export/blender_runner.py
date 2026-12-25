"""Ejecuta Blender como proceso separado, cancelable y sin heredar el entorno Python del núcleo."""
from __future__ import annotations

import functools
import glob
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from ..errors import MocapError
from ..paths import read_json, write_json

SCRIPTS = Path(__file__).resolve().parents[1] / "blender"
MINIMUM = (4, 2)


def _err(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="export", recoverable=True, context=context)


def find(configured: str = "") -> str | None:
    """Orden: configuración, MOCAP_BLENDER, PATH y carpetas habituales de Windows."""
    for candidate in (configured, os.environ.get("MOCAP_BLENDER", "")):
        if candidate:
            return candidate if Path(candidate).is_file() else None
    if found := shutil.which("blender"):
        return found
    roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramW6432", "LOCALAPPDATA")]
    options = [p for r in roots if r for p in glob.glob(os.path.join(glob.escape(r), "Blender Foundation", "Blender *", "blender.exe"))]
    return max(options, key=lambda p: [int(n) for n in re.findall(r"\d+", Path(p).parent.name)], default=None)


@functools.lru_cache
def version(executable: str) -> str | None:
    try:
        text = subprocess.run([executable, "--version"], capture_output=True, text=True, errors="replace", timeout=60,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = re.search(r"Blender (\d+\.\d+(?:\.\d+)?)", text)
    return match.group(1) if match else None


def require(configured: str = "") -> tuple[str, str]:
    executable = find(configured)
    if not executable:
        raise _err("BLENDER_MISSING", "No se encuentra Blender: instálelo o indique export.blender_executable o MOCAP_BLENDER",
                   configured=configured)
    found = version(executable)
    if not found:
        raise _err("BLENDER_MISSING", "El ejecutable indicado no responde como Blender", path=executable)
    if tuple(int(v) for v in found.split(".")[:2]) < MINIMUM:
        raise _err("BLENDER_UNSUPPORTED", f"Blender {found}: se requiere 4.2 o posterior")
    return executable, found


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
    try:
        process.wait(5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run(script: str, job_data: dict, executable: str, log_path: Path, cancelled=lambda: False, timeout_s: float = 600) -> dict:
    environment = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "BLENDER_USER"))}
    with tempfile.TemporaryDirectory(prefix="mocap_blender_") as folder:
        request, result = Path(folder) / "job.json", Path(folder) / "result.json"
        write_json(request, {**job_data, "result": str(result)})
        command = [executable, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "9",
                   "--python", str(SCRIPTS / script), "--", str(request)]
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "ab") as log:
            log.write(f"\n=== {script}\n".encode())
            log.flush()
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                       env=environment, **options)
            deadline = time.monotonic() + timeout_s
            try:
                while process.poll() is None:
                    if cancelled():
                        raise _err("CANCELLED", "Exportación cancelada")
                    if time.monotonic() > deadline:
                        raise _err("EXPORT_FAILED", f"Blender superó {timeout_s:.0f} s")
                    time.sleep(0.1)
            finally:
                _stop(process)
        if not result.is_file():
            raise _err("EXPORT_FAILED", f"Blender terminó (código {process.returncode}) sin resultado", log=log_path.name)
        reply = read_json(result)
    if not reply["ok"]:
        raise _err(reply["code"], reply["error"], log=log_path.name)
    return reply
