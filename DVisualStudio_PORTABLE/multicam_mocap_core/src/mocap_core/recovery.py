"""Recuperación de sesiones cuyo proceso terminó a medias (corte de luz, cierre forzado)."""
from __future__ import annotations

import csv
import shutil

import cv2

from . import SCHEMA_VERSION
from .capture.recorder import count_frames
from .jobs import utc_now
from .paths import read_json, replace, session_lock, write_json
from .schema import validate

LIVE_STATES = ("queued", "running", "stopping")


def _rows(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        # una fila cortada por el apagón no tiene todos los campos
        return [r for r in csv.DictReader(fh) if r.get("uncertainty_ns") not in (None, "")]


def _recover_camera(folder, camera_id: str) -> dict:
    video, sidecar = folder / f"{camera_id}.partial.avi", folder / f"{camera_id}.partial.csv"
    rows = _rows(sidecar)
    source = cv2.VideoCapture(str(video))
    writer, written, size = None, 0, (0, 0)
    fps = source.get(cv2.CAP_PROP_FPS) or 30.0
    temporary = folder / f"{camera_id}.recovering.avi"
    try:
        # se reescribe para dejar un índice válido y exactamente un cuadro por fila; el .partial se conserva
        while written < len(rows):
            ok, frame = source.read()
            if not ok:
                break
            if writer is None:
                size = (frame.shape[1], frame.shape[0])
                writer = cv2.VideoWriter(str(temporary), cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
            writer.write(frame)
            written += 1
    finally:
        source.release()
        if writer is not None:
            writer.release()
    if not written or count_frames(temporary) != (written, True):
        temporary.unlink(missing_ok=True)
        return {"status": "failed", "frames": 0}
    replace(temporary, folder / f"{camera_id}.avi")
    rows = rows[:written]
    with open(folder / f"{camera_id}.timestamps.csv", "w", newline="", encoding="utf-8") as fh:
        out = csv.DictWriter(fh, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)
    return {"status": "partial", "frames": written, "width": size[0], "height": size[1], "nominal_fps": fps,
            "timestamp_source": rows[0]["timestamp_source"]}


def recover_session(session) -> dict:
    """Solo actúa si ningún proceso tiene la sesión bloqueada. Nunca borra capturas."""
    actions: list[str] = []
    with session_lock(session.dir):
        for path in sorted((session.dir / "logs" / "jobs").glob("*.json")):
            status = read_json(path)
            if status.get("state") in LIVE_STATES:
                status.update(state="failed", updated_utc=utc_now(), error={
                    "code": "INTERRUPTED", "message": "El proceso terminó sin cerrar el trabajo",
                    "stage": status.get("stage", ""), "recoverable": True, "context": {}})
                write_json(path, status)
                actions.append(f"trabajo {status.get('stage')} marcado como interrumpido")
        temporary = session.dir / "tmp"
        for old in temporary.glob("mocap_tmp_*") if temporary.is_dir() else ():
            shutil.rmtree(old, ignore_errors=True)
            actions.append(f"temporal eliminado: {old.name}")
        state = session.data["state"]
        if state == "importing":
            session.update(state="failed")
            actions.append("importación incompleta: vuelva a importar los vídeos originales")
        elif state == "recording":
            actions += _recover_recording(session)
    return {"session_id": session.id, "state": session.data["state"], "actions": actions}


def _recover_recording(session) -> list[str]:
    folder = session.dir / "capture"
    devices = {c["camera_id"]: c["device_id"] for c in session.config["cameras"]}
    cameras, actions = [], []
    for camera_id, device in devices.items():
        if (folder / f"{camera_id}.partial.avi").is_file() and (folder / f"{camera_id}.partial.csv").is_file():
            item = _recover_camera(folder, camera_id)
        elif (folder / f"{camera_id}.avi").is_file() and (folder / f"{camera_id}.timestamps.csv").is_file():
            rows = _rows(folder / f"{camera_id}.timestamps.csv")
            count, ok = count_frames(folder / f"{camera_id}.avi")
            item = {"status": "partial", "frames": count, "width": int(rows[0]["width"]),
                    "height": int(rows[0]["height"]), "nominal_fps": session.config["capture"]["fps"],
                    "timestamp_source": rows[0]["timestamp_source"]} if ok and count == len(rows) else \
                {"status": "failed", "frames": 0}
        else:
            item = {"status": "failed", "frames": 0}
        good = item["status"] == "partial"
        cameras.append({"camera_id": camera_id, "device_id": device, "status": item["status"],
                        "video": f"capture/{camera_id}.avi" if good else None,
                        "timestamps": f"capture/{camera_id}.timestamps.csv" if good else None,
                        "frames": item["frames"], "width": item.get("width", 0), "height": item.get("height", 0),
                        "nominal_fps": item.get("nominal_fps", 0.0),
                        "timestamp_source": item.get("timestamp_source", "none")})
        actions.append(f"{camera_id}: {item['frames']} cuadros recuperados")
    usable = [c for c in cameras if c["video"]]
    session.update(cameras=cameras, state="partial" if usable else "failed")
    if usable:
        duration = 0.0
        for camera in usable:
            times = [int(r["t_relative_ns"]) for r in _rows(folder / f"{camera['camera_id']}.timestamps.csv")]
            duration = max(duration, (times[-1] - times[0]) / 1e9)
        report = {"schema_version": SCHEMA_VERSION, "kind": "recovered", "duration_s": round(duration, 3),
                  "cameras": {c["camera_id"]: {**c, "frames_written": c["frames"], "verified": bool(c["video"])}
                              for c in cameras},
                  "warnings": ["Toma recuperada tras una interrupción: recomprimida, puede faltar el final"]}
        validate(report, "capture_report")
        write_json(folder / "capture_report.json", report)
        session.publish_stage("capture", "partial", ["capture/capture_report.json"] + [
            c[k] for c in usable for k in ("video", "timestamps")])
    return actions
