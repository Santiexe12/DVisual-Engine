"""BIBLIOTECA DE ASSETS de Zombodia: modelos 3D, texturas, imágenes y sonidos.

Igual que la biblioteca de animaciones, pero para TODO lo demás: árboles, rocas, ánforas, casas,
armas, enemigos, texturas de madera o mármol, sonidos de disparos...

Cómo funciona:
  1. Guardas lo que descargues (Sketchfab, Poly Haven, Kenney, Quaternius, Tripo3D, tus propios
     modelos de Blender...) en UNA carpeta, tu "biblioteca". Sueltos o en .zip, con el nombre
     que traigan: "Oak_Tree_LowPoly_v2.glb", "Wood026_2K_Color.jpg", "pistol_shot_03.wav"...
  2. El programa saca del propio juego la lista de TODO lo que se puede cambiar (catalogo_assets.py:
     los LEEME, el código y las medidas). Hoy son más de 250 huecos.
  3. Lee cada archivo de la biblioteca POR DENTRO:
       · modelos .glb/.gltf/.fbx/.obj: medidas reales, polígonos, si tiene esqueleto,
         animaciones, nombres de piezas y materiales; si es solo una animación de Mixamo, lo
         aparta (eso va a la biblioteca de animaciones).
       · texturas: si es el color, el relieve (normal) o un mapa que el juego no usa; junta
         los juegos PBR (color + normal) para instalarlos juntos.
       · sonidos: duración (wav y ogg).
     y lo entiende con su propio diccionario (diccionario_assets.py, inglés → español).
  4. Para cada hueco del juego propone el mejor archivo (y alternativas), con los puntos y el
     porqué: nombre, medida, polígonos (lo que se repite miles de veces debe ser ligero),
     esqueleto (los personajes lo necesitan)...
  5. APLICAR copia los elegidos con su nombre exacto. Lo que había se guarda en
     _respaldo_assets/ (Godot no lo ve) y DESHACER lo deja como estaba.

Uso:
  python tools/biblioteca_assets.py                      ventana
  python tools/biblioteca_assets.py --informe RUTA_BIBLIOTECA [--proyecto RUTA]   solo texto
"""

import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from . import diccionario_assets as dic, lector_fbx  # noqa: E402

CACHE_FILE = Path(__file__).with_name("biblioteca_assets_cache.json")
CONFIG_FILE = Path(__file__).with_name("gestor_mixamo_config.json")   # la misma que el gestor
CONFIG_KEY = "assets_library"
BACKUP_DIR = "_respaldo_assets"
MIN_SCORE = 14
MODEL_EXT = {".glb", ".gltf", ".fbx", ".obj"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".tga"}
SOUND_EXT = {".ogg", ".mp3", ".wav"}
READABLE_IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".svg"}   # Godot no lee .tga como textura del juego
## Qué mapa de una textura PBR es cada archivo (por su nombre).
MAP_WORDS = {
    "color": ["color", "colour", "albedo", "basecolor", "base color", "diffuse", "diff", "col", "base"],
    "normal": ["normal", "normalgl", "normal gl", "nrm", "nor", "normaldx", "nor gl", "normal dx"],
    "otro": ["roughness", "rough", "rgh", "metallic", "metalness", "metal", "ao", "ambientocclusion",
             "ambient occlusion", "occlusion", "height", "displacement", "disp", "bump", "spec", "specular",
             "gloss", "opacity", "alpha", "emission", "emissive", "mask", "arm", "orm"],
}


# --- Archivos de la biblioteca ---------------------------------------------------------------------

class Item:
    """Un archivo de la biblioteca (suelto o dentro de un zip)."""

    def __init__(self, source: Path, member: str = ""):
        self.source = source
        self.member = member
        self.info: dict = {}
        self.kind = "otro"            # modelo, imagen, sonido, animacion, otro
        self.strong: list[str] = []   # conceptos del nombre del archivo
        self.weak: list[str] = []     # de las carpetas, el zip y las piezas de dentro
        self.unknown: list[str] = []
        self.map = "color"            # en imágenes: color, normal u otro
        self.set_key = ""             # juego PBR al que pertenece
        self.partner: "Item | None" = None   # su mapa normal, si lo hay
        self.notes: list[str] = []

    @property
    def name(self) -> str:
        return Path(self.member).name if self.member else self.source.name

    @property
    def ext(self) -> str:
        return Path(self.name).suffix.lower()

    @property
    def folder_key(self) -> str:
        """La carpeta donde está (dentro del zip si viene en uno)."""
        if self.member:
            return f"{self.source}::{Path(self.member).parent}"
        return str(self.source.parent)

    @property
    def key(self) -> str:
        return f"{self.source}::{self.member}" if self.member else str(self.source)

    def read(self) -> bytes:
        if self.member:
            with zipfile.ZipFile(self.source) as archive:
                return archive.read(self.member)
        return self.source.read_bytes()

    def sibling(self, relative: str) -> bytes | None:
        """Otro archivo junto a este (para los .gltf con .bin y texturas aparte)."""
        try:
            if self.member:
                base = str(Path(self.member).parent).replace("\\", "/")
                inner = (base + "/" + relative) if base not in ("", ".") else relative
                with zipfile.ZipFile(self.source) as archive:
                    return archive.read(inner)
            return (self.source.parent / relative).read_bytes()
        except (OSError, KeyError, zipfile.BadZipFile):
            return None

    def label(self) -> str:
        where = f"  [{self.source.name}]" if self.member else ""
        return f"{Path(self.name).stem}  ({dic.translate(self.name)}){where}"


def find_items(library: Path) -> list[Item]:
    items: list[Item] = []
    wanted = MODEL_EXT | IMAGE_EXT | SOUND_EXT
    for path in sorted(library.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix in wanted:
            items.append(Item(path))
        elif suffix == ".zip":
            try:
                with zipfile.ZipFile(path) as archive:
                    for member in archive.namelist():
                        if not member.endswith("/") and Path(member).suffix.lower() in wanted \
                                and "__MACOSX" not in member:
                            items.append(Item(path, member))
            except zipfile.BadZipFile:
                continue
    return items


# --- Lectores ------------------------------------------------------------------------------------

def _mat_mul(a: list[float], b: list[float]) -> list[float]:
    """Matrices 4x4 en orden de columnas (como glTF)."""
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[col * 4 + row] = sum(a[k * 4 + row] * b[col * 4 + k] for k in range(4))
    return out


def _trs(node: dict) -> list[float]:
    if "matrix" in node:
        return [float(v) for v in node["matrix"]]
    tx, ty, tz = node.get("translation", [0, 0, 0])
    qx, qy, qz, qw = node.get("rotation", [0, 0, 0, 1])
    sx, sy, sz = node.get("scale", [1, 1, 1])
    r = [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy + qz * qw), 2 * (qx * qz - qy * qw),
         2 * (qx * qy - qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz + qx * qw),
         2 * (qx * qz + qy * qw), 2 * (qy * qz - qx * qw), 1 - 2 * (qx * qx + qy * qy)]
    return [r[0] * sx, r[1] * sx, r[2] * sx, 0, r[3] * sy, r[4] * sy, r[5] * sy, 0,
            r[6] * sz, r[7] * sz, r[8] * sz, 0, tx, ty, tz, 1]


def gltf_info(doc: dict) -> dict:
    accessors = doc.get("accessors", [])
    meshes = doc.get("meshes", [])
    nodes = doc.get("nodes", [])
    low = [math.inf] * 3
    high = [-math.inf] * 3
    tris = 0
    visits = 0

    def visit(index: int, parent: list[float], depth: int) -> None:
        nonlocal tris, visits
        visits += 1
        if visits > 100000: raise ValueError("grafo glTF demasiado complejo")
        if depth > 64 or index < 0 or index >= len(nodes):
            return
        node = nodes[index]
        world = _mat_mul(parent, _trs(node))
        if "mesh" in node and node["mesh"] < len(meshes):
            for primitive in meshes[node["mesh"]].get("primitives", []):
                position = primitive.get("attributes", {}).get("POSITION")
                if position is None or position >= len(accessors):
                    continue
                accessor = accessors[position]
                count = accessors[primitive["indices"]]["count"] if "indices" in primitive else accessor.get("count", 0)
                tris += count // 3
                lo, hi = accessor.get("min"), accessor.get("max")
                if not lo or not hi:
                    continue
                for corner in range(8):
                    p = [hi[a] if corner >> a & 1 else lo[a] for a in range(3)]
                    for a in range(3):
                        value = world[a] * p[0] + world[4 + a] * p[1] + world[8 + a] * p[2] + world[12 + a]
                        low[a] = min(low[a], value)
                        high[a] = max(high[a], value)
        for child in node.get("children", []):
            visit(child, world, depth + 1)

    identity = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]
    scenes = doc.get("scenes", [])
    roots = scenes[doc.get("scene", 0)].get("nodes", []) if scenes else list(range(len(nodes)))
    for root in roots:
        visit(root, identity, 0)
    external = [entry["uri"] for key in ("buffers", "images") for entry in doc.get(key, [])
                if isinstance(entry.get("uri"), str) and not entry["uri"].startswith("data:")]
    size = [round(high[a] - low[a], 3) for a in range(3)] if low[0] != math.inf else None
    return {"size": size, "tris": tris, "skinned": bool(doc.get("skins")),
            "animations": len(doc.get("animations", [])), "has_mesh": bool(meshes),
            "names": [n.get("name", "") for n in nodes[:40] if n.get("name")] + [m.get("name", "") for m in meshes[:20] if m.get("name")],
            "materials": [m.get("name", "") for m in doc.get("materials", [])[:20] if m.get("name")],
            "external": external}


def read_glb(data: bytes) -> dict:
    magic, _version, _length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF":
        raise ValueError("no es glb")
    chunk_length, _chunk_type = struct.unpack_from("<II", data, 12)
    return gltf_info(json.loads(data[20:20 + chunk_length].decode("utf-8")))


def read_obj(data: bytes) -> dict:
    low = [math.inf] * 3
    high = [-math.inf] * 3
    tris = 0
    names: list[str] = []
    materials: list[str] = []
    mtl = ""
    for raw in data.decode("utf-8", "replace").splitlines():
        if raw.startswith("v "):
            parts = raw.split()
            try:
                point = [float(parts[1]), float(parts[2]), float(parts[3])]
            except (IndexError, ValueError):
                continue
            for a in range(3):
                low[a] = min(low[a], point[a])
                high[a] = max(high[a], point[a])
        elif raw.startswith("f "):
            tris += max(len(raw.split()) - 3, 1)
        elif raw.startswith(("o ", "g ")) and len(names) < 40:
            names.append(raw[2:].strip())
        elif raw.startswith("usemtl ") and len(materials) < 20:
            materials.append(raw[7:].strip())
        elif raw.startswith("mtllib "):
            mtl = raw[7:].strip()
    size = [round(high[a] - low[a], 3) for a in range(3)] if low[0] != math.inf else None
    return {"size": size, "tris": tris, "skinned": False, "animations": 0, "has_mesh": tris > 0,
            "names": names, "materials": materials, "external": [mtl] if mtl else []}


def image_size(data: bytes) -> list[int] | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return list(struct.unpack(">II", data[16:24]))
    if data[:2] == b"\xff\xd8":
        pos = 2
        while pos < len(data) - 9:
            if data[pos] != 0xFF:
                pos += 1
                continue
            marker = data[pos + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
                return [width, height]
            length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
            pos += 2 + length
    return None


def sound_length(data: bytes, ext: str) -> float | None:
    try:
        if ext == ".wav" and data[:4] == b"RIFF":
            pos = 12
            rate = channels = bits = 0
            while pos < len(data) - 8:
                chunk, size = struct.unpack_from("<4sI", data, pos)
                if chunk == b"fmt ":
                    channels, rate = struct.unpack_from("<HI", data, pos + 10)
                    bits = struct.unpack_from("<H", data, pos + 22)[0]
                elif chunk == b"data" and rate and channels and bits:
                    return round(size / (rate * channels * bits / 8), 2)
                pos += 8 + size + (size & 1)
        if ext == ".ogg" and data[:4] == b"OggS":
            start = data.find(b"\x01vorbis")
            rate = struct.unpack_from("<I", data, start + 12)[0] if start >= 0 else 0
            last = data.rfind(b"OggS")
            granule = struct.unpack_from("<q", data, last + 6)[0]
            if rate and granule > 0:
                return round(granule / rate, 2)
    except struct.error:
        return None
    return None


def _map_of(name: str) -> str:
    words = " " + dic.normalize(Path(name).stem) + " "
    for kind in ("normal", "otro", "color"):
        for word in MAP_WORDS[kind]:
            if f" {word} " in words:
                return kind
    return "color"


def _set_key(name: str) -> str:
    """'Wood026_2K_NormalGL' y 'Wood026_2K_Color' -> 'wood 026'."""
    words = dic.normalize(Path(name).stem).split()
    every = {w for group in MAP_WORDS.values() for phrase in group for w in phrase.split()}
    keep = [w for w in words if w not in every and not re.fullmatch(r"\d+k", w) and w not in ("jpg", "png")]
    return " ".join(keep)


def analyze(items: list[Item], progress=None) -> None:
    try:
        cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    for index, item in enumerate(items):
        stat = item.source.stat()
        stamp = f"{stat.st_size}:{int(stat.st_mtime)}"
        cached = cache.get(item.key)
        if cached and cached.get("stamp") == stamp:
            item.info = cached.get("info") or {}
        else:
            item.info = _read_info(item)
            cache[item.key] = {"stamp": stamp, "info": item.info}
        _classify(item)
        if progress is not None and index % 15 == 0:
            progress(index + 1, len(items))
    # Juegos PBR: el mapa normal acompaña al de color.
    colors = {}
    for item in items:
        if item.kind == "imagen" and item.map == "color":
            colors.setdefault((item.folder_key, item.set_key), item)
    for item in items:
        if item.kind == "imagen" and item.map == "normal":
            owner = colors.get((item.folder_key, item.set_key))
            if owner is not None:
                owner.partner = item
    try:
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _read_info(item: Item) -> dict:
    try:
        data = item.read()
    except (OSError, KeyError, zipfile.BadZipFile):
        return {"error": "no se pudo leer"}
    try:
        if item.ext == ".glb":
            return read_glb(data)
        if item.ext == ".gltf":
            return gltf_info(json.loads(data.decode("utf-8")))
        if item.ext == ".obj":
            return read_obj(data)
        if item.ext == ".fbx":
            info = lector_fbx.geometry(data) or {}
            if not info: return {"error": "FBX no analizable; solo nombre"}
            motion = lector_fbx.analyze(data) or {}
            info["animations"] = 1 if motion.get("duration", 0) > 0 else 0
            info["mixamo"] = motion.get("mixamo", False)
            if not data.startswith(b"Kaydara FBX Binary"):
                info["error"] = "FBX en texto (ASCII): solo se mira el nombre"
            return info
        if item.ext in IMAGE_EXT:
            return {"pixels": image_size(data)}
        if item.ext in SOUND_EXT:
            return {"seconds": sound_length(data, item.ext)}
    except (ValueError, struct.error, UnicodeDecodeError, KeyError, IndexError, TypeError):
        return {"error": "formato raro: solo se mira el nombre"}
    return {}


def _classify(item: Item) -> None:
    info = item.info
    if item.ext in MODEL_EXT:
        item.kind = "modelo"
        if item.ext == ".fbx" and not info.get("has_mesh", True) and info.get("animations"):
            item.kind = "animacion"   # para la biblioteca de animaciones
    elif item.ext in IMAGE_EXT:
        item.kind = "imagen"
        item.map = _map_of(item.name)
        item.set_key = _set_key(item.name)
    elif item.ext in SOUND_EXT:
        item.kind = "sonido"
    item.strong, item.unknown = dic.concepts(Path(item.name).stem)
    context = [part for part in Path(item.member).parent.parts] if item.member else []
    context += [item.source.stem if item.member else item.source.parent.name]
    weak = []
    for text in context + list(info.get("names", []))[:12] + list(info.get("materials", []))[:8]:
        for word in dic.concepts(text)[0]:
            if word not in item.strong and word not in weak:
                weak.append(word)
    item.weak = weak
    item.notes = dic.warnings(item.name)
    if info.get("error"):
        item.notes.append(info["error"])
    if info.get("external"):
        item.notes.append("trae archivos aparte (" + ", ".join(info["external"][:3]) + ")")


# --- Puntuación ----------------------------------------------------------------------------------

class Matcher:
    """Compara archivos con los huecos del catálogo. Las palabras raras (que salen en pocos huecos)
    valen más que las comunes ("arbol" sale en muchos; "cipres" en uno)."""

    def __init__(self, slots: dict[str, dict]):
        self.slots = slots
        self.name_words: dict[str, set[str]] = {}
        self.desc_words: dict[str, set[str]] = {}
        frequency: dict[str, int] = {}
        for key, slot in slots.items():
            name_set = set(dic.concepts(slot["name"])[0]) | {w for w in dic.normalize(slot["name"]).split() if len(w) > 2}
            name_set.add(dic.normalize(slot["name"]).replace(" ", "_"))
            desc_set = set(dic.concepts(slot["desc"])[0]) | {w for w in dic.normalize(slot["desc"]).split() if len(w) > 3}
            desc_set -= name_set
            self.name_words[key] = name_set
            self.desc_words[key] = desc_set
            for word in name_set | desc_set:
                frequency[word] = frequency.get(word, 0) + 1
        total = max(len(slots), 1)
        self.weight = {word: math.log(1.0 + total / count) for word, count in frequency.items()}

    def score(self, item: Item, key: str) -> tuple[int, list[str]]:
        slot = self.slots[key]
        if not _kinds_match(item, slot):
            return -999, []
        points = 0.0
        why: list[str] = []
        stem = dic.normalize(Path(item.name).stem).replace(" ", "_")
        if stem == slot["name"]:
            points += 60
            why.append("se llama igual")
        names = self.name_words[key]
        descs = self.desc_words[key]
        hits = [w for w in item.strong if w in names]
        for word in hits:
            points += 14 * self.weight.get(word, 1.0)
        if hits:
            why.append("nombre: " + ", ".join(hits[:3]))
        soft = [w for w in item.strong if w in descs]
        for word in soft:
            points += 5 * self.weight.get(word, 1.0)
        if soft:
            why.append("descripción: " + ", ".join(soft[:3]))
        inner = [w for w in item.weak if w in names]
        for word in inner:
            points += 5 * self.weight.get(word, 1.0)
        if inner:
            why.append("por dentro/carpeta: " + ", ".join(inner[:3]))
        if not hits and not inner and stem != slot["name"]:
            return 0, []   # sin ninguna palabra del nombre del hueco no se propone
        # Un hueco más concreto que el archivo ("anfora_aceite" frente a "anfora") pierde algo.
        missing = [w for w in names if "_" not in w and w not in item.strong and w not in item.weak and len(names) > 1]
        for word in missing:
            points -= 6 * self.weight.get(word, 1.0)
        extra, reasons = _quality(item, slot)
        points += extra
        why += reasons
        return round(points), why


def _kinds_match(item: Item, slot: dict) -> bool:
    if item.kind == "modelo":
        return slot["kind"] == "modelo"
    if item.kind == "imagen":
        if item.map != "color":
            return False   # los normales van con su color; los demás mapas no se usan
        if item.ext not in READABLE_IMAGE:
            return False
        return slot["kind"] in ("textura", "imagen")
    if item.kind == "sonido":
        return slot["kind"] == "sonido"
    return False


def _quality(item: Item, slot: dict) -> tuple[float, list[str]]:
    info = item.info
    points = 0.0
    why: list[str] = []
    if slot["kind"] == "modelo":
        size = info.get("size")
        tris = int(info.get("tris") or 0)
        if slot["rigged"]:
            if info.get("skinned"):
                points += 12
                why.append("tiene esqueleto")
            elif info.get("has_mesh"):
                points -= 15
                why.append("SIN esqueleto: no se podrá animar")
        elif info.get("skinned") and not slot["key"].startswith(("equipo/", "armas/")):
            points -= 3
        if slot["repeated"] and tris:
            if tris > 20000:
                points -= 25
                why.append(f"{tris} triángulos: demasiado para repetirse")
            elif tris > 5000:
                points -= 10
                why.append(f"{tris} triángulos: algo pesado")
            elif tris <= 1500:
                points += 5
                why.append(f"ligero ({tris} triángulos)")
        if size and slot["size"]:
            meters, axis = slot["size"][0], slot["size"][1]
            measured = {"alto": size[1], "largo": max(size[0], size[2]), "ancho": size[0]}.get(axis, max(size))
            if measured > 0:
                ratio = measured / meters
                if 0.4 <= ratio <= 2.5:
                    points += 6
                    why.append(f"mide {measured:.2f} m (bien)")
                elif 40 <= ratio <= 250:
                    why.append("parece en centímetros (el juego lo ajusta)")
            height, width = size[1], max(size[0], size[2], 0.001)
            if axis == "alto" and height / width < 0.45 and not slot["key"].startswith("naturaleza/hierba"):
                points -= 8
                why.append("está tumbado o es muy plano")
    elif slot["kind"] == "sonido":
        seconds = info.get("seconds")
        if seconds:
            long_wanted = any(word in slot["name"] for word in ("ambient", "birds", "pajaros", "crowd"))
            if long_wanted and seconds >= 5:
                points += 6
                why.append(f"{seconds:.1f} s (bien para ambiente)")
            elif not long_wanted and seconds > 6:
                points -= 8
                why.append(f"{seconds:.1f} s: largo para un efecto")
            elif not long_wanted and seconds <= 2.5:
                points += 3
    elif item.kind == "imagen":
        pixels = info.get("pixels")
        if slot["kind"] == "textura":
            if item.partner is not None:
                points += 6
                why.append("trae su relieve (normal)")
            if pixels and pixels[0] > 2048:
                points -= 2
                why.append(f"{pixels[0]} px: pesado para el móvil")
    return points, why


# --- Propuestas ----------------------------------------------------------------------------------

def propose(items: list[Item], slots: dict[str, dict], replace: bool, kinds: set[str]) -> dict[str, dict]:
    """{slot: {"choice": (puntos, item, porqué) | None, "alternatives": [...], "apply", "exists"}}"""
    matcher = Matcher(slots)
    usable = [item for item in items if item.kind in ("modelo", "imagen", "sonido")]
    candidates: dict[str, list[tuple[int, Item, list[str]]]] = {}
    for key, slot in slots.items():
        if slot["kind"] not in kinds:
            continue
        options = []
        for item in usable:
            points, why = matcher.score(item, key)
            if points >= MIN_SCORE:
                options.append((points, item, why))
        options.sort(key=lambda option: -option[0])
        candidates[key] = options
    # Reparto: de mayor a menor puntuación, cada archivo va a un solo hueco.
    ranked = sorted(((options[0][0], key) for key, options in candidates.items() if options), reverse=True)
    used: set[str] = set()
    rows: dict[str, dict] = {}
    for key in candidates:
        rows[key] = {"choice": None, "alternatives": candidates[key][:8], "apply": False,
                     "exists": slots[key]["have"] is not None}
    for _points, key in ranked:
        for option in candidates[key]:
            if option[1].key in used:
                continue
            rows[key]["choice"] = option
            used.add(option[1].key)
            break
    for key, row in rows.items():
        row["apply"] = row["choice"] is not None and (replace or not row["exists"])
    return rows


def best_slots(item: Item, slots: dict[str, dict], limit: int = 6) -> list[tuple[int, str, list[str]]]:
    """Los huecos del juego a los que mejor va un archivo (para lo que llega a Descargas)."""
    matcher = Matcher(slots)
    found = []
    for key in slots:
        points, why = matcher.score(item, key)
        if points >= MIN_SCORE:
            found.append((points, key, why))
    found.sort(key=lambda entry: -entry[0])
    return found[:limit]


