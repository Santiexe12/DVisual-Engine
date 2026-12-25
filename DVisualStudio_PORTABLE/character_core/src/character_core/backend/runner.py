"""Ejecuta el worker en su propio proceso, con progreso, límite de tiempo y cancelación del árbol completo."""
from __future__ import annotations

import collections
import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from ..errors import CoreError
from ..paths import read_json, write_json
from ..safety import redact
from .discovery import command, environment

MARK = "@@CC@@ "


def kill_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(30)


def run_worker(runtime: dict, request: dict, workdir: Path, timeout_s: float, cancelled=lambda: False,
               on_progress=lambda item: None, log: Path | None = None) -> dict:
    workdir = Path(workdir).resolve()
    request = {**request, "result": str(workdir / "result.json"), "threads": runtime.get("threads", 0)}
    write_json(workdir / "request.json", request)
    tail: collections.deque = collections.deque(maxlen=200)
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    try:
        process = subprocess.Popen(command(runtime, workdir / "request.json"), stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, errors="replace",
                                   env=environment(), cwd=workdir, **options)
    except OSError as exc:
        raise CoreError("DEPENDENCY_MISSING", "No se pudo iniciar Blender", "Revise doctor", str(exc)) from exc

    def read() -> None:
        for line in process.stdout:
            if line.startswith(MARK):
                try:
                    on_progress(json.loads(line[len(MARK):]))
                except ValueError:
                    pass
            else:
                tail.append(line)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout_s
    try:
        while process.poll() is None:
            if cancelled():
                raise CoreError("CANCELLED", "Trabajo cancelado")
            if time.monotonic() > deadline:
                raise CoreError("BACKEND_TIMEOUT", f"Blender superó {timeout_s:g} s", "Aumente backend.timeout_s",
                                "".join(tail))
            time.sleep(0.05)
    finally:
        if process.poll() is None:
            kill_tree(process)
        reader.join(5)
        if log:
            project = Path(log).parents[2]
            Path(log).write_text(redact("".join(tail), project), "utf-8")
    result_path = Path(request["result"])
    if not result_path.is_file():
        raise CoreError("GENERATION_FAILED", f"Blender terminó sin resultado (código {process.returncode})",
                        "Revise el registro del trabajo", "".join(tail))
    result = read_json(result_path)
    if not result.get("ok") or process.returncode != 0:
        error = result.get("error") or {"code": "GENERATION_FAILED", "message": f"Código {process.returncode}"}
        raise CoreError(error["code"], error["message"], "Revise el registro del trabajo", error.get("detail", ""))
    return result["data"]
