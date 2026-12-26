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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalogo_assets as catalogo  # noqa: E402
import diccionario_assets as dic  # noqa: E402
import lector_fbx  # noqa: E402

CACHE_FILE = Path(__import__("os").environ["EDIE_STATE"]).joinpath("biblioteca_assets_cache.json")
CONFIG_FILE = Path(__import__("os").environ["EDIE_STATE"]).joinpath("gestor_mixamo_config.json")   # la misma que el gestor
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
            target=(self.source.parent/relative).resolve()
            if not target.is_relative_to(self.source.parent.resolve()):return None
            return target.read_bytes()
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

    def visit(index: int, parent: list[float], depth: int) -> None:
        nonlocal tris
        if depth > 64 or index >= len(nodes):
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


# --- Instalar y deshacer ---------------------------------------------------------------------------

def _backup_root(project: Path) -> Path:
    root = project / BACKUP_DIR
    root.mkdir(exist_ok=True)
    (root / ".gdignore").touch(exist_ok=True)   # Godot no importa nada de aquí
    return root


def _move_away(path: Path, project: Path, backup: Path, manifest: dict) -> None:
    if not path.exists():
        return
    target = backup / path.relative_to(project)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(target))
    manifest["moved"].append(str(path.relative_to(project)))
    imported = Path(str(path) + ".import")
    if imported.exists():
        imported.unlink()


def install(item: Item, slot: dict, project: Path, backup: Path, manifest: dict) -> list[Path]:
    """Copia el archivo con el nombre del hueco. Lo que hubiera con ese nombre (en cualquier
    formato) va al respaldo, para que el juego no siga usando el viejo."""
    folder: Path = slot["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    extensions = {"modelo": catalogo.MODEL_EXT, "sonido": catalogo.SOUND_EXT}.get(slot["kind"], catalogo.IMAGE_EXT)
    stems = [slot["name"]]
    if item.partner is not None and slot["kind"] == "textura":
        stems.append(slot["name"] + "_normal")
    for stem in stems:
        for ext in extensions:
            _move_away(folder / (stem + ext), project, backup, manifest)
        _move_away(folder / (stem + "_archivos"), project, backup, manifest)
    written: list[Path] = []
    destination = folder / (slot["name"] + (".jpg" if item.ext == ".jpeg" else item.ext))
    data = item.read()
    if item.ext == ".gltf":
        data = _bundle_gltf(item, data, folder / (slot["name"] + "_archivos"), written)
    elif item.ext == ".obj":
        data = _bundle_obj(item, data, folder, slot["name"], written)
    destination.write_bytes(data)
    written.append(destination)
    if item.partner is not None and slot["kind"] == "textura":
        normal = folder / (slot["name"] + "_normal" + (".jpg" if item.partner.ext == ".jpeg" else item.partner.ext))
        normal.write_bytes(item.partner.read())
        written.append(normal)
    manifest["written"] += [str(path.relative_to(project)) for path in written]
    return written


def _bundle_gltf(item: Item, data: bytes, deps_folder: Path, written: list[Path]) -> bytes:
    doc = json.loads(data.decode("utf-8"))
    for group in ("buffers", "images"):
        for entry in doc.get(group, []):
            uri = entry.get("uri")
            if not isinstance(uri, str) or uri.startswith("data:"):
                continue
            content = item.sibling(uri)
            if content is None:
                continue
            deps_folder.mkdir(parents=True, exist_ok=True)
            target = deps_folder / Path(uri).name
            target.write_bytes(content)
            written.append(target)
            entry["uri"] = f"{deps_folder.name}/{Path(uri).name}"
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def _bundle_obj(item: Item, data: bytes, folder: Path, name: str, written: list[Path]) -> bytes:
    text = data.decode("utf-8", "replace")
    match = re.search(r"^mtllib\s+(.+)$", text, re.MULTILINE)
    if match:
        content = item.sibling(match.group(1).strip())
        if content is not None:
            target = folder / (name + ".mtl")
            target.write_bytes(content)
            written.append(target)
            text = text[:match.start(1)] + target.name + text[match.end(1):]
    return text.encode("utf-8")


def apply_rows(rows: dict[str, dict], slots: dict[str, dict], project: Path) -> tuple[int, Path, list[str]]:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = _backup_root(project) / stamp
    backup.mkdir(parents=True, exist_ok=True)
    manifest = {"moved": [], "written": [], "slots": []}
    errors: list[str] = []
    done = 0
    for key, row in rows.items():
        if not row["apply"] or row["choice"] is None:
            continue
        item = row["choice"][1]
        try:
            install(item, slots[key], project, backup, manifest)
            manifest["slots"].append(f"{key} ← {item.name}")
            done += 1
        except (OSError, KeyError, zipfile.BadZipFile, ValueError) as error:
            errors.append(f"{key}: {error}")
    (backup / "cambios.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    (backup / "informe.txt").write_text("\n".join(manifest["slots"]) + "\n", encoding="utf-8")
    return done, backup, errors


def open_externally(path: Path) -> None:
    """Abre el archivo con el reproductor que el sistema use para ese tipo (externo a la biblioteca)."""
    if sys.platform.startswith("win"):
        os.startfile(str(path))   # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def delete_placed(path: Path, project: Path) -> str:
    """Manda el sonido puesto en el juego al respaldo (se puede recuperar con «Deshacer lo último»)."""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = _backup_root(project) / stamp
    backup.mkdir(parents=True, exist_ok=True)
    manifest = {"moved": [], "written": [], "slots": [f"borrado: {path.relative_to(project)}"]}
    _move_away(path, project, backup, manifest)
    (backup / "cambios.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return path.name


SYNTH_SFX_DIR = ("audio", "sfx")   # donde generar_sonidos.py / generar_extras.py crean sus .wav


def synth_sfx_files(project: Path) -> list[Path]:
    """Los efectos .wav que sintetizaron los scripts. Tus propios sonidos (.ogg/.mp3) no entran."""
    folder = project.joinpath(*SYNTH_SFX_DIR)
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.glob("*.wav") if path.is_file())


def delete_synth_sfx(project: Path) -> tuple[int, list[str]]:
    """Manda al respaldo los archivos WAV (se recuperan con «Deshacer lo último»)."""
    files = synth_sfx_files(project)
    if not files:
        return 0, []
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = _backup_root(project) / stamp
    backup.mkdir(parents=True, exist_ok=True)
    manifest = {"moved": [], "written": [], "slots": [f"archivos WAV borrados: {len(files)}"]}
    names = []
    for path in files:
        _move_away(path, project, backup, manifest)
        names.append(path.name)
    (backup / "cambios.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(names), names


def slot_extensions(slot: dict) -> set:
    """Las extensiones válidas para el hueco (modelo, sonido o imagen/textura)."""
    return {"modelo": MODEL_EXT, "sonido": SOUND_EXT}.get(slot["kind"], IMAGE_EXT)


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def convert_to_compatible(source: Path, kind: str) -> Path:
    """Convierte con ffmpeg un archivo a un formato que el juego acepta.
    sonido -> .ogg · imagen/textura -> .png. Devuelve el archivo nuevo (en una carpeta temporal).
    Los modelos 3D no se pueden convertir aquí (hace falta Blender)."""
    if kind == "modelo":
        raise ValueError("los modelos 3D no se pueden convertir aquí; exporta a .glb desde Blender")
    if not ffmpeg_available():
        raise RuntimeError("falta ffmpeg (el mismo que usan los generadores de audio)")
    target_ext = ".ogg" if kind == "sonido" else ".png"
    dest = Path(tempfile.mkdtemp(prefix="convertir_")) / (source.stem + target_ext)
    if target_ext == ".ogg":
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-c:a", "libvorbis", "-q:a", "5", str(dest)]
    else:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), str(dest)]
    subprocess.run(cmd, check=True)
    if not dest.exists():
        raise RuntimeError("ffmpeg no produjo el archivo (¿formato no soportado?)")
    return dest


def install_external(file: Path, slot: dict, project: Path) -> list[Path]:
    """Pone un archivo de cualquier parte del disco en el hueco, con el nombre que el juego espera.
    Lo que hubiera va al respaldo; se deshace con «Deshacer lo último»."""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = _backup_root(project) / stamp
    backup.mkdir(parents=True, exist_ok=True)
    manifest = {"moved": [], "written": [], "slots": []}
    item = Item(file)
    written = install(item, slot, project, backup, manifest)
    manifest["slots"].append(f"{slot['key']} ← {item.name} (de fuera de la biblioteca)")
    (backup / "cambios.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    (backup / "informe.txt").write_text("\n".join(manifest["slots"]) + "\n", encoding="utf-8")
    return written


def undo_last(project: Path) -> str:
    root = project / BACKUP_DIR
    stamps = sorted(p for p in root.iterdir() if p.is_dir() and (p / "cambios.json").exists()) if root.is_dir() else []
    if not stamps:
        return "No hay nada que deshacer."
    last = stamps[-1]
    manifest = json.loads((last / "cambios.json").read_text(encoding="utf-8"))
    for relative in manifest["written"]:
        path = project / relative
        if path.exists():
            path.unlink()
        imported = Path(str(path) + ".import")
        if imported.exists():
            imported.unlink()
    for relative in manifest["moved"]:
        source = last / relative
        if source.exists():
            (project / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(project / relative))
    shutil.rmtree(last, ignore_errors=True)
    return f"Deshecho: {len(manifest['slots'])} cambios de {last.name}."


# --- Trabajo en equipo: paquetes ------------------------------------------------------------------

TEAM_LOG = "_registro_equipo.txt"
PACKAGE_ROOTS = ("assets/", "audio/", "ui/")   # un paquete solo puede tocar estas carpetas


def export_package(project: Path, author: str, destination: Path) -> tuple[int, str]:
    """Empaqueta lo que se puso en el juego la última vez (los archivos y quién los hizo)."""
    root = project / BACKUP_DIR
    stamps = sorted(p for p in root.iterdir() if p.is_dir() and (p / "cambios.json").exists()) if root.is_dir() else []
    if not stamps:
        return 0, "Primero pon algo en el juego con «③ Poner en el juego lo marcado»; el paquete lleva lo último que pusiste."
    manifest = json.loads((stamps[-1] / "cambios.json").read_text(encoding="utf-8"))
    files = [name for name in manifest["written"] if (project / name).is_file()]
    info = {"autor": author or "sin nombre", "fecha": time.strftime("%Y-%m-%d %H:%M"), "cambios": manifest["slots"],
            "archivos": [name.replace("\\", "/") for name in files]}
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("paquete.json", json.dumps(info, ensure_ascii=False, indent=1))
        for name in files:
            package.write(project / name, name.replace("\\", "/"))
    return len(files), f"Paquete de {info['autor']} con {len(files)} archivos."


def read_package(path: Path) -> dict:
    with zipfile.ZipFile(path) as package:
        info = json.loads(package.read("paquete.json").decode("utf-8"))
    for name in info.get("archivos", []):
        if chr(92) in name or ":" in name or name.startswith(("/", "..")) or ".." in name.split("/") or not name.startswith(PACKAGE_ROOTS):
            raise ValueError(f"El paquete trae un archivo no permitido: {name}")
    return info


def import_package(project: Path, path: Path) -> tuple[int, dict]:
    """Mete el paquete en el juego. Lo que había se guarda en el respaldo (se puede deshacer)."""
    info = read_package(path)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = _backup_root(project) / stamp
    backup.mkdir(parents=True, exist_ok=True)
    manifest = {"moved": [], "written": [], "slots": [f"{c}  (paquete de {info.get('autor', '?')})" for c in info.get("cambios", [])]}
    with zipfile.ZipFile(path) as package:
        for name in info["archivos"]:
            target = project / name
            if not target.resolve().is_relative_to(project.resolve()): raise ValueError("Destino fuera del proyecto")
            _move_away(target, project, backup, manifest)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(package.read(name))
            manifest["written"].append(name)
    (backup / "cambios.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(project / TEAM_LOG, "a", encoding="utf-8") as log:
        log.write(f"{time.strftime('%Y-%m-%d %H:%M')} · recibido de {info.get('autor', '?')} ({info.get('fecha', '?')}): "
                  f"{len(info['archivos'])} archivos\n")
    return len(info["archivos"]), info


# --- Texto -----------------------------------------------------------------------------------------

def report(library: Path, project: Path, replace: bool = False) -> str:
    slots = catalogo.build(project)
    items = find_items(library)
    analyze(items)
    rows = propose(items, slots, replace, {"modelo", "textura", "imagen", "sonido"})
    lines = [f"Biblioteca: {library}  ·  {len(items)} archivos  ·  catálogo del juego: {len(slots)} huecos", ""]
    for key in sorted(rows):
        row = rows[key]
        if row["choice"] is None:
            continue
        points, item, why = row["choice"]
        mark = "→" if row["apply"] else "✔ (ya lo tienes)"
        lines.append(f"{mark} {key:30} {points:>4}  {item.label()}")
        lines.append(f"      {'; '.join(why[:5])}")
    apart = [item for item in items if item.kind == "animacion"]
    if apart:
        lines.append("")
        lines.append(f"{len(apart)} animaciones apartadas (úsalas en la biblioteca de animaciones).")
    unused = {row["choice"][1].key for row in rows.values() if row["choice"]}
    lost = [item for item in items if item.kind in ("modelo", "imagen", "sonido") and item.key not in unused
            and not (item.kind == "imagen" and item.map != "color")]
    if lost:
        lines.append("")
        lines.append("Sin hueco en el juego (o con poca coincidencia):")
        for item in lost[:40]:
            lines.append(f"   {item.label()}   palabras no entendidas: {', '.join(item.unknown[:4]) or '-'}")
    return "\n".join(lines)


# --- Ventana ---------------------------------------------------------------------------------------

def _load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        guess = Path(__file__).resolve().parent.parent
        return {"project": str(guess) if (guess / "project.godot").exists() else ""}


def _save_config(config: dict) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


KIND_TABS = [("modelo", "🧱 MODELOS 3D"), ("textura", "🎨 TEXTURAS"), ("imagen", "🖼 IMÁGENES"), ("sonido", "🔊 SONIDOS")]
SOUND_SECTIONS = ["Diálogos", "Efectos", "Música"]
FOLDER_TITLES = {"ui": "Imágenes de menú", "sfx": "Efectos", "texturas": "Texturas"}


def slot_section(key: str, slot: dict) -> str:
    """Botón de la barra pequeña al que pertenece el hueco (sonidos: Diálogos / Efectos / Música)."""
    if slot.get("section"):
        return slot["section"]
    top = key.split("/")[0]
    return FOLDER_TITLES.get(top, top.replace("_", " ").capitalize())


def slot_group(key: str, slot: dict) -> str:
    """Título de cada bloque de color de la lista: quién lo dice, de qué carpeta es…"""
    if slot.get("group"):
        return slot["group"]
    parts = key.split("/")
    if parts[0] == "ui" and len(parts) > 2:
        return "Imágenes · " + parts[1].replace("_", " ")
    return slot_section(key, slot)


def pastel(index: int, strength: float) -> str:
    """Color pastel distinto para cada grupo (tono por la razón áurea; strength = cuánto color)."""
    import colorsys
    red, green, blue = colorsys.hsv_to_rgb((index * 0.618034) % 1.0, strength, 1.0)
    return "#%02x%02x%02x" % (int(red * 255), int(green * 255), int(blue * 255))


def build_slots(game: Path) -> dict[str, dict]:
    """Todo lo que necesita el juego. Los sonidos traen diálogos (con lo que dicen), efectos y música."""
    slots = catalogo.build(game)
    if not any(key.startswith("voces/") for key in slots):
        try:
            import catalogo_audio
            for key, slot in catalogo_audio.build(game).items():
                slots[key] = slot
        except Exception as error:   # sin catálogo de audio, la ventana sigue con lo demás
            print("catalogo_audio:", error)
    return slots


def main(parent=None, title: str = "", kinds: tuple = ()) -> None:
    """`title` y `kinds` los usa gestor_audio.py para reutilizar esta ventana solo con sonidos."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    config = _load_config()
    root = tk.Toplevel(parent) if parent is not None else tk.Tk()
    root.title(title or "Zombodia · Biblioteca de assets (modelos, texturas, imágenes y sonidos)")
    root.geometry(f"{min(1500, root.winfo_screenwidth() - 80)}x{min(860, root.winfo_screenheight() - 100)}")
    default_project = os.environ["EDIE_GAME"]
    if not default_project and (Path(__file__).resolve().parent.parent / "project.godot").exists():
        default_project = str(Path(__file__).resolve().parent.parent)
    project_var = tk.StringVar(value=default_project)
    library_var = tk.StringVar(value=config.get(CONFIG_KEY, ""))
    replace_var = tk.BooleanVar(value=False)
    show_var = tk.StringVar(value="Todo lo que necesita el juego")
    tabs = [(kind, text) for kind, text in KIND_TABS if not kinds or kind in kinds]
    tab_var = tk.StringVar(value=tabs[0][0])
    section_var = tk.StringVar(value="(todo)")
    search_var = tk.StringVar()
    state: dict = {"items": [], "rows": {}, "slots": {}, "gidx": {}}

    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    for row, (label, var) in enumerate([("Carpeta del juego (la que tiene project.godot):", project_var),
                                        ("Carpeta con mis descargas:", library_var)]):
        ttk.Label(top, text=label).grid(row=row, column=0, sticky="w")
        ttk.Entry(top, textvariable=var, width=96).grid(row=row, column=1, sticky="we", padx=4)
        ttk.Button(top, text="Elegir…", command=lambda v=var: pick(v)).grid(row=row, column=2)
    ttk.Separator(top, orient="horizontal").grid(row=2, column=0, columnspan=3, sticky="we", pady=(10, 6))
    ttk.Label(top, text="Archivos WAV de audio/sfx").grid(row=3, column=0, sticky="w")
    ttk.Button(top, text="Apartar todos los WAV",
               command=lambda: delete_synth_now()).grid(row=3, column=1, sticky="w", padx=4)
    top.columnconfigure(1, weight=1)

    style = ttk.Style()
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    root.configure(background="#20242b")
    style.configure(".", background="#20242b", font=("Segoe UI", 10))
    style.configure("Treeview", rowheight=28, font=("Segoe UI", 10), background="#252b34", fieldbackground="#252b34", borderwidth=0)
    style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), background="#394657", relief="flat", padding=6)
    style.map("Treeview", background=[("selected", "#bcd4f0")], foreground=[("selected", "#000000")])
    style.configure("TButton", padding=(12, 6), relief="flat", background="#394657")
    style.map("TButton", background=[("active", "#485e79")])
    style.configure("Accent.TButton", background="#3b82f6", foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=(16, 8))
    style.map("Accent.TButton", background=[("active", "#2563eb")])
    style.configure("Go.TButton", background="#22a06b", foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=(16, 8))
    style.map("Go.TButton", background=[("active", "#168457")])
    style.configure("TCheckbutton", background="#20242b")
    style.map("Tab.Toolbutton", background=[("selected", "#456083"), ("active", "#384965")])
    style.map("Sub.Toolbutton", background=[("selected", "#286455"), ("active", "#345149")])
    style.configure("Tab.Toolbutton", padding=(16, 8), font=("Segoe UI", 11, "bold"))
    style.configure("Sub.Toolbutton", padding=(10, 3))

    def _fixed_map(option: str) -> list:   # arregla los colores de filas en algunas versiones de Tk 8.6
        return [entry for entry in style.map("Treeview", query_opt=option) if entry[:2] != ("!disabled", "!selected")]

    style.map("Treeview", foreground=_fixed_map("foreground"), background=_fixed_map("background"))

    options = ttk.Frame(root, padding=(8, 4, 8, 0))
    options.pack(fill="x")
    tab_buttons: dict = {}
    for kind, text in tabs:
        button = ttk.Radiobutton(options, text=text, value=kind, variable=tab_var, style="Tab.Toolbutton",
                                 command=lambda: change_tab())
        button.pack(side="left", padx=2)
        tab_buttons[kind] = button
    ttk.Label(options, text="    Mostrar:").pack(side="left")
    show_box = ttk.Combobox(options, textvariable=show_var, values=["Los que tienen archivo para poner", "Todo lo que necesita el juego", "Solo lo que me falta"],
                            state="readonly", width=18)
    show_box.pack(side="left")
    show_box.bind("<<ComboboxSelected>>", lambda _e: redraw())
    ttk.Label(options, text="   🔎").pack(side="left")
    ttk.Entry(options, textvariable=search_var, width=22).pack(side="left")
    search_var.trace_add("write", lambda *_a: redraw())

    subbar = ttk.Frame(root, padding=(8, 4))
    subbar.pack(fill="x")

    second = ttk.Frame(root, padding=(8, 4))
    second.pack(fill="x")
    ttk.Checkbutton(second, text="Cambiar también lo que el juego ya tiene", variable=replace_var).pack(side="left")
    ttk.Button(second, text="Qué entiende el programa…", command=lambda: dictionary_window()).pack(side="left", padx=6)
    ttk.Button(second, text="Ver mis archivos", command=lambda: files_window()).pack(side="left")
    watch_button = ttk.Button(second, text="📥 Vigilar Descargas")
    watch_button.pack(side="left", padx=6)
    analyze_button = ttk.Button(second, text="① Buscar en mi biblioteca", style="Accent.TButton")
    analyze_button.pack(side="right")
    status = ttk.Label(second, text="")
    status.pack(side="right", padx=8)

    banner = tk.Frame(root, bg="#2f3542")
    banner.pack(fill="x", before=top)
    tk.Label(banner, text="🧟  Biblioteca de assets de Zombodia", bg="#2f3542", fg="#ffffff",
             font=("Segoe UI", 15, "bold"), padx=16, pady=10).pack(side="left")
    tk.Label(banner, text="① Buscar en mi biblioteca   →   ② Revisar la lista   →   ③ Poner en el juego", bg="#2f3542",
             fg="#aeb6c6", font=("Segoe UI", 10)).pack(side="left", padx=20)
    folders_open = {"on": True}

    def toggle_folders() -> None:
        folders_open["on"] = not folders_open["on"]
        if folders_open["on"]:
            top.pack(fill="x", after=banner)
        else:
            top.pack_forget()
        folders_button.configure(text="⚙ Carpetas ▾" if folders_open["on"] else "⚙ Carpetas ▸")

    HELP = [
        ("🧱 MODELOS 3D", "#456083", [
            "Formatos: .glb (el mejor, desde Blender), .gltf, .fbx y .obj.",
            "Medida real: 1 unidad = 1 metro. Si viene en centímetros el juego lo escala solo.",
            "El frente mira hacia -Z (en Blender: Forward -Y antes de exportar). Los personajes que salen al revés se giran solos.",
            "El origen va en los pies o en la base; si flota o se hunde, el juego lo apoya en el suelo.",
            "Personajes y enemigos: con esqueleto, y animaciones llamadas reposo, caminar, atacar, morir (vale idle, walk, attack, die).",
            "Lo que se repite muchas veces (árboles, hierba, rocas): ligero, pocos cientos de triángulos. Lo que se ve una vez puede ser más detallado.",
            "Si es solo una animación de Mixamo, no es un modelo: va a la biblioteca de animaciones."]),
        ("🎨 TEXTURAS", "#cfe3ff", [
            "Formatos: .png, .jpg, .jpeg o .webp (el .tga no lo lee el juego).",
            "Color: el archivo normal, por ejemplo fortaleza_muro.png.",
            "Relieve (opcional): mismo nombre más _normal, por ejemplo fortaleza_muro_normal.png.",
            "Los juegos PBR descargados (Color, Normal, Roughness...) se juntan solos; solo se usan el color y el normal.",
            "Mejor cuadradas y que se repitan sin costuras; 1024 o 2048 px bastan (más pesa en el celular)."]),
        ("🖼 IMÁGENES DE MENÚ", "#d7f0d0", [
            "Formatos: .png (el mejor, admite transparencia), .jpg, .webp o .svg.",
            "Iconos, fondo, título, botones y paneles del inicio: el nombre debe ser exacto (mira ui/LEEME.txt).",
            "Para iconos y botones usa fondo transparente (.png)."]),
        ("🔊 SONIDOS", "#f6d4ec", [
            "Formatos: .ogg (el mejor, pesa poco), .wav y .mp3. Si hay .ogg o .mp3 con el mismo nombre que un .wav, gana el .ogg o .mp3.",
            "Efectos: nombre exacto del hueco (shoot, zombie_die...), cortos (menos de 2 segundos casi todos). Los que suenan en el espacio 3D, mejor en mono.",
            "Música: .ogg en la carpeta audio/ con el nombre de la pista (menu, superficie, juego, bosque, torre, tema). Que se pueda repetir sin corte.",
            "Diálogos: un audio por frase y el archivo se llama como la frase (ya viene escrito en la lista). Voz clara, sin música, de 1 a 5 segundos.",
            "Si un sonido suena muy fuerte o bajo, se corrige en el gestor de audio (mezcla), no hace falta editar el archivo."]),
        ("👥 TRABAJO EN EQUIPO", "#fff3b0", [
            "Cada persona pone los assets en SU copia del juego con «③ Poner en el juego lo marcado».",
            "Luego pulsa «📦 Crear paquete para el equipo»: genera un .zip con lo último que puso y su nombre.",
            "Se manda el .zip por WhatsApp, Drive, Discord... y quien lleva el proyecto pulsa «📥 Recibir paquete» y lo elige.",
            "Antes de meterlo, muestra quién lo hizo y qué trae. Lo que se reemplaza va al respaldo y se puede deshacer.",
            "Todo lo recibido queda anotado en _registro_equipo.txt (en la carpeta del juego)."]),
    ]

    def help_window() -> None:
        window = tk.Toplevel(root)
        window.title("Ayuda · formatos y requisitos")
        window.geometry("820x640")
        window.configure(background="#20242b")
        text = tk.Text(window, wrap="word", font=("Segoe UI", 11), bg="#ffffff", relief="flat", padx=18, pady=14, cursor="arrow")
        text.pack(fill="both", expand=True, padx=10, pady=10)
        text.tag_configure("intro", font=("Segoe UI", 11, "italic"), foreground="#b5c4d5", spacing3=10)
        text.insert("end", "Qué formatos entiende cada pestaña y qué necesita cada archivo para funcionar bien.\n", "intro")
        for index, (title, color, lines) in enumerate(HELP):
            text.tag_configure(f"t{index}", font=("Segoe UI", 12, "bold"), background=color, spacing1=12, spacing3=6, lmargin1=4)
            text.insert("end", f"  {title}\n", f"t{index}")
            for line in lines:
                text.insert("end", f"   •  {line}\n")
        text.configure(state="disabled")

    help_button = tk.Canvas(banner, width=34, height=34, bg="#2f3542", highlightthickness=0, cursor="hand2")
    help_button.create_oval(3, 3, 31, 31, outline="#ffffff", width=2, fill="#3d4556", tags="c")
    help_button.create_text(17, 17, text="?", fill="#ffffff", font=("Segoe UI", 14, "bold"), tags="c")
    help_button.bind("<Button-1>", lambda _e: help_window())
    help_button.bind("<Enter>", lambda _e: help_button.itemconfigure(1, fill="#4c566b"))
    help_button.bind("<Leave>", lambda _e: help_button.itemconfigure(1, fill="#3d4556"))
    help_button.pack(side="right", padx=(0, 14))

    folders_button = tk.Button(banner, text="⚙ Carpetas ▾", command=toggle_folders, bg="#3d4556", fg="#ffffff", relief="flat",
                               activebackground="#4c566b", activeforeground="#ffffff", font=("Segoe UI", 10), padx=12, pady=4,
                               cursor="hand2")
    folders_button.pack(side="right", padx=12)
    frame = ttk.Frame(root, padding=8)
    frame.pack(fill="both", expand=True)
    columns = ("usar", "hueco", "elegido", "puntos", "por_que")
    table = ttk.Treeview(frame, columns=columns, show="tree headings", height=10)
    table.heading("#0", text="Quién lo dice / grupo")
    table.column("#0", width=250, minwidth=150, anchor="w", stretch=False)
    for column, title, width in [("usar", "Usar", 54), ("hueco", "Qué necesita el juego / lo que dice", 560), ("elegido", "Archivo que se pondrá", 280), ("puntos", "Parecido", 72),
                                 ("por_que", "Por qué lo elegí", 240)]:
        table.heading(column, text=title)
        table.column(column, width=width, minwidth=min(width, 60), anchor="center" if column in ("usar", "puntos") else "w",
                     stretch=False)
    table.tag_configure("off", foreground="#999")
    table.tag_configure("none", foreground="#b03030")
    table.tag_configure("have", foreground="#2a7a3a")
    for index in range(40):
        table.tag_configure(f"h{index}", background=pastel(index, 0.32), font=("Segoe UI", 10, "bold"))
        table.tag_configure(f"c{index}", background=pastel(index, 0.13))
    scroll = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
    scroll_x = ttk.Scrollbar(frame, orient="horizontal", command=table.xview)
    table.configure(yscrollcommand=scroll.set, xscrollcommand=scroll_x.set)
    # Las barras se colocan PRIMERO para que nunca queden fuera de la ventana.
    scroll.pack(side="right", fill="y")
    scroll_x.pack(side="bottom", fill="x")
    table.pack(side="left", fill="both", expand=True)

    def wheel(event: tk.Event) -> str:
        if event.num == 4 or getattr(event, "delta", 0) > 0:
            amount = -3
        else:
            amount = 3
        if event.state & 0x1:   # con Shift: de lado
            table.xview_scroll(amount, "units")
        else:
            table.yview_scroll(amount, "units")
        return "break"

    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        table.bind(sequence, wheel)

    detail_bar = tk.Frame(root, bg="#ffffff")
    detail_bar.pack(fill="x", padx=8, pady=(0, 2))
    detail = tk.Label(detail_bar, text="Elige una fila para ver aquí la frase completa y el archivo.", anchor="w", justify="left",
                      wraplength=1120, bg="#ffffff", fg="#333", font=("Segoe UI", 11), padx=14, pady=8, relief="flat")
    detail.pack(side="left", fill="x", expand=True)

    sound_tools = tk.Frame(detail_bar, bg="#ffffff")
    sound_tools.pack(side="right", padx=(6, 10))
    play_button = tk.Button(sound_tools, text="▶  Escuchar", font=("Segoe UI", 10, "bold"),
                            bg="#2f9e68", fg="#ffffff", activebackground="#267d53", activeforeground="#ffffff",
                            relief="flat", padx=12, pady=5, cursor="hand2")
    trash_button = tk.Button(sound_tools, text="🗑  Borrar el puesto", font=("Segoe UI", 10, "bold"),
                             bg="#c0493f", fg="#ffffff", activebackground="#9c3a32", activeforeground="#ffffff",
                             relief="flat", padx=12, pady=5, cursor="hand2")
    put_button = tk.Button(sound_tools, text="📂  Poner archivo de fuera…", font=("Segoe UI", 10, "bold"),
                           bg="#3f6fc0", fg="#ffffff", activebackground="#325aa0", activeforeground="#ffffff",
                           relief="flat", padx=12, pady=5, cursor="hand2")

    def selected_slot() -> tuple[str, dict] | None:
        """El hueco de la fila elegida (no un título de grupo), o None."""
        key = table.focus()
        if not key or key.startswith("g:"):
            return None
        slot = state["slots"].get(key)
        return (key, slot) if slot is not None else None

    def placed_sound() -> Path | None:
        """El sonido que está puesto ahora en el juego para la fila elegida (o None)."""
        chosen = selected_slot()
        if chosen is None or chosen[1]["kind"] != "sonido":
            return None
        have = chosen[1].get("have")
        return have if (have and Path(have).exists()) else None

    def refresh_sound_tools() -> None:
        if selected_slot() is not None:
            put_button.pack(side="left", padx=2)
        else:
            put_button.pack_forget()
        if placed_sound() is not None:
            play_button.pack(side="left", padx=2)
            trash_button.pack(side="left", padx=2)
        else:
            play_button.pack_forget()
            trash_button.pack_forget()

    def play_now() -> None:
        path = placed_sound()
        if path is None:
            return
        try:
            open_externally(Path(path))
        except OSError as error:
            messagebox.showerror("Escuchar", f"No se pudo abrir el reproductor:\n{error}")

    def trash_now() -> None:
        path = placed_sound()
        if path is None:
            return
        if not messagebox.askyesno("Borrar sonido", f"¿Quitar «{Path(path).name}» del juego?\n\n"
                                   "Se guarda en el respaldo; puedes recuperarlo con «Deshacer lo último»."):
            return
        name = delete_placed(Path(path), Path(project_var.get()))
        status.configure(text=f"Sonido quitado: {name}  ·  recuperable con «Deshacer lo último».")
        show_catalog()

    def put_now() -> None:
        chosen = selected_slot()
        if chosen is None:
            return
        slot = chosen[1]
        game = project()
        if game is None:
            messagebox.showwarning("Proyecto", "Elige la carpeta del juego primero.")
            return
        allowed = slot_extensions(slot)
        kind_name = {"modelo": "modelo 3D", "sonido": "sonido"}.get(slot["kind"], "imagen/textura")
        patterns = " ".join("*" + ext for ext in sorted(allowed))
        picked = filedialog.askopenfilename(title=f"Elige un {kind_name} para «{slot['name']}»",
                                            filetypes=[(f"Archivos de {kind_name}", patterns), ("Todos", "*.*")])
        if not picked:
            return
        file = Path(picked)
        converted_from = ""
        if file.suffix.lower() not in allowed:
            if slot["kind"] == "modelo":
                messagebox.showwarning("Formato que no va", f"Este hueco necesita un {kind_name} ({patterns}).\n"
                                       "Los modelos 3D no se pueden convertir aquí; expórtalo a .glb desde Blender.")
                return
            target = ".ogg" if slot["kind"] == "sonido" else ".png"
            if not ffmpeg_available():
                messagebox.showwarning("Formato que no va", f"«{file.name}» no es un formato que el juego acepte y "
                                       "no encontré ffmpeg para convertirlo (es el mismo que usan los generadores de audio).")
                return
            if not messagebox.askyesno("Convertir y poner",
                                       f"«{file.name}» no es un formato que el juego acepte.\n\n"
                                       f"¿Lo convierto a {target} y lo pongo como «{slot['name']}»?"):
                return
            status.configure(text=f"Convirtiendo «{file.name}» a {target}…")
            root.update_idletasks()
            try:
                converted = convert_to_compatible(file, slot["kind"])
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
                messagebox.showerror("No se pudo convertir", f"{type(error).__name__}: {error}")
                return
            converted_from = file.name
            file = converted
        else:
            if not messagebox.askyesno("Poner archivo de fuera",
                                       f"¿Poner «{file.name}» en el juego como «{slot['name']}»?\n\n"
                                       "Lo que hubiera ahí se guarda en el respaldo; se deshace con «Deshacer lo último».\n"
                                       "Después vuelve a Godot para que lo importe."):
                return
        try:
            install_external(file, slot, game)
        except (OSError, KeyError, zipfile.BadZipFile, ValueError) as error:
            messagebox.showerror("No se pudo poner", f"{type(error).__name__}: {error}")
            return
        extra = f" (convertido de «{converted_from}»)" if converted_from else ""
        status.configure(text=f"Puesto «{file.name}» en «{slot['name']}»{extra}  ·  vuelve a Godot para importarlo.")
        show_catalog()

    play_button.configure(command=play_now)
    trash_button.configure(command=trash_now)
    put_button.configure(command=put_now)

    def show_detail(_event: object = None) -> None:
        key = table.focus()
        if not key:
            return
        refresh_sound_tools()
        if key.startswith("g:"):
            detail.configure(text=table.item(key, "text").strip())
            return
        slot = state["slots"][key]
        row = state["rows"][key]
        lines = []
        if slot.get("text"):
            lines.append("“" + slot["text"] + "”")
            lines.append(f"Lo dice: {slot_group(key, slot)}   ·   archivo: {key}")
        else:
            lines.append(key)
            lines.append(catalogo.describe(slot))
        if row["choice"]:
            lines.append("Se pondrá: " + row["choice"][1].label())
        detail.configure(text="\n".join(lines))

    table.bind("<<TreeviewSelect>>", show_detail)

    bottom = ttk.Frame(root, padding=8)
    bottom.pack(fill="x")
    ttk.Label(bottom, foreground="#b5c4d5",
              text="Clic en el cuadrito de «Usar» para marcar o quitar (en un título de color, marca todo el grupo) · doble clic en una fila para elegir otro archivo").pack(side="left")
    apply_button = ttk.Button(bottom, text="③ Poner en el juego lo marcado", style="Go.TButton")
    apply_button.pack(side="right")
    undo_button = ttk.Button(bottom, text="Deshacer lo último")
    undo_button.pack(side="right", padx=6)
    team_in_button = ttk.Button(bottom, text="📥 Recibir paquete")
    team_in_button.pack(side="right", padx=2)
    team_out_button = ttk.Button(bottom, text="📦 Crear paquete para el equipo")
    team_out_button.pack(side="right", padx=2)

    def pick(var: tk.StringVar) -> None:
        chosen = filedialog.askdirectory(initialdir=var.get() or str(Path.home()))
        if chosen:
            var.set(chosen)
            remember()
            if var is project_var:
                show_catalog()

    def remember() -> None:
        data = _load_config()
        data["project"] = project_var.get()
        data[CONFIG_KEY] = library_var.get()
        _save_config(data)

    def project() -> Path | None:
        path = Path(project_var.get())
        return path if (path / "project.godot").exists() else None

    def show_catalog() -> None:
        """Al abrir: la lista completa de huecos del juego ya aparece, sin analizar nada."""
        game = project()
        if game is None:
            return
        status.configure(text="Leyendo el juego…")
        root.update()
        slots = build_slots(game)
        state["slots"] = slots
        state["items"] = []
        state["rows"] = propose([], slots, False, {"modelo", "textura", "imagen", "sonido"})
        change_tab()

    def analyze_now() -> None:
        game = project()
        library = Path(library_var.get())
        if game is None:
            messagebox.showwarning("Proyecto", "Elige la carpeta del proyecto (la que tiene project.godot).")
            return
        if not library.is_dir():
            messagebox.showwarning("Biblioteca", "Elige la carpeta donde guardas tus descargas.")
            return
        remember()
        status.configure(text="Leyendo el juego…")
        root.update()
        slots = build_slots(game)
        status.configure(text="Buscando archivos…")
        root.update()
        items = find_items(library)

        def progress(done: int, total: int) -> None:
            status.configure(text=f"Leyendo {done} de {total}…")
            root.update()

        try:
            analyze(items, progress)
            proposed = propose(items, slots, replace_var.get(), {"modelo", "textura", "imagen", "sonido"})
        except Exception as error:   # que un archivo raro no deje la ventana vacía
            messagebox.showerror("No pude leer tu biblioteca", f"{type(error).__name__}: {error}")
            show_catalog()
            return
        state["slots"] = slots
        state["items"] = items
        state["rows"] = proposed
        found = sum(1 for row in proposed.values() if row["choice"] is not None)
        change_tab()
        status.configure(text=status.cget("text") + f" · {found} huecos con archivo propuesto")

    def tab_kinds() -> set:
        return {tab_var.get()}

    def sections_of(kind: str) -> list[str]:
        found = {slot_section(key, slot) for key, slot in state["slots"].items() if slot["kind"] == kind}
        ordered = [name for name in SOUND_SECTIONS if name in found]
        return ordered + sorted(found - set(ordered))

    def change_tab() -> None:
        """Cambió la pestaña grande: rehace la barra pequeña (secciones) y la lista."""
        section_var.set("(todo)")
        table.heading("#0", text="Quién lo dice / grupo" if tab_var.get() == "sonido" else "Grupo")
        for child in subbar.winfo_children():
            child.destroy()
        if state["slots"]:
            ttk.Label(subbar, text="Sección:").pack(side="left")
            names = ["(todo)"] + sections_of(tab_var.get())
            for name in names:
                count = sum(1 for key, slot in state["slots"].items()
                            if slot["kind"] == tab_var.get() and (name == "(todo)" or slot_section(key, slot) == name))
                ttk.Radiobutton(subbar, text=f"{'Todo' if name == '(todo)' else name} ({count})", value=name,
                                variable=section_var, style="Sub.Toolbutton", command=redraw).pack(side="left", padx=2)
            for kind, text in tabs:
                total = sum(1 for slot in state["slots"].values() if slot["kind"] == kind)
                tab_buttons[kind].configure(text=f"{text} ({total})")
        redraw()

    def visible(key: str) -> bool:
        slot = state["slots"][key]
        row = state["rows"].get(key)
        if row is None or slot["kind"] not in tab_kinds():
            return False
        if section_var.get() != "(todo)" and slot_section(key, slot) != section_var.get():
            return False
        needle = search_var.get().strip().lower()
        if needle and needle not in (key + " " + slot.get("text", "") + " " + catalogo.describe(slot)).lower():
            return False
        mode = show_var.get()
        if mode == "Los que tienen archivo para poner":
            return row["choice"] is not None
        if mode == "Solo lo que me falta":
            return not row["exists"]
        return True

    def redraw() -> None:
        table.delete(*table.get_children())
        if not state["rows"]:
            return
        groups: dict[str, list[str]] = {}
        for key in sorted(state["rows"]):
            if visible(key):
                slot = state["slots"][key]
                groups.setdefault(slot_group(key, slot), []).append(key)
        all_groups = sorted({slot_group(k, s) for k, s in state["slots"].items()})
        state["gidx"] = {name: index for index, name in enumerate(all_groups)}
        order = {name: index for index, name in enumerate(SOUND_SECTIONS)}
        shown = proposals = 0
        for group in sorted(groups, key=lambda g: (order.get(slot_section(groups[g][0], state["slots"][groups[g][0]]), 9), g)):
            table.insert("", "end", iid="g:" + group, open=True, tags=(f"h{state['gidx'][group] % 40}",))
            for key in groups[group]:
                table.insert("g:" + group, "end", iid=key)
                draw(key)
                shown += 1
                proposals += 1 if state["rows"][key]["apply"] else 0
            header(group)
        apart = sum(1 for item in state["items"] if item.kind == "animacion")
        extra = f" · {apart} animaciones apartadas (van a la biblioteca de animaciones)" if apart else ""
        status.configure(text=f"{len(state['items'])} archivos · {shown} en la lista · {proposals} marcados{extra}")

    def header(group: str) -> None:
        """Título del bloque: nombre, cuántos hay y cuántos están marcados."""
        iid = "g:" + group
        if not table.exists(iid):
            return
        kids = table.get_children(iid)
        marked = sum(1 for key in kids if state["rows"][key]["apply"])
        usable = sum(1 for key in kids if state["rows"][key]["choice"] is not None)
        table.item(iid, text=f"  {group}   ({len(kids)})",
                   values=("☑" if usable and marked == usable else "☐", "", "", "", f"{marked} marcados" if marked else ""))

    def draw(key: str) -> None:
        row = state["rows"][key]
        slot = state["slots"][key]
        choice = row["choice"]
        if choice is None:
            tag, text = ("have", "✔ ya lo tienes") if row["exists"] else ("none", "— nada que sirva en tu biblioteca")
        elif row["exists"] and not row["apply"]:
            tag, text = "have", "✔ ya lo tienes · mejor opción: " + choice[1].label()
        else:
            tag, text = ("" if row["apply"] else "off"), choice[1].label()
        points = str(choice[0]) if choice else ""
        why = "; ".join(choice[2][:4]) if choice else ""
        name = ("“" + slot["text"] + "”") if slot.get("text") else key
        group_tag = f"c{state['gidx'].get(slot_group(key, slot), 0) % 40}"
        table.item(key, values=("☑" if row["apply"] else "☐", name, text, points, why), tags=(group_tag, tag) if tag else (group_tag,))

    def toggle(event: tk.Event) -> None:
        key = table.identify_row(event.y)
        if not key or table.identify_column(event.x) != "#1":
            return
        if key.startswith("g:"):   # título de grupo: marca/desmarca todo el bloque
            kids = [k for k in table.get_children(key) if state["rows"][k]["choice"] is not None]
            turn_on = not all(state["rows"][k]["apply"] for k in kids)
            for kid in kids:
                state["rows"][kid]["apply"] = turn_on
                draw(kid)
            header(key[2:])
            return
        row = state["rows"][key]
        if row["choice"] is not None:
            row["apply"] = not row["apply"]
            draw(key)
            parent_id = table.parent(key)
            if parent_id:
                header(parent_id[2:])

    def choose_other(_event: tk.Event) -> None:
        key = table.focus()
        if not key or key.startswith("g:"):
            return
        row = state["rows"][key]
        options_list = row["alternatives"]
        if not options_list:
            messagebox.showinfo("Sin opciones", "Tu biblioteca no tiene nada que sirva para esto.")
            return
        window = tk.Toplevel(root)
        window.title(key)
        window.transient(root)
        listbox = tk.Listbox(window, width=130, height=min(10, len(options_list)))
        for points, item, reasons in options_list:
            listbox.insert("end", f"{points:>4}  {item.label()}   — {'; '.join(reasons[:3])}")
        listbox.pack(fill="both", expand=True, padx=8, pady=8)
        listbox.selection_set(0)

        def accept() -> None:
            selection = listbox.curselection()
            if selection:
                row["choice"] = options_list[selection[0]]
                row["apply"] = True
                draw(key)
                header(slot_group(key, state["slots"][key]))
            window.destroy()

        ttk.Button(window, text="Usar este", command=accept).pack(pady=(0, 8))
        listbox.bind("<Double-1>", lambda _e: accept())

    def apply_now() -> None:
        game = project()
        if game is None:
            return
        chosen = [key for key, row in state["rows"].items() if row["apply"] and row["choice"]]
        if not chosen:
            messagebox.showinfo("Nada que aplicar", "Marca alguna fila en la columna «Usar».")
            return
        if not messagebox.askyesno("Aplicar", f"¿Copiar {len(chosen)} archivos al juego?\n"
                                              "Lo que se reemplace se guarda en _respaldo_assets."):
            return
        done, backup, errors = apply_rows(state["rows"], state["slots"], game)
        if errors:
            messagebox.showerror("Algunos fallaron", "\n".join(errors[:12]))
        messagebox.showinfo("Listo", f"✔ {done} archivos copiados.\nRespaldo: {backup.name}\n"
                                     "Vuelve a Godot para que los importe. Mira la Sala de modelos del modo test.")
        analyze_now()

    def delete_synth_now() -> None:
        game = project()
        if game is None:
            messagebox.showwarning("Proyecto", "Elige la carpeta del juego primero.")
            return
        files = synth_sfx_files(game)
        if not files:
            messagebox.showinfo("Archivos WAV", "No encontré archivos WAV en audio/sfx.")
            return
        preview = "\n".join("• " + path.name for path in files[:15])
        if len(files) > 15:
            preview += f"\n…y {len(files) - 15} más"
        if not messagebox.askyesno("Borrar archivos WAV",
                                   f"¿Quitar los {len(files)} archivos WAV de audio/sfx, incluidos los tuyos?\n\n"
                                   f"{preview}\n\nTus sonidos propios (.ogg/.mp3) se quedan. "
                                   "Se guardan en el respaldo; se recuperan con «Deshacer lo último»."):
            return
        count, _names = delete_synth_sfx(game)
        status.configure(text=f"Borrados {count} archivos WAV  ·  recuperables con «Deshacer lo último».")
        show_catalog()

    def undo_now() -> None:
        game = project()
        if game is None:
            return
        if messagebox.askyesno("Deshacer", "¿Deshacer la última vez que aplicaste?"):
            messagebox.showinfo("Deshacer", undo_last(game))
            analyze_now()

    def team_out() -> None:
        game = project()
        if game is None:
            messagebox.showwarning("Juego", "Elige la carpeta del juego primero.")
            return
        from tkinter import simpledialog
        data = _load_config()
        author = simpledialog.askstring("Tu nombre", "¿Cómo te llamas? (sale en el paquete para que tu equipo sepa quién lo hizo)",
                                        initialvalue=data.get("nombre", ""), parent=root)
        if author is None:
            return
        data["nombre"] = author
        _save_config(data)
        chosen = filedialog.asksaveasfilename(defaultextension=".zip", initialfile=f"paquete_{author or 'equipo'}_{time.strftime('%Y%m%d_%H%M')}.zip",
                                              filetypes=[("Paquete de equipo", "*.zip")])
        if not chosen:
            return
        count, message = export_package(game, author, Path(chosen))
        (messagebox.showinfo if count else messagebox.showwarning)("Paquete", message + ("\nMándalo a quien lleva el proyecto." if count else ""))

    def team_in() -> None:
        game = project()
        if game is None:
            messagebox.showwarning("Juego", "Elige la carpeta del juego primero.")
            return
        chosen = filedialog.askopenfilename(filetypes=[("Paquete de equipo", "*.zip")])
        if not chosen:
            return
        try:
            info = read_package(Path(chosen))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
            messagebox.showerror("Paquete no válido", str(error))
            return
        resumen = "\n".join(info.get("cambios", [])[:15])
        if not messagebox.askyesno("Recibir paquete", f"De: {info.get('autor', '?')}  ({info.get('fecha', '?')})\n"
                                   f"{len(info['archivos'])} archivos:\n\n{resumen}\n\n¿Meterlos en el juego?\n"
                                   "Lo que se reemplace se guarda en _respaldo_assets."):
            return
        count, _info = import_package(game, Path(chosen))
        messagebox.showinfo("Listo", f"✔ {count} archivos recibidos. Vuelve a Godot para que los importe.")
        show_catalog()

    def dictionary_window() -> None:
        window = tk.Toplevel(root)
        window.title("Diccionario de assets (inglés → español)")
        window.geometry("820x520")
        query = tk.StringVar()
        entry = ttk.Entry(window, textvariable=query, width=40)
        entry.pack(padx=8, pady=8, anchor="w")
        test = ttk.Label(window, text="Escribe una palabra o un nombre de archivo entero (ej. Oak_Tree_LowPoly_v2.glb).",
                         foreground="#b5c4d5")
        test.pack(anchor="w", padx=8)
        listbox = tk.Listbox(window, font=("Consolas", 10))
        listbox.pack(fill="both", expand=True, padx=8, pady=8)

        def refresh(*_args: object) -> None:
            listbox.delete(0, "end")
            text = query.get().strip()
            if not text:
                return
            found, unknown = dic.concepts(text)
            listbox.insert("end", f"Entiende: {', '.join(found) or '—'}    No entiende: {', '.join(unknown) or '—'}")
            listbox.insert("end", "")
            for english, spanish, note in dic.search(text)[:200]:
                listbox.insert("end", f"{english[:48]:48} → {spanish:26} {note}")

        query.trace_add("write", refresh)
        entry.focus_set()

    def files_window() -> None:
        if not state["items"]:
            messagebox.showinfo("Primero analiza", "Pulsa ① ANALIZAR primero.")
            return
        window = tk.Toplevel(root)
        window.title("Tus archivos: qué entiende el programa de cada uno")
        window.geometry("1180x560")
        cols = ("archivo", "tipo", "entiende", "datos", "va_a", "avisos")
        tree = ttk.Treeview(window, columns=cols, show="headings")
        for column, title, width in [("archivo", "Archivo", 300), ("tipo", "Tipo", 80), ("entiende", "Entiende", 200),
                                     ("datos", "Datos", 220), ("va_a", "Va a", 180), ("avisos", "Avisos", 200)]:
            tree.heading(column, text=title)
            tree.column(column, width=width, anchor="w")
        tree.pack(fill="both", expand=True, padx=8, pady=8)
        destination = {row["choice"][1].key: key for key, row in state["rows"].items() if row["choice"]}
        for index, item in enumerate(state["items"]):
            info = item.info
            data = ""
            if item.kind == "modelo":
                size = info.get("size")
                data = (f"{size[0]:.2f}×{size[1]:.2f}×{size[2]:.2f} m · " if size else "") + f"{info.get('tris', '?')} tri"
                if info.get("skinned"):
                    data += " · esqueleto"
            elif item.kind == "imagen":
                pixels = info.get("pixels")
                data = (f"{pixels[0]}×{pixels[1]} px · " if pixels else "") + item.map
            elif item.kind == "sonido":
                data = f"{info.get('seconds') or '?'} s"
            elif item.kind == "animacion":
                data = "animación (biblioteca de animaciones)"
            tree.insert("", "end", iid=str(index), values=(item.name, item.kind, ", ".join(item.strong + item.weak[:3]) or "?",
                                                           data, destination.get(item.key, ""), "; ".join(item.notes[:2])))

    # --- Vigilar Descargas: lo que bajes se coloca solo (tú solo confirmas) -------------------
    watching = {"on": False, "since": 0.0, "seen": set()}

    def downloads_folder() -> Path:
        data = _load_config()
        folder = Path(data.get("downloads", "")) if data.get("downloads") else Path.home() / "Downloads"
        if not folder.exists():
            folder = Path.home() / "Descargas"
        return folder

    def toggle_watch() -> None:
        if project() is None:
            messagebox.showwarning("Proyecto", "Elige la carpeta del proyecto primero.")
            return
        watching["on"] = not watching["on"]
        watching["since"] = time.time()
        watch_button.configure(text="⏹ Dejar de vigilar" if watching["on"] else "📥 Vigilar Descargas")
        status.configure(text=f"Vigilando {downloads_folder()}…" if watching["on"] else "")
        if watching["on"]:
            if not state["slots"]:
                state["slots"] = build_slots(project())
            poll()

    def poll() -> None:
        if not watching["on"]:
            return
        folder = downloads_folder()
        wanted = MODEL_EXT | IMAGE_EXT | SOUND_EXT
        try:
            entries = list(folder.iterdir())
        except OSError:
            entries = []
        for path in entries:
            if path.suffix.lower() not in wanted or str(path) in watching["seen"]:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_mtime < watching["since"] or stat.st_size == 0:
                continue
            watching["seen"].add(str(path))
            arrived(path)
        root.after(2000, poll)

    def arrived(path: Path) -> None:
        item = Item(path)
        analyze([item])
        if item.kind == "animacion":
            status.configure(text=f"{path.name}: es una animación → usa la biblioteca o el gestor de animaciones.")
            return
        if item.kind == "imagen" and item.map != "color":
            status.configure(text=f"{path.name}: mapa {item.map} (se instala junto a su textura de color).")
            return
        options_list = best_slots(item, state["slots"])
        window = tk.Toplevel(root)
        window.title(f"Nuevo: {path.name}")
        window.transient(root)
        ttk.Label(window, text=f"{path.name}\nEntiendo: {dic.translate(path.name)}", padding=8).pack(anchor="w")
        if not options_list:
            ttk.Label(window, text="No sé a qué hueco del juego va. Renómbralo o mira el Diccionario.", padding=8).pack()
            ttk.Button(window, text="Cerrar", command=window.destroy).pack(pady=8)
            return
        listbox = tk.Listbox(window, width=110, height=len(options_list))
        for points, key, why in options_list:
            have = "  (reemplaza el que tienes)" if state["slots"][key]["have"] else ""
            listbox.insert("end", f"{points:>4}  {key}{have}   — {'; '.join(why[:3])}")
        listbox.pack(fill="both", expand=True, padx=8)
        listbox.selection_set(0)

        def place() -> None:
            selection = listbox.curselection()
            if not selection:
                return
            points, key, why = options_list[selection[0]]
            rows = {key: {"choice": (points, item, why), "apply": True, "alternatives": [], "exists": False}}
            done, _backup, errors = apply_rows(rows, state["slots"], project())
            status.configure(text=f"✔ {path.name} → {key}" if done else f"Error: {'; '.join(errors)}")
            state["slots"] = build_slots(project())
            window.destroy()

        buttons = ttk.Frame(window, padding=8)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Ignorar", command=window.destroy).pack(side="right", padx=4)
        ttk.Button(buttons, text="✔ COLOCAR", command=place).pack(side="right")
        listbox.bind("<Double-1>", lambda _e: place())

    watch_button.configure(command=toggle_watch)
    analyze_button.configure(command=analyze_now)
    apply_button.configure(command=apply_now)
    undo_button.configure(command=undo_now)
    team_out_button.configure(command=team_out)
    team_in_button.configure(command=team_in)
    table.bind("<Button-1>", toggle, add="+")
    table.bind("<Double-1>", choose_other)
    root.after(100, show_catalog)
    if project() is not None and Path(library_var.get()).is_dir():
        root.after(150, toggle_folders)
    root.protocol("WM_DELETE_WINDOW", lambda: (remember(), root.destroy()))
    if parent is None:
        root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--informe":
        project_path = Path(__file__).resolve().parent.parent
        if "--proyecto" in sys.argv:
            project_path = Path(sys.argv[sys.argv.index("--proyecto") + 1])
        print(report(Path(sys.argv[2]), project_path))
    else:
        main()
