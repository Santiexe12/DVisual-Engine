"""Cola de un solo trabajo pesado, eventos JSONL, cancelación desde cualquier proceso y un único evento final."""
from __future__ import annotations

import errno
import json
import logging
import queue
import re
import threading
import uuid
from pathlib import Path

from . import SCHEMA_VERSION
from .errors import CoreError
from .paths import read_json, write_json

log = logging.getLogger("character_core")
TERMINAL = {"succeeded", "failed", "cancelled"}
JOB_ID = re.compile(r"^j-[0-9a-f]{12}$")


class Job:
    def __init__(self, project_dir: Path, kind: str, revision: int, publish):
        self.id = f"j-{uuid.uuid4().hex[:12]}"
        self.project_dir, self.kind, self.revision = Path(project_dir), kind, revision
        self.state, self.progress, self.error, self.result = "queued", None, None, {}
        self.cancel_event, self.done = threading.Event(), threading.Event()
        self._publish, self._lock = publish, threading.RLock()

    @property
    def control_file(self) -> Path:
        return self.project_dir / "reports" / "jobs" / f"{self.id}.cancel"

    def cancelled(self) -> bool:
        if self.control_file.exists():
            self.cancel_event.set()
        return self.cancel_event.is_set()

    def status(self) -> dict:
        with self._lock:
            return {"job_id": self.id, "kind": self.kind, "state": self.state, "progress": self.progress,
                    "revision": self.revision, "error": self.error, "result": self.result}

    def emit(self, event: str, key: str, message: str, **extra) -> None:
        with self._lock:
            record = {"schema_version": SCHEMA_VERSION, "job_id": self.id, "event": event, "stage": self.kind,
                      "progress": self.progress, "message_key": key, "message": message,
                      "revision": self.revision, **extra}
            try:
                write_json(self.project_dir / "reports" / "jobs" / f"{self.id}.json", self.status())
                with open(self.project_dir / "reports" / "events.jsonl", "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            except OSError:
                log.exception("No se pudo registrar el evento")
            self._publish(record)

    def step(self, item: dict) -> None:
        with self._lock:
            # el 100 % solo se anuncia cuando los archivos están confirmados
            self.progress = min(float(item["progress"]), 0.95)
            self.emit("progress", item["message_key"], item["message"])


class JobQueue:
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self.subscribers: list = []
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None

    def publish(self, record: dict) -> None:
        for callback in list(self.subscribers):
            try:
                callback(record)
            except Exception:
                log.exception("Un suscriptor falló")

    def submit(self, project_dir: Path, kind: str, revision: int, target) -> str:
        job = Job(project_dir, kind, revision, self.publish)
        self.jobs[job.id] = job
        job.emit("queued", "job.queued", "En cola")
        self._queue.put((job, target))
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, daemon=True, name="character-core-jobs")
            self._thread.start()
        return job.id

    def _work(self) -> None:
        while True:
            job, target = self._queue.get()
            self._run(job, target)

    def _run(self, job: Job, target) -> None:
        try:
            if job.cancelled():
                raise CoreError("CANCELLED", "Cancelado antes de empezar")
            job.state = "running"
            job.emit("running", "job.running", "En curso")
            artifacts = target(job)
            job.state, job.progress = "succeeded", 1.0
            job.emit("completed", "job.completed", "Terminado", artifacts=artifacts)
        except CoreError as exc:
            job.error = exc.to_dict()
            job.state = "cancelled" if exc.code == "CANCELLED" else "failed"
            job.emit(job.state, f"job.{job.state}", exc.message, error=job.error)
        except OSError as exc:
            code, text = ("DISK_FULL", "No queda espacio en disco") if exc.errno == errno.ENOSPC else \
                ("FILE_ACCESS", "Un archivo está bloqueado, no existe o no hay permiso")
            job.state = "failed"
            job.error = CoreError(code, text, "Cierre otros programas y revise el disco",
                                  f"{type(exc).__name__}: {exc}").to_dict()
            job.emit("failed", "job.failed", text, error=job.error)
        except Exception as exc:  # límite del trabajo: siempre hay evento final
            log.exception("Error inesperado")
            job.state = "failed"
            job.error = CoreError("INTERNAL_ERROR", f"{type(exc).__name__}: {exc}").to_dict()
            job.emit("failed", "job.failed", job.error["message"], error=job.error)
        finally:
            job.control_file.unlink(missing_ok=True)
            job.done.set()


def stored_status(project_dir: Path, job_id: str) -> dict:
    if not JOB_ID.match(job_id) or not (path := Path(project_dir) / "reports" / "jobs" / f"{job_id}.json").is_file():
        raise CoreError("JOB_NOT_FOUND", "Trabajo desconocido")
    return read_json(path)
