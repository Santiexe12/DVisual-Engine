"""API pública sin interfaz gráfica. Las funciones de módulo usan una instancia por defecto."""
from __future__ import annotations

import shutil
import tempfile
import uuid
from pathlib import Path

import numpy as np

from .capture import devices as devices_mod
from .capture.clock import Clock
from .capture.import_video import check_source, import_one
from .capture.recorder import Recorder, count_frames
from .capture.sync import load_times, run_sync
from .calibration.engine import load_calibration, models_for, run_calibration
from . import configio
from .pipeline import Pipeline
from .recovery import recover_session
from .config import load_config
from .doctor import run_doctor
from .errors import MocapError
from .export.clips import check as check_clip
from .export.engine import inspect as inspect_rig_file
from .export.engine import run_export, run_retarget
from .events import EventBus, Subscription
from .jobs import Job, JobManager
from .paths import read_json, session_lock, write_json
from .schema import validate
from .session import Session
from . import SCHEMA_VERSION
from .instrument.engine import run_instrument
from .reconstruction.engine import check_edits, load_edits, run_reconstruction
from .tracking import landmark_store
from .tracking.engine import default_factory, run_tracking

STAGE_ALIASES = {"track": "tracking", "calibrate": "calibration", "reconstruct": "reconstruction", "annotate": "instrument"}
STAGES = ("sync", "tracking", "calibration", "reconstruction", "instrument", "retarget", "export", "pipeline")


class MocapCore:
    def __init__(self, output_root: str | Path = "sessions", clock: Clock | None = None,
                 tracking_factory=default_factory):
        self.tracking_factory = tracking_factory  # sustituible en pruebas
        self.output_root = Path(output_root)
        self.clock = clock or Clock()
        self.bus = EventBus()
        self.manager = JobManager(self.bus)
        self._sessions: dict[str, Path] = {}
        self._recordings: dict[str, tuple[Job, list]] = {}

    # --- dispositivos ---------------------------------------------------------
    def list_devices(self) -> list[dict]:
        return devices_mod.list_devices()

    def probe_device(self, device_id: str, requested_format: dict | None = None) -> dict:
        capture = load_config({"capture": requested_format or {}})["capture"]
        return devices_mod.probe_device(device_id, capture, timeout_s=capture["open_timeout_s"])

    # --- sesiones -------------------------------------------------------------
    def _session(self, ref: str | Path) -> Session:
        """Acepta un session_id (bajo output_root) o la ruta de la sesión."""
        text = str(ref)
        if text in self._sessions:
            return Session(self._sessions[text])
        try:
            path = self.output_root / str(uuid.UUID(text))
        except ValueError:
            path = Path(text)
        if not (path / "session.json").is_file():
            raise MocapError("SESSION_NOT_FOUND", "Sesión no encontrada", context={"session": text})
        session = Session(path)
        self._sessions[session.id] = session.dir
        return session

    def create_session(self, config: str | Path | dict | None, output_root: str | Path | None = None) -> dict:
        cfg = load_config(config)
        session = Session.create(Path(output_root or self.output_root), cfg, "live")
        self._sessions[session.id] = session.dir
        return session.info()

    def inspect_session(self, session_ref: str | Path) -> dict:
        return self._session(session_ref).info()

    # --- captura --------------------------------------------------------------
    def start_recording(self, session_ref: str | Path) -> str:
        session = self._session(session_ref)
        data, config = session.data, session.config
        if data["state"] != "created":
            raise MocapError("SESSION_STATE", "La sesión ya tiene una toma; cree una nueva (no se sobrescribe)",
                             stage="capture", context={"state": data["state"]})
        if not config["cameras"]:
            raise MocapError("CONFIG_INVALID", "No hay cámaras seleccionadas ([[cameras]])", stage="capture")
        holder: list[Recorder] = []

        def target(job: Job) -> str:
            with session_lock(session.dir):
                if session.data["state"] != "created":
                    raise MocapError("SESSION_STATE", "La sesión ya fue grabada", stage="capture")
                session.update(state="recording")
                try:
                    present = None
                    ids = [c["device_id"] for c in config["cameras"]]
                    if not all(i.startswith("synthetic:") for i in ids):
                        present = devices_mod.list_devices()
                    devices_mod.check_distinct(ids, present)
                    sources = {c["camera_id"]: devices_mod.make_source(c["device_id"], config["capture"],
                                                                       self.clock, present)
                               for c in config["cameras"]}
                    recorder = Recorder(session.dir, sources, config, job, self.clock)
                    holder.append(recorder)
                    report = recorder.run()
                    return self._publish_capture(session, job, report)
                except MocapError as exc:
                    session.update(state="canceled" if exc.code == "CANCELLED" else "failed")
                    raise
                except Exception:
                    session.update(state="failed")
                    raise

        job = self.manager.submit(session.dir, data["session_id"], "capture", target)
        self._recordings[data["session_id"]] = (job, holder)
        return job.id

    @staticmethod
    def _camera_entry(camera_id: str, item: dict) -> dict:
        return {"camera_id": camera_id, "device_id": item["device_id"], "status": item["status"],
                "video": item["video"], "timestamps": item["timestamps"], "frames": item["frames_written"],
                "width": item["width"], "height": item["height"], "nominal_fps": item["nominal_fps"],
                "timestamp_source": item["timestamp_source"]}

    def _publish_capture(self, session: Session, job: Job, report: dict) -> str:
        cameras = [self._camera_entry(cid, item) for cid, item in report["cameras"].items()]
        statuses = {c["status"] for c in cameras}
        usable = [c for c in cameras if c["status"] in ("ok", "partial")]
        if job.cancel_event.is_set():
            state, session_state = "canceled", "canceled"
        elif not usable:
            state, session_state = "failed", "failed"
        elif statuses == {"ok"}:
            state, session_state = "succeeded", "ready"
        else:
            state, session_state = "partial", "partial"
        session.update(cameras=cameras, state=session_state)
        job.result = {"session_path": str(session.dir), "duration_s": report["duration_s"],
                      "cameras": {cid: {k: item[k] for k in ("status", "frames_written", "frames_dropped",
                                                              "effective_fps")}
                                  for cid, item in report["cameras"].items()}}
        if state in ("succeeded", "partial"):
            outputs = ["capture/capture_report.json"] + [c[k] for c in usable for k in ("video", "timestamps")]
            session.publish_stage("capture", state, outputs)
        elif state == "failed":
            errors = [item["error"] for item in report["cameras"].values() if item["error"]]
            job.error = errors[0] if errors else MocapError(
                "NO_FRAMES", "No se grabó ningún fotograma", stage="capture").to_dict()
        return state

    def stop_recording(self, session_ref: str | Path, timeout_s: float | None = None) -> dict:
        session_id = self._session(session_ref).data["session_id"]
        if session_id not in self._recordings:
            raise MocapError("JOB_NOT_FOUND", "No hay grabación de esta sesión en este proceso", stage="capture")
        job, _ = self._recordings[session_id]
        job.stop_event.set()
        return self.wait_job(job.id, timeout_s)

    def get_previews(self, session_ref: str | Path) -> dict:
        """Último cuadro reducido por cámara (requiere capture.preview_fps > 0)."""
        _, holder = self._recordings.get(self._session(session_ref).data["session_id"], (None, []))
        return holder[0].previews() if holder else {}

    # --- importación ----------------------------------------------------------
    def import_videos(self, paths: list, options: dict | None = None) -> dict:
        """options: {config, output_root}. Devuelve SessionInfo más job_id y job_state."""
        options = dict(options or {})
        sources = [Path(p) for p in paths]
        if not sources:
            raise MocapError("CONFIG_INVALID", "Indique al menos un vídeo", stage="import")
        for path in sources:
            check_source(path)
        if len({p.resolve() for p in sources}) != len(sources):
            raise MocapError("CONFIG_INVALID", "Vídeo repetido", stage="import")
        cfg = load_config(options.get("config"))
        session = Session.create(Path(options.get("output_root") or self.output_root), cfg, "import")
        self._sessions[session.id] = session.dir

        def target(job: Job) -> str:
            with session_lock(session.dir):
                session.update(state="importing")
                try:
                    ffprobe = shutil.which("ffprobe")
                    if not ffprobe:
                        job.warn("FFPROBE_MISSING", "Sin ffprobe: timestamps y metadatos aproximados")
                    results = {}
                    for index, path in enumerate(sources):
                        results[f"cam{index}"] = import_one(path, session.dir / "capture", f"cam{index}", job, ffprobe)
                        job.emit("job.progress", "IMPORT_FILE", f"Importado {path.name}",
                                 progress={"completed": index + 1, "total": len(sources), "unit": "videos"})
                    report = {"schema_version": SCHEMA_VERSION, "kind": "import",
                              "duration_s": max(r["duration_s"] for r in results.values()),
                              "cameras": results,
                              "warnings": [w for r in results.values() for w in r["warnings"]]}
                    validate(report, "capture_report")
                    write_json(session.dir / "capture" / "capture_report.json", report)
                    session.update(state="ready", cameras=[self._camera_entry(c, r) for c, r in results.items()])
                    session.publish_stage("capture", "succeeded", ["capture/capture_report.json"] + [
                        r[k] for r in results.values() for k in ("video", "timestamps")])
                    job.result = {"session_path": str(session.dir), "cameras": list(results)}
                    return "succeeded"
                except MocapError as exc:
                    session.update(state="canceled" if exc.code == "CANCELLED" else "failed")
                    raise
                except Exception:
                    session.update(state="failed")
                    raise

        job = self.manager.submit(session.dir, session.id, "import", target)
        status = self.wait_job(job.id)
        info = {**session.info(), "job_id": job.id, "job_state": status["state"]}
        if status["error"]:
            info["error"] = status["error"]
        return info

    # --- marcas y trabajos ----------------------------------------------------
    def add_mark(self, session_ref: str | Path, camera_id: str, label: str, *, frame_index: int | None = None,
                 time_s: float | None = None) -> dict:
        """Marca visual (p. ej. palmada). La misma label en otra cámara es el mismo suceso físico."""
        session = self._session(session_ref)
        camera = next((c for c in session.data["cameras"] if c["camera_id"] == camera_id and c["timestamps"]), None)
        if camera is None:
            raise MocapError("CONFIG_INVALID", "Cámara sin datos", stage="sync")
        if (frame_index is None) == (time_s is None):
            raise MocapError("CONFIG_INVALID", "Indique frame o time_s (solo uno)", stage="sync")
        with session_lock(session.dir):
            times = load_times(session.path(camera["timestamps"]))
            if time_s is not None:
                frame_index = int(abs(times - times[0] - round(time_s * 1e9)).argmin())
            if not 0 <= frame_index < len(times):
                raise MocapError("CONFIG_INVALID", "Fotograma fuera de rango", stage="sync")
            path = session.dir / "sync" / "marks.json"
            marks = read_json(path)["marks"] if path.exists() else []
            marks = [m for m in marks if (m["camera_id"], m["label"]) != (camera_id, label)]
            mark = {"camera_id": camera_id, "label": label, "frame_index": frame_index}
            write_json(path, {"schema_version": SCHEMA_VERSION, "marks": marks + [mark]})
            session.invalidate("sync")
        return mark

    def start_job(self, session_ref: str | Path, stage: str, options: dict | None = None) -> str:
        session = self._session(session_ref)
        options = dict(options or {})
        stage = STAGE_ALIASES.get(stage, stage)
        if stage not in STAGES:
            raise MocapError("CONFIG_INVALID", f"Etapa desconocida: {stage}")

        handler = {"sync": self._sync, "tracking": self._tracking, "calibration": self._calibration,
                   "reconstruction": self._reconstruction, "instrument": self._instrument,
                   "retarget": self._retarget, "export": self._export, "pipeline": self._pipeline}[stage]

        def target(job: Job) -> str:
            return handler(session, job, options)

        return self.manager.submit(session.dir, session.data["session_id"], stage, target).id

    def _sync(self, session: Session, job: Job, options: dict) -> str:
        """options: method, offsets_s, overrides."""
        self._usable(session, "sync")
        config = session.config["sync"]
        with session_lock(session.dir):
            report = run_sync(session, options.get("method"), options.get("offsets_s"), options.get("overrides"), job)
        job.result = {"report": "sync/alignment.json", "method": report["method"], "evidence": report["evidence"],
                      "pairs": report["pairs"], "triangulation_eligible": report["triangulation_eligible"]}
        approximate = report["evidence"] == "none"
        low = report["method"] != "single_camera" and \
            report["pairs"]["matched_fraction"] < config["min_valid_pair_fraction"]
        if approximate:
            job.warn("SYNC_UNVERIFIED", "Sin referencia temporal común: pares solo aproximados")
        if low:
            job.warn("SYNC_LOW_COVERAGE", "Pocos pares válidos")
        return "partial" if approximate or low else "succeeded"

    def _pipeline(self, session: Session, job: Job, options: dict) -> str:
        """options: ver docs/API.md. Encadena las etapas en este mismo trabajo."""
        if options.get("config"):
            with session_lock(session.dir):
                configio.apply_to_session(session, options["config"])
        return Pipeline(self, session, job, options).run()

    def run_pipeline(self, session_ref: str | Path, options: dict | None = None) -> str:
        """Devuelve el job_id del pipeline completo."""
        return self.start_job(session_ref, "pipeline", options)

    # --- configuración, recuperación y capacidades ----------------------------
    def export_config(self, session_ref: str | Path | None = None, path: str | Path | None = None) -> dict:
        config = self._session(session_ref).config if session_ref else load_config(None)
        if path:
            configio.write_config(config, Path(path))
        return config

    def import_config(self, session_ref: str | Path, source: str | Path | dict) -> dict:
        session = self._session(session_ref)
        with session_lock(session.dir):
            return configio.apply_to_session(session, source)

    def recover(self, session_ref: str | Path) -> dict:
        return recover_session(self._session(session_ref))

    def capabilities(self, session_ref: str | Path | None = None) -> dict:
        report = run_doctor()
        flags = dict(report["capabilities"])
        if session_ref:
            session = self._session(session_ref)
            flags["calibration_valid"] = session.outputs_valid("calibration")
            flags["session_state"] = session.data["state"]
            flags["valid_stages"] = [n for n in session.stages if session.outputs_valid(n)]
        flags["warnings"] = report["warnings"]
        return flags

    def _tracking(self, session: Session, job: Job, options: dict) -> str:
        if session.data["state"] not in ("ready", "partial"):
            raise MocapError("SESSION_STATE", "La sesión no tiene una toma utilizable", stage="tracking")
        # La configuración resuelta de la sesión, con anulaciones de este trabajo, se valida de nuevo.
        base = session.config.get("tracking", {})
        cfg = load_config({"tracking": {**base, **options.get("overrides", {})}})["tracking"]
        with session_lock(session.dir):
            job.result = run_tracking(session, cfg, job, self.tracking_factory)
        for camera_id, item in job.result["cameras"].items():
            if item["suspect_inversion"]:
                job.warn("HANDEDNESS_SUSPECT", "La lateralidad del modelo discrepa de las muñecas",
                         camera_id=camera_id)
        return "succeeded"

    @staticmethod
    def _stage_config(session: Session, name: str, options: dict) -> dict:
        base = session.config.get(name, {})
        return load_config({name: {**base, **options.get("overrides", {})}})[name]

    @staticmethod
    def _usable(session: Session, stage: str) -> None:
        if session.data["state"] not in ("ready", "partial"):
            raise MocapError("SESSION_STATE", "La sesión no tiene una toma utilizable", stage=stage)

    def _calibration(self, session: Session, job: Job, options: dict) -> str:
        """options: pattern (ruta a pattern.json medido), mirrored [cam], overrides."""
        self._usable(session, "calibration")
        if not options.get("pattern"):
            raise MocapError("CONFIG_INVALID", "Indique el archivo del patrón", stage="calibration")
        cfg = self._stage_config(session, "calibration", options)
        mirrored = {c["camera_id"]: c["camera_id"] in options.get("mirrored", ()) for c in session.data["cameras"]}
        with session_lock(session.dir):
            result = run_calibration(session, options["pattern"], cfg, mirrored, job)
        report = read_json(session.dir / "calibration" / "report.json")
        job.result = {"calibration_id": result["calibration_id"], "path": str(session.dir / "calibration" / "cameras.json"),
                      "intrinsic_rms_px": {c: round(v["rms_px"], 3) for c, v in report["intrinsics"].items()},
                      "pairs": {k: {"rms_px": round(v["rms_px"], 3), "baseline_m": round(v["baseline_m"], 4),
                                    "holdout": v["holdout"]} for k, v in report["pairs"].items()}}
        return "succeeded"

    def _calibration_file(self, session: Session, reference) -> Path | None:
        """Nunca se busca una calibración antigua: o es de esta sesión o se indica."""
        if not reference:
            own = session.dir / "calibration" / "cameras.json"
            return own if session.outputs_valid("calibration") else None
        path = Path(str(reference))
        if path.is_file():
            return path
        source = self._session(reference)
        if not source.outputs_valid("calibration"):
            raise MocapError("CALIBRATION_INVALID", "Esa sesión no tiene una calibración válida", stage="calibration")
        return source.dir / "calibration" / "cameras.json"

    def _cameras_loader(self, session: Session, calibration: dict, accept_setup: bool):
        meta = read_json(session.dir / "tracking" / "metadata.json")["cameras"]
        cameras = [c for c in session.data["cameras"] if c["camera_id"] in meta]
        return lambda: models_for(calibration, session, cameras, {c: m["mirrored"] for c, m in meta.items()}, accept_setup)

    def _reconstruction(self, session: Session, job: Job, options: dict) -> str:
        """options: calibration (sesión o cameras.json), accept_setup, overrides."""
        self._usable(session, "reconstruction")
        cfg = self._stage_config(session, "reconstruction", options)
        with session_lock(session.dir):
            path = None if cfg["mode"] in ("mono_estimated", "multi_uncalibrated") else \
                self._calibration_file(session, options.get("calibration"))
            calibration = load_calibration(path) if path else None
            loader = self._cameras_loader(session, calibration, bool(options.get("accept_setup"))) if calibration else None
            quality = run_reconstruction(session, cfg, loader, calibration, job)
            if quality["mode"] == "multi_calibrated":  # copia usada: la toma queda autosuficiente
                write_json(session.dir / "reconstruction" / "calibration_used.json", calibration)
        job.result = {k: quality[k] for k in ("mode", "units", "metric", "frames", "points", "held_joint_fraction", "limitation")}
        return "succeeded"

    def _instrument(self, session: Session, job: Job, options: dict) -> str:
        """options: annotations y profile (ruta o dict), overrides."""
        self._usable(session, "instrument")
        cfg = self._stage_config(session, "instrument", options)
        source, profile = options.get("annotations"), options.get("profile") or cfg["profile"]
        if source is None or not profile:
            raise MocapError("CONFIG_INVALID", "Indique anotaciones y perfil del instrumento", stage="instrument")
        source = source if isinstance(source, dict) else read_json(Path(source))
        profile = profile if isinstance(profile, dict) else read_json(Path(profile))

        def loader():
            used = session.dir / "reconstruction" / "calibration_used.json"
            if not used.exists():
                raise MocapError("CALIBRATION_INVALID", "Marcar puntos en la imagen requiere una toma calibrada",
                                 stage="instrument", recoverable=True)
            return self._cameras_loader(session, load_calibration(used), True)()

        with session_lock(session.dir):
            report = run_instrument(session, source, profile, cfg, loader, job)
        job.result = {"instrument_pose": report["instrument_pose"], "contacts": len(report["contacts"]),
                      "unreachable": report["unreachable"], "report": "instrument/report.json"}
        return "partial" if report["unreachable"] else "succeeded"

    def revoke_calibration(self, session_ref: str | Path) -> dict:
        """Invalidación expresa: la cámara se movió, se reenfocó o cambió el zoom."""
        session = self._session(session_ref)
        with session_lock(session.dir):
            path = session.dir / "calibration" / "cameras.json"
            data = read_json(path)
            data["revoked"] = True
            write_json(path, data)
            session.invalidate("calibration")
        return {"calibration_id": data["calibration_id"], "revoked": True}

    def set_edits(self, session_ref: str | Path, edits: dict) -> dict:
        """Correcciones manuales {cuts_s, edits}; se aplican al volver a reconstruir, sin repetir detección."""
        session = self._session(session_ref)
        data = {"schema_version": SCHEMA_VERSION, "cuts_s": list(edits.get("cuts_s", [])), "edits": list(edits.get("edits", []))}
        check_edits(data)
        with session_lock(session.dir):
            write_json(session.dir / "reconstruction" / "edits.json", data)
        return data

    def get_edits(self, session_ref: str | Path) -> dict:
        return load_edits(self._session(session_ref).dir / "reconstruction" / "edits.json")

    def get_skeleton(self, session_ref: str | Path, corrected: bool = True) -> dict:
        """Esqueleto canónico; con contactos si existen y corrected=True."""
        session = self._session(session_ref)
        stage = "instrument" if corrected and session.outputs_valid("instrument") else "reconstruction"
        if not session.outputs_valid(stage):
            raise MocapError("STAGE_NOT_READY", "No hay reconstrucción vigente", stage="reconstruction")
        with np.load(session.dir / stage / "skeleton.npz", allow_pickle=False) as archive:
            return {k: archive[k] for k in archive.files}

    def get_landmarks(self, session_ref: str | Path, camera_id: str) -> dict:
        """Arrays validados de una cámara; solo si la etapa de seguimiento está publicada e íntegra."""
        session = self._session(session_ref)
        if not session.outputs_valid("tracking") or \
                camera_id not in {c["camera_id"] for c in session.data["cameras"]}:
            raise MocapError("STAGE_NOT_READY", "No hay observaciones vigentes de esa cámara", stage="tracking")
        return landmark_store.load(session.path(f"tracking/{camera_id}.landmarks.npz"))

    def _retarget(self, session: Session, job: Job, options: dict) -> str:
        """options: rig (FBX/GLB/BLEND), profile (ruta o dict), overrides de [export]."""
        cfg = self._stage_config(session, "export", options)
        defaults = session.config.get("retarget", {})
        rig, profile = options.get("rig") or defaults.get("rig"), options.get("profile") or defaults.get("rig_profile")
        if not rig or not profile:
            raise MocapError("CONFIG_INVALID", "Indique el rig y su perfil", stage="retarget")
        profile = profile if isinstance(profile, dict) else read_json(Path(profile))
        with session_lock(session.dir):
            report = run_retarget(session, Path(rig), profile, cfg, job)
        job.result = {k: report[k] for k in ("armature", "bones", "mapping", "unmapped_bones", "size_m", "blender", "warnings")}
        return "succeeded"

    def _export(self, session: Session, job: Job, options: dict) -> str:
        """options: clip_id, output_dir, rig y profile (opcionales si ya se hizo retarget), overrides."""
        self._usable(session, "export")
        cfg = self._stage_config(session, "export", options)
        clip = next((c for c in self.list_clips(session.dir) if c["clip_id"] == options.get("clip_id")), None)
        if clip is None:
            raise MocapError("CLIP_NOT_FOUND", f"No existe el clip {options.get('clip_id')}", stage="export", recoverable=True)
        if options.get("rig") and cfg["format"] != "canonical":
            self._retarget(session, job, options)
        output = Path(options["output_dir"]) if options.get("output_dir") else None
        with session_lock(session.dir):
            job.result = run_export(session, clip, cfg, job, output)
        return "partial" if job.result["contacts_unmet"] else "succeeded"

    # --- clips y rigs ---------------------------------------------------------
    def _duration(self, session: Session) -> float:
        times = self.get_skeleton(session.dir)["times_ns"]
        return float(times[-1] - times[0]) / 1e9

    def list_clips(self, session_ref: str | Path) -> list[dict]:
        """Los definidos más 'full_take', que abarca toda la toma."""
        session = self._session(session_ref)
        path = session.dir / "clips" / "clips.json"
        found = read_json(path)["clips"] if path.exists() else []
        if not any(c["clip_id"] == "full_take" for c in found):
            settings = {**load_config({})["retarget"], **session.config.get("retarget", {})}
            duration = self._duration(session)
            found.append(check_clip({"clip_id": "full_take", "type": "full_take", "start_s": 0.0, "end_s": duration,
                                     "fps": settings["export_fps"], "root_mode": settings["root_motion_mode"]}, duration))
        return found

    def set_clip(self, session_ref: str | Path, clip: dict) -> dict:
        """Crea o sustituye un clip. Tiempos en segundos desde el primer cuadro reconstruido."""
        session = self._session(session_ref)
        clip = check_clip(clip, self._duration(session))
        with session_lock(session.dir):
            path = session.dir / "clips" / "clips.json"
            others = [c for c in (read_json(path)["clips"] if path.exists() else []) if c["clip_id"] != clip["clip_id"]]
            write_json(path, {"schema_version": SCHEMA_VERSION, "clips": others + [clip]})
            session.invalidate(f"export:{clip['clip_id']}")
        return clip

    def remove_clip(self, session_ref: str | Path, clip_id: str) -> None:
        session = self._session(session_ref)
        with session_lock(session.dir):
            path = session.dir / "clips" / "clips.json"
            data = read_json(path)["clips"] if path.exists() else []
            if not any(c["clip_id"] == clip_id for c in data):
                raise MocapError("CLIP_NOT_FOUND", f"No existe el clip {clip_id}", stage="export", recoverable=True)
            write_json(path, {"schema_version": SCHEMA_VERSION, "clips": [c for c in data if c["clip_id"] != clip_id]})
            session.invalidate(f"export:{clip_id}")

    def inspect_rig(self, path: str | Path, armature: str | None = None, blender: str = "") -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            return inspect_rig_file(Path(path), armature, blender, Path(tmp) / "blender.log")

    def export_animation(self, session_ref, clip_id: str, rig_profile, output_dir, rig=None, fmt: str = "fbx") -> str:
        """rig puede omitirse si la sesión ya tiene un rig preparado con retarget."""
        return self.start_job(session_ref, "export", {"clip_id": clip_id, "profile": rig_profile, "rig": rig,
                                                      "output_dir": output_dir, "overrides": {"format": fmt}})

    @staticmethod
    def _job_uuid(job_id: str) -> str:
        try:
            return str(uuid.UUID(job_id))
        except ValueError as exc:
            raise MocapError("JOB_NOT_FOUND", "job_id inválido", context={"job_id": job_id}) from exc

    def get_job(self, job_id: str, session_ref: str | Path | None = None) -> dict:
        if job_id in self.manager.jobs or session_ref is None:
            return self.manager.get(job_id).status()
        session = self._session(session_ref)
        return read_json(session.dir / "logs" / "jobs" / f"{self._job_uuid(job_id)}.json")

    def cancel_job(self, job_id: str, session_ref: str | Path | None = None, action: str = "cancel") -> dict:
        """En otro proceso escribe un archivo de control que el trabajo atiende."""
        if job_id in self.manager.jobs:
            job = self.manager.get(job_id)
            if not job.done.is_set():
                if action == "cancel":
                    job.cancel_event.set()
                job.stop_event.set()
            return job.status()
        status = self.get_job(job_id, session_ref)
        if status["state"] in ("queued", "running", "stopping"):
            write_json(self._session(session_ref).dir / "logs" / "control" / f"{self._job_uuid(job_id)}.json",
                       {"action": action})
        return status

    def wait_job(self, job_id: str, timeout_s: float | None = None) -> dict:
        job = self.manager.get(job_id)
        if timeout_s is None:  # espera troceada: en Windows permite atender Ctrl+C
            while not job.done.wait(0.2):
                pass
        else:
            job.done.wait(timeout_s)
        return job.status()

    def subscribe_events(self, callback=None) -> Subscription:
        return self.bus.subscribe(callback)

    # --- validación -----------------------------------------------------------
    def validate_session(self, session_ref: str | Path) -> dict:
        session = self._session(session_ref)
        problems: list[str] = []

        def check(label, action):
            try:
                action()
            except (MocapError, OSError, KeyError, ValueError) as exc:
                problems.append(f"{label}: {exc}")

        data = session.data
        for name in session.stages:
            if not session.outputs_valid(name):
                problems.append(f"Etapa '{name}': salidas ausentes o modificadas")
        for camera in data["cameras"]:
            if camera["status"] in ("ok", "partial"):
                def frames(c=camera):
                    rows = len(load_times(session.path(c["timestamps"])))
                    decoded, ok = count_frames(session.path(c["video"]))
                    if not ok or rows != decoded or rows != c["frames"]:
                        raise ValueError(f"vídeo={decoded}, sidecar={rows}, sesión={c['frames']}")
                check(camera["camera_id"], frames)
        if "sync" in session.stages:
            check("sync", lambda: validate(read_json(session.dir / "sync" / "alignment.json"), "alignment"))
        if data["state"] not in ("ready", "partial"):
            problems.append(f"Estado de sesión: {data['state']}")
        return {"session_id": data["session_id"], "valid": not problems, "state": data["state"],
                "problems": problems}


_default = MocapCore()
list_devices = _default.list_devices
probe_device = _default.probe_device
create_session = _default.create_session
start_recording = _default.start_recording
stop_recording = _default.stop_recording
import_videos = _default.import_videos
start_job = _default.start_job
get_job = _default.get_job
cancel_job = _default.cancel_job
wait_job = _default.wait_job
subscribe_events = _default.subscribe_events
inspect_session = _default.inspect_session
export_animation = _default.export_animation
get_landmarks = _default.get_landmarks
run_pipeline = _default.run_pipeline
export_config = _default.export_config
import_config = _default.import_config
recover = _default.recover
capabilities = _default.capabilities
