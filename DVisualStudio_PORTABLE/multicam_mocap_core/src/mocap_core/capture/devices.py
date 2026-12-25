"""Enumeración acotada y sondeo (en subproceso, con timeout real) de cámaras."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from ..errors import MocapError
from .backend import BACKENDS, OpenCVCameraSource, SyntheticSource, default_backends
from .clock import Clock

MAX_FALLBACK_INDEX = 4


def _device(backend: str, index: int, name: str | None, path: str | None, vid=None, pid=None) -> dict:
    stable = bool(path)
    key = hashlib.sha1(path.encode("utf-8", "replace")).hexdigest()[:10] if stable else str(index)
    return {"device_id": f"{backend}:{key}", "backend": backend, "index": index, "name": name,
            "system_path": path or None, "vid": vid, "pid": pid, "stable_id": stable,
            # MSMF y DirectShow dan la misma ruta salvo el GUID de interfaz final.
            "physical_id": (path or f"index:{index}").lower().split("#{")[0], "available": None, "capabilities": None}


def list_devices() -> list[dict]:
    """No abre las cámaras: `available` es desconocido hasta sondear."""
    found: list[dict] = []
    for backend in default_backends():
        try:
            from cv2_enumerate_cameras import enumerate_cameras
            for cam in enumerate_cameras(BACKENDS[backend]):
                found.append(_device(backend, cam.index, cam.name, cam.path, cam.vid, cam.pid))
        except (ImportError, NotImplementedError, OSError):
            continue
    if not found and sys.platform != "linux":
        # Sin enumerador: índices candidatos no verificados, lista acotada.
        backend = default_backends()[0]
        found = [_device(backend, i, None, None) for i in range(MAX_FALLBACK_INDEX)]
    ids: dict[str, int] = {}
    for dev in found:  # rutas repetidas: desambiguar y marcar como no estables
        ids[dev["device_id"]] = ids.get(dev["device_id"], 0) + 1
    for dev in found:
        if ids[dev["device_id"]] > 1:
            dev["device_id"] += f"#{dev['index']}"
            dev["stable_id"] = False
    return found


def resolve(device_id: str, devices: list[dict] | None = None) -> dict:
    """Nunca sustituye una cámara por otra: si el id no existe, falla."""
    devices = list_devices() if devices is None else devices
    for dev in devices:
        if dev["device_id"] == device_id:
            return dev
    raise MocapError("DEVICE_NOT_FOUND", "La cámara solicitada no está presente; vuelva a listar y confirme",
                     stage="capture", recoverable=True,
                     context={"device_id": device_id, "present": [d["device_id"] for d in devices]})


def make_source(device_id: str, settings: dict, clock: Clock, devices: list[dict] | None = None):
    if device_id.startswith("synthetic:"):
        return SyntheticSource(device_id, settings, clock)
    dev = resolve(device_id, devices)
    return OpenCVCameraSource(device_id, dev["backend"], dev["index"], settings)


def check_distinct(device_ids: list[str], devices: list[dict] | None = None) -> None:
    real = [d for d in device_ids if not d.startswith("synthetic:")]
    if len(real) < 2:
        return
    devices = list_devices() if devices is None else devices
    physical = [resolve(d, devices)["physical_id"] for d in real]
    if len(set(physical)) != len(physical):
        raise MocapError("DEVICE_DUPLICATE", "Dos ids apuntan al mismo dispositivo físico (p. ej. por dos "
                         "backends)", stage="capture", recoverable=True, context={"device_ids": real})


def probe_device(device_id: str, requested: dict, timeout_s: float = 15.0, measure_frames: int = 30) -> dict:
    """Abre la cámara en un proceso aparte para que un controlador colgado no bloquee ni retenga nada."""
    payload = json.dumps({"device_id": device_id, "settings": requested, "frames": measure_frames})
    try:
        proc = subprocess.run([sys.executable, "-m", "mocap_core.capture.devices"], input=payload,
                              capture_output=True, text=True, timeout=timeout_s,
                              cwd=Path(__file__).resolve().parents[2],creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except subprocess.TimeoutExpired as exc:
        raise MocapError("DEVICE_TIMEOUT", f"El sondeo superó {timeout_s} s", stage="capture",
                         recoverable=True, context={"device_id": device_id}) from exc
    try:
        reply = json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise MocapError("DEVICE_PROBE_CRASHED", "El proceso de sondeo terminó sin respuesta", stage="capture",
                         recoverable=True, context={"exit_code": proc.returncode}) from exc
    if "error" in reply:
        err = reply["error"]
        raise MocapError(err["code"], err["message"], stage=err["stage"], recoverable=err["recoverable"],
                         context=err["context"])
    return reply


def _probe_worker() -> None:
    request = json.load(sys.stdin)
    clock, source = Clock(), None
    try:
        source = make_source(request["device_id"], request["settings"], clock)
        info = source.open()
        times = []
        for _ in range(request["frames"]):
            frame, _pts = source.read()
            if frame is None:
                break
            times.append(clock.now_ns())
        span = (times[-1] - times[0]) / 1e9 if len(times) > 1 else 0
        reply = {"device_id": request["device_id"], "available": True, **info,
                 "measured_fps": round((len(times) - 1) / span, 2) if span > 0 else None,
                 "measured_frames": len(times), "requested": {k: request["settings"][k]
                                                              for k in ("width", "height", "fps", "fourcc")}}
    except MocapError as exc:
        reply = {"error": exc.to_dict()}
    finally:
        if source:
            source.release()
    print(json.dumps(reply))


if __name__ == "__main__":
    _probe_worker()
