"""Materiales locales: registro, detección de mapas, importación, paquetes a demanda y lectura de .mhmat."""
from __future__ import annotations

import hashlib
import re
import shutil
import struct
import tempfile
import urllib.request
from pathlib import Path

from ..errors import CoreError
from ..safety import LIMITS
from ..generation import wardrobe
from ..paths import data_home, read_json, sha256_file, write_json

HERE = Path(__file__).parent
CATEGORIES = ("skin", "hair", "eyes", "fabric", "denim", "wool", "leather", "metal", "rubber", "plastic", "other")
UV_MODES = ("none", "tileable", "human_uv", "eye_uv", "custom")
# rugosidad permitida: el brillo nunca sale de lo plausible para ese material
ROUGHNESS = {"skin": (0.3, 0.8), "hair": (0.25, 0.85), "eyes": (0.02, 0.4), "fabric": (0.5, 1.0),
             "denim": (0.55, 1.0), "wool": (0.7, 1.0), "leather": (0.2, 0.9), "metal": (0.05, 0.8),
             "rubber": (0.3, 1.0), "plastic": (0.08, 0.85), "other": (0.05, 1.0)}
IMAGES = (".png", ".jpg", ".jpeg")
MAX_IMAGE = 60_000_000
COLOR_MAPS = {"base_color", "emission"}
_KINDS = (("base_color", {"basecolor", "albedo", "diffuse", "diff", "color", "col"}),
          ("roughness", {"roughness", "rough"}), ("gloss", {"gloss", "glossiness", "smoothness"}),
          ("metallic", {"metalness", "metallic"}), ("ao", {"ao", "ambientocclusion", "occlusion"}),
          ("opacity", {"opacity", "alpha"}), ("normal", {"normal", "normalgl", "normaldx", "nor", "nrm"}),
          ("displacement", {"displacement", "disp", "height"}))


def library_dir() -> Path:
    return data_home() / "materials"


def image_size(path: Path) -> tuple[int, int]:
    """Tamaño leído de la cabecera PNG/JPEG; rechaza lo que no sea una imagen de esos formatos."""
    path = Path(path)
    if not path.is_file():
        raise CoreError("MATERIAL_MAP_MISSING", f"Falta la textura {path.name}")
    if path.stat().st_size > MAX_IMAGE:
        raise CoreError("ASSET_CORRUPT", f"Textura demasiado grande: {path.name}")
    data = path.read_bytes()
    size = None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 33:
        size = struct.unpack(">II", data[16:24])
    elif data[:2] == b"\xff\xd8":
        offset = 2
        while offset + 9 < len(data) and data[offset] == 0xFF:
            marker, length = data[offset + 1], struct.unpack(">H", data[offset + 2:offset + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[offset + 5:offset + 9])
                size = (width, height)
                break
            offset += 2 + length
    if not size or not 0 < min(size) or max(size) > LIMITS["max_image_side"]:
        raise CoreError("ASSET_CORRUPT", f"No es una textura PNG o JPEG válida (máximo {LIMITS['max_image_side']} px): {path.name}")
    return size


def map_kind(name: str) -> str | None:
    """Tipo de mapa si el nombre termina en un token reconocido ("tela_Roughness", "x_nor_gl_1k"); si no, None."""
    stem = re.sub(r"([a-z])([A-Z])", r"\1_\2", Path(name).stem)
    words = [w for w in re.split(r"[^a-z]+", stem.lower()) if w]
    while words and words[-1] in {"gl", "dx", "opengl", "directx", "k", "jpg", "png"}:
        words.pop()
    ending = {"".join(words[-n:]) for n in (1, 2) if words}
    return next((kind for kind, options in reversed(_KINDS) if options & ending), None)


def normal_convention(name: str) -> str | None:
    found = re.search(r"normal_?(gl|dx)|nor_(gl|dx)|(opengl|directx)", Path(name).name.lower())
    if not found:
        return None
    return "opengl_plus_y" if (found[1] or found[2] or found[3]) in ("gl", "opengl") else "directx_minus_y"


def detect_maps(folder: Path, convention: str | None, gloss_inverse: bool) -> tuple[dict, list[str]]:
    """Mapas por nombre. Lo ambiguo se pregunta; lo desconocido se ignora y se informa."""
    found: dict[str, list[Path]] = {}
    ignored = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in IMAGES):
        kind = map_kind(path.name)
        if kind in (None, "displacement"):
            ignored.append(path.name)
        else:
            found.setdefault(kind, []).append(path)
    normals = found.pop("normal", [])
    if len(normals) > 1:  # normalmente vienen GL y DX: basta el nativo
        chosen = [n for n in normals if normal_convention(n.name) == (convention or "opengl_plus_y")]
        ignored += [n.name for n in normals if n not in chosen]
        normals = chosen or normals
    if duplicated := [k for k, v in {**found, "normal": normals}.items() if len(v) > 1]:
        raise CoreError("CONFIRMATION_REQUIRED", f"Varios archivos para: {', '.join(duplicated)}",
                        "Deje un solo conjunto o use un manifiesto material.json")
    maps = {kind: {"file": files[0]} for kind, files in found.items()}
    if normals:
        convention = normal_convention(normals[0].name) or convention
        if convention is None:
            raise CoreError("CONFIRMATION_REQUIRED", "El mapa de normales no declara su convención",
                            "Indique normal_convention = opengl_plus_y o directx_minus_y")
        maps["normal"] = {"file": normals[0], "convention": convention}
    if "gloss" in maps:
        if not gloss_inverse:
            raise CoreError("CONFIRMATION_REQUIRED", "Hay un mapa de brillo (gloss), no de rugosidad",
                            "Confirme gloss_is_inverse_roughness para convertirlo como 1 - brillo")
        gloss = maps.pop("gloss")
        maps.setdefault("roughness", {**gloss, "invert": True})
    return maps, ignored


def store(meta: dict, maps: dict, library: Path | None = None) -> dict:
    """maps: tipo -> {file: Path, convention?, invert?}. Copia los originales sin modificarlos."""
    library = Path(library or library_dir())
    if not maps:
        raise CoreError("MATERIAL_MAP_MISSING", "El material no tiene ningún mapa reconocible")
    files, described, sides = {}, {}, []
    for kind, item in sorted(maps.items()):
        source = Path(item["file"])
        size = image_size(source)
        sides.append(max(size))
        if files.setdefault(source.name, source) != source:
            raise CoreError("ASSET_CORRUPT", f"Dos texturas distintas se llaman {source.name}")
        described[kind] = {**item, "file": source.name, "size": list(size), "sha256": sha256_file(source),
                           "color_space": "sRGB" if kind in COLOR_MAPS else "Non-Color"}
    if meta["category"] not in CATEGORIES or meta["uv_mode"] not in UV_MODES:
        raise CoreError("INVALID_INPUT", f"Categorías: {', '.join(CATEGORIES)}")
    if meta["uv_mode"] == "tileable" and not 0.001 <= meta["tile_size_m"] <= 20:
        raise CoreError("INVALID_INPUT", "tile_size_m debe estar entre 0.001 y 20")
    identity = hashlib.sha256(repr(sorted((k, v["sha256"]) for k, v in described.items())).encode()).hexdigest()
    record = {"schema_version": "1.0", "id": f"{wardrobe.slug(meta['display_name']['es'])}-{identity[:8]}", **meta,
              "version": identity[:12], "maps": described, "resolution": max(sides),
              "redistributable": meta["license"] in wardrobe.ALLOWED_LICENSES}
    target = library / record["id"]
    if not (target / "material.json").is_file():
        library.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=library, prefix=".new-") as tmp:
            staging = Path(tmp) / record["id"]
            staging.mkdir()
            for name, path in files.items():
                shutil.copyfile(path, staging / name)
            write_json(staging / "material.json", record)
            staging.rename(target)
    return read_json(target / "material.json", "ASSET_CORRUPT")


def import_material(path: Path, *, name: str | None = None, category: str | None = None, uv_mode: str = "tileable",
                    tile_size_m: float | None = None, license_id: str | None = None, author: str | None = None,
                    source_url: str | None = None, private: bool = False, normal_convention: str | None = None,
                    gloss_is_inverse_roughness: bool = False, library: Path | None = None) -> dict:
    """Carpeta o ZIP con mapas detectados por nombre, o con un material.json que los declara."""
    path = Path(path)
    if normal_convention not in (None, "opengl_plus_y", "directx_minus_y"):
        raise CoreError("INVALID_INPUT", "normal_convention: opengl_plus_y o directx_minus_y")
    if uv_mode not in ("tileable", "human_uv", "eye_uv"):
        raise CoreError("INVALID_INPUT", "uv_mode: tileable, human_uv o eye_uv")
    with tempfile.TemporaryDirectory(prefix="cc_mat_") as tmp:
        root = Path(tmp).resolve() if path.is_file() else path.resolve()
        if path.is_file():
            wardrobe.safe_unzip(path, root)
        elif not path.is_dir():
            raise CoreError("INVALID_INPUT", "La carpeta o el ZIP no existe")
        declared = read_json(root / "material.json", "ASSET_CORRUPT") if (root / "material.json").is_file() else {}
        if not isinstance(declared, dict) or not isinstance(declared.get("maps", {}), dict):
            raise CoreError("ASSET_CORRUPT", "material.json no es válido")
        ignored: list[str] = []
        if declared.get("maps"):
            maps = {}
            for kind, item in declared["maps"].items():
                item = item if isinstance(item, dict) else {"file": item}
                if kind not in ("base_color", "roughness", "metallic", "ao", "normal", "opacity") \
                        or not isinstance(item.get("file"), str):
                    raise CoreError("ASSET_CORRUPT", f"Mapa no admitido en el manifiesto: {kind}")
                maps[kind] = {"file": wardrobe.reference(root, item["file"], root)}
                if kind == "normal":
                    maps[kind]["convention"] = declared.get("normal_convention") or normal_convention
                    if maps[kind]["convention"] not in ("opengl_plus_y", "directx_minus_y"):
                        raise CoreError("CONFIRMATION_REQUIRED", "Falta la convención del mapa de normales")
        else:
            maps, ignored = detect_maps(root, normal_convention, gloss_is_inverse_roughness)
        license_id = wardrobe.check_license(license_id or declared.get("license"), author or declared.get("author"),
                                            private)
        names = declared.get("display_name") or {}
        title = name or names.get("es") or path.stem
        size = tile_size_m or declared.get("tile_size_m")
        category = category or declared.get("category")
        if category is None:
            raise CoreError("INVALID_INPUT", "Indique la categoría", ", ".join(CATEGORIES))
        record = store({"display_name": {"es": title, "en": names.get("en") or title}, "category": category,
                        "source_type": "user_pbr", "license": license_id, "author": author or declared.get("author"),
                        "source_url": source_url or declared.get("source_url"), "uv_mode": uv_mode,
                        "tile_size_m": float(size or 0.3), "tile_size_estimated": size is None,
                        "defaults": {}, "tags": [], "transforms": []}, maps, library)
    return {"material": record, "ignored_files": ignored}


# --- .mhmat ------------------------------------------------------------------
def read_mhmat(path: Path) -> dict:
    data: dict = {"tags": []}
    for line in wardrobe.lines(path):
        words = line.split(None, 1)
        if len(words) == 2 and not line.startswith(("#", "//")):
            if words[0] == "tag":
                data["tags"].append(words[1].strip())
            else:
                data[words[0]] = words[1].strip()
    return data


CATEGORY_OF_SLOT = {"hair": "hair", "eyebrows": "hair", "eyelashes": "hair", "eyes": "eyes"}
ROUGHNESS_OF_SLOT = {"hair": 0.55, "eyebrows": 0.7, "eyelashes": 0.7, "eyes": 0.1, "teeth": 0.3, "tongue": 0.4,
                     "footwear": 0.5}


def mhmat_spec(folder: Path, mhmat: str | None, slot: str) -> dict:
    """Material propio de una prenda como especificación PBR. El .mhmat no declara rugosidad: se supone por slot."""
    spec = {"category": CATEGORY_OF_SLOT.get(slot, "other"), "base_color": [0.5, 0.5, 0.5],
            "roughness": ROUGHNESS_OF_SLOT.get(slot, 0.8), "metallic": 0.0, "alpha_mode": "OPAQUE", "maps": {},
            "uv_mode": "custom", "assumptions": ["roughness"], "ignored_maps": []}
    if not mhmat:
        return spec
    data = read_mhmat(folder / mhmat)
    for key, kind in (("diffuseTexture", "base_color"), ("normalmapTexture", "normal"), ("aomapTexture", "ao")):
        if data.get(key) and (folder / Path(data[key].replace("\\", "/")).name).is_file():
            spec["maps"][kind] = {"file": Path(data[key].replace("\\", "/")).name}
    if "normal" in spec["maps"]:
        spec["maps"]["normal"]["convention"] = "opengl_plus_y"
    spec["ignored_maps"] = [k for k in data if k.endswith("Texture") and k not in
                            ("diffuseTexture", "normalmapTexture", "aomapTexture", "litsphereTexture")]
    if "base_color" not in spec["maps"] and "diffuseColor" in data:
        try:
            spec["base_color"] = [min(max(float(v), 0.0), 1.0) for v in data["diffuseColor"].split()[:3]]
        except ValueError as exc:
            raise CoreError("ASSET_CORRUPT", "diffuseColor no válido") from exc
    if data.get("transparent", "").lower() == "true":
        spec["alpha_mode"] = "MASK" if slot == "hair" else "BLEND"
    return spec


def import_mhmat(path: Path, category: str, uv_mode: str, source: str, library: Path | None = None,
                 private: bool = False) -> dict:
    """Pieles y ojos de los paquetes de MakeHuman."""
    path = Path(path)
    data = read_mhmat(path)
    if not data.get("diffuseTexture"):
        raise CoreError("MATERIAL_MAP_MISSING", "El material no declara textura de color")
    header = "\n".join(line for line in wardrobe.lines(path) if line.startswith(("#", "//")))
    texture = wardrobe.reference(path.parent, data["diffuseTexture"], path.parent.resolve())
    defaults = {"roughness": 0.1, "alpha_mode": "BLEND"} if category == "eyes" else {"roughness": 0.5}
    title = path.stem.replace("_", " ")
    return store({"display_name": {"es": title, "en": title}, "category": category, "source_type": "uv_texture",
                  "license": wardrobe.check_license(wardrobe.detect_license(header), None, private),
                  "author": "MakeHuman (Data Collection AB, Joel Palmius, Jonas Hauquier)" if "Palmius" in header
                  else None, "source_url": None, "source": source, "uv_mode": uv_mode, "tile_size_m": None,
                  "tile_size_estimated": False, "defaults": defaults,
                  "tags": [t for t in data["tags"] if "MakeHuman" not in t], "transforms": []},
                 {"base_color": {"file": texture}}, library)


# --- catálogo ----------------------------------------------------------------
def parametric() -> dict[str, dict]:
    return {m["id"]: {"schema_version": "1.0", "source_type": "parametric", "license": "GPL-3.0-or-later",
                      "author": "D'Visual Character Core", "source_url": None, "uv_mode": "none", "maps": {},
                      "tile_size_m": None, "tile_size_estimated": False, "resolution": None, "version": "1",
                      "redistributable": True, "tags": [], "transforms": [], **m}
            for m in read_json(HERE / "parametric.json")}


def index() -> dict[str, dict]:
    return {item["id"]: item for item in read_json(HERE / "index.json")["packs"]}


def catalog(library: Path | None = None) -> dict[str, tuple[dict, Path | None]]:
    found: dict[str, tuple[dict, Path | None]] = {k: (v, None) for k, v in parametric().items()}
    for base in (HERE / "starter", Path(library or library_dir())):
        for manifest in sorted(base.glob("*/material.json")) if base.is_dir() else []:
            record = read_json(manifest, "ASSET_CORRUPT")
            found[record["id"]] = (record, manifest.parent)
    return found


def list_materials(query: str = "", filters: dict | None = None, page: int = 1, size: int = 50,
                   locale: str = "es") -> dict:
    """Instalados y, marcados como no instalados, los que se pueden descargar a demanda."""
    filters = filters or {}
    if set(filters) - {"category", "uv_mode", "installed", "source_type"} or page < 1 or size < 1:
        raise CoreError("INVALID_INPUT", "Filtros: category, uv_mode, source_type, installed; página desde 1")
    local = catalog()
    packs = {r.get("pack") for r, _ in local.values()}
    items = [{**r, "installed": True, "path": str(folder) if folder else None} for r, folder in local.values()]
    items += [{k: v for k, v in pack.items() if k != "sha256"} | {"installed": False, "path": None}
              for pack in index().values() if pack["type"] == "material" and pack["id"] not in packs]
    items = [{**i, "label": i["display_name"].get(locale, i["display_name"]["en"]), "description":
              {"parametric": "parámetros físicos, sin mapas"}.get(i["source_type"], "con texturas reales")}
             for i in items]
    items = [i for i in items if query.lower() in f"{i['id']} {i['label']} {' '.join(i['tags'])}".lower()
             and all(i[k] == v for k, v in filters.items())]
    items.sort(key=lambda i: (i["category"], i["label"].lower(), i["id"]))
    return {"total": len(items), "page": page, "items": items[(page - 1) * size:page * size]}


def fetch_pack(pack_id: str, destination: Path, source: Path | None = None) -> tuple[dict, Path]:
    """Descarga explícita de un paquete fijado por tamaño y SHA-256 (o verifica un archivo ya descargado)."""
    if pack_id not in (packs := index()):
        raise CoreError("INVALID_INPUT", f"Paquete desconocido: {pack_id}", ", ".join(packs))
    pack = packs[pack_id]
    archive = Path(source) if source else Path(destination) / "pack.zip"
    if source is None:
        if shutil.disk_usage(destination).free < 3 * pack["bytes"]:
            raise CoreError("DISK_FULL", "No hay espacio para descargar el paquete")
        request = urllib.request.Request(pack["url"], headers={"User-Agent": "character-core"})
        try:
            with urllib.request.urlopen(request, timeout=60) as reply, open(archive, "wb") as fh:
                total = 0
                while block := reply.read(1 << 20):
                    total += len(block)
                    if total > pack["bytes"]:
                        break
                    fh.write(block)
        except OSError as exc:
            raise CoreError("DOWNLOAD_FAILED", "No se pudo descargar el paquete",
                            f"Descargue {pack['url']} y use --from", str(exc)) from exc
    if not archive.is_file() or sha256_file(archive) != pack["sha256"]:
        raise CoreError("ASSET_CORRUPT", "El archivo no coincide con la versión fijada",
                        f"El origen pudo publicar otra versión: {pack['source_url']}")
    return pack, archive


def install_pack(pack_id: str, source: Path | None = None, library: Path | None = None) -> dict:
    with tempfile.TemporaryDirectory(prefix="cc_pack_") as tmp:
        pack, archive = fetch_pack(pack_id, Path(tmp), source)
        if pack["type"] == "wardrobe":
            return {"pack": pack_id, **wardrobe.import_pack(archive)}
        folder = Path(tmp) / "maps"
        folder.mkdir()
        wardrobe.safe_unzip(archive, folder)
        maps, ignored = detect_maps(folder, None, False)
        meta = {k: pack[k] for k in ("display_name", "category", "source_type", "license", "author", "source_url",
                                     "uv_mode", "tile_size_m", "tile_size_estimated", "tags")}
        record = store({**meta, "pack": pack_id, "defaults": {}, "transforms": []}, maps, library)
    return {"pack": pack_id, "materials": [record["id"]], "ignored_files": ignored}


def copy_to_project(material_id: str, project_dir: Path) -> tuple[dict, Path | None]:
    """Copia portable y verificada en project/assets/<id>; los paramétricos no tienen archivos."""
    target = Path(project_dir) / "assets" / material_id
    if not (target / "material.json").is_file():
        available = catalog()
        if material_id not in available:
            if material_id in index():
                raise CoreError("INVALID_INPUT", "Ese material no está instalado", f"material-install {material_id}")
            raise CoreError("INVALID_INPUT", f"Material desconocido: {material_id}", "Consulte list_materials")
        record, folder = available[material_id]
        if folder is None:
            return record, None
        verify(record, folder)
        shutil.copytree(folder, target, dirs_exist_ok=True)
    record = read_json(target / "material.json", "ASSET_CORRUPT")
    verify(record, target)
    return record, target


def verify(record: dict, folder: Path) -> None:
    for kind, item in record["maps"].items():
        path = folder / Path(item["file"]).name
        if not path.is_file():
            raise CoreError("MATERIAL_MAP_MISSING", f"Falta el mapa {kind} de {record['id']}")
        if sha256_file(path) != item["sha256"]:
            raise CoreError("ASSET_CORRUPT", f"El mapa {kind} de {record['id']} fue modificado")


def spec_of(record: dict) -> dict:
    """Registro de catálogo -> especificación que entiende el worker."""
    defaults = record["defaults"]
    low, high = ROUGHNESS[record["category"]]
    return {"category": record["category"], "base_color": defaults.get("base_color", [0.8, 0.8, 0.8]),
            "roughness": defaults.get("roughness", (low + high) / 2), "metallic": defaults.get("metallic", 0.0),
            "alpha_mode": defaults.get("alpha_mode", "MASK" if "opacity" in record["maps"] else "OPAQUE"),
            "uv_mode": record["uv_mode"], "tile_size_m": record["tile_size_m"],
            "maps": {k: {f: v[f] for f in ("file", "convention", "invert") if f in v}
                     for k, v in record["maps"].items()}, "assumptions": [], "ignored_maps": []}
