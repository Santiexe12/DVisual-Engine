"""Proyecto en disco: project.json es la única fuente de verdad; las revisiones confirmadas no se modifican."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

from . import PROJECT_SCHEMA_VERSION
from .backend.discovery import LOCK
from .errors import CoreError
from .generation.controls import defaults
from .paths import read_json, sha256_file, write_json

SUBDIRS = ("source", "overrides", "assets", "revisions", "cache", "exports", "reports/jobs")
_SCHEMA = read_json(Path(__file__).parent / "schemas" / "project.schema.json")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def migrate_1_0(data: dict) -> dict:
    """Proyectos de la tanda A: se completan en memoria y se guardan como 1.1 en la siguiente revisión."""
    return {**data, "schema_version": "1.1", "height_target_m": None,
            "expression": {"id": "neutral", "intensity": 1.0}, "pose": "rest",
            "controls": {**defaults(), **data.get("controls", {})}}


def migrate_1_1(data: dict) -> dict:
    """Tanda C: regiones, umbrales y materiales por pieza."""
    return {**data, "schema_version": "1.2", "part_regions": [], "classification": {}, "part_overrides": {},
            "material_assignments": {}}


class Project:
    def __init__(self, directory: Path):
        self.dir = Path(directory).resolve()

    @classmethod
    def create(cls, directory: Path, seed: int, preset: str | None) -> "Project":
        directory = Path(directory)
        if directory.exists() and any(directory.iterdir()):
            raise CoreError("PROJECT_EXISTS", "La carpeta no está vacía; no se sobrescribe", "Elija otra ruta")
        self = cls(directory)
        try:
            for sub in SUBDIRS:
                (self.dir / sub).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise CoreError("INVALID_INPUT", "No se puede escribir en esa ruta", detail=str(exc)) from exc
        self.save({"schema_version": PROJECT_SCHEMA_VERSION, "project_id": f"char-{uuid.uuid4().hex[:12]}", "revision": 0,
                   "backend": {"id": "mpfb_blender", "version": LOCK["mpfb"]["version"],
                               "commit": LOCK["mpfb"]["commit"]},
                   "source": {"kind": "parametric_human", "base_mesh_id": LOCK["mpfb"]["base_obj_sha256"]},
                   "controls": defaults(), "preset": preset, "seed": seed, "rig_profile": "game_engine",
                   "height_target_m": None, "expression": {"id": "neutral", "intensity": 1.0}, "pose": "rest",
                   "asset_instances": [], "part_overrides": {}, "part_regions": [],
                   "classification": {}, "material_assignments": {}, "units": "m",
                   "canonical_axes": "right_handed_z_up", "active_snapshot": None, "history": [],
                   "created_utc": utc_now()})
        return self

    @classmethod
    def open(cls, directory: Path) -> "Project":
        self = cls(directory)
        if not (self.dir / "project.json").is_file():
            raise CoreError("PROJECT_NOT_FOUND", "No hay un proyecto en esa ruta")
        self.data  # valida
        return self

    @property
    def data(self) -> dict:
        data = read_json(self.dir / "project.json")
        if isinstance(data, dict) and data.get("schema_version") == "1.0":
            data = migrate_1_0(data)
        if isinstance(data, dict) and data.get("schema_version") == "1.1":
            data = migrate_1_1(data)
        try:
            jsonschema.validate(data, _SCHEMA)
        except jsonschema.ValidationError as exc:
            raise CoreError("PROJECT_CORRUPT", f"project.json inválido: {exc.message}") from exc
        from .generation.controls import FACE_MAP_V1
        for key in FACE_MAP_V1:data["controls"].setdefault(key,0.0)
        return data

    def save(self, data: dict) -> None:
        jsonschema.validate(data, _SCHEMA)
        current = self.dir / "project.json"
        if current.is_file():  # respaldo antes de cambiar de formato
            old = read_json(current).get("schema_version")
            if old != data["schema_version"]:
                backup = self.dir / f"project.json.bak-{re.sub(r'[^0-9.]', '', str(old))}"
                if not backup.exists():
                    backup.write_bytes(current.read_bytes())
        write_json(self.dir / "project.json", data)

    def revision_files(self, revision: int) -> dict[str, Path]:
        """Rutas de una revisión confirmada, tras comprobar sus hashes."""
        entry = next((h for h in self.data["history"] if h["revision"] == revision), None)
        if entry is None:
            raise CoreError("NOTHING_GENERATED", "El proyecto todavía no tiene un personaje", "Use create_human")
        folder = self.dir / "revisions" / str(int(revision))
        for name, digest in entry["files"].items():
            path = folder / Path(name).name
            if not path.is_file() or sha256_file(path) != digest:
                raise CoreError("PROJECT_CORRUPT", f"La revisión {revision} fue modificada o está incompleta: {name}")
        return {name: folder / Path(name).name for name in entry["files"]}

    def state(self) -> dict:
        return read_json(self.revision_files(self.data["revision"])["state.json"])
