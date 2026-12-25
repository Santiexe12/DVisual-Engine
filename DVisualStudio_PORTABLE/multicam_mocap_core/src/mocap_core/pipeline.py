"""Orquestador: sync → tracking → calibración → reconstrucción → instrumento → rig → exportación.

Es un único trabajo (un job_id, un evento terminal) que llama a las etapas existentes. Cada etapa tiene una
huella de sus entradas y su configuración: si no cambió nada, no se repite. Una etapa que no puede
ejecutarse bloquea solo a las que dependen de ella.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from . import SCHEMA_VERSION, __version__
from .errors import MocapError
from .paths import read_json, sha256_file, sha256_json, write_json
from .tracking import landmark_store, models

STAGES = ("sync", "tracking", "calibration", "reconstruction", "instrument", "retarget", "export")
# opciones que se recuerdan entre ejecuciones (reanudar sin repetirlas)
REMEMBERED = ("sync_method", "offsets_s", "pattern", "mirrored", "calibration", "accept_setup", "annotations",
              "instrument_profile", "rig", "rig_profile", "test_rig", "format", "clips", "output_dir")
PATHS = ("pattern", "annotations", "instrument_profile", "rig", "rig_profile", "output_dir")
# recursos ausentes: la etapa queda bloqueada, no "fallida"
BLOCKING = {"MODEL_MISSING", "MODEL_CORRUPT", "DEPENDENCY_MISSING", "BLENDER_MISSING", "INPUT_MISSING"}
NO_EFFECT = ("max_workers", "save_debug_overlay", "overlay_every", "block_frames", "model_dir")


def _digest(session, stage: str) -> list:
    entry = session.stages.get(stage)
    return sorted((o["path"], o["sha256"]) for o in entry["outputs"]) if entry else []


def _file(path) -> str | None:
    return sha256_file(path) if path and Path(path).is_file() else None


class Pipeline:
    def __init__(self, core, session, job, options: dict):
        self.core, self.session, self.job = core, session, job
        unknown = set(options) - set(REMEMBERED) - {"from_stage", "until", "config"}
        if unknown:
            raise MocapError("CONFIG_INVALID", f"Opciones desconocidas: {', '.join(sorted(unknown))}",
                             stage="pipeline")
        self.from_stage, self.until = options.get("from_stage"), options.get("until")
        for value in (self.from_stage, self.until):
            if value and value not in STAGES:
                raise MocapError("CONFIG_INVALID", f"Etapa desconocida: {value}", stage="pipeline")
        self.state_path = session.dir / "manifests" / "pipeline.json"
        saved = read_json(self.state_path) if self.state_path.exists() else {}
        self.records: dict = saved.get("records", {})
        self.options: dict = saved.get("options", {})
        for key in REMEMBERED:
            value = options.get(key)
            if value not in (None, [], {}, False):
                self.options[key] = str(Path(value).resolve()) if key in PATHS else value
        self.report: dict = {}

    # --- utilidades -----------------------------------------------------------
    def _save(self) -> None:
        write_json(self.state_path, {"schema_version": SCHEMA_VERSION, "options": self.options,
                                     "records": self.records})

    def _note(self, name: str, status: str, reason: str = "", **extra) -> None:
        self.report[name] = {"status": status, **({"reason": reason} if reason else {}), **extra}
        self.job.emit("job.progress", "PIPELINE_STAGE", f"{name}: {status}" + (f" ({reason})" if reason else ""),
                      details={"pipeline_stage": name, "status": status})

    def _ok(self, name: str) -> bool:
        return self.session.outputs_valid(name)

    def _forced(self, name: str) -> bool:
        return bool(self.from_stage) and STAGES.index(name) >= STAGES.index(self.from_stage)

    def _execute(self, name: str, manifest: str, fingerprint: str, handler, options: dict) -> str:
        """Ejecuta una etapa salvo que su huella siga vigente. Devuelve done/cached/partial/blocked/failed."""
        record = self.records.get(manifest)
        entry = self.session.stages.get(manifest)
        if not self._forced(name) and record and entry and record["fingerprint"] == fingerprint \
                and record["completed_utc"] == entry["completed_utc"] and self._ok(manifest):
            return "cached"
        started = time.perf_counter()
        try:
            state = handler(self.session, self.job, options)
        except MocapError as exc:
            if exc.code == "CANCELLED":
                raise
            status = "blocked" if exc.code in BLOCKING else "failed"
            self._note(name, status, exc.message, code=exc.code)
            return status
        entry = self.session.stages.get(manifest)
        if entry:
            self.records[manifest] = {"fingerprint": fingerprint, "completed_utc": entry["completed_utc"]}
            self._save()
        self.report[name] = {"seconds": round(time.perf_counter() - started, 3)}
        return "partial" if state == "partial" else "done"

    def _finish(self, name: str, status: str, **extra) -> None:
        if status not in ("blocked", "failed"):
            self._note(name, status, **{**self.report.get(name, {}), **extra})

    def _check_cancel(self) -> None:
        if self.job.cancel_event.is_set():
            raise MocapError("CANCELLED", "Pipeline cancelado; lo ya terminado se conserva", stage="pipeline")

    # --- etapas ---------------------------------------------------------------
    def sync(self) -> None:
        config = self.session.config["sync"]
        marks = self.session.dir / "sync" / "marks.json"
        key = sha256_json({"capture": _digest(self.session, "capture"), "config": config, "marks": _file(marks),
                           "method": self.options.get("sync_method"), "offsets": self.options.get("offsets_s")})
        status = self._execute("sync", "sync", key, self.core._sync,
                               {"method": self.options.get("sync_method"), "offsets_s": self.options.get("offsets_s")})
        self._finish("sync", status)

    def tracking(self) -> None:
        config = self.session.config["tracking"]
        manifest = models.manifest(models.model_dir(config["model_dir"] or None))
        key = sha256_json({"capture": _digest(self.session, "capture"),
                           "models": {k: v["sha256"] for k, v in manifest.items()},
                           "config": {k: v for k, v in config.items() if k not in NO_EFFECT}})
        self._finish("tracking", self._execute("tracking", "tracking", key, self.core._tracking, {}))

    def calibration(self) -> None:
        pattern = self.options.get("pattern")
        if not pattern:
            if self.options.get("calibration"):
                return self._note("calibration", "skipped", "se usa una calibración externa")
            if self._ok("calibration"):
                return self._note("calibration", "cached")
            return self._note("calibration", "skipped", "sin patrón: la reconstrucción será estimada")
        if len(self.session.data["cameras"]) < 2:
            return self._note("calibration", "skipped", "una sola cámara")
        key = sha256_json({"sync": _digest(self.session, "sync"), "pattern": _file(pattern),
                           "config": self.session.config.get("calibration", {}),
                           "mirrored": self.options.get("mirrored", [])})
        status = self._execute("calibration", "calibration", key, self.core._calibration,
                               {"pattern": pattern, "mirrored": self.options.get("mirrored", [])})
        self._finish("calibration", status)

    def reconstruction(self) -> None:
        reference = self.options.get("calibration")
        external = None
        if reference:
            external = Path(reference)
            if not external.is_file():
                external = self.core._session(reference).dir / "calibration" / "cameras.json"
        edits = self.session.dir / "reconstruction" / "edits.json"
        key = sha256_json({"sync": _digest(self.session, "sync"), "tracking": _digest(self.session, "tracking"),
                           "calibration": _digest(self.session, "calibration"), "external": _file(external),
                           "edits": _file(edits), "config": self.session.config["reconstruction"],
                           "accept": bool(self.options.get("accept_setup"))})
        status = self._execute("reconstruction", "reconstruction", key, self.core._reconstruction,
                               {"calibration": reference, "accept_setup": self.options.get("accept_setup")})
        if status in ("blocked", "failed"):
            return
        quality = read_json(self.session.dir / "reconstruction" / "quality.json")
        self._finish("reconstruction", status, mode=quality["mode"], metric=quality["metric"],
                     limitation=quality["limitation"])

    def instrument(self) -> None:
        config = self.session.config["instrument"]
        annotations = self.options.get("annotations")
        profile = self.options.get("instrument_profile") or config["profile"]
        if not config["enabled"]:
            return self._note("instrument", "skipped", "desactivado en la configuración")
        if not annotations:
            return self._note("instrument", "skipped", "sin anotaciones: se exporta solo el cuerpo")
        if not profile or not Path(profile).is_file():
            return self._note("instrument", "blocked", "falta el perfil del instrumento", code="INPUT_MISSING")
        key = sha256_json({"reconstruction": _digest(self.session, "reconstruction"), "config": config,
                           "annotations": _file(annotations), "profile": _file(profile)})
        status = self._execute("instrument", "instrument", key, self.core._instrument,
                               {"annotations": annotations, "profile": profile})
        self._finish("instrument", status)

    def retarget(self) -> None:
        cfg = self.session.config
        if (self.options.get("format") or cfg["export"]["format"]) == "canonical":
            return self._note("retarget", "skipped", "formato canónico")
        rig = self.options.get("rig") or cfg["retarget"]["rig"]
        profile = self.options.get("rig_profile") or cfg["retarget"]["rig_profile"]
        if not rig and self.options.get("test_rig"):
            rig = self.session.dir / "rigs" / "rig_de_prueba.fbx"
            if not rig.is_file():
                from .export.engine import make_test_rig
                try:
                    make_test_rig(rig, cfg["export"]["blender_executable"])
                except MocapError as exc:
                    return self._note("retarget", "blocked", exc.message, code=exc.code)
        if not rig:
            return self._note("retarget", "skipped", "sin rig: se exportará en formato canónico")
        if not profile or not Path(profile).is_file():
            return self._note("retarget", "blocked", "falta el perfil del rig", code="INPUT_MISSING")
        key = sha256_json({"rig": _file(rig), "profile": _file(profile)})
        # run_retarget tiene su propia caché: llamarlo siempre es barato
        status = self._execute("retarget", "retarget", key, self.core._retarget,
                               {"rig": str(rig), "profile": str(profile)})
        self._finish("retarget", status, rig=Path(rig).name, test_rig=bool(self.options.get("test_rig")))

    def export(self) -> None:
        wanted = self.options.get("format") or self.session.config["export"]["format"]
        fmt = wanted
        warning = ""
        if wanted != "canonical" and not self._ok("retarget"):
            fmt = "canonical"
            if self.report.get("retarget", {}).get("status") in ("blocked", "failed"):
                warning = "el rig no se pudo preparar: se exporta en formato canónico"
        clips = self.core.list_clips(self.session.dir)
        if self.options.get("clips"):
            missing = set(self.options["clips"]) - {c["clip_id"] for c in clips}
            if missing:
                return self._note("export", "failed", f"clips inexistentes: {sorted(missing)}", code="CLIP_NOT_FOUND")
            clips = [c for c in clips if c["clip_id"] in self.options["clips"]]
        results, statuses = {}, []
        for clip in clips:
            self._check_cancel()
            name = f"export:{clip['clip_id']}"
            key = sha256_json({"clip": clip, "format": fmt, "output": self.options.get("output_dir"),
                               "config": self.session.config["export"],
                               "reconstruction": _digest(self.session, "reconstruction"),
                               "instrument": _digest(self.session, "instrument"),
                               "retarget": _digest(self.session, "retarget") if fmt != "canonical" else []})
            status = self._execute("export", name, key, self.core._export,
                                   {"clip_id": clip["clip_id"], "output_dir": self.options.get("output_dir"),
                                    "overrides": {"format": fmt}})
            detail = self.report.pop("export", {})
            results[clip["clip_id"]] = {**detail, "status": status,
                                        "files": [o["path"] for o in self.session.stages.get(name, {}).get("outputs", [])]
                                        if status not in ("blocked", "failed") else []}
            statuses.append(status)
        bad = [s for s in statuses if s in ("blocked", "failed")]
        if statuses and len(bad) == len(statuses):
            status = "failed" if "failed" in bad else "blocked"
        elif bad or "partial" in statuses or warning:
            status = "partial"
        else:
            status = "cached" if set(statuses) == {"cached"} else "done"
        self._note("export", status, warning, format=fmt, clips=results)

    # --- ejecución ------------------------------------------------------------
    REQUIRES = {"sync": (), "tracking": (), "calibration": ("sync",), "reconstruction": ("sync", "tracking"),
                "instrument": ("reconstruction",), "retarget": (), "export": ("reconstruction",)}

    def run(self) -> str:
        if self.session.data["state"] not in ("ready", "partial"):
            raise MocapError("SESSION_STATE", "La sesión no tiene una toma utilizable (vea `recover`)",
                             stage="pipeline", context={"state": self.session.data["state"]})
        self._save()
        for name in STAGES:
            self._check_cancel()
            if self.until and STAGES.index(name) > STAGES.index(self.until):
                self._note(name, "skipped", "fuera del tramo pedido")
                continue
            missing = [r for r in self.REQUIRES[name] if not self._ok(r)]
            if missing:
                self._note(name, "blocked", f"falta: {', '.join(missing)}")
            elif self.from_stage and STAGES.index(name) < STAGES.index(self.from_stage) and self._ok(name):
                self._note(name, "cached", "anterior a --from")
            else:
                getattr(self, name)()
        return self._summarize()

    def _summarize(self) -> str:
        statuses = {k: v["status"] for k, v in self.report.items()}
        essential = [statuses.get(n) for n in ("sync", "tracking", "reconstruction")]
        if "failed" in essential:
            state = "failed"
        elif "blocked" in essential:
            state = "blocked"
        elif any(s in ("blocked", "failed", "partial") for s in statuses.values()):
            state = "partial"
        else:
            state = "succeeded"
        result = {"schema_version": SCHEMA_VERSION, "core_version": __version__, "session_path": str(self.session.dir),
                  "state": state, "stages": self.report, "capture_advice": capture_advice(self.session)}
        write_json(self.session.dir / "logs" / "pipeline_report.json", result)
        self.job.result = result
        return state


def capture_advice(session) -> list[str]:
    """Consejos a partir de lo medido en el seguimiento (tamaño y presencia de las manos)."""
    if not session.outputs_valid("tracking"):
        return []
    advice = []
    meta = read_json(session.dir / "tracking" / "metadata.json")["cameras"]
    for camera_id, info in meta.items():
        data = landmark_store.load(session.path(info["landmarks"]))
        processed = data["frame_status"] != landmark_store.FRAME_SKIPPED
        if not processed.any():
            continue
        for side, label in enumerate(("izquierda", "derecha")):
            valid = data["hands_valid"][processed, side]
            seen = valid.all(axis=1)
            if seen.mean() < 0.5:
                advice.append(f"{camera_id}: la mano {label} solo aparece en el {seen.mean():.0%} de los cuadros. "
                              "Acerque la cámara (plano medio), ilumine los dedos desde arriba y evite taparlos.")
            if seen.any():
                pixels = data["hands_xy"][processed, side][seen] * [info["width"], info["height"]]
                size = float(np.median(np.linalg.norm(pixels.max(axis=1) - pixels.min(axis=1), axis=1)))
                if size < 80:
                    advice.append(f"{camera_id}: la mano {label} mide unos {size:.0f} px: los dedos serán poco "
                                  "fiables. Acérquese o grabe una toma aparte de las manos.")
    return advice
