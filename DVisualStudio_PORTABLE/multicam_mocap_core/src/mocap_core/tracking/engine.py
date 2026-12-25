"""Inferencia por cámara, en orden y cancelable, con caché por entradas + configuración + modelos."""
from __future__ import annotations

import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata as dist
from pathlib import Path

import cv2
import numpy as np

from .. import SCHEMA_VERSION
from ..capture.sync import load_times
from ..errors import MocapError
from ..paths import read_json, sha256_file, sha256_json, write_json
from ..schema import validate
from . import association as assoc
from . import landmark_store as store
from . import models
from .diagnostics import camera_quality, render_overlay

ALGORITHM = "tracking-1"


def _err(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="tracking", recoverable=True, context=context)


def default_factory(cfg: dict):
    """Crea los adaptadores reales. Los modelos se leen y verifican una sola vez."""
    directory = models.model_dir(cfg["model_dir"] or None)
    loaded = {kind: models.resolve(directory, kind) for kind, wanted in
              (("pose", cfg["detect_pose"]), ("hands", cfg["detect_hands"])) if wanted}
    try:
        from .adapters.mediapipe_hands import HandsAdapter
        from .adapters.mediapipe_pose import PoseAdapter
        sdk = f"mediapipe {dist.version('mediapipe')}"
    except (ImportError, dist.PackageNotFoundError) as exc:
        raise _err("DEPENDENCY_MISSING", "Instale las dependencias de seguimiento "
                   "(requirements-tracking.lock)") from exc

    def create():
        try:
            pose = PoseAdapter(loaded["pose"][0], cfg["actor_candidates"], cfg["min_confidence"]) \
                if "pose" in loaded else None
            hands = HandsAdapter(loaded["hands"][0], cfg["min_confidence"]) if "hands" in loaded else None
        except Exception as exc:  # el SDK lanza tipos variados al abrir un modelo
            raise _err("MODEL_INCOMPATIBLE", f"El SDK rechazó el modelo: {str(exc)[:300]}") from exc
        return pose, hands

    description = {"sdk": sdk, "models": {k: {f: v[1].get(f) for f in ("sha256", "source", "variant")}
                                          for k, v in loaded.items()}}
    verified = loaded.get("hands", (None, {}))[1].get("handedness_verified", False)
    return create, description, verified


def process_frame(bgr: np.ndarray, pose_model, hand_model, selector, associator, t_ms: int, t_s: float,
                  cfg: dict) -> tuple[dict, list]:
    """Un cuadro (ya sin espejo). Devuelve resultado asociado y todas las detecciones de manos."""
    height, width = bgr.shape[:2]
    infer = bgr
    if cfg["inference_width"] and width > cfg["inference_width"]:
        scale = cfg["inference_width"] / width
        infer = cv2.resize(bgr, (cfg["inference_width"], round(height * scale)), interpolation=cv2.INTER_AREA)
    rgb = np.ascontiguousarray(infer[:, :, ::-1])
    pose, ambiguous, poses = None, False, []
    if pose_model:
        poses = pose_model.detect(rgb, t_ms)
        index, ambiguous = selector.update(poses, t_s)
        pose = poses[index] if index >= 0 else None
    detections, assigned = [], [None, None]
    if hand_model:
        detections = hand_model.detect(rgb, t_ms)
        present = bool(poses)  # con alguien en cuadro no se asigna solo por etiqueta
        assigned = associator.assign(associator.deduplicate(detections), pose, present, t_s)
        if pose is not None and cfg["hand_roi"] != "off":
            extra = []
            for side in (0, 1):
                if cfg["hand_roi"] == "fallback" and assigned[side]:
                    continue
                roi = assoc.wrist_roi(pose, side, (width, height))
                if roi is None:
                    continue
                x, y, w, h = roi
                crop = bgr[y:y + h, x:x + w]  # siempre desde la resolución original
                if max(w, h) < cfg["roi_min_size"]:
                    factor = cfg["roi_min_size"] / max(w, h)
                    crop = cv2.resize(crop, None, fx=factor, fy=factor, interpolation=cv2.INTER_LINEAR)
                for det in hand_model.detect_crop(np.ascontiguousarray(crop[:, :, ::-1])):
                    extra.append(assoc.crop_to_frame(det, roi, (width, height)))
            if extra:
                detections = detections + extra
                assigned = associator.assign(associator.deduplicate(detections), pose, present, t_s)
        associator.commit(assigned, t_s)
    status = store.FRAME_AMBIGUOUS if ambiguous else \
        (store.FRAME_NO_PERSON if pose_model and pose is None else store.FRAME_OK)
    return {"pose": pose, "hands": assigned, "status": status}, detections


def _fill(data: dict, row: int, result: dict, cfg: dict) -> None:
    data["frame_status"][row] = result["status"]
    pose = result["pose"]
    if pose is not None:
        data["body_xy"][row], data["body_z"][row] = pose.xy, pose.z
        data["body_world_model"][row] = pose.world
        data["body_visibility"][row], data["body_presence"][row] = pose.visibility, pose.presence
        inside = np.all((pose.xy >= 0) & (pose.xy <= 1), axis=1)
        confident = np.nan_to_num(pose.visibility, nan=1.0) >= cfg["visibility_threshold"]
        data["body_valid"][row] = inside & confident & np.isfinite(pose.xy).all(axis=1)
        data["provenance_flags"][row, :33] = store.OBSERVED | np.where(data["body_valid"][row], 0,
                                                                        store.BELOW_THRESHOLD).astype(np.uint8)
    for side, item in enumerate(result["hands"]):
        if not item:
            continue
        det, method = item
        data["hands_xy"][row, side], data["hands_z"][row, side] = det.xy, det.z
        data["hands_world_model"][row, side] = det.world
        data["hands_valid"][row, side] = np.all((det.xy >= 0) & (det.xy <= 1), axis=1)
        data["hand_handedness_score"][row, side] = det.score
        data["hand_assignment"][row, side] = method
        flags = store.OBSERVED | (store.FROM_ROI if det.source == "roi" else 0) | \
            {assoc.ASSIGN_TEMPORAL: store.ASSIGNED_TEMPORAL, assoc.ASSIGN_LABEL: store.ASSIGNED_LABEL}.get(method, 0)
        start = 33 + 21 * side
        data["provenance_flags"][row, start:start + 21] = flags


def _raw_arrays(raw: list[tuple[int, object, int]]) -> dict:
    """Todas las detecciones de manos, asignadas o no."""
    stack = lambda values, shape: np.asarray(values, np.float32).reshape((len(raw), *shape))
    return {"frame_index": np.asarray([r for r, _, _ in raw], np.int32),
            "xy": stack([d.xy for _, d, _ in raw], (21, 2)), "z": stack([d.z for _, d, _ in raw], (21,)),
            "world_model": stack([d.world for _, d, _ in raw], (21, 3)),
            "label_is_left": np.asarray([d.label == "Left" for _, d, _ in raw], np.bool_),
            "score": np.asarray([d.score for _, d, _ in raw], np.float32),
            "from_roi": np.asarray([d.source == "roi" for _, d, _ in raw], np.bool_),
            "assigned_side": np.asarray([s for _, _, s in raw], np.int8)}


class _RawSpool:
    """Detecciones sin asignar: se vuelcan a disco cada `block` cuadros en tomas largas."""

    def __init__(self, directory: Path | None, block: int):
        self.directory, self.block, self.items, self.parts, self.start = directory, block, [], [], 0

    def add(self, row: int, items: list) -> None:
        self.items += items
        if self.directory and row - self.start >= self.block:
            self.flush()
            self.start = row

    def flush(self) -> None:
        path = self.directory / f"raw_{len(self.parts):05d}.npz"
        np.savez(path, **_raw_arrays(self.items))
        self.parts.append(path)
        self.items = []

    def arrays(self) -> dict:
        if not self.parts:
            return _raw_arrays(self.items)
        self.flush()
        result = {}
        for name, empty in _raw_arrays([]).items():
            sizes = []
            for path in self.parts:
                with np.load(path, allow_pickle=False) as part:
                    sizes.append(len(part[name]))
            merged = np.lib.format.open_memmap(self.directory / f"all_{name}.npy", "w+", empty.dtype,
                                               (sum(sizes), *empty.shape[1:]))
            at = 0
            for path, size in zip(self.parts, sizes):
                with np.load(path, allow_pickle=False) as part:
                    merged[at:at + size] = part[name]
                at += size
            result[name] = merged
        return result


def _track_camera(session, camera: dict, cfg: dict, create, verified: bool, job, progress, temp: Path | None) -> dict:
    cid = camera["camera_id"]
    times = load_times(session.path(camera["timestamps"]))
    setting = cfg["cameras"].get(cid, {})
    mirrored, hint = bool(setting.get("mirrored", False)), setting.get("actor_hint")
    stride = setting.get("frame_stride", cfg["frame_stride"])
    data = store.empty(times, temp)
    pose_model, hand_model = create()  # instancias nuevas: reinicia el estado temporal por fuente
    cap = cv2.VideoCapture(str(session.path(camera["video"])))
    raw, elapsed = _RawSpool(temp, cfg["block_frames"]), []
    try:
        cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
        selector = associator = None
        size, previous_ms = None, -1
        for row, t_ns in enumerate(times.tolist()):
            if job.cancel_event.is_set():
                raise MocapError("CANCELLED", "Seguimiento cancelado", stage="tracking")
            if row % stride:
                if not cap.grab():
                    raise _err("VIDEO_MISMATCH", "El vídeo tiene menos cuadros que el sidecar", camera_id=cid)
                continue
            ok, frame = cap.read()
            if not ok:
                raise _err("VIDEO_MISMATCH", "No se pudo decodificar un cuadro del sidecar", camera_id=cid,
                           frame=row)
            if size is None:
                size = (frame.shape[1], frame.shape[0])
                selector = assoc.ActorSelector(size, hint)
                associator = assoc.HandAssociator(size, True, verified)
            if mirrored:
                frame = cv2.flip(frame, 1)
            t_ms = max(previous_ms + 1, round(t_ns / 1e6))  # estrictamente creciente para el SDK
            previous_ms = t_ms
            start = time.perf_counter()
            result, detections = process_frame(frame, pose_model, hand_model, selector, associator, t_ms,
                                               t_ns / 1e9, cfg)
            elapsed.append((time.perf_counter() - start) * 1000)
            _fill(data, row, result, cfg)
            sides = {id(item[0]): side for side, item in enumerate(result["hands"]) if item}
            raw.add(row, [(row, det, sides.get(id(det), -1)) for det in detections])
            progress(cid)
        if cap.grab():
            raise _err("VIDEO_MISMATCH", "El vídeo tiene más cuadros que el sidecar", camera_id=cid)
    finally:
        cap.release()
        for model in (pose_model, hand_model):
            if model:
                model.close()
    store.save(session.dir / "tracking" / f"{cid}.landmarks.npz", data)
    np.savez_compressed(session.dir / "tracking" / f"{cid}.hand_detections.npz", **raw.arrays())
    quality = camera_quality(data, size, elapsed)
    agree, disagree = associator.label_agree, associator.label_disagree
    quality["handedness"] = {"convention_verified": verified, "label_agrees_with_wrist": agree,
                             "label_disagrees_with_wrist": disagree,
                             "suspect_inversion": disagree > agree and agree + disagree >= 10}
    return {"quality": quality, "width": size[0], "height": size[1], "mirrored": mirrored, "actor_hint": hint}


def run_tracking(session, config: dict, job, factory=default_factory) -> dict:
    cfg = config
    create, description, verified = factory(cfg)
    cameras = [c for c in session.data["cameras"] if c["status"] in ("ok", "partial") and c["video"]]
    if not cameras:
        raise _err("SESSION_STATE", "No hay vídeos utilizables")
    if unknown := set(cfg["cameras"]) - {c["camera_id"] for c in cameras}:
        raise _err("CONFIG_INVALID", f"Cámaras desconocidas en tracking.cameras: {sorted(unknown)}")
    folder = session.dir / "tracking"
    folder.mkdir(exist_ok=True)
    def processed(camera: dict) -> int:
        stride = cfg["cameras"].get(camera["camera_id"], {}).get("frame_stride", cfg["frame_stride"])
        return len(range(0, camera["frames"], stride))

    total = sum(processed(c) for c in cameras)
    configured = session.config.get("project", {}).get("temp_dir", "")
    temp_root = Path(configured) if configured else session.dir / "tmp"
    done = [0, 0.0]

    def progress(camera_id: str) -> None:
        done[0] += 1
        if time.monotonic() - done[1] >= 1.0 or done[0] == total:
            done[1] = time.monotonic()
            job.emit("job.progress", "TRACKING_FRAME_BATCH", "Procesando observaciones",
                     progress={"completed": done[0], "total": total, "unit": "frames"},
                     details={"camera_id": camera_id})

    session.invalidate("tracking")

    def one(camera: dict) -> tuple[str, dict, bool]:
        cid = camera["camera_id"]
        key = sha256_json({
            "algorithm": ALGORITHM, "video": sha256_file(session.path(camera["video"])),
            "timestamps": sha256_file(session.path(camera["timestamps"])), "model": description,
            "verified": verified, "camera": cfg["cameras"].get(cid, {}),
            "config": {k: v for k, v in cfg.items() if k not in
                       ("cameras", "model_dir", "max_workers", "save_debug_overlay", "overlay_every",
                        "block_frames")}})
        meta_path = folder / f"{cid}.meta.json"
        names = [f"{cid}.landmarks.npz", f"{cid}.hand_detections.npz"]
        if meta_path.exists():
            meta = read_json(meta_path)
            if meta.get("fingerprint") == key and all(
                    (folder / n).is_file() and sha256_file(folder / n) == meta["outputs"][n] for n in names):
                done[0] += processed(camera)
                job.emit("job.progress", "CACHE_HIT", "Observaciones vigentes reutilizadas",
                         details={"camera_id": cid})
                return cid, meta, True
            meta_path.unlink()
        temp = None
        if camera["frames"] > cfg["block_frames"]:  # carpeta propia: es lo único que se borra
            temp_root.mkdir(parents=True, exist_ok=True)
            temp = Path(tempfile.mkdtemp(prefix="mocap_tmp_", dir=temp_root))
        try:
            meta = _track_camera(session, camera, cfg, create, verified, job, progress, temp)
        finally:
            if temp:
                shutil.rmtree(temp, ignore_errors=True)
        meta.update(fingerprint=key, outputs={n: sha256_file(folder / n) for n in names})
        write_json(meta_path, meta)  # cada cámara terminada queda recuperable
        return cid, meta, False

    if cfg["max_workers"] > 1 and len(cameras) > 1:
        with ThreadPoolExecutor(cfg["max_workers"]) as pool:
            results = list(pool.map(one, cameras))
    else:
        results = [one(camera) for camera in cameras]

    outputs = []
    if cfg["save_debug_overlay"]:
        for camera in cameras:
            cid = camera["camera_id"]
            meta = next(m for c, m, _ in results if c == cid)
            render_overlay(session.path(camera["video"]), store.load(folder / f"{cid}.landmarks.npz"),
                           folder / f"{cid}.overlay.avi", cfg["overlay_every"], camera["nominal_fps"],
                           meta["mirrored"])
            outputs.append(f"tracking/{cid}.overlay.avi")

    record = {
        "schema_version": SCHEMA_VERSION, "model": description, "parameters": cfg,
        "coordinates": {"xy": "normalizado [0,1] sobre la imagen sin espejo; x derecha, y abajo",
                        "to_pixels": "u = x*width - 0.5, v = y*height - 0.5",
                        "z": "escala relativa del SDK; NO es profundidad métrica",
                        "world_model": "metros estimados por el modelo; origen en caderas (cuerpo) o centro de "
                                       "cada mano; no comparten sistema entre sí ni entre cámaras",
                        "mirrored_source": "si mirrored=true, x_archivo = 1 - x"},
        "joints": {"body": "MediaPipe Pose, 33 (índices impares 11..31 = izquierda anatómica)",
                   "hand": "MediaPipe Hands, 21", "hand_axis": ["left", "right"]},
        "source_confidence": {"body": "visibility/presence por punto", "hand": "solo lateralidad global"},
        "cameras": {cid: {"width": m["width"], "height": m["height"], "mirrored": m["mirrored"],
                          "actor_hint": m["actor_hint"], "landmarks": f"tracking/{cid}.landmarks.npz",
                          "hand_detections": f"tracking/{cid}.hand_detections.npz"} for cid, m, _ in results},
    }
    validate(record, "landmark_metadata")
    write_json(folder / "metadata.json", record)
    write_json(folder / "quality.json", {"schema_version": SCHEMA_VERSION,
                                         "cameras": {cid: m["quality"] for cid, m, _ in results}})
    for cid, _, _ in results:
        outputs += [f"tracking/{cid}.landmarks.npz", f"tracking/{cid}.hand_detections.npz"]
    session.publish_stage("tracking", "succeeded", ["tracking/metadata.json", "tracking/quality.json", *outputs],
                          parameters=cfg, model=description)
    return {"cameras": {cid: {"cached": cached, "no_person": m["quality"]["no_person"],
                              "left_hand": m["quality"]["hands"]["left"]["detected_fraction"],
                              "right_hand": m["quality"]["hands"]["right"]["detected_fraction"],
                              "suspect_inversion": m["quality"]["handedness"]["suspect_inversion"]}
                        for cid, m, cached in results}}
