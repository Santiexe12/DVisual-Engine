"""Mantenimiento: caché, copia portable del proyecto, diagnóstico sin datos privados y traducciones."""
from __future__ import annotations

import json
import shutil
import uuid
import zipfile
from pathlib import Path

from . import cache, i18n
from .errors import CoreError
from .jobs import TERMINAL
from .paths import project_lock, read_json, write_json
from .safety import redact


class ToolsMixin:
    def translations(self, locale: str = "es") -> dict:
        return i18n.translations(locale)

    def clean_cache(self, project_ref, max_mb: float = 0) -> dict:
        """Borra caché regenerable (vistas, copias optimizadas, geometría). No toca revisiones ni exportaciones."""
        if isinstance(max_mb, bool) or not isinstance(max_mb, (int, float)) or max_mb < 0:
            raise CoreError("INVALID_INPUT", "max_mb debe ser un número no negativo")
        project = self._project(project_ref)
        with project_lock(project.dir):
            return cache.prune(project.dir, max_mb)

    def package_project(self, project_ref, destination) -> dict:
        """Copia portable y editable con solo la revisión actual, sin caché, registros ni exportaciones."""
        project = self._project(project_ref)
        final = Path(destination).resolve()
        if final.exists() and (not final.is_dir() or any(final.iterdir())):
            raise CoreError("PROJECT_EXISTS", "El destino no está vacío")
        if project.dir == final or project.dir in final.parents:
            raise CoreError("INVALID_INPUT", "El destino no puede estar dentro del proyecto")
        with project_lock(project.dir):
            data = project.data
            project.revision_files(data["revision"])  # comprueba hashes
            staging = final.parent / f".package-{uuid.uuid4().hex[:8]}"
            try:
                staging.mkdir(parents=True)
                for name in ("source", "overrides", "assets", f"revisions/{data['revision']}"):
                    if (project.dir / name).is_dir():
                        shutil.copytree(project.dir / name, staging / name, symlinks=True)
                if any(p.is_symlink() for p in staging.rglob("*")):
                    raise CoreError("PROJECT_CORRUPT", "El proyecto contiene enlaces; no se copia")
                for name in ("cache", "exports", "reports/jobs"):
                    (staging / name).mkdir(parents=True, exist_ok=True)
                history = [h for h in data["history"] if h["revision"] == data["revision"]]
                write_json(staging / "project.json", {**data, "history": history})
                if final.exists():
                    final.rmdir()
                staging.rename(final)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        return {"path": str(final), "revision": data["revision"]}

    def export_diagnostics(self, destination, project_ref=None) -> dict:
        """ZIP local para informar un fallo: entorno, eventos y registros con las rutas ocultas. No se envía nada."""
        target = Path(destination)
        if target.exists():
            raise CoreError("EXPORT_EXISTS", "El archivo ya existe")
        folder = self._project(project_ref).dir if project_ref else None
        files = {"doctor.json": json.dumps(self.doctor(probe=False), ensure_ascii=False, indent=2)}
        if folder:
            data = read_json(folder / "project.json")
            files["project_summary.json"] = json.dumps(
                {k: data.get(k) for k in ("schema_version", "revision", "backend", "rig_profile", "pose")}, indent=2)
            logs = sorted((folder / "reports" / "jobs").glob("*.log"), key=lambda p: p.stat().st_mtime)[-10:]
            for path in [folder / "reports" / "events.jsonl", *logs]:
                if path.is_file():
                    files[path.name] = path.read_bytes()[-500_000:].decode("utf-8", "replace")
        with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as bundle:
            for name, text in files.items():
                bundle.writestr(name, redact(text, folder))
        return {"path": str(target), "files": sorted(files)}

    def _cancel_stale_previews(self, project_dir: Path) -> None:
        for job in list(self.queue.jobs.values()):
            if job.kind == "get_preview" and job.project_dir == project_dir and job.state not in TERMINAL:
                job.cancel_event.set()
