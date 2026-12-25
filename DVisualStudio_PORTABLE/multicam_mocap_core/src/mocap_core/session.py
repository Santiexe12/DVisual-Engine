"""Autoridad del estado de una sesión: session.json y manifests/stages.json."""
from __future__ import annotations

import uuid
from pathlib import Path

from . import SCHEMA_VERSION, __version__
from .errors import MocapError
from .jobs import utc_now
from .paths import read_json, safe_join, sha256_file, write_json
from .schema import validate

# al invalidar una etapa caen las que dependen de ella
DEPENDENTS = {"capture": ("sync", "tracking"), "sync": ("calibration", "reconstruction"), "tracking": ("reconstruction",),
              "calibration": (), "reconstruction": ("instrument", "export:*"), "instrument": ("export:*",),
              "retarget": ("export:*",)}
SUBDIRS = ("capture", "sync", "logs/jobs", "logs/control", "manifests")


class Session:
    def __init__(self, directory: Path):
        self.dir = Path(directory).resolve()

    @classmethod
    def create(cls, output_root: Path, config: dict, kind: str) -> "Session":
        session_id = str(uuid.uuid4())
        self = cls(Path(output_root) / session_id)
        try:
            for sub in SUBDIRS:
                (self.dir / sub).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise MocapError("OUTPUT_NOT_WRITABLE", f"No se pudo crear la sesión: {exc}") from exc
        write_json(self.dir / "config_resolved.json", config)
        write_json(self.dir / "manifests" / "stages.json", {"schema_version": SCHEMA_VERSION, "stages": {}})
        self.save({"schema_version": SCHEMA_VERSION, "session_id": session_id, "core_version": __version__,
                   "kind": kind, "state": "created", "created_utc": utc_now(), "cameras": []})
        return self

    @property
    def data(self) -> dict:
        data = read_json(self.dir / "session.json")
        validate(data, "session")
        return data

    @property
    def id(self) -> str:
        return self.data["session_id"]

    @property
    def config(self) -> dict:
        return read_json(self.dir / "config_resolved.json")

    def save(self, data: dict) -> None:
        validate(data, "session")
        write_json(self.dir / "session.json", data)

    def update(self, **fields) -> None:
        self.save({**self.data, **fields})

    def path(self, relative: str) -> Path:
        return safe_join(self.dir, relative)

    # --- manifiesto de etapas -------------------------------------------------
    @property
    def stages(self) -> dict:
        return read_json(self.dir / "manifests" / "stages.json")["stages"]

    def _write_stages(self, stages: dict) -> None:
        write_json(self.dir / "manifests" / "stages.json", {"schema_version": SCHEMA_VERSION, "stages": stages})

    def publish_stage(self, name: str, state: str, outputs: list[str], **info) -> None:
        """Solo se llama con artefactos ya cerrados y validados."""
        stages = self.stages
        files = [{"path": rel, "bytes": self.path(rel).stat().st_size, "sha256": sha256_file(self.path(rel))}
                 for rel in outputs]
        stages[name] = {"state": state, "outputs": files, "completed_utc": utc_now(),
                        "core_version": __version__, **info}
        self._write_stages(stages)

    def invalidate(self, *names: str) -> None:
        stages, pending = self.stages, list(names)
        while pending:
            name = pending.pop()
            if name == "export:*":
                pending += [k for k in stages if k.startswith("export:")]
                continue
            stages.pop(name, None)
            pending += DEPENDENTS.get(name, ())
        self._write_stages(stages)

    def outputs_valid(self, name: str) -> bool:
        entry = self.stages.get(name)
        if not entry:
            return False
        for item in entry["outputs"]:
            path = self.path(item["path"])
            if not path.is_file() or path.stat().st_size != item["bytes"] or sha256_file(path) != item["sha256"]:
                return False
        return True

    def info(self) -> dict:
        return {**self.data, "path": str(self.dir), "stages": self.stages}
