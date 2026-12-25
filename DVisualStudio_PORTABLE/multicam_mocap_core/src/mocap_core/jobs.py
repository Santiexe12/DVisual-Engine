"""Trabajos cancelables con un único evento terminal y estado persistido por sesión."""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import SCHEMA_VERSION
from .errors import TERMINAL_STATES, MocapError
from .events import EventBus, to_line
from .paths import read_json, write_json

log = logging.getLogger("mocap_core")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Job:
    def __init__(self, manager: "JobManager", session_dir: Path, session_id: str, stage: str):
        self.id = str(uuid.uuid4())
        self.manager, self.session_dir = manager, Path(session_dir)
        self.session_id, self.stage = session_id, stage
        self.stop_event, self.cancel_event, self.done = threading.Event(), threading.Event(), threading.Event()
        self.started = time.monotonic()
        self.state, self.progress, self.error, self.result = "queued", None, None, {}
        self.warnings: list[str] = []
        self._lock = threading.RLock()

    def status(self) -> dict:
        with self._lock:
            return {"job_id": self.id, "session_id": self.session_id, "stage": self.stage,
                    "state": self.state, "progress": self.progress, "error": self.error,
                    "warnings": list(self.warnings), "result": self.result, "pid": os.getpid(),
                    "updated_utc": utc_now()}

    def emit(self, event: str, code: str, message: str, *, level: str = "info",
             details: dict | None = None, progress: dict | None = None) -> None:
        with self._lock:
            if progress is not None:
                self.progress = progress
            record = {"schema_version": SCHEMA_VERSION, "event": event, "job_id": self.id,
                      "session_id": self.session_id, "stage": self.stage, "state": self.state,
                      "progress": self.progress, "message_code": code, "message": message,
                      "level": level, "elapsed_s": round(time.monotonic() - self.started, 3),
                      "eta_s": None, "details": details or {}}
            if self.error and event == "job.terminal":
                record["error"] = self.error
            try:
                with open(self.session_dir / "logs" / "jobs.jsonl", "a", encoding="utf-8") as fh:
                    fh.write(to_line(record) + "\n")
                write_json(self.session_dir / "logs" / "jobs" / f"{self.id}.json", self.status())
            except OSError:  # disco lleno: el evento debe llegar al consumidor igualmente
                log.exception("No se pudo persistir el evento")
            self.manager.bus.publish(record)

    def warn(self, code: str, message: str, **details) -> None:
        self.warnings.append(f"{code}: {message}")
        self.emit("job.warning", code, message, level="warning", details=details)

    def finish(self, state: str, code: str, message: str) -> None:
        with self._lock:
            if self.state in TERMINAL_STATES:
                return
            self.state = state
            level = {"succeeded": "info", "failed": "error"}.get(state, "warning")
            self.emit("job.terminal", code, message, level=level, details=self.result)


class JobManager:
    """El target recibe el Job, rellena job.result y devuelve el estado terminal."""

    def __init__(self, bus: EventBus):
        self.bus = bus
        self.jobs: dict[str, Job] = {}

    def submit(self, session_dir: Path, session_id: str, stage: str, target) -> Job:
        job = Job(self, session_dir, session_id, stage)
        (job.session_dir / "logs" / "jobs").mkdir(parents=True, exist_ok=True)
        self.jobs[job.id] = job
        job.emit("job.queued", "JOB_QUEUED", "Trabajo en cola")
        threading.Thread(target=self._run, args=(job, target), name=f"job-{stage}", daemon=True).start()
        return job

    def _run(self, job: Job, target) -> None:
        watcher = threading.Thread(target=self._watch_control, args=(job,), daemon=True)
        try:
            job.state = "running"
            job.emit("job.started", "JOB_STARTED", "Trabajo iniciado")
            watcher.start()
            state = target(job)
            job.finish(state, f"JOB_{state.upper()}", f"Trabajo terminado: {state}")
        except MocapError as exc:
            job.error = exc.to_dict()
            state = {"CANCELLED": "canceled", "BLENDER_MISSING": "blocked"}.get(exc.code, "failed")
            job.finish(state, exc.code, exc.message)
        except Exception as exc:  # límite del trabajo: siempre hay evento terminal
            log.exception("Error inesperado")
            job.error = MocapError("INTERNAL_ERROR", f"{type(exc).__name__}: {exc}", stage=job.stage).to_dict()
            job.finish("failed", "INTERNAL_ERROR", job.error["message"])
        finally:
            job.done.set()

    @staticmethod
    def _watch_control(job: Job) -> None:
        """Permite detener/cancelar desde otro proceso (CLI o interfaz)."""
        path = job.session_dir / "logs" / "control" / f"{job.id}.json"
        while not job.done.wait(0.2):
            if not path.exists():
                continue
            try:
                action = read_json(path).get("action")
            except (MocapError, OSError):
                continue
            path.unlink(missing_ok=True)
            if action == "cancel":
                job.cancel_event.set()
                job.stop_event.set()
            elif action == "stop":
                job.stop_event.set()

    def get(self, job_id: str) -> Job:
        if job_id not in self.jobs:
            raise MocapError("JOB_NOT_FOUND", "Trabajo desconocido en este proceso", context={"job_id": job_id})
        return self.jobs[job_id]
