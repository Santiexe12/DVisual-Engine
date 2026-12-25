"""Importación de vídeos existentes preservando la fuente y sus timestamps."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from ..errors import MocapError
from ..paths import atomic_open, replace, sha256_file
from .recorder import CSV_FIELDS

EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".m4v", ".webm"}  # sin listas de reproducción


def _err(code: str, message: str, path: Path) -> MocapError:
    return MocapError(code, message, stage="import", recoverable=True, context={"file": path.name})


def check_source(path: Path) -> None:
    if not path.is_file():
        raise _err("INPUT_MISSING", "No existe el archivo de vídeo", path)
    if path.suffix.lower() not in EXTENSIONS:
        raise _err("INPUT_UNSUPPORTED", f"Extensión no admitida ({', '.join(sorted(EXTENSIONS))})", path)


def _ffprobe(path: Path, ffprobe: str, args: list[str]) -> dict:
    command = [ffprobe, "-v", "error", "-protocol_whitelist", "file", *args, "-of", "json", f"file:{path.resolve()}"]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=600,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except subprocess.TimeoutExpired as exc:
        raise _err("INPUT_CORRUPT", "ffprobe no terminó a tiempo", path) from exc
    if proc.returncode:
        raise _err("INPUT_CORRUPT", f"ffprobe rechazó el archivo: {proc.stderr.strip()[-200:]}", path)
    return json.loads(proc.stdout or "{}")


def probe_metadata(path: Path, ffprobe: str | None) -> tuple[dict, list[int | None] | None]:
    """Metadatos y PTS por cuadro en orden de presentación (None sin ffprobe)."""
    if not ffprobe:
        return {"ffprobe": False, "streams": None, "rotation_deg": None, "codec": None}, None
    info = _ffprobe(path, ffprobe, ["-show_streams", "-show_format"])
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if video is None:
        raise _err("INPUT_CORRUPT", "El archivo no contiene un flujo de vídeo", path)
    rotation = video.get("tags", {}).get("rotate")
    for side in video.get("side_data_list", []):
        rotation = side.get("rotation", rotation)
    frames = _ffprobe(path, ffprobe, ["-select_streams", "v:0", "-show_entries",
                                      "frame=best_effort_timestamp_time"]).get("frames", [])
    pts = []
    for frame in frames:
        value = frame.get("best_effort_timestamp_time")
        pts.append(None if value in (None, "N/A") else round(float(value) * 1e9))
    meta = {"ffprobe": True, "codec": video.get("codec_name"),
            "rotation_deg": None if rotation is None else int(float(rotation)),
            "r_frame_rate": video.get("r_frame_rate"), "avg_frame_rate": video.get("avg_frame_rate"),
            "streams": [{"index": s.get("index"), "type": s.get("codec_type"), "codec": s.get("codec_name")}
                        for s in info.get("streams", [])],
            "container": info.get("format", {}).get("format_name")}
    return meta, pts


def decode_scan(path: Path, job) -> tuple[list[int], float, int, int]:
    """Recorre el vídeo: posición (ns) por cuadro, fps nominal, ancho y alto tras rotación."""
    cap = cv2.VideoCapture(str(path))
    try:
        cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
        ok, frame = cap.read()
        if not ok:
            raise _err("INPUT_CORRUPT", "OpenCV no puede decodificar el vídeo", path)
        height, width = frame.shape[:2]
        fps = cap.get(cv2.CAP_PROP_FPS)
        positions = [round(cap.get(cv2.CAP_PROP_POS_MSEC) * 1e6)]
        while cap.grab():
            positions.append(round(cap.get(cv2.CAP_PROP_POS_MSEC) * 1e6))
            if len(positions) % 300 == 0:
                if job.cancel_event.is_set():
                    raise MocapError("CANCELLED", "Importación cancelada", stage="import")
                job.emit("job.progress", "IMPORT_SCAN", f"Analizando {path.name}",
                         progress={"completed": len(positions), "total": None, "unit": "frames"})
        return positions, fps if 0 < fps < 1000 else 0.0, width, height
    finally:
        cap.release()


def _increasing(values) -> bool:
    return all(v is not None for v in values) and all(b > a for a, b in zip(values, values[1:]))


def import_one(path: Path, capture_dir: Path, camera_id: str, job, ffprobe: str | None) -> dict:
    check_source(path)
    target = capture_dir / f"{camera_id}{path.suffix.lower()}"
    partial = capture_dir / f"{camera_id}.partial{path.suffix.lower()}"
    need = path.stat().st_size + 50_000_000
    if shutil.disk_usage(capture_dir).free < need:
        raise _err("OUT_OF_DISK", "Espacio insuficiente para copiar el vídeo", path)
    with open(path, "rb") as src, open(partial, "wb") as dst:
        while block := src.read(1 << 20):
            if job.cancel_event.is_set():
                raise MocapError("CANCELLED", "Importación cancelada", stage="import")
            dst.write(block)
    meta, pts = probe_metadata(partial, ffprobe)
    positions, fps, width, height = decode_scan(partial, job)
    count = len(positions)
    warnings = []
    if pts is not None and len(pts) != count:
        warnings.append(f"ffprobe ve {len(pts)} cuadros y OpenCV {count}: no se usan los PTS de ffprobe")
        pts = None
    if pts is not None and _increasing(pts):
        source, times = "container_pts", pts
    elif _increasing(positions):
        source, times = "decoder_position", positions
        warnings.append("Sin PTS verificables: tiempos estimados por el decodificador")
    elif fps:
        source, times = "nominal_fps_assumed", [round(i * 1e9 / fps) for i in range(count)]
        warnings.append("Sin PTS utilizables: se asume FPS constante; sincronización aproximada")
    else:
        raise _err("INPUT_NO_TIMING", "No hay timestamps ni FPS nominal", path)
    intervals = np.diff(np.asarray(times, np.int64)) / 1e6
    median = float(np.median(intervals)) if len(intervals) else 0.0
    vfr = bool(len(intervals) and np.percentile(np.abs(intervals - median), 99) > max(1.5, median * 0.1))
    fps = fps or (1000 / median if median else 0.0)
    # Cuantización del contenedor/decodificador; no incluye la incertidumbre del instante de exposición.
    uncertainty = 1_000_000 if source == "container_pts" else round(1e9 / (fps or 30))
    sidecar = capture_dir / f"{camera_id}.timestamps.csv"
    with atomic_open(sidecar) as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_FIELDS)
        for index, t in enumerate(times):
            writer.writerow([camera_id, index, t - times[0], t - times[0], t, width, height, 1, "ok",
                             source, uncertainty])
    replace(partial, target)
    for message in warnings:
        job.warn("IMPORT_APPROXIMATE", message, camera_id=camera_id)
    return {"status": "ok", "verified": True, "device_id": None, "video": f"capture/{target.name}",
            "timestamps": f"capture/{sidecar.name}", "frames_written": count, "frames_dropped": 0,
            "nominal_fps": float(fps), "width": width, "height": height, "variable_frame_rate": vfr,
            "timestamp_source": source, "interval_ms": {"median": round(median, 3)},
            "duration_s": round((times[-1] - times[0]) / 1e9, 3),
            "source": {"name": path.name, "sha256": sha256_file(target), "bytes": target.stat().st_size},
            "metadata": meta, "warnings": warnings}
