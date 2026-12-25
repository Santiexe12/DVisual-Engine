"""Fuentes de fotogramas: webcam (OpenCV) y sintética."""
from __future__ import annotations

import os
import sys

# Evita aperturas de decenas de segundos en algunos controladores MSMF.
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from ..errors import MocapError  # noqa: E402
from .clock import Clock  # noqa: E402

BACKENDS = {"msmf": cv2.CAP_MSMF, "dshow": cv2.CAP_DSHOW, "v4l2": cv2.CAP_V4L2, "any": cv2.CAP_ANY}


def default_backends() -> list[str]:
    return {"win32": ["msmf", "dshow"], "linux": ["v4l2"]}.get(sys.platform, ["any"])


def fourcc_text(value: float) -> str | None:
    code = int(value)
    text = "".join(chr((code >> 8 * k) & 0xFF) for k in range(4))
    return text if code > 0 and text.isprintable() else None


def _fail(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="capture", recoverable=True, context=context)


class OpenCVCameraSource:
    """Cada instancia pertenece a un único hilo, que la abre, lee y libera."""

    timestamp_source = "host_arrival"

    def __init__(self, device_id: str, backend: str, index: int, settings: dict):
        self.device_id, self.backend, self.index, self.settings = device_id, backend, index, settings
        self._cap = None

    def open(self) -> dict:
        cfg = self.settings
        cap = cv2.VideoCapture(self.index, BACKENDS[self.backend])
        self._cap = cap
        if not cap.isOpened():
            self.release()
            raise _fail("DEVICE_OPEN_FAILED", "No se pudo abrir la cámara (ocupada por otra aplicación, "
                        "permiso de cámara denegado, desconectada o backend no soportado)",
                        device_id=self.device_id, backend=self.backend)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*cfg["fourcc"]))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg["width"])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg["height"])
        cap.set(cv2.CAP_PROP_FPS, cfg["fps"])
        controls = self._lock_controls() if cfg["lock_controls"] else {"requested": False}
        ok, frame = False, None
        for _ in range(5):  # calentamiento: los primeros cuadros pueden venir vacíos
            ok, frame = cap.read()
            if ok and frame is not None:
                break
        if not ok or frame is None:
            self.release()
            raise _fail("DEVICE_NO_FRAMES", "La cámara abre pero no entrega imagen (ocupada, permisos o "
                        "formato no soportado)", device_id=self.device_id)
        fps = cap.get(cv2.CAP_PROP_FPS)
        return {"width": frame.shape[1], "height": frame.shape[0],
                "fps": float(fps) if 1 <= fps <= 240 else float(cfg["fps"]),
                "fps_reported_by_driver": float(fps),
                "fourcc": fourcc_text(cap.get(cv2.CAP_PROP_FOURCC)), "backend": self.backend,
                "controls": controls}

    def _lock_controls(self) -> dict:
        """'confirmed' solo si el controlador acepta el valor y la relectura coincide."""
        cap, result = self._cap, {"requested": True}

        def apply(name: str, prop: int, value: float) -> None:
            accepted = cap.set(prop, value)
            read = cap.get(prop)
            state = "confirmed" if accepted and abs(read - value) < 1e-3 else \
                ("unconfirmed" if accepted else "unsupported")
            result[name] = {"state": state, "requested_value": value, "read_value": read}

        exposure = cap.get(cv2.CAP_PROP_EXPOSURE)
        apply("autofocus_off", cv2.CAP_PROP_AUTOFOCUS, 0)
        apply("auto_wb_off", cv2.CAP_PROP_AUTO_WB, 0)
        # El valor de "exposición manual" depende del backend.
        apply("auto_exposure_off", cv2.CAP_PROP_AUTO_EXPOSURE, 1 if self.backend == "v4l2" else 0.25)
        apply("exposure_fixed", cv2.CAP_PROP_EXPOSURE, exposure)
        return result

    def read(self):
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return None, None
        return frame, None  # OpenCV no ofrece un timestamp de hardware fiable

    exhausted = False

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class SyntheticSource:
    """id: synthetic:fps=30,width=320,height=240,offset_ms=0,frames=0,fail_after=0,stall_after=0,name=a"""

    timestamp_source = "host_arrival"

    def __init__(self, device_id: str, settings: dict, clock: Clock):
        self.device_id, self.clock = device_id, clock
        params = {"fps": settings["fps"], "width": settings["width"], "height": settings["height"],
                  "offset_ms": 0, "frames": 0, "fail_after": 0, "stall_after": 0}
        spec = device_id.partition(":")[2]
        for part in filter(None, spec.split(",")):
            key, _, value = part.partition("=")
            if key == "name":
                continue
            if key not in params:
                raise _fail("DEVICE_NOT_FOUND", f"Parámetro sintético desconocido: {key}")
            params[key] = float(value)
        self.p = params
        self.count = 0
        self.released = False
        self.exhausted = False
        self._start = 0

    def open(self) -> dict:
        self._start = 0
        return {"width": int(self.p["width"]), "height": int(self.p["height"]), "fps": float(self.p["fps"]),
                "fps_reported_by_driver": float(self.p["fps"]), "fourcc": None, "backend": "synthetic",
                "controls": {"requested": False}}

    def read(self):
        p = self.p
        if p["frames"] and self.count >= p["frames"]:
            self.exhausted = True
            return None, None
        if p["fail_after"] and self.count >= p["fail_after"]:
            return None, None
        if p["stall_after"] and self.count >= p["stall_after"]:
            self.clock.sleep_until(self.clock.now_ns() + 3_600_000_000_000)
        if not self._start:
            self._start = self.clock.now_ns() + int(p["offset_ms"] * 1e6)
        self.clock.sleep_until(self._start + int(self.count * 1e9 / p["fps"]))
        frame = np.zeros((int(p["height"]), int(p["width"]), 3), np.uint8)
        x = (self.count * 7) % max(1, frame.shape[1] - 20)
        frame[10:30, x:x + 20] = 255
        self.count += 1
        return frame, int((self.count - 1) * 1e9 / p["fps"])

    def release(self) -> None:
        self.released = True
