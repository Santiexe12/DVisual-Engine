"""Formato NPZ de observaciones: formas y dtypes validados; ausencia = valid False + NaN."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..errors import MocapError
from ..paths import atomic_open

FRAME_OK, FRAME_NO_PERSON, FRAME_SKIPPED, FRAME_AMBIGUOUS = 0, 1, 2, 3
# bits de provenance_flags
OBSERVED, FROM_ROI, ASSIGNED_TEMPORAL, ASSIGNED_LABEL, BELOW_THRESHOLD = 1, 2, 4, 8, 16

SPEC = {  # nombre: (dtype, forma sin F, relleno)
    "times_ns": (np.int64, (), 0),
    "frame_status": (np.uint8, (), FRAME_SKIPPED),
    "body_xy": (np.float32, (33, 2), np.nan),
    "body_z": (np.float32, (33,), np.nan),
    "body_world_model": (np.float32, (33, 3), np.nan),
    "body_visibility": (np.float32, (33,), np.nan),
    "body_presence": (np.float32, (33,), np.nan),
    "body_valid": (np.bool_, (33,), False),
    "hands_xy": (np.float32, (2, 21, 2), np.nan),
    "hands_z": (np.float32, (2, 21), np.nan),
    "hands_world_model": (np.float32, (2, 21, 3), np.nan),
    "hands_valid": (np.bool_, (2, 21), False),
    "hand_handedness_score": (np.float32, (2,), np.nan),
    "hand_instance_confidence": (np.float32, (2,), np.nan),  # el SDK no la entrega: siempre NaN
    "hand_assignment": (np.uint8, (2,), 0),
    "provenance_flags": (np.uint8, (75,), 0),  # 33 cuerpo + 21 mano izq. + 21 mano der.
}


def empty(times_ns: np.ndarray, directory: Path | None = None) -> dict[str, np.ndarray]:
    """Con `directory`, los arrays viven en archivos .npy mapeados en memoria (tomas largas)."""
    count = len(times_ns)
    data = {}
    for name, (dtype, shape, fill) in SPEC.items():
        if directory is None:
            data[name] = np.full((count, *shape), fill, dtype)
        else:
            data[name] = np.lib.format.open_memmap(Path(directory) / f"{name}.npy", "w+", dtype, (count, *shape))
            data[name][:] = fill
    data["times_ns"][:] = times_ns
    return data


def check(data: dict) -> None:
    count = len(data.get("times_ns", ()))
    for name, (dtype, shape, _) in SPEC.items():
        array = data.get(name)
        if array is None or array.dtype != dtype or array.shape != (count, *shape):
            raise MocapError("LANDMARKS_INVALID", f"Array '{name}' ausente o con forma/dtype incorrectos",
                             stage="tracking")
    for valid, values in (("body_valid", "body_xy"), ("hands_valid", "hands_xy")):
        if not np.isfinite(data[values][data[valid]]).all():
            raise MocapError("LANDMARKS_INVALID", f"{values} no finito marcado como válido", stage="tracking")


def save(path: Path, data: dict) -> None:
    check(data)
    with atomic_open(path, "wb") as fh:
        np.savez_compressed(fh, **data)


def load(path: Path) -> dict[str, np.ndarray]:
    try:
        with np.load(path, allow_pickle=False) as archive:
            data = {name: archive[name] for name in archive.files}
    except (OSError, ValueError) as exc:
        raise MocapError("LANDMARKS_INVALID", f"No se pudo leer {Path(path).name}: {exc}", stage="tracking") from exc
    check(data)
    return data


def to_pixels(xy_normalized: np.ndarray, width: int, height: int) -> np.ndarray:
    """Convención de centro de píxel en coordenadas enteras (la de OpenCV): u = x*W - 0.5."""
    return xy_normalized * np.array([width, height], np.float32) - 0.5
