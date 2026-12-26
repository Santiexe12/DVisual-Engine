"""CATÁLOGO DE TODOS LOS ASSETS DE ZOMBODIA (lo que el juego puede usar con su nombre exacto).

No hay una lista escrita a mano: se saca del propio proyecto cada vez, así que si el juego
gana un objeto nuevo, la biblioteca lo conoce sin tocar nada aquí. Mira tres sitios:
  1. Los LEEME.txt de assets/ (modelos/<carpeta>, texturas, ui/...): nombre y descripción.
  2. El código (scripts/*.gd): cada "carpeta/nombre" que el juego busca con Assets.model(),
     Assets.mesh(), replace_visuals()... y cada sonido de Sfx.play("nombre").
  3. scripts/assets.gd: la medida normal de cada modelo (AUTO_SIZES), en metros y el eje.

Cada hueco ("slot") del catálogo es un dict:
  key        "naturaleza/roble", "texturas/marmol", "sfx/shoot"...
  kind       "modelo", "textura", "imagen" o "sonido"
  folder     carpeta de destino dentro del proyecto (assets/modelos/naturaleza...)
  name       nombre del archivo sin extensión
  desc       descripción (del LEEME), puede estar vacía
  size       [metros, eje, suelo] o None
  repeated   True si se repite cientos de veces (necesita pocos polígonos)
  rigged     True si es un personaje (necesita esqueleto para animarse)
  have       ruta del archivo que ya tienes, o None
"""

import re
from pathlib import Path

MODEL_EXT = [".glb", ".gltf", ".fbx", ".tscn", ".scn", ".obj"]
IMAGE_EXT = [".png", ".jpg", ".jpeg", ".webp", ".svg"]
SOUND_EXT = [".ogg", ".mp3", ".wav"]
CHARACTER_FOLDERS = {"personajes", "enemigos", "jefes"}
## Animaciones (van con la biblioteca de animaciones, no aquí): carpeta/prefijo_<acción>.
ANIMATION_PREFIXES = ("personajes/jugador_", "enemigos/soldado_", "enemigos/espartano_", "enemigos/guerrero_",
                      "enemigos/arquero_", "enemigos/zombi_animaciones")
## Rutas del código que no son un asset (prefijos que se completan en tiempo de ejecución).
IGNORE_SUFFIX = ("_", "/")

_NAME_LINE = re.compile(r"^\s{1,8}([a-z0-9_ñ]+)(?:(\.[a-z]{3,4})\s+|\s{2,})(\S.*)$")
_CODE_MODEL = re.compile(r"\"((?:personajes|enemigos|jefes|armas|equipo|objetos|batalla|naturaleza|ruinas|mundo|arena|fortaleza)/[a-z0-9_ñ]+)\"")
_CODE_TEXTURE = re.compile(r"(?:apply_texture\([^,]+,\s*|_mat\(|mat\([^,]+,\s*)\"([a-z0-9_]+)\"")
_CODE_SOUND = re.compile(r"Sfx\.play(?:_3d)?\(\s*\"([a-z0-9_]+)\"")
_AUTO_SIZE = re.compile(r"\"([a-z_]+/[a-z0-9_ñ]+)\":\s*\[([\d.]+),\s*\"(\w+)\",\s*(true|false)")


def _find_existing(folder: Path, name: str, extensions: list[str]) -> Path | None:
    for ext in extensions:
        candidate = folder / (name + ext)
        if candidate.is_file():
            return candidate
    return None


def _parse_leeme(path: Path, extensions: dict | None = None) -> dict[str, str]:
    """{nombre: descripción} de un LEEME (las líneas siguientes más sangradas se juntan).
    En `extensions` anota qué nombres venían con extensión (amapola.glb)."""
    entries: dict[str, str] = {}
    last = ""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return entries
    for line in lines:
        match = _NAME_LINE.match(line)
        if match and len(match.group(1)) > 2:
            name = match.group(1)
            if match.group(2) and match.group(2).lower() not in MODEL_EXT + IMAGE_EXT + SOUND_EXT:
                continue
            entries[name] = match.group(3).strip()
            if extensions is not None and match.group(2):
                extensions[name] = match.group(2)
            last = name
        elif last and line.startswith(" " * 10) and line.strip():
            entries[last] += " " + line.strip()
        elif not line.strip():
            last = ""
    return entries


def build(project: Path) -> dict[str, dict]:
    assets = project / "assets"
    scripts = project / "scripts"
    catalog: dict[str, dict] = {}

    proven: set[str] = set()   ## modelos que seguro existen (el código los busca o tienen medida o extensión)

    def add(key: str, kind: str, folder: Path, name: str, desc: str = "") -> None:
        if key.startswith(ANIMATION_PREFIXES):
            return
        slot = catalog.get(key)
        if slot is None:
            extensions = {"modelo": MODEL_EXT, "sonido": SOUND_EXT}.get(kind, IMAGE_EXT)
            slot = {"key": key, "kind": kind, "folder": folder, "name": name, "desc": "", "size": None,
                    "repeated": False, "rigged": kind == "modelo" and key.split("/")[0] in CHARACTER_FOLDERS,
                    "have": _find_existing(folder, name, extensions)}
            catalog[key] = slot
        if desc and len(desc) > len(slot["desc"]):
            slot["desc"] = desc

    # 1. LEEME de modelos, texturas e imágenes.
    models = assets / "modelos"
    if models.is_dir():
        for folder in sorted(p for p in models.iterdir() if p.is_dir()):
            with_ext: dict[str, str] = {}
            for name, desc in _parse_leeme(folder / "LEEME.txt", with_ext).items():
                add(f"{folder.name}/{name}", "modelo", folder, name, desc)
                if name in with_ext:
                    proven.add(f"{folder.name}/{name}")
    for name, desc in _parse_leeme(assets / "texturas" / "LEEME.txt").items():
        add(f"texturas/{name}", "textura", assets / "texturas", name, desc)
    if (assets / "texturas").is_dir():
        for image in (assets / "texturas").iterdir():
            if image.suffix.lower() in IMAGE_EXT and not image.stem.endswith("_normal"):
                add(f"texturas/{image.stem}", "textura", assets / "texturas", image.stem)
    ui = assets / "ui"
    if ui.is_dir():
        for leeme in ui.rglob("LEEME.txt"):
            for name, desc in _parse_leeme(leeme).items():
                if leeme.parent == ui:
                    continue   # el LEEME de arriba solo lista carpetas
                relative = leeme.parent.relative_to(assets).as_posix()
                add(f"{relative}/{name}", "imagen", leeme.parent, name, desc)

    # 2. Lo que busca el código.
    sounds = project / "audio" / "sfx"
    for script in sorted(scripts.glob("*.gd")) if scripts.is_dir() else []:
        try:
            code = script.read_text(encoding="utf-8")
        except OSError:
            continue
        for path in _CODE_MODEL.findall(code):
            if path.endswith(IGNORE_SUFFIX):
                continue
            folder, name = path.split("/", 1)
            add(path, "modelo", models / folder, name)
            proven.add(path)
        for name in _CODE_TEXTURE.findall(code):
            add(f"texturas/{name}", "textura", assets / "texturas", name)
        for name in _CODE_SOUND.findall(code):
            add(f"sfx/{name}", "sonido", sounds, name)
    if sounds.is_dir():
        for sound in sounds.iterdir():
            if sound.suffix.lower() in SOUND_EXT:
                add(f"sfx/{sound.stem}", "sonido", sounds, sound.stem)

    # 3. Medidas normales.
    try:
        code = (scripts / "assets.gd").read_text(encoding="utf-8")
        for path, meters, axis, ground in _AUTO_SIZE.findall(code):
            if path in catalog:
                catalog[path]["size"] = [float(meters), axis, ground == "true"]
                proven.add(path)
    except OSError:
        pass
    # Las tablas de los LEEME (acciones de animación, columnas...) no son modelos.
    for key in [k for k, slot in catalog.items() if slot["kind"] == "modelo" and k not in proven and slot["have"] is None]:
        del catalog[key]
    for slot in catalog.values():
        desc = slot["desc"].lower()
        slot["repeated"] = ("repite" in desc or "una malla" in desc or "primera malla" in desc
                            or slot["key"].startswith("batalla/") and "grandes" not in desc and slot["name"] in (
                                "lanza", "flecha", "escudo", "espada", "casco", "calavera", "hueso", "estaca",
                                "estandarte", "tela", "empalizada", "piedra"))
        if slot["key"] in ("naturaleza/roble", "naturaleza/pino", "naturaleza/cipres", "naturaleza/olivo",
                           "naturaleza/trigo", "naturaleza/hierba", "naturaleza/amapola", "naturaleza/arbusto"):
            slot["repeated"] = True
    return catalog


def describe(slot: dict) -> str:
    text = slot["desc"] or slot["name"].replace("_", " ")
    return text if len(text) < 110 else text[:107] + "…"


if __name__ == "__main__":
    import sys
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    found = build(root)
    by_kind: dict[str, int] = {}
    for slot in found.values():
        by_kind[slot["kind"]] = by_kind.get(slot["kind"], 0) + 1
    for key in sorted(found):
        slot = found[key]
        have = "✔" if slot["have"] else " "
        size = f"{slot['size'][0]} m {slot['size'][1]}" if slot["size"] else ""
        print(f"{have} {key:34} {size:12} {describe(slot)}")
    print(by_kind)
