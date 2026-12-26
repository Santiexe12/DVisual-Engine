"""CATÁLOGO DE AUDIO DE ZOMBODIA: todos los sonidos, pistas y voces que el juego puede usar.

Igual que catalogo_assets.py, no hay lista escrita a mano:
  · EFECTOS  (sfx/nombre)    el código (Sfx.play("nombre")), los .wav que ya hay y audio/LEEME.txt.
  · MÚSICA   (musica/nombre) las pistas que busca scripts/music.gd (menu, superficie, juego...).
  · VOCES    (voces/frase)   tools/frases.txt: una por frase; el archivo se llama como la frase.
Cada hueco es un dict como los de catalogo_assets.build (key, kind="sonido", folder, name, desc, have...).
"""

import re
from pathlib import Path

from . import catalogo_assets as catalogo

SOUND_EXT = catalogo.SOUND_EXT
_ASSETS_BUILD = catalogo.build   # el original (gestor_audio.py cambia catalogo.build por el de aquí)
FORBIDDEN = ['\\', '/', ':', '*', '?', '"', '<', '>', '|', '«', '»', '\n', '\t']
MUSIC_DESC = {
    "menu": "música de la pantalla de inicio",
    "superficie": "música del mar rojo (donde empieza la partida)",
    "juego": "música del gulag (catacumbas)",
    "bosque": "música del mundo restaurado (tras tocar la gema)",
    "torre": "música de la Gran Torre",
    "tema": "tema de Zombodia: menú, cargas y celebraciones",
}
_TOKEN = re.compile(r"([a-z][a-z0-9_]+)(?:\s*\(([^)]*)\))?")


def voice_file_name(text: str) -> str:
    """Igual que Voces.file_name() de scripts/voices.gd."""
    clean = text.strip()
    for c in FORBIDDEN:
        clean = clean.replace(c, " " if c == "\n" else "")
    while "  " in clean:
        clean = clean.replace("  ", " ")
    clean = clean.strip()
    while clean.endswith(".") or clean.endswith(" "):
        clean = clean[:-1]
    return clean


   # sonido -> encabezado del LEEME (para agrupar en la biblioteca)
_PART = re.compile(r"^([a-z][a-z0-9_]+)(?:\s*\(([^)]*)\))?$")


def _split_top(line: str) -> list[str]:
    """Parte por comas que no estén dentro de paréntesis."""
    parts, depth, current = [], 0, ""
    for ch in line:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += ch
    parts.append(current.strip())
    return [p for p in parts if p]


def _leeme_descriptions(path: Path, groups: dict) -> dict[str, str]:
    """{sonido: descripción} de audio/LEEME.txt (el encabezado + lo que va entre paréntesis).
    Solo cuenta la sección de efectos y las líneas que son SOLO nombres de sonido."""
    found: dict[str, str] = {}

    heading = ""
    in_sfx = False
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return found
    for line in lines:
        if line and not line.startswith(" "):
            in_sfx = line.startswith("EFECTOS DE SONIDO")
            continue
        if not in_sfx or not line.strip():
            continue
        if line.startswith("  ") and not line.startswith("    "):
            heading = line.strip()
            continue
        for part in _split_top(line.strip()):
            match = _PART.match(part)
            if match:
                found.setdefault(match.group(1), " · ".join(x for x in (heading, match.group(2) or "") if x))
                groups.setdefault(match.group(1), heading)
    return found


def build(project: Path, assets=None, extracted=None) -> dict[str, dict]:
    audio = project / "audio"
    catalog: dict[str, dict] = {}
    groups = {}
    descriptions = _leeme_descriptions(audio / "LEEME.txt", groups)

    # 1. Efectos: los del código y los archivos que ya hay (catalogo_assets ya sabe sacarlos).
    for key, slot in (assets if assets is not None else _ASSETS_BUILD(project)).items():
        if slot["kind"] == "sonido" and key.startswith("sfx/"):
            slot = dict(slot)
            slot["desc"] = slot["desc"] or descriptions.get(slot["name"], "")
            catalog[key] = slot
    for name, desc in descriptions.items():
        key = f"sfx/{name}"
        if key not in catalog and len(name) > 3:
            catalog[key] = _slot(key, audio / "sfx", name, desc)
    for key in [k for k in catalog if k.endswith(("_1", "_2", "_3", "_4"))]:
        catalog[key]["desc"] = catalog[key]["desc"] or "uno al azar entre varios"

    # 2. Música.
    for name, desc in MUSIC_DESC.items():
        catalog[f"musica/{name}"] = _slot(f"musica/{name}", audio, name, desc)

    # 3. Voces.
    try:
        phrases = (project / "tools" / "frases.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        phrases = []
    for phrase in dict.fromkeys([*phrases, *(extracted or {})]):
        name = voice_file_name(phrase)
        if name:
            catalog[f"voces/{name}"] = _slot(f"voces/{name}", audio / "voces", name, "voz: " + phrase.strip())
    # 4. Grupo (quién/qué lo produce) y texto, para que la biblioteca los muestre ordenados y con color.
    import json
    try:
        info = json.loads((project / "tools" / "frases_info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    if not isinstance(info, dict): info = {}
    info.update(extracted or {})
    for key, slot in catalog.items():
        kind, _, name = key.partition("/")
        if kind == "voces":
            data = info.get(name, {})
            if not isinstance(data, dict): data = {}
            slot["group"] = data.get("quien", "Otras voces")
            slot["text"] = data.get("texto", name)
            slot["section"] = "Diálogos"
        elif kind == "musica":
            slot["group"], slot["section"] = "Música", "Música"
        else:
            slot["group"] = groups.get(name) or "Otros efectos"
            slot["section"] = "Efectos"
    return catalog


def _slot(key: str, folder: Path, name: str, desc: str) -> dict:
    return {"key": key, "kind": "sonido", "folder": folder, "name": name, "desc": desc, "size": None,
            "repeated": False, "rigged": False, "have": catalogo._find_existing(folder, name, SOUND_EXT)}


if __name__ == "__main__":
    import sys
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    found = build(root)
    groups: dict[str, list[int]] = {}
    for key, slot in found.items():
        total = groups.setdefault(key.split("/")[0], [0, 0])
        total[0] += 1
        total[1] += 1 if slot["have"] else 0
    for group, (count, have) in groups.items():
        print(f"{group:8} {have}/{count} con archivo")
