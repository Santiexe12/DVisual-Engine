"""Diagnóstico del entorno sin abrir cámaras ni usar la red."""
from __future__ import annotations

import platform
import shutil
import struct
import sys
from importlib import metadata

from . import __version__
from .errors import MocapError

OPENCV_DISTS = ("opencv-python", "opencv-contrib-python", "opencv-python-headless",
                "opencv-contrib-python-headless")


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def run_doctor(output_root: str = ".") -> dict:
    warnings: list[str] = []
    packages = {n: _version(n) for n in ("numpy", "jsonschema", "cv2-enumerate-cameras", "mediapipe", *OPENCV_DISTS)}
    installed = [n for n in OPENCV_DISTS if packages[n]]
    if len(installed) > 1:
        warnings.append(f"Varias distribuciones exportan cv2 ({', '.join(installed)}): deje solo una")
    if struct.calcsize("P") != 8:
        warnings.append("Se requiere Python de 64 bits")
    mjpg, devices = False, []
    try:
        import cv2
        import tempfile
        from pathlib import Path
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "t.avi")
            writer = cv2.VideoWriter(path, cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*"MJPG"), 30, (64, 64))
            writer.write(np.zeros((64, 64, 3), np.uint8))
            writer.release()
            cap = cv2.VideoCapture(path)
            mjpg = cap.read()[0]
            cap.release()
        from .capture.devices import list_devices
        devices = list_devices()
    except Exception as exc:  # el diagnóstico informa, no revienta
        warnings.append(f"OpenCV no operativo: {exc}")
    if not mjpg:
        warnings.append("No se puede escribir/leer MJPG AVI: la captura no funcionará")
    if not shutil.which("ffprobe"):
        warnings.append("ffprobe no está en PATH: la importación usará tiempos aproximados")
    if not devices:
        warnings.append("No se detectan cámaras (se pueden importar vídeos)")
    from .tracking import models
    model_status = models.status(models.model_dir())
    for kind, item in model_status.items():
        if not item["available"] or not packages["mediapipe"]:
            warnings.append(f"Seguimiento '{kind}' no disponible (ver `models status`)")
    from .export import blender_runner
    try:
        blender = dict(zip(("path", "version"), blender_runner.require()))
    except MocapError as exc:
        blender = None
        warnings.append(f"Exportación FBX no disponible: {exc.message}")
    blender_ok = blender is not None
    return {
        "blender": blender,
        "core_version": __version__, "python": platform.python_version(), "os": platform.platform(),
        "machine": platform.processor() or platform.machine(), "executable_bits": struct.calcsize("P") * 8,
        "packages": packages, "ffmpeg": shutil.which("ffmpeg"), "ffprobe": shutil.which("ffprobe"),
        "free_disk_mb": int(shutil.disk_usage(output_root).free / 1e6), "python_prefix": sys.prefix,
        "capabilities": {"camera_available": bool(devices), "mjpg_avi": mjpg, "pose_model_available": model_status["pose"]["available"],
                         "hand_model_available": model_status["hands"]["available"], "calibration_valid": False,
                         "blender_available": blender_ok, "supports_fbx": blender_ok},
        "devices_detected": len(devices), "warnings": warnings,
    }
