"""Biblioteca local de ropa y accesorios: importación verificada, licencias, catálogo y copias por proyecto."""
from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

from ..errors import CoreError
from ..paths import data_home, read_json, sha256_file, write_json
from ..safety import LIMITS, safe_unzip

STARTER = Path(__file__).parents[1] / "starter"
BASE_MESH, BASE_VERTICES = "hm08", 19158
SLOTS = ("hair", "eyes", "eyebrows", "eyelashes", "teeth", "tongue", "upper", "outerwear", "lower", "full_body",
         "footwear", "headwear", "accessory")
EXCLUSIVE = {"hair", "eyes", "eyebrows", "eyelashes", "teeth", "tongue", "full_body", "footwear", "headwear", "lower"}
ALLOWED_LICENSES = ("CC0-1.0", "CC-BY-4.0", "CC-BY-3.0")
MESH_FORMATS = (".obj", ".glb", ".fbx")
TEXTURES = (".png", ".jpg", ".jpeg")
MAX_FILE = 80_000_000
_GUESS = (("footwear", ("shoe", "boot", "sock", "sandal", "sneaker")),
          ("headwear", ("hat", "fedora", "cap", "helmet")),
          ("full_body", ("suit", "dress", "robe", "overall")), ("lower", ("pant", "jeans", "skirt", "short", "trouser")),
          ("outerwear", ("jacket", "coat", "vest")), ("upper", ("shirt", "top", "sweater", "hoodie")))


def library_dir() -> Path:
    return data_home() / "library"


def detect_license(header: str) -> str | None:
    text = header.upper()
    if re.search(r"\bNC\b|\bND\b|-NC|-ND|NONCOMMERCIAL|NODERIV", text):
        return "NONFREE"
    if "AGPL" in text or re.search(r"\bGPL", text):
        return "GPL-family"
    if re.search(r"CC[ -]?0\b", text):
        return "CC0-1.0"
    if found := re.search(r"CC[ -]?BY(?:[ -]?(\d\.\d))?", text):
        return f"CC-BY-{found[1] or '4.0'}"
    return None


def lines(path: Path) -> list[str]:
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        raise CoreError("ASSET_CORRUPT", f"Falta o es demasiado grande: {path.name}")
    return path.read_text("utf-8", errors="replace").splitlines()


def reference(base: Path, value: str, root: Path) -> Path:
    """Resuelve una referencia declarada por el recurso sin permitir salir de root."""
    target = (base / value.strip().replace("\\", "/")).resolve()
    if root.resolve() not in target.parents:
        raise CoreError("ASSET_CORRUPT", f"Referencia fuera de la carpeta del recurso: {value}")
    return target


def parse_mhclo(path: Path) -> dict:
    info = {"name": path.stem, "basemesh": BASE_MESH, "obj_file": None, "material": None, "header": "", "author": None}
    max_index, mode = 0, None
    for line in lines(path):
        words = line.split()
        if not words:
            continue
        if words[0].startswith("#"):
            info["header"] += line + "\n"
            if found := re.match(r"#\s*author:?\s+(.+)", line, re.I):
                info["author"] = found[1].strip()
            continue
        if words[0] in ("name", "basemesh", "obj_file", "material") and len(words) > 1:
            info[words[0]] = line.split(None, 1)[1].strip()
        elif words[0] == "verts":
            mode = "verts"
        elif words[0] in ("delete_verts", "weights"):
            mode = None
        elif mode == "verts" and words[0].isdigit():
            indices = words[:3] if len(words) >= 9 else words[:1]
            max_index = max(max_index, *(int(x) for x in indices))
    if not info["obj_file"]:
        raise CoreError("ASSET_CORRUPT", f"{path.name} no declara obj_file")
    if info["basemesh"] != BASE_MESH or max_index >= BASE_VERTICES:
        raise CoreError("UNSUPPORTED_TOPOLOGY",
                        f"{path.name} está hecho para otra malla base ({info['basemesh']}, índice {max_index})")
    return info


def _material_files(mhmat: Path, root: Path) -> tuple[list[Path], str]:
    files, header = [mhmat], ""
    for line in lines(mhmat):
        words = line.split(None, 1)
        if line.startswith(("#", "//", "license", "tag")):
            header += line + "\n"
        elif len(words) == 2 and words[0].endswith("Texture") and words[0] != "litsphereTexture":
            texture = reference(mhmat.parent, words[1], root)
            if texture.suffix.lower() in TEXTURES and texture.is_file():
                files.append(texture)
    return files, header


def check_image(path: Path) -> None:
    """Cabecera válida y lado dentro del límite, sin decodificar la imagen."""
    from ..materials.library import image_size
    image_size(path)


def guess_slot(folder_kind: str, name: str) -> str:
    if folder_kind in SLOTS:
        return folder_kind
    lowered = name.lower()
    return next((slot for slot, words in _GUESS if any(w in lowered for w in words)), "accessory")


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40] or "asset"


def store(files: list[Path], meta: dict, library: Path | None = None) -> dict:
    """Copia los archivos (planos) a la biblioteca con asset.json. El mismo contenido da el mismo ID."""
    library = Path(library or library_dir())
    names = [f.name for f in files]
    if len(set(names)) != len(names) or "asset.json" in names:
        raise CoreError("ASSET_CORRUPT", "Nombres de archivo repetidos o reservados")
    digests = {f.name: sha256_file(f) for f in files}
    identity = hashlib.sha256(repr(sorted((k, v) for k, v in digests.items() if k != meta["thumbnail"]))
                              .encode()).hexdigest()
    record = {"schema_version": "1.0", "id": f"{slug(meta['name'])}-{identity[:8]}", **meta,
              "version": identity[:12], "base_mesh": BASE_MESH if meta["kind"] == "mhclo" else None,
              "dependencies": [], "size_bytes": sum(f.stat().st_size for f in files), "files": digests,
              "redistributable": meta["license"] in ALLOWED_LICENSES}
    target = library / record["id"]
    if not (target / "asset.json").is_file():
        library.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=library, prefix=".new-") as tmp:
            staging = Path(tmp) / record["id"]
            staging.mkdir()
            for f in files:
                shutil.copyfile(f, staging / f.name)
            write_json(staging / "asset.json", record)
            staging.rename(target)
    return read_json(target / "asset.json", "ASSET_CORRUPT")


def check_license(found: str | None, author: str | None, private: bool) -> str:
    if private:
        return found or "user-private"
    if found not in ALLOWED_LICENSES:
        raise CoreError("ASSET_LICENSE_UNKNOWN", f"Licencia no admitida o desconocida: {found or 'sin declarar'}",
                        "Importe como recurso privado (--private) si tiene derecho a usarlo")
    if found.startswith("CC-BY") and (not author or author.lower() == "unknown"):
        raise CoreError("ASSET_LICENSE_UNKNOWN", "CC BY necesita autor para la atribución")
    return found


def import_mhclo(path: Path, *, slot: str | None = None, private: bool = False, source: str = "usuario",
                 folder_kind: str = "", root: Path | None = None, material: Path | None = None,
                 library: Path | None = None) -> dict:
    path = Path(path).resolve()
    root = Path(root or path.parent).resolve()
    info = parse_mhclo(path)
    files = [path, reference(path.parent, info["obj_file"], root)]
    header = info["header"]
    if material is None and info["material"]:
        candidate = reference(path.parent, info["material"], root)
        material = candidate if candidate.is_file() else None
    if material is not None:
        more, material_header = _material_files(Path(material).resolve(), root)
        files += more
        header += material_header
    for texture in files:
        if texture.suffix.lower() in TEXTURES:
            check_image(texture)
    if not files[1].is_file():
        raise CoreError("ASSET_CORRUPT", f"Falta la malla {info['obj_file']}")
    slot = slot or guess_slot(folder_kind, info["name"])
    if slot not in SLOTS:
        raise CoreError("INVALID_INPUT", f"Slot desconocido: {slot}")
    license_id = check_license(detect_license(header), info["author"], private)
    thumbnail = path.with_suffix(".thumb")  # PNG con otra extensión
    if thumbnail.is_file() and thumbnail.stat().st_size < 2_000_000 and thumbnail.read_bytes()[:4] == b"\x89PNG":
        files.append(thumbnail)
    else:
        thumbnail = None
    return store(list(dict.fromkeys(files)), {
        "name": info["name"], "kind": "mhclo", "slot": slot, "category": folder_kind or "clothes",
        "license": license_id, "author": info["author"], "source": source, "mhclo": path.name,
        "material": Path(material).name if material is not None else None, "mesh": files[1].name,
        "thumbnail": thumbnail.name if thumbnail else None, "unit": None}, library)


def import_pack(source: Path, *, private: bool = False, library: Path | None = None) -> dict:
    """Paquete de recursos con carpetas clothes/, hair/, eyes/, skins/… (formato de los packs de MakeHuman)."""
    from ..materials import library as library_materials
    source = Path(source)
    kinds = {"clothes", "hair", "eyes", "eyebrows", "eyelashes", "teeth", "tongue"}
    with tempfile.TemporaryDirectory(prefix="cc_pack_") as tmp:
        root = Path(tmp) if source.is_file() else source.resolve()
        if source.is_file():
            safe_unzip(source, root)
        elif not source.is_dir():
            raise CoreError("INVALID_INPUT", "El paquete no existe")
        imported, rejected, materials = [], [], []
        for mhclo in sorted(root.rglob("*.mhclo")):
            parts = mhclo.relative_to(root).parts
            kind = next((p for p in parts[:-1] if p in kinds), "")
            material = None
            if kind == "eyes":  # los ojos comparten materiales
                shared = sorted((mhclo.parent.parent / "materials").glob("*.mhmat"))
                material = next((m for m in shared if m.stem == "brown"), shared[0] if shared else None)
            try:
                record = import_mhclo(mhclo, private=private, source=f"paquete {source.name}", folder_kind=kind,
                                      root=root, material=material, library=library)
                imported.append({k: record[k] for k in ("id", "name", "slot", "license")})
            except CoreError as exc:
                rejected.append({"file": "/".join(parts), "code": exc.code, "message": exc.message})
        for mhmat in sorted(root.rglob("*.mhmat")):  # pieles y colores de ojos
            parts = mhmat.relative_to(root).parts
            category = "skin" if "skins" in parts[:-1] else "eyes" if parts[-3:-1] == ("eyes", "materials") else None
            if category:
                try:
                    record = library_materials.import_mhmat(mhmat, category, "human_uv" if category == "skin" else
                                                            "eye_uv", f"paquete {source.name}", private=private,
                                                            library=Path(library) / "materials" if library else None)
                    materials.append({"id": record["id"], "category": category, "license": record["license"]})
                except CoreError as exc:
                    rejected.append({"file": "/".join(parts), "code": exc.code, "message": exc.message})
    if not imported and not rejected and not materials:
        raise CoreError("ASSET_CORRUPT", "El paquete no contiene recursos .mhclo")
    return {"imported": imported, "materials": materials, "rejected": rejected}


def catalog(library: Path | None = None) -> dict[str, tuple[dict, Path]]:
    found = {}
    for base in (STARTER, Path(library or library_dir())):
        for manifest in sorted(base.glob("*/asset.json")) if base.is_dir() else []:
            record = read_json(manifest, "ASSET_CORRUPT")
            found[record["id"]] = (record, manifest.parent)
    return found


def list_assets(query: str = "", filters: dict | None = None, page: int = 1, size: int = 50) -> dict:
    filters = filters or {}
    if set(filters) - {"slot", "license", "kind"} or page < 1 or size < 1:
        raise CoreError("INVALID_INPUT", "Filtros admitidos: slot, license, kind; página desde 1")
    items = [r for r, _ in catalog().values()
             if query.lower() in f"{r['id']} {r['name']}".lower() and all(r[k] == v for k, v in filters.items())]
    items.sort(key=lambda r: (r["slot"], r["name"].lower()))
    folders = {k: folder for k, (_, folder) in catalog().items()}
    return {"total": len(items), "page": page, "items": [
        {**{k: v for k, v in r.items() if k != "files"},
         "thumbnail_path": str(folders[r["id"]] / r["thumbnail"]) if r["thumbnail"] else None}
        for r in items[(page - 1) * size:page * size]]}


def verify(record: dict, folder: Path) -> None:
    for name, digest in record["files"].items():
        path = folder / Path(name).name
        if not path.is_file() or sha256_file(path) != digest:
            raise CoreError("ASSET_CORRUPT", f"El recurso {record['id']} está incompleto o fue modificado: {name}")


def copy_to_project(asset_id: str, project_dir: Path) -> dict:
    """Copia portable en project/assets/<id>; si ya está, se verifica."""
    target = Path(project_dir) / "assets" / asset_id
    if not (target / "asset.json").is_file():
        if asset_id not in (available := catalog()):
            raise CoreError("INVALID_INPUT", f"Recurso desconocido: {asset_id}", "Consulte list_assets")
        record, folder = available[asset_id]
        verify(record, folder)
        shutil.copytree(folder, target, dirs_exist_ok=True)
    record = read_json(target / "asset.json", "ASSET_CORRUPT")
    verify(record, target)
    return record
