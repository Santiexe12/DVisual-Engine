"""Grabación multicámara: un productor y un escritor por cámara con cola acotada.

Los archivos se escriben como *.partial.* y solo se renombran tras verificar que el número de
fotogramas decodificables coincide con las filas del sidecar.
"""
from __future__ import annotations

import collections
import csv
import shutil
import threading
from pathlib import Path

import cv2
import numpy as np

from .. import SCHEMA_VERSION
from ..errors import MocapError
from ..paths import replace, write_json
from ..schema import validate
from .backend import BACKENDS  # noqa: F401  (fija variables de entorno de OpenCV)
from .clock import Clock

CSV_FIELDS = ["camera_id", "frame_index", "t_monotonic_ns", "t_relative_ns", "source_pts_ns",
              "width", "height", "valid", "status", "timestamp_source", "uncertainty_ns"]
DROP_FIELDS = ["camera_id", "capture_index", "t_monotonic_ns", "t_relative_ns", "reason"]
MJPG_BYTES_PER_PIXEL = 0.3  # estimación conservadora para reservar disco


def count_frames(path: Path) -> tuple[int, bool]:
    """Fotogramas demultiplexables y si el primero y el último decodifican."""
    cap = cv2.VideoCapture(str(path))
    try:
        count, first_ok = 0, False
        while cap.grab():
            if count == 0:
                first_ok = cap.retrieve()[0]
            count += 1
        last_ok = False
        if count:
            cap.set(cv2.CAP_PROP_POS_FRAMES, count - 1)
            last_ok = cap.read()[0]
        return count, first_ok and last_ok
    finally:
        cap.release()


class CameraChannel:
    def __init__(self, camera_id: str, source, capacity: int, policy: str):
        self.camera_id, self.source = camera_id, source
        self.capacity, self.policy = capacity, policy
        self.queue: collections.deque = collections.deque()
        self.cond = threading.Condition()
        self.opened = threading.Event()
        self.info: dict = {}
        self.error: MocapError | None = None
        self.producer_done = False
        self.captured = 0
        self.written = 0
        self.last_frame_ns = 0
        self.first_ns: int | None = None
        self.end_ns: int | None = None
        self.times: list[int] = []
        self.drops: list[tuple[int, int, str]] = []  # (índice de captura, t, motivo)
        self.max_queue = 0
        self.preview: collections.deque = collections.deque(maxlen=1)
        self.threads: list[threading.Thread] = []

    def fail(self, code: str, message: str) -> None:
        if not self.error:
            self.error = MocapError(code, message, stage="capture", recoverable=True,
                                    context={"camera_id": self.camera_id})

    def push(self, item: tuple) -> None:
        with self.cond:
            if len(self.queue) >= self.capacity:
                if self.policy == "drop_newest":
                    self.drops.append((item[0], item[1], "queue_full"))
                    return
                old = self.queue.popleft()
                self.drops.append((old[0], old[1], "queue_full"))
            self.queue.append(item)
            self.max_queue = max(self.max_queue, len(self.queue))
            self.cond.notify()


class Recorder:
    def __init__(self, session_dir: Path, sources: dict, config: dict, job, clock: Clock | None = None):
        self.dir = Path(session_dir) / "capture"
        self.cfg, self.job, self.clock = config["capture"], job, clock or Clock()
        self.channels = [CameraChannel(cid, src, self.cfg["max_queue_frames_per_camera"],
                                       self.cfg["drop_policy"]) for cid, src in sources.items()]
        self.start_event = threading.Event()
        self.halt = threading.Event()
        self.t0 = 0
        self.warnings: list[str] = []
        self.failure: MocapError | None = None

    # --- hilos ----------------------------------------------------------------
    def _produce(self, ch: CameraChannel) -> None:
        misses = 0
        try:
            ch.info = ch.source.open()
            ch.opened.set()
            self.start_event.wait()  # barrera lógica; no implica genlock
            while not self.halt.is_set() and not ch.error:  # apertura tardía o escritor caído
                frame, pts = ch.source.read()
                now = self.clock.now_ns()
                if frame is None:
                    if ch.source.exhausted:
                        break
                    misses += 1
                    if misses >= 10:
                        ch.fail("DEVICE_DISCONNECTED", "La cámara dejó de entregar fotogramas")
                        break
                    self.halt.wait(0.02)
                    continue
                misses = 0
                ch.last_frame_ns = now
                if self.halt.is_set():
                    break
                ch.push((ch.captured, now, pts, frame))
                ch.captured += 1
        except MocapError as exc:
            ch.error = exc
        except Exception as exc:  # fallo del controlador
            ch.fail("DEVICE_ERROR", f"{type(exc).__name__}: {exc}")
        finally:
            try:
                ch.source.release()
            finally:
                ch.end_ns = self.clock.now_ns()
                ch.producer_done = True
                ch.opened.set()
                with ch.cond:
                    ch.cond.notify_all()

    def _write(self, ch: CameraChannel) -> None:
        writer, csv_file = None, None
        size = (ch.info["width"], ch.info["height"])
        uncertainty = int(1e9 / ch.info["fps"])
        preview_every = int(1e9 / self.cfg["preview_fps"]) if self.cfg["preview_fps"] else 0
        next_preview = 0
        try:
            path = self.dir / f"{ch.camera_id}.partial.avi"
            writer = cv2.VideoWriter(str(path), cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*"MJPG"),
                                     ch.info["fps"], size)
            if not writer.isOpened():
                raise MocapError("WRITER_FAILED", "No se pudo abrir el escritor MJPG/AVI", stage="capture")
            csv_file = open(self.dir / f"{ch.camera_id}.partial.csv", "w", newline="", encoding="utf-8")
            rows = csv.writer(csv_file)
            rows.writerow(CSV_FIELDS)
            while True:
                with ch.cond:
                    while not ch.queue and not ch.producer_done:
                        ch.cond.wait(0.1)
                    if not ch.queue:
                        if ch.producer_done:
                            break
                        continue
                    index, t_ns, pts, frame = ch.queue.popleft()
                if self.halt.is_set() and self.cfg["stop_policy"] == "discard":
                    ch.drops.append((index, t_ns, "stop_discard"))
                    continue
                if (frame.shape[1], frame.shape[0]) != size or frame.dtype != np.uint8:
                    # VideoWriter descartaría en silencio un tamaño distinto.
                    ch.drops.append((index, t_ns, "format_changed"))
                    continue
                writer.write(frame)
                rows.writerow([ch.camera_id, ch.written, t_ns, t_ns - self.t0, "" if pts is None else pts,
                               size[0], size[1], 1, "ok", ch.source.timestamp_source, uncertainty])
                ch.times.append(t_ns)
                ch.first_ns = t_ns if ch.first_ns is None else ch.first_ns
                ch.written += 1
                if ch.written % 30 == 0:
                    csv_file.flush()
                if preview_every and t_ns >= next_preview:
                    width = min(self.cfg["preview_width"], size[0])
                    ch.preview.append(cv2.resize(frame, (width, max(1, width * size[1] // size[0])),
                                                 interpolation=cv2.INTER_AREA))
                    next_preview = t_ns + preview_every
        except MocapError as exc:
            ch.error = exc
        except OSError as exc:
            ch.fail("OUT_OF_DISK" if exc.errno == 28 else "WRITER_FAILED", str(exc))
        except Exception as exc:
            ch.fail("WRITER_FAILED", f"{type(exc).__name__}: {exc}")
        finally:
            if writer is not None:
                writer.release()
            if csv_file is not None:
                csv_file.close()

    # --- control --------------------------------------------------------------
    def _check_disk(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        try:
            probe = self.dir / ".write_test"
            probe.write_bytes(b"0" * 4096)
            probe.unlink()
        except OSError as exc:
            raise MocapError("OUTPUT_NOT_WRITABLE", str(exc), stage="capture") from exc
        cfg = self.cfg
        seconds = cfg["max_duration_s"] or 60
        rate = cfg["width"] * cfg["height"] * MJPG_BYTES_PER_PIXEL * cfg["fps"] * len(self.channels)
        need = rate * seconds + cfg["min_free_disk_mb"] * 1e6
        free = shutil.disk_usage(self.dir).free
        if free < need:
            raise MocapError("OUT_OF_DISK", "Espacio insuficiente para la toma", stage="capture",
                             recoverable=True, context={"free_mb": int(free / 1e6), "estimated_mb": int(need / 1e6),
                                                        "seconds_assumed": seconds})

    def _open_all(self) -> None:
        deadline = self.clock.now_ns() + int(self.cfg["open_timeout_s"] * 1e9)
        for ch in self.channels:
            thread = threading.Thread(target=self._produce, args=(ch,), daemon=True, name=f"cap-{ch.camera_id}")
            ch.threads.append(thread)
            thread.start()
        for ch in self.channels:
            while not ch.opened.wait(0.05):
                if self.job.cancel_event.is_set():
                    raise MocapError("CANCELLED", "Cancelado durante la apertura", stage="capture")
                if self.clock.now_ns() > deadline:
                    ch.fail("DEVICE_TIMEOUT", "La apertura superó el tiempo límite")
                    break
        failed = [ch for ch in self.channels if ch.error]
        for ch in failed:
            self._warn(ch.error.code, ch.error.message, camera_id=ch.camera_id)
        if failed and (len(failed) == len(self.channels) or self.cfg["on_camera_failure"] == "abort"):
            raise failed[0].error

    def _warn(self, code: str, message: str, **details) -> None:
        self.warnings.append(f"{code}: {message} {details}")
        self.job.warn(code, message, **details)

    def run(self) -> dict:
        """Bloquea hasta stop/cancel/duración/fin de fuentes. Devuelve el informe."""
        self._check_disk()
        try:
            self._open_all()
            active = [ch for ch in self.channels if not ch.error]
            self.t0 = self.clock.now_ns()
            for ch in active:
                ch.last_frame_ns = self.t0
                writer = threading.Thread(target=self._write, args=(ch,), daemon=True, name=f"wr-{ch.camera_id}")
                ch.threads.append(writer)
                writer.start()
            self.start_event.set()
            self._monitor(active)
        finally:
            if self.t0:
                self.job.state = "stopping"
                self.job.emit("job.progress", "CAPTURE_STOPPING", "Cerrando cámaras y escritores")
            self.halt.set()
            self.start_event.set()
            self._join()
        return self._finalize()

    def _monitor(self, active: list[CameraChannel]) -> None:
        reported: set[str] = set()
        last_report = self.t0
        while True:
            now = self.clock.now_ns()
            if self.job.stop_event.is_set() or self.job.cancel_event.is_set():
                return
            if self.cfg["max_duration_s"] and now - self.t0 >= self.cfg["max_duration_s"] * 1e9:
                return
            for ch in active:
                if not ch.producer_done and not ch.error and \
                        now - ch.last_frame_ns > self.cfg["stall_timeout_s"] * 1e9:
                    ch.fail("DEVICE_DISCONNECTED", "Sin fotogramas durante el tiempo límite")
                if ch.error and ch.camera_id not in reported:
                    reported.add(ch.camera_id)
                    self._warn(ch.error.code, ch.error.message, camera_id=ch.camera_id)
                    if self.cfg["on_camera_failure"] == "abort":
                        return
            if all(ch.producer_done or ch.error for ch in active):
                return
            if now - last_report >= 1e9:
                last_report = now
                if shutil.disk_usage(self.dir).free < self.cfg["min_free_disk_mb"] * 1e6:
                    self.failure = MocapError("OUT_OF_DISK", "Se alcanzó el margen mínimo de disco", stage="capture")
                    self._warn(self.failure.code, self.failure.message)
                    return
                self.job.emit("job.progress", "CAPTURE_PROGRESS", "Grabando", progress={
                    "completed": round((now - self.t0) / 1e9, 1),
                    "total": self.cfg["max_duration_s"] or None, "unit": "seconds"},
                    details={ch.camera_id: {"captured": ch.captured, "written": ch.written,
                                            "dropped": len(ch.drops)} for ch in active})
            self.job.stop_event.wait(0.05)

    def _join(self) -> None:
        for ch in self.channels:
            producer = ch.threads[0] if ch.threads else None
            if producer:
                producer.join(timeout=2.0)
                if producer.is_alive():
                    ch.fail("DEVICE_DISCONNECTED", "La lectura está bloqueada")
                    self._warn("HANDLE_NOT_RELEASED", "El controlador no respondió; la cámara se liberará al "
                               "cerrar el proceso", camera_id=ch.camera_id)
                    with ch.cond:
                        ch.producer_done = True
                        ch.cond.notify_all()
        for ch in self.channels:
            for writer in ch.threads[1:]:
                writer.join()  # nunca se abandona un escritor: el archivo quedaría sin cerrar

    def _finalize(self) -> dict:
        cancelled = self.job.cancel_event.is_set()
        cameras = {}
        for ch in self.channels:
            partial_video = self.dir / f"{ch.camera_id}.partial.avi"
            partial_csv = self.dir / f"{ch.camera_id}.partial.csv"
            with open(self.dir / f"{ch.camera_id}.dropped.csv", "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(DROP_FIELDS)
                writer.writerows([ch.camera_id, i, t, t - self.t0, why] for i, t, why in ch.drops)
            decodable, decodes = count_frames(partial_video) if partial_video.exists() else (0, False)
            verified = ch.written > 0 and decodes and decodable == ch.written
            if ch.written and not verified:
                ch.fail("WRITER_FAILED", f"Verificación fallida: {decodable} decodificables de {ch.written}")
                self._warn(ch.error.code, ch.error.message, camera_id=ch.camera_id)
            video, sidecar = partial_video.name, partial_csv.name
            if verified and not cancelled:
                video, sidecar = f"{ch.camera_id}.avi", f"{ch.camera_id}.timestamps.csv"
                replace(partial_video, self.dir / video)
                replace(partial_csv, self.dir / sidecar)
            if not ch.written:
                for leftover in (partial_video, partial_csv):
                    leftover.unlink(missing_ok=True)
                video = sidecar = None
            if not ch.written:
                status = "canceled" if cancelled else "failed"
            elif cancelled:
                status = "canceled"
            elif not verified:
                status = "failed"  # el .partial se conserva, nunca se anuncia como válido
            else:
                status = "partial" if ch.error or ch.drops or self.failure else "ok"
            intervals = np.diff(np.asarray(ch.times, np.int64)) / 1e6
            span = (ch.times[-1] - ch.times[0]) / 1e9 if len(ch.times) > 1 else 0
            cameras[ch.camera_id] = {
                "status": status, "verified": verified, "device_id": ch.source.device_id,
                "video": f"capture/{video}" if video else None,
                "timestamps": f"capture/{sidecar}" if sidecar else None,
                "frames_captured": ch.captured, "frames_written": ch.written, "frames_dropped": len(ch.drops),
                "drop_reasons": dict(collections.Counter(why for *_, why in ch.drops)),
                "max_queue_used": ch.max_queue, "negotiated": ch.info,
                "nominal_fps": ch.info.get("fps", 0.0), "width": ch.info.get("width", 0),
                "height": ch.info.get("height", 0),
                "effective_fps": round((len(ch.times) - 1) / span, 3) if span else None,
                "interval_ms": {"median": round(float(np.median(intervals)), 3),
                                "p95": round(float(np.percentile(intervals, 95)), 3),
                                "max": round(float(intervals.max()), 3)} if len(intervals) else None,
                "first_frame_offset_ms": None if ch.first_ns is None else round((ch.first_ns - self.t0) / 1e6, 3),
                "timestamp_source": ch.source.timestamp_source if ch.written else "none",
                "error": ch.error.to_dict() if ch.error else None,
            }
        ends = [t for ch in self.channels for t in ch.times[-1:]]
        report = {"schema_version": SCHEMA_VERSION, "kind": "live",
                  "duration_s": round((max(ends) - self.t0) / 1e9, 3) if ends else 0.0,
                  "cameras": cameras, "warnings": self.warnings, "drop_policy": self.cfg["drop_policy"],
                  "stop_policy": self.cfg["stop_policy"],
                  "timestamp_semantics": "Llegada del cuadro al proceso (perf_counter_ns), no exposición. "
                                         "uncertainty_ns = un periodo nominal (supuesto, no medido)."}
        validate(report, "capture_report")
        write_json(self.dir / "capture_report.json", report)
        return report

    def previews(self) -> dict[str, np.ndarray]:
        return {ch.camera_id: ch.preview[-1] for ch in self.channels if ch.preview}
