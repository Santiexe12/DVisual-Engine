# SPDX-License-Identifier: GPL-3.0-or-later
"""Protocolo local v1. Solo archivos fijos del directorio privado de intercambio."""
import json
import os
import re
import zipfile
from pathlib import Path
import numpy as np

VERSION = 1
MARK = b"@@CCLIVE@@ "
MAX_MESSAGE = 4 * 1024 * 1024
MAX_ARRAY_BYTES = 192 * 1024 * 1024
MAX_VERTICES = 2_000_000
MAX_MATERIALS = 128
ID = re.compile(r"[0-9a-f]{32}\Z")
OPS = {"init", "update", "snapshot", "shutdown"}

def encode(msg):
    value = json.dumps(msg, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")
    if len(value) > MAX_MESSAGE:
        raise ValueError("Mensaje demasiado grande")
    return value + b"\n"

def decode(raw):
    if len(raw) > MAX_MESSAGE + 1:
        raise ValueError("Mensaje demasiado grande")
    value = json.loads(raw, parse_constant=lambda s: (_ for _ in ()).throw(ValueError(s)))
    if not isinstance(value, dict) or value.get("protocol") != VERSION:
        raise ValueError("Protocolo incompatible")
    for k in ("session_id", "request_id"):
        if not isinstance(value.get(k), str) or not ID.fullmatch(value[k]):
            raise ValueError("Identificador inválido")
    for k in ("base_revision", "seq"):
        if type(value.get(k)) is not int or not 0 <= value[k] < 2**63:
            raise ValueError("Secuencia o revisión inválida")
    return value

def atomic_arrays(folder, name, arrays):
    if sum(a.nbytes for a in arrays.values()) > MAX_ARRAY_BYTES - 65536:
        raise ValueError("Buffer excede presupuesto")
    target = Path(folder) / name
    with open(target.with_suffix(".tmp"), "wb") as fh:
        np.savez(fh, **arrays)
    os.replace(target.with_suffix(".tmp"), target)

def read_arrays(folder, name):
    path = Path(folder) / name
    if path.is_symlink() or path.stat().st_size > MAX_ARRAY_BYTES:
        raise ValueError("Buffer fuera de límite")
    # Prevalida encabezado NPY ANTES de que NumPy reserve memoria.
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_MATERIALS + 10 or sum(i.file_size for i in infos) > MAX_ARRAY_BYTES:
            raise ValueError("Buffer descomprimido excesivo")
        if len({i.filename for i in infos}) != len(infos):
            raise ValueError("Entradas duplicadas")
        for info in infos:
            if not re.fullmatch(r"(positions|normals|uv|indices|groups|colors|shine|modes|tex[0-9]+)\.npy", info.filename):
                raise ValueError("Entrada inesperada")
            with archive.open(info) as fh:
                version = np.lib.format.read_magic(fh)
                if version != (1, 0):
                    raise ValueError("Formato NPY no admitido")
                shape, fortran, dtype = np.lib.format.read_array_header_1_0(fh)
                import math
                if fortran or dtype not in (np.dtype("float32"), np.dtype("uint32"), np.dtype("uint8")) or \
                        math.prod(shape) * dtype.itemsize != info.file_size - fh.tell():
                    raise ValueError("Cabecera de buffer inválida")
    with np.load(path, allow_pickle=False) as f:
        return {k: f[k] for k in f.files}

def validate_frame(frame, topology):
    def check(a, dtype, shape):
        if a.dtype != dtype or a.shape != shape or not np.isfinite(a).all():
            raise ValueError("Forma o tipo de buffer inválido")
    if set(frame) != {"positions", "normals", "colors", "shine", "modes"}:
        raise ValueError("Frame inválido")
    n = len(frame["positions"])
    if not 0 < n <= MAX_VERTICES:
        raise ValueError("Límite de vértices")
    groups = topology["groups"]
    m = len(groups)
    if not 0 < m <= MAX_MATERIALS:
        raise ValueError("Límite de materiales")
    check(frame["positions"], np.float32, (n, 3))
    check(frame["normals"], np.float32, (n, 3))
    check(frame["colors"], np.float32, (m, 4))
    check(frame["shine"], np.float32, (m,))
    check(frame["modes"], np.uint32, (m,))
    if frame["modes"].max()>2: raise ValueError("Modo alfa inválido")
    check(topology["uv"], np.float32, (n, 2))
    check(groups, np.uint32, (m, 2))
    indices = topology["indices"]
    check(indices, np.uint32, (len(indices),))
    if not len(indices) or len(indices) % 3 or indices.max() >= n:
        raise ValueError("Índices inválidos")
    pos = 0
    for start, count in groups.tolist():
        if start != pos or count % 3 or not count:
            raise ValueError("Submalla inválida")
        pos += count
    if pos != len(indices):
        raise ValueError("Submallas incompletas")
    for k, a in topology.items():
        if k in {"uv", "indices", "groups"}:
            continue
        if not k.startswith("tex") or not k[3:].isdigit() or int(k[3:]) >= m or a.dtype != np.uint8 or \
                a.ndim != 3 or a.shape[2] != 4 or not 0 < min(a.shape[:2]) <= max(a.shape[:2]) <= 1024:
            raise ValueError("Textura inválida")
    return frame, topology
