"""Obtención, registro e integridad de los modelos locales.

Dos orígenes: (1) paquetes .task oficiales descargados de Google; (2) respaldo sin ese acceso:
los .tflite contenidos en el wheel oficial `mediapipe` de PyPI, verificados por SHA-256 fijado y
empaquetados añadiendo la normalización de entrada que exige la API Tasks.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

from ..errors import MocapError
from ..jobs import utc_now
from ..paths import atomic_open, read_json, sha256_file, write_json

BASE_URL = "https://storage.googleapis.com/mediapipe-models"
OFFICIAL = {
    ("pose", "lite"): f"{BASE_URL}/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
    ("pose", "full"): f"{BASE_URL}/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task",
    ("hands", "full"): f"{BASE_URL}/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
}
BUNDLES = {"pose": ("pose_detector.tflite", "pose_landmarks_detector.tflite"),
           "hands": ("hand_detector.tflite", "hand_landmarks_detector.tflite")}
# (archivo en el wheel, media, desviación) según los grafos clásicos de MediaPipe
WHEEL_PARTS = {
    "pose": (("pose_detection/pose_detection", 127.5, 127.5), ("pose_landmark/pose_landmark_full", 0.0, 255.0)),
    "hands": (("palm_detection/palm_detection_lite", 0.0, 255.0), ("hand_landmark/hand_landmark_lite", 0.0, 255.0)),
}


def _err(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="tracking", recoverable=True, context=context)


def model_dir(explicit: str | Path | None = None) -> Path:
    return Path(explicit or os.environ.get("MOCAP_MODELS") or Path.home() / ".mocap_core" / "models")


def manifest(directory: Path) -> dict:
    path = directory / "manifest.json"
    return read_json(path) if path.exists() else {}


def status(directory: Path) -> dict:
    result = {}
    for kind in BUNDLES:
        try:
            result[kind] = {"available": True, **resolve(directory, kind)[1]}
        except MocapError as exc:
            result[kind] = {"available": False, "error": exc.code}
    return result


def resolve(directory: Path, kind: str) -> tuple[bytes, dict]:
    """Devuelve el contenido verificado del modelo y su registro."""
    entry = manifest(directory).get(kind)
    if not entry or not (directory / entry["file"]).is_file():
        raise _err("MODEL_MISSING", f"Falta el modelo '{kind}'. Ejecute `mocap-core models fetch` "
                   "o `models from-wheel`", kind=kind, model_dir=str(directory))
    data = (directory / entry["file"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise _err("MODEL_CORRUPT", f"El modelo '{kind}' no coincide con su SHA-256 registrado", kind=kind)
    return data, entry


def _check_bundle(data: bytes, kind: str) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as bundle:
            names = set(bundle.namelist())
    except zipfile.BadZipFile as exc:
        raise _err("MODEL_CORRUPT", "El archivo no es un paquete .task", kind=kind) from exc
    if not set(BUNDLES[kind]) <= names:
        raise _err("MODEL_CORRUPT", f"El paquete no contiene los modelos de '{kind}'", found=sorted(names))


def _register(directory: Path, kind: str, data: bytes, **info) -> dict:
    _check_bundle(data, kind)
    name = f"{kind}-{hashlib.sha256(data).hexdigest()[:12]}.task"
    with atomic_open(directory / name, "wb") as fh:
        fh.write(data)
    entries = manifest(directory)
    entries[kind] = {"file": name, "sha256": sha256_file(directory / name), "installed_utc": utc_now(), **info}
    write_json(directory / "manifest.json", entries)
    return entries[kind]


def fetch(directory: Path, pose_variant: str = "lite", expected: dict | None = None) -> dict:
    """Descarga los .task oficiales. Sin SHA publicado, fija el hash en la primera descarga."""
    result = {}
    for kind, variant in (("pose", pose_variant), ("hands", "full")):
        url = OFFICIAL[(kind, variant)]
        try:
            with urllib.request.urlopen(url, timeout=120) as response:
                data = response.read()
        except OSError as exc:
            raise _err("MODEL_DOWNLOAD_FAILED", f"No se pudo descargar: {exc}", url=url) from exc
        wanted = (expected or {}).get(kind)
        if wanted and hashlib.sha256(data).hexdigest() != wanted.lower():
            raise _err("MODEL_CORRUPT", "SHA-256 distinto del esperado", kind=kind)
        result[kind] = _register(directory, kind, data, source="official-task", url=url, variant=variant,
                                 license="Apache-2.0 (ver model card)", handedness_verified=False)
    return result


def _with_normalization(model: bytes, mean: float, std: float) -> bytes:
    import flatbuffers
    from mediapipe.tasks.metadata import metadata_schema_py_generated as meta
    from mediapipe.tasks.metadata import schema_py_generated as schema

    parsed = schema.Model.GetRootAsModel(model, 0)
    normalization = meta.NormalizationOptionsT()
    normalization.mean, normalization.std = [mean], [std]
    unit = meta.ProcessUnitT()
    unit.optionsType, unit.options = meta.ProcessUnitOptions.NormalizationOptions, normalization
    content = meta.ContentT()
    content.contentPropertiesType = meta.ContentProperties.ImageProperties
    content.contentProperties = meta.ImagePropertiesT()
    content.contentProperties.colorSpace = meta.ColorSpaceType.RGB
    tensor = meta.TensorMetadataT()
    tensor.name, tensor.content, tensor.processUnits = "image", content, [unit]
    graph = meta.SubGraphMetadataT()
    graph.inputTensorMetadata = [tensor]
    graph.outputTensorMetadata = [meta.TensorMetadataT() for _ in range(parsed.Subgraphs(0).OutputsLength())]
    root = meta.ModelMetadataT()
    root.name, root.subgraphMetadata = "mocap_core_legacy", [graph]
    builder = flatbuffers.Builder(0)
    builder.Finish(root.Pack(builder), b"M001")

    full = schema.ModelT.InitFromObj(parsed)
    buffer = schema.BufferT()
    buffer.data = np.frombuffer(bytes(builder.Output()), np.uint8)
    full.buffers.append(buffer)
    entry = schema.MetadataT()
    entry.name, entry.buffer = "TFLITE_METADATA", len(full.buffers) - 1
    full.metadata = (full.metadata or []) + [entry]
    out = flatbuffers.Builder(len(model) + 1024)
    out.Finish(full.Pack(out), b"TFL3")
    return bytes(out.Output())


def from_wheel(directory: Path, wheel: Path) -> dict:
    pinned = json.loads(Path(__file__).with_name("wheel_models.json").read_text("utf-8"))
    try:
        source = zipfile.ZipFile(wheel)
    except (OSError, zipfile.BadZipFile) as exc:
        raise _err("MODEL_MISSING", f"Wheel ilegible: {exc}") from exc
    result = {}
    with source:
        for kind, parts in WHEEL_PARTS.items():
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w", zipfile.ZIP_STORED) as bundle:
                for target, (member, mean, std) in zip(BUNDLES[kind], parts):
                    try:
                        data = source.read(f"mediapipe/modules/{member}.tflite")
                    except KeyError as exc:
                        raise _err("MODEL_MISSING", f"El wheel no contiene {member}; use mediapipe "
                                   f"{pinned['version']}") from exc
                    if hashlib.sha256(data).hexdigest() != pinned["sha256"][member]:
                        raise _err("MODEL_CORRUPT", f"SHA-256 inesperado en {member}")
                    # fecha fija: el mismo wheel produce el mismo paquete (caché estable)
                    bundle.writestr(zipfile.ZipInfo(target, (2020, 1, 1, 0, 0, 0)),
                                    _with_normalization(data, mean, std))
            result[kind] = _register(
                directory, kind, output.getvalue(), source=f"pypi-wheel-mediapipe-{pinned['version']}",
                variant="full" if kind == "pose" else "lite", license=pinned["license"],
                handedness_verified=True)
    return result
