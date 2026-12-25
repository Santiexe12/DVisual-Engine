"""Comprobación propia de GLB y glTF: estructura, índices, pesos, jerarquía y referencias, sin Blender."""
from __future__ import annotations

import json
import os
import struct
import subprocess
from pathlib import Path
from urllib.parse import unquote

import numpy as np

TYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def load(path: Path) -> tuple[dict, list[bytes]]:
    path = Path(path)
    data = path.read_bytes()
    if path.suffix.lower() == ".gltf":
        scene = json.loads(data)
        buffers = [(path.parent / unquote(b["uri"])).read_bytes() for b in scene.get("buffers", [])]
        return scene, buffers
    magic, version, total = struct.unpack("<4sII", data[:12])
    if magic != b"glTF" or version != 2 or total != len(data):
        raise ValueError("cabecera GLB no válida")
    chunks, offset = {}, 12
    while offset < len(data):
        length, kind = struct.unpack("<I4s", data[offset:offset + 8])
        chunks[kind] = data[offset + 8:offset + 8 + length]
        offset += 8 + length
    return json.loads(chunks[b"JSON"]), [chunks.get(b"BIN\0", b"")]


def accessor(scene: dict, buffers: list[bytes], index: int) -> np.ndarray:
    item = scene["accessors"][index]
    dtype, width = np.dtype(TYPES[item["componentType"]]).newbyteorder("<"), WIDTH[item["type"]]
    result = np.zeros((item["count"], width), dtype)

    def read(view_index, offset, count, kind, columns):
        view = scene["bufferViews"][view_index]
        size = kind.itemsize * columns
        stride = view.get("byteStride", size)
        start = view.get("byteOffset", 0) + offset
        if offset + stride * (count - 1) + size > view["byteLength"] or \
                view.get("byteOffset", 0) + view["byteLength"] > len(buffers[view["buffer"]]):
            raise ValueError(f"el accessor {index} sale de su buffer")
        raw = np.ndarray((count, columns), kind, buffers[view["buffer"]], start, (stride, kind.itemsize))
        return raw.copy()
    if "bufferView" in item:
        result = read(item["bufferView"], item.get("byteOffset", 0), item["count"], dtype, width)
    if sparse := item.get("sparse"):
        where = read(sparse["indices"]["bufferView"], sparse["indices"].get("byteOffset", 0), sparse["count"],
                     np.dtype(TYPES[sparse["indices"]["componentType"]]).newbyteorder("<"), 1)[:, 0]
        if len(where) and where.max() >= item["count"]:
            raise ValueError(f"el accessor disperso {index} apunta fuera de rango")
        result[where] = read(sparse["values"]["bufferView"], sparse["values"].get("byteOffset", 0), sparse["count"],
                             dtype, width)
    return result


def check(path: Path) -> dict:
    """{valid, problems, stats}. No sustituye al validador oficial de Khronos."""
    problems: list[str] = []
    stats = {"bytes": Path(path).stat().st_size, "triangles": 0, "vertices": 0, "primitives": 0, "max_influences": 0,
             "morph_targets": {}, "joints": 0, "images": [], "materials": [], "animations": [], "nodes": []}
    try:
        scene, buffers = load(path)
        nodes = scene.get("nodes", [])
        parents: dict[int, int] = {}
        for number, node in enumerate(nodes):
            for child in node.get("children", []):
                if child in parents or not 0 <= child < len(nodes):
                    problems.append(f"jerarquía inválida en el nodo {child}")
                parents[child] = number
        for number in range(len(nodes)):
            seen, current = set(), number
            while current in parents:
                if current in seen:
                    problems.append("ciclo en la jerarquía")
                    break
                seen.add(current)
                current = parents[current]
        for node in nodes:
            values = [v for k in ("matrix", "translation", "rotation", "scale") for v in node.get(k, [])]
            if not np.isfinite(values).all():
                problems.append(f"transformación no finita en {node.get('name')}")
        for skin in scene.get("skins", []):
            joints = len(skin["joints"])
            stats["joints"] = max(stats["joints"], joints)
            matrices = accessor(scene, buffers, skin["inverseBindMatrices"])
            if len(matrices) < joints or not np.isfinite(matrices).all():
                problems.append("matrices de enlace incompletas o no finitas")
        for node in nodes:
            if "mesh" not in node:
                continue
            mesh = scene["meshes"][node["mesh"]]
            names = mesh.get("extras", {}).get("targetNames", [])
            stats["nodes"].append({"name": node.get("name"), "skinned": "skin" in node, "extras": node.get("extras", {})})
            joints = len(scene["skins"][node["skin"]]["joints"]) if "skin" in node else 0
            for part in mesh["primitives"]:
                stats["primitives"] += 1
                attributes = {k: accessor(scene, buffers, v) for k, v in part["attributes"].items()}
                count = len(attributes["POSITION"])
                stats["vertices"] += count
                if any(len(v) != count for v in attributes.values()):
                    problems.append(f"atributos de distinta longitud en {mesh.get('name')}")
                if not all(np.isfinite(v).all() for v in attributes.values()):
                    problems.append(f"atributos no finitos en {mesh.get('name')}")
                indices = accessor(scene, buffers, part["indices"])[:, 0] if "indices" in part else np.arange(count)
                if part.get("mode", 4) != 4 or len(indices) % 3 or (len(indices) and indices.max() >= count):
                    problems.append(f"índices inválidos en {mesh.get('name')}")
                stats["triangles"] += len(indices) // 3
                sets = sorted(k for k in attributes if k.startswith("WEIGHTS_"))
                if "skin" in node and not sets:
                    problems.append(f"{mesh.get('name')} tiene esqueleto pero no pesos")
                if sets:
                    weights = np.concatenate([_unit(attributes[k]) for k in sets], 1)
                    used = np.concatenate([attributes[k.replace("WEIGHTS", "JOINTS")] for k in sets], 1)
                    if (weights < 0).any() or abs(weights.sum(1) - 1).max() > 0.01:
                        problems.append(f"pesos sin normalizar en {mesh.get('name')}")
                    if joints and used[weights > 0].max(initial=0) >= joints:
                        problems.append(f"huesos inexistentes en {mesh.get('name')}")
                    stats["max_influences"] = max(stats["max_influences"], int((weights > 0).sum(1).max()))
                for target in part.get("targets", []):
                    for index in target.values():
                        values = accessor(scene, buffers, index)
                        if len(values) != count or not np.isfinite(values).all():
                            problems.append(f"morph inválido en {mesh.get('name')}")
                if part.get("targets"):
                    if names and len(names) != len(part["targets"]):
                        problems.append(f"nombres de morph incompletos en {mesh.get('name')}")
                    stats["morph_targets"][node.get("name")] = names or len(part["targets"])
        for image in scene.get("images", []):
            if "bufferView" in image:
                view = scene["bufferViews"][image["bufferView"]]
                start = view.get("byteOffset", 0)
                raw = buffers[view["buffer"]][start:start + view["byteLength"]]
            else:
                raw = (Path(path).parent / unquote(image["uri"])).read_bytes()
            kind = "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg" if raw[:2] == b"\xff\xd8" else None
            if kind is None or image.get("mimeType", kind) != kind:
                problems.append(f"imagen ilegible: {image.get('name')}")
            stats["images"].append({"name": image.get("name"), "mime": kind, "bytes": len(raw)})
        textures = len(scene.get("textures", []))
        for material in scene.get("materials", []):
            found = [v["index"] for v in _textures(material)]
            if any(i >= textures for i in found):
                problems.append(f"textura inexistente en {material.get('name')}")
            stats["materials"].append({"name": material.get("name"), "alpha_mode": material.get("alphaMode", "OPAQUE"),
                                       "textures": len(found)})
        stats["animations"] = [a.get("name") for a in scene.get("animations", [])]
        stats["extensions"] = scene.get("extensionsUsed", [])
    except (KeyError, IndexError, ValueError, OSError, struct.error) as exc:
        problems.append(f"archivo mal formado: {type(exc).__name__}: {exc}")
    return {"valid": not problems, "problems": problems, "stats": stats}


def _unit(weights: np.ndarray) -> np.ndarray:
    return weights / np.iinfo(weights.dtype).max if weights.dtype.kind == "u" else weights


def _textures(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key.endswith("Texture") and isinstance(item, dict) and "index" in item:
                yield item
            else:
                yield from _textures(item)


def joint_transforms(path: Path) -> dict:
    """Transformación local de cada hueso tal como quedó en el archivo (convención glTF: +Y arriba, xyzw)."""
    scene, _ = load(path)
    return {scene["nodes"][j]["name"]: {k: scene["nodes"][j].get(k, d) for k, d in (
        ("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1]), ("scale", [1, 1, 1]))}
        for skin in scene.get("skins", []) for j in skin["joints"]}


def khronos(path: Path) -> dict:
    """Ejecuta el validador oficial si CHARACTER_CORE_GLTF_VALIDATOR indica su ejecutable."""
    tool = os.environ.get("CHARACTER_CORE_GLTF_VALIDATOR", "")
    if not tool or not Path(tool).is_file():
        return {"status": "not_available"}
    try:
        done = subprocess.run([tool, "-o", str(path)], capture_output=True, text=True, timeout=120,
                              stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        report = json.loads(done.stdout)
        issues = report["issues"]
        return {"status": "ok" if not issues["numErrors"] else "errors", "version": report.get("validatorVersion"),
                "errors": issues["numErrors"], "warnings": issues["numWarnings"], "infos": issues["numInfos"],
                "codes": sorted({m["code"] for m in issues.get("messages", []) if m["severity"] <= 1})}
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError) as exc:
        return {"status": "failed", "reason": f"{type(exc).__name__}: {exc}"}
