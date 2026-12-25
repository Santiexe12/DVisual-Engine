"""Validación y almacenamiento del contrato Animation; no se modifica la sesión."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

import numpy as np

from ..errors import MocapError
from ..paths import atomic_open, sha256_file, safe_join
from ..reconstruction.orientation import continuous, to_matrix
from ..reconstruction.skeleton import NAMES, PARENTS, pack

MAX_FRAMES = 36000
MAX_BYTES = 768 * 1024**2
AXES = "+X actor left, +Y up, +Z forward; right-handed; metres; xyzw"


def fail(message, code="ANIMATION_INVALID", **context):
    raise MocapError(code, message, stage="animation", recoverable=True, context=context)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value) or re.fullmatch(
            r"(?i)con|prn|aux|nul|com[0-9]|lpt[0-9]", value):
        fail("ID no válido", value=str(value)[:100])
    return value


def finite(value, shape=None):
    try:
        a = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError, OverflowError):
        fail("Valor numérico no válido")
    if (shape is not None and a.shape != shape) or not np.isfinite(a).all():
        fail("Dimensiones o valores no válidos", expected=str(shape), got=str(a.shape))
    return a


def quat(value, shape=None):
    q = finite(value, shape)
    norm = np.linalg.norm(q, axis=-1, keepdims=True)
    if np.any(norm < 1e-8) or np.any(abs(norm - 1) > .02):
        fail("Cuaternión no unitario o nulo")
    return q / norm


def load_npz(path):
    try:
        with zipfile.ZipFile(path) as z:
            if sum(x.file_size for x in z.infolist()) > MAX_BYTES or len(z.infolist()) > 100:
                fail("NPZ excede límites")
        with np.load(path, allow_pickle=False) as n:
            return {k: n[k] for k in n.files}
    except (ValueError, OSError, zipfile.BadZipFile, EOFError) as e:
        fail(f"NPZ ilegible: {e}", "SOURCE_CORRUPT")


def save_npz(path, data):
    with atomic_open(path, "wb") as f:
        np.savez_compressed(f, **data)


def canonical(raw):
    """Acepta skeleton.npz y motion.npz del exportador (tiempo ns o s)."""
    if not {"joint_names", "parents", "rest_offsets_m", "local_quat_xyzw", "root_position_m", "joint_state"} <= raw.keys():
        fail("Faltan arrays canónicos", "SOURCE_CORRUPT")
    if raw["joint_names"].tolist() != NAMES or raw["parents"].tolist() != PARENTS:
        fail("Jerarquía canónica incompatible")
    if "times_ns" in raw:
        ns = np.asarray(raw["times_ns"])
        if ns.dtype.kind not in "iu":
            fail("times_ns debe ser entero")
        times = (ns - ns[0]).astype(float) / 1e9 if ns.size else ns.astype(float)
        origin_ns = int(ns[0]) if ns.size else 0
    elif "times_s" in raw:
        times = finite(raw["times_s"])
        origin_ns = int(np.asarray(raw.get("origin_ns", 0)).item()) + (round(float(times[0])*1e9) if times.size else 0)
        times = times - times[0] if times.size else times
    else:
        fail("Falta reloj de origen")
    if times.ndim != 1 or not 2 <= len(times) <= MAX_FRAMES or not np.all(np.diff(times) > 0) or times[-1] > 3600:
        fail("Reloj no creciente, duración o número de cuadros fuera de límites")
    n, j = len(times), len(NAMES)
    q = continuous(quat(raw["local_quat_xyzw"], (n,j,4)))
    offsets = finite(raw["rest_offsets_m"], (j,3))
    root = finite(raw["root_position_m"], (n,3))
    if np.max(abs(offsets)) > 10 or np.max(abs(root)) > 1e5 or np.linalg.norm(offsets[0]) > 1e-8:
        fail("Escala canónica inválida")
    state = np.asarray(raw["joint_state"])
    if state.shape != (n,j) or state.dtype.kind not in "iu" or state.min() < 0 or state.max() > 255:
        fail("joint_state inválido")
    result = pack(to_matrix(q), root, offsets, state.astype(np.uint8))
    if "positions_m" in raw and not np.allclose(finite(raw["positions_m"],(n,j,3)), result["positions_m"], atol=2e-4):
        fail("Posiciones fuente no coinciden con FK")
    if "global_quat_xyzw" in raw:
        g = quat(raw["global_quat_xyzw"], (n,j,4))
        if not np.allclose(abs(np.sum(g*result["global_quat_xyzw"],axis=-1)), 1, atol=1e-5):
            fail("Rotaciones globales incompatibles")
    if "manual_mask" in raw:
        mask=np.asarray(raw["manual_mask"])
        if mask.shape!=(n,j) or mask.dtype.kind!="b":fail("Máscara de edición inválida")
        result["manual_mask"]=mask.copy()
    result.update(times_s=times, origin_ns=np.asarray(origin_ns, dtype=np.int64))
    return result


def checked_asset(root, ref):
    p = safe_join(root, ref["path"])
    if not p.is_file() or sha256_file(p) != ref["sha256"]:
        fail("Asset ausente o modificado; restaure la fuente copiada", "ASSET_CHANGED", path=ref["path"])
    return p
