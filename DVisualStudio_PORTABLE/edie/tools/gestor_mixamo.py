"""GESTOR DE ANIMACIONES DE MIXAMO para Zombodia.

Qué hace:
  - Eliges el personaje (protagonista, espartano, guerrero, arquero o "todos los soldados").
  - Ves la lista de TODOS sus movimientos: cuáles ya tienes y cuáles faltan.
  - Cada movimiento trae una búsqueda sugerida para Mixamo (se copia con un clic).
  - Marcas un movimiento y lo descargas de Mixamo: el programa vigila tu carpeta de Descargas
    y, en cuanto termina la descarga, le pone el nombre correcto (p. ej. espartano_caminar.fbx)
    y lo copia a la carpeta del juego. Después pasa solo al siguiente que falte.
  - También puedes asignar a mano un .fbx que ya tengas.
  - MODO DETECTAR: descarga lo que quieras de Mixamo sin marcar nada. Un diccionario de cientos
    de palabras (walk, backwards, rifle, slash, kidney hit, dying...) adivina qué movimiento es y
    de qué personaje, y te pregunta antes de colocarlo. Si ya tienes ese movimiento, propone la
    siguiente variante libre (dano -> dano_2 -> dano_3...).

Cómo se usa:
  1. Doble clic en este archivo (o en una terminal:  python tools/gestor_mixamo.py).
  2. La primera vez elige la carpeta del proyecto (la que tiene project.godot) y tu carpeta de
     Descargas. Se recuerdan para la próxima vez.

Solo usa lo que trae Python (tkinter). Windows: instala Python desde python.org con la casilla
"tcl/tk" marcada (viene marcada por defecto).
"""

import json
import os
import re
import shutil
import sys
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diccionario_mixamo import GLOSSARY, search as search_glossary, translate  # noqa: E402

CONFIG_FILE = Path(__import__("os").environ["EDIE_STATE"]).joinpath("gestor_mixamo_config.json")
MIXAMO_URL = "https://www.mixamo.com/#/?page=1&type=Motion%2CMotionPack"
WITH_SKIN_SIZE = 4 * 1024 * 1024   # más que esto: seguramente se descargó "With Skin"

# Personajes: nombre visible -> (carpeta dentro de assets/modelos, prefijo, tipo de lista)
CHARACTERS = {
    "Protagonista (jugador)": ("personajes", "jugador", "jugador"),
    "Espartano": ("enemigos", "espartano", "soldado"),
    "Guerrero": ("enemigos", "guerrero", "soldado"),
    "Arquero": ("enemigos", "arquero", "soldado"),
    "Todos los soldados (soldado_)": ("enemigos", "soldado", "soldado"),
}
GUN_VARIANTS = ["(ninguna)", "fusil", "uzi", "escopeta"]

# Búsqueda sugerida en Mixamo para cada movimiento.
SEARCH = {
    "reposo": "Idle", "reposo_arma": "Rifle Idle", "en_guardia": "Sword And Shield Idle",
    "caminar": "Walking", "caminar_adelante": "Rifle Walk", "caminar_atras": "Walking Backwards",
    "caminar_izquierda": "Left Strafe Walking", "caminar_derecha": "Right Strafe Walking",
    "correr": "Rifle Run", "saltar": "Jump", "caer": "Falling Idle", "aterrizar": "Falling To Landing",
    "deslizar": "Running Slide", "trepar": "Climbing", "disparar": "Firing Rifle",
    "disparar_adelante": "Walking Firing Rifle", "disparar_atras": "Rifle Walk Backwards Shooting",
    "disparar_izquierda": "Strafe Left Shooting", "disparar_derecha": "Strafe Right Shooting",
    "disparar_2": "Standing Aim Recoil", "recargar": "Reloading", "cambiar_arma": "Rifle Pull Out",
    "equipar": "Rifle Pull Out", "golpe": "Rifle Butt", "golpe_2": "Punching", "golpe_3": "Hook Punch",
    "golpe_4": "Kicking", "golpe_5": "Elbow Punch",
    "dano": "Hit Reaction", "dano_2": "Rifle Hit Reaction", "dano_3": "Head Hit", "dano_4": "Stomach Hit",
    "dano_5": "Shoulder Hit", "dano_6": "Big Hit", "dano_correr": "Running Hit Reaction",
    "dano_espalda": "Hit From Back", "dano_fuerte": "Big Kidney Hit", "aturdido": "Stunned",
    "morir": "Dying", "morir_2": "Falling Back Death", "morir_3": "Dying Backwards",
    "morir_espalda": "Falling Forward Death", "levantarse": "Getting Up",
    "preparar": "Sword And Shield Power Up", "apuntar": "Standing Draw Arrow",
    "atacar": "Sword And Shield Slash", "atacar_2": "Sword And Shield Attack",
    "atacar_3": "Stable Sword Outward Slash", "atacar_4": "Great Sword Slash",
    "bloquear": "Sword And Shield Block Idle", "bloquear_golpe": "Sword And Shield Block",
    "esquivar": "Dodging", "esquivar_izquierda": "Dodging Left", "esquivar_derecha": "Dodging Right",
    "guardia_rota": "Sword And Shield Impact", "panico": "Terrified Running", "alertar": "Yelling",
    "rendirse": "Surrender", "celebrar": "Victory",
}

FALLBACK_PLAYER = ["reposo", "reposo_arma", "caminar", "caminar_adelante", "caminar_atras",
    "caminar_izquierda", "caminar_derecha", "correr", "saltar", "caer", "deslizar", "trepar",
    "disparar", "recargar", "cambiar_arma", "equipar", "golpe", "dano", "morir", "levantarse"]
FALLBACK_SOLDIER = ["reposo", "caminar", "correr", "preparar", "atacar", "dano", "morir"]


# --- DICCIONARIO: qué movimiento es por el nombre del archivo de Mixamo -------------------------
# Primero se buscan "ideas" en el nombre (caminar, atrás, rifle, golpe...) y luego unas reglas
# combinan esas ideas: "Rifle Walk Backwards" = CAMINAR + ATRÁS + ARMA -> caminar_atras.

CONCEPTS = {
    "IDLE": ["idle", "breathing", "stand still", "bored", "look around", "looking around",
             "waiting", "wait", "neutral", "rest", "relaxed", "happy idle", "sad idle", "offensive idle",
             "warrior idle", "listening", "thinking", "weight shift", "quieto", "reposo"],
    "GUARD": ["fighting idle", "combat idle", "ready idle", "battle idle", "guard", "en guard", "stance",
              "fight stance", "boxing idle", "bouncing fight", "sword and shield idle", "great sword idle",
              "warrior idle", "offensive idle", "unarmed idle"],
    "WALK": ["walk", "walking", "stride", "step", "steps", "sneak", "sneaking", "crouch walk", "tiptoe",
             "limp", "limping", "march", "marching", "patrol", "stroll", "caminar"],
    "RUN": ["run", "running", "sprint", "sprinting", "jog", "jogging", "dash", "charge forward", "rush",
            "fast run", "correr"],
    "STRAFE": ["strafe", "strafing", "sidestep", "side step", "lateral"],
    "BACK": ["backward", "backwards", "back walk", "walk back", "walking back", "retreat", "retreating",
             "reverse", "atras"],
    "FORWARD": ["forward", "forwards", "front", "ahead", "adelante"],
    "LEFT": ["left", "izquierda"],
    "RIGHT": ["right", "derecha"],
    "GUN": ["rifle", "gun", "pistol", "handgun", "shotgun", "smg", "uzi", "firearm", "assault",
            "weapon", "armed", "m4", "ak", "carbine", "fusil", "escopeta"],
    "SHOTGUN": ["shotgun", "escopeta"],
    "SMG": ["uzi", "smg", "submachine", "pistol", "handgun"],
    "SHOOT": ["firing", "fire", "fires", "shoot", "shooting", "shot", "recoil", "gunplay", "blast",
              "spray", "disparar"],
    "AIM": ["aim", "aiming", "aimed", "point gun", "sight", "apuntar"],
    "RELOAD": ["reload", "reloading", "ammo", "magazine", "recargar"],
    "DRAW": ["pull out", "pulling out", "draw", "drawing", "unholster", "unsheath", "equip",
             "pick up", "picking up", "grab", "take out", "equipar"],
    "HOLSTER": ["holster", "holstering", "put away", "putting away", "sheath", "sheathing", "switch",
                "change weapon", "swap"],
    "JUMP": ["jump", "jumping", "hop", "leap", "leaping", "saltar"],
    "FALL": ["fall", "falling", "in air", "airborne", "freefall", "free fall", "caer"],
    "LAND": ["land", "landing", "touch down", "hard landing", "aterrizar"],
    "SLIDE": ["slide", "sliding", "baseball slide", "deslizar"],
    "CLIMB": ["climb", "climbing", "ledge", "vault", "vaulting", "hang", "hanging", "braced hang",
              "over obstacle", "jump over", "mantle", "scale wall", "trepar"],
    "MELEE": ["punch", "punching", "hook", "jab", "uppercut", "cross punch", "kick", "kicking",
              "roundhouse", "elbow", "knee", "headbutt", "butt", "bash", "melee", "smash", "slap",
              "combo", "brawl", "golpe"],
    "BLADE": ["slash", "slashing", "stab", "stabbing", "sword", "swing", "swinging", "thrust",
              "strike", "attack", "attacking", "cut", "chop", "inward", "outward", "spear", "lance",
              "great sword", "katana", "axe", "mace", "hammer", "atacar"],
    "HIT": ["hit", "hits", "impact", "get hit", "getting hit", "hurt", "damage", "damaged", "pain",
            "reaction", "flinch", "struck", "receive", "receiving", "taking", "dano", "dano"],
    "BIGHIT": ["big hit", "kidney", "knocked", "knockback", "knock back", "knockdown", "knock down",
               "heavy hit", "stomach", "gut", "blown back", "flying back", "fuerte"],
    "FROMBACK": ["from back", "from behind", "back hit", "hit back", "behind", "espalda"],
    "STUN": ["stun", "stunned", "dizzy", "stagger", "staggering", "drunk", "shaking head", "daze",
             "dazed", "aturdido"],
    "BLOCK": ["block", "blocking", "parry", "shield up", "defend", "defense", "bloquear"],
    "GUARDBREAK": ["guard break", "shield break", "shield broken", "disarm", "disarmed", "guardia rota"],
    "DEATH": ["death", "dying", "die", "dies", "dead", "killed", "kill", "collapse", "collapsing",
              "falling dead", "morir"],
    "GETUP": ["getting up", "get up", "stand up", "standing up", "rise", "rising", "recover",
              "recovery", "kip up", "levantarse"],
    "WINDUP": ["power up", "powerup", "wind up", "windup", "charge", "charging", "preparing", "prepare",
               "ready", "raise", "raising", "preparar"],
    "BOW": ["bow", "arrow", "archer", "archery", "longbow", "crossbow", "arco", "flecha"],
    "SHIELD": ["shield", "escudo"],
    "SWORD": ["sword", "katana", "great sword", "blade", "espada"],
    "SPEAR": ["spear", "lance", "pike", "lanza"],
    "DODGE": ["dodge", "dodging", "evade", "evading", "roll", "rolling", "dive", "diving", "duck",
              "ducking", "esquivar"],
    "PANIC": ["terrified", "scared", "panic", "run away", "flee", "fleeing", "frightened", "fear",
              "afraid", "cower", "cowering", "panico"],
    "ALERT": ["yell", "yelling", "shout", "shouting", "alert", "taunt", "taunting", "battlecry",
              "battle cry", "war cry", "roar", "roaring", "pointing", "spot", "intimidate", "alertar"],
    "SURRENDER": ["surrender", "kneel", "kneeling", "hands up", "giving up", "give up", "defeated",
                  "defeat", "beg", "begging", "rendirse"],
    "CELEBRATE": ["victory", "cheer", "cheering", "celebrate", "celebrating", "celebration", "dance",
                  "dancing", "fist pump", "rally", "rallying", "laugh", "laughing", "win", "celebrar"],
}

# (acción, ideas que DEBE tener, ideas que NO puede tener, puntos extra)
RULES = [
    ("disparar_atras", {"SHOOT", "BACK"}, set(), 6), ("disparar_izquierda", {"SHOOT", "LEFT"}, set(), 6),
    ("disparar_derecha", {"SHOOT", "RIGHT"}, set(), 6), ("disparar_adelante", {"SHOOT", "WALK"}, {"BACK", "LEFT", "RIGHT"}, 4),
    ("disparar_adelante", {"SHOOT", "RUN"}, {"BACK", "LEFT", "RIGHT"}, 3),
    ("disparar_adelante", {"SHOOT", "FORWARD"}, {"BACK"}, 4),
    ("disparar", {"SHOOT"}, set(), 2), ("disparar", {"BOW", "SHOOT"}, set(), 4),
    ("disparar", {"SHOOT", "AIM"}, {"WALK", "RUN"}, 8),
    ("disparar", {"AIM", "GUN"}, {"WALK", "RUN", "IDLE"}, 0),
    ("apuntar", {"BOW", "AIM"}, set(), 5), ("apuntar", {"BOW", "DRAW"}, set(), 6),
    ("apuntar", {"AIM"}, {"SHOOT"}, 1),
    ("recargar", {"RELOAD"}, set(), 8),
    ("cambiar_arma", {"HOLSTER"}, set(), 5), ("equipar", {"DRAW"}, {"BOW"}, 4),
    ("caminar_atras", {"WALK", "BACK"}, {"SHOOT"}, 6), ("caminar_atras", {"BACK"}, {"SHOOT", "HIT", "DEATH", "DODGE", "FROMBACK", "BIGHIT"}, 1),
    ("caminar_izquierda", {"STRAFE", "LEFT"}, {"SHOOT"}, 7), ("caminar_izquierda", {"WALK", "LEFT"}, {"SHOOT", "DODGE"}, 5),
    ("caminar_derecha", {"STRAFE", "RIGHT"}, {"SHOOT"}, 7), ("caminar_derecha", {"WALK", "RIGHT"}, {"SHOOT", "DODGE"}, 5),
    ("caminar_adelante", {"WALK", "GUN"}, {"BACK", "LEFT", "RIGHT", "SHOOT"}, 5),
    ("caminar", {"WALK"}, {"BACK", "LEFT", "RIGHT", "SHOOT", "HIT", "DEATH", "STRAFE"}, 2),
    ("dano_correr", {"HIT", "RUN"}, set(), 7),
    ("correr", {"RUN"}, {"SHOOT", "HIT", "DEATH", "PANIC", "SLIDE", "JUMP"}, 3),
    ("panico", {"PANIC"}, set(), 6),
    ("saltar", {"JUMP"}, {"CLIMB", "LAND", "FALL"}, 4), ("caer", {"FALL"}, {"DEATH", "LAND", "HIT"}, 3),
    ("aterrizar", {"LAND"}, set(), 5), ("aterrizar", {"FALL", "LAND"}, set(), 6),
    ("deslizar", {"SLIDE"}, set(), 6), ("trepar", {"CLIMB"}, set(), 6),
    ("bloquear_golpe", {"BLOCK", "HIT"}, set(), 7), ("bloquear", {"BLOCK"}, {"HIT"}, 5),
    ("guardia_rota", {"GUARDBREAK"}, set(), 8), ("guardia_rota", {"SHIELD", "HIT"}, {"BLOCK"}, 4),
    ("dano_espalda", {"HIT", "FROMBACK"}, set(), 8), ("dano_fuerte", {"BIGHIT"}, {"DEATH"}, 6),
    ("aturdido", {"STUN"}, set(), 6), ("dano", {"HIT"}, {"DEATH", "BLOCK"}, 3),
    ("morir_espalda", {"DEATH", "FORWARD"}, set(), 7), ("morir", {"DEATH"}, set(), 5),
    ("levantarse", {"GETUP"}, set(), 7),
    ("golpe", {"MELEE"}, {"HIT", "BLOCK"}, 3), ("golpe", {"MELEE", "GUN"}, {"HIT"}, 5),
    ("atacar", {"BLADE"}, {"HIT", "BLOCK", "IDLE", "BOW", "WALK", "RUN", "DEATH", "WINDUP", "GUARD"}, 3),
    ("preparar", {"WINDUP"}, {"RUN"}, 4),
    ("esquivar_izquierda", {"DODGE", "LEFT"}, set(), 7), ("esquivar_derecha", {"DODGE", "RIGHT"}, set(), 7),
    ("esquivar", {"DODGE"}, set(), 5),
    ("alertar", {"ALERT"}, set(), 5), ("rendirse", {"SURRENDER"}, set(), 6),
    ("celebrar", {"CELEBRATE"}, set(), 5),
    ("en_guardia", {"GUARD"}, set(), 4),
    ("reposo_arma", {"IDLE", "GUN"}, {"WALK", "RUN", "SHOOT"}, 4), ("reposo_arma", {"AIM", "IDLE"}, {"BOW"}, 4),
    ("reposo", {"IDLE"}, {"WALK", "RUN", "SHOOT", "GUARD", "BLOCK", "FALL", "AIM"}, 1),
]

# Si el personaje no tiene esa acción, la más parecida que sí tiene.
EQUIVALENT = {
    "golpe": "atacar", "atacar": "golpe", "reposo_arma": "en_guardia", "en_guardia": "reposo_arma",
    "caminar_adelante": "caminar", "disparar_adelante": "disparar", "disparar_atras": "caminar_atras",
    "disparar_izquierda": "caminar_izquierda", "disparar_derecha": "caminar_derecha",
    "dano_correr": "dano", "dano_espalda": "dano", "dano_fuerte": "dano", "bloquear_golpe": "dano",
    "aturdido": "dano", "guardia_rota": "aturdido", "esquivar_izquierda": "esquivar",
    "esquivar_derecha": "esquivar", "esquivar": "deslizar", "aterrizar": "caer", "trepar": "saltar",
    "deslizar": "correr", "morir_espalda": "morir", "panico": "correr", "equipar": "cambiar_arma",
    "cambiar_arma": "equipar", "preparar": "reposo_arma", "apuntar": "reposo_arma",
}

# Familias con variantes (_2, _3...): si ya tienes la primera, se propone la siguiente libre.
VARIANTS = {"golpe": 5, "dano": 6, "atacar": 4, "morir": 3, "disparar": 2}


def normalize(name: str) -> str:
    """'Rifle_Walk-Backwards (1).fbx' -> 'rifle walk backwards'"""
    text = Path(name).stem.lower()
    text = re.sub(r"\(\d+\)", " ", text)
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = re.sub(r"[^a-záéíóúñ0-9]+", " ", text)
    text = text.replace("ñ", "n").replace("á", "a").replace("é", "e").replace("í", "i").replace("ó", "o").replace("ú", "u")
    return " " + re.sub(r"\s+", " ", text).strip() + " "


def translate_name(name: str) -> tuple[str, list[str]]:
    """Traducción al español del nombre de un archivo de Mixamo, y sus avisos."""
    return translate(normalize(name).strip())


def concepts_in(name: str) -> dict[str, list[str]]:
    text = normalize(name)
    found: dict[str, list[str]] = {}
    for concept, phrases in CONCEPTS.items():
        for phrase in phrases:
            if f" {phrase} " in text:
                found.setdefault(concept, []).append(phrase)
    # Un ataque con escudo/espada es de soldado; "strafe" ya es moverse de lado.
    if "STRAFE" in found and "WALK" not in found and "RUN" not in found:
        found["WALK"] = ["(strafe)"]
    return found


def guess_actions(name: str, available: list[str]) -> list[tuple[str, int, str]]:
    """Movimientos más probables para un archivo: [(acción, puntos, por qué)], el mejor primero."""
    found = concepts_in(name)
    keys = set(found)
    scores: dict[str, tuple[int, str]] = {}
    for action, need, forbid, bonus in RULES:
        if need <= keys and not (forbid & keys):
            points = 10 * len(need) + bonus
            target = action
            hops = 0
            while target not in available and target in EQUIVALENT and hops < 4:
                target = EQUIVALENT[target]
                points -= 4
                hops += 1
            if target not in available:
                continue
            why = ", ".join(word for concept in sorted(need) for word in found.get(concept, [])[:2])
            if target not in scores or points > scores[target][0]:
                scores[target] = (points, why)
    ranked = sorted(scores.items(), key=lambda item: -item[1][0])
    return [(action, points, why) for action, (points, why) in ranked]


def guess_character(name: str) -> tuple[str, str]:
    """(personaje probable, arma) según las palabras del archivo."""
    found = concepts_in(name)
    if "BOW" in found:
        return "Arquero", "(ninguna)"
    if "SHIELD" in found or "SPEAR" in found:
        return "Espartano", "(ninguna)"
    if "SWORD" in found or ("BLADE" in found and "GUN" not in found):
        return "Guerrero", "(ninguna)"
    if "SHOTGUN" in found:
        return "Protagonista (jugador)", "escopeta"
    if "GUN" in found or "SHOOT" in found or "RELOAD" in found:
        return "Protagonista (jugador)", "(ninguna)"
    return "", "(ninguna)"


def free_variant(project: Path, character: str, action: str, gun: str) -> str:
    """Si ya tienes `action` y es de una familia con variantes, la siguiente libre (dano -> dano_2)."""
    base = re.sub(r"_\d$", "", action)
    if base not in VARIANTS:
        return action
    folder_name, prefix, _kind = CHARACTERS[character]
    folder = target_folder(project, folder_name)
    candidates = [base] + [f"{base}_{n}" for n in range(2, VARIANTS[base] + 1)]
    for candidate in candidates:
        if not find_existing(folder, file_stem(prefix, candidate, gun)):
            return candidate
    return action


# --- Lógica (sin ventana) ------------------------------------------------------------------------

def read_clip_names(project: Path, kind: str) -> list[str]:
    """Lee la lista de movimientos directamente del código del juego (así siempre está al día)."""
    if kind == "jugador":
        source, const = project / "scripts" / "player.gd", "AVATAR_CLIPS"
    else:
        source, const = project / "scripts" / "enemy_anims.gd", "CLIPS"
    try:
        text = source.read_text(encoding="utf-8")
        match = re.search(r"const " + const + r" := \{(.*?)\n\}", text, re.S)
        names = re.findall(r'"(\w+)"\s*:', match.group(1)) if match else []
        if names:
            return names
    except OSError:
        pass
    return FALLBACK_PLAYER if kind == "jugador" else FALLBACK_SOLDIER


def target_folder(project: Path, folder: str) -> Path:
    return project / "assets" / "modelos" / folder


def file_stem(prefix: str, action: str, gun: str) -> str:
    stem = f"{prefix}_{action}"
    if gun and gun != "(ninguna)":
        stem += f"_{gun}"
    return stem


def find_existing(folder: Path, stem: str) -> Path | None:
    for ext in (".fbx", ".glb", ".gltf"):
        candidate = folder / (stem + ext)
        if candidate.exists():
            return candidate
    return None


def status_of(project: Path, character: str, action: str, gun: str) -> str:
    folder_name, prefix, kind = CHARACTERS[character]
    folder = target_folder(project, folder_name)
    if find_existing(folder, file_stem(prefix, action, gun)):
        return "✔ LA TIENES"
    if kind == "soldado" and prefix != "soldado" and find_existing(folder, f"soldado_{action}"):
        return "✔ usa soldado_"
    return "— falta"


def install(source: Path, project: Path, character: str, action: str, gun: str) -> Path:
    """Renombra y copia el archivo descargado a su sitio. Devuelve la ruta final."""
    folder_name, prefix, _kind = CHARACTERS[character]
    folder = target_folder(project, folder_name)
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / (file_stem(prefix, action, gun) + source.suffix.lower())
    from storage import save_clip
    if not destination.resolve().is_relative_to(project.resolve()):raise ValueError("Nombre de animación no válido")
    return save_clip(destination, source.read_bytes())


def new_downloads(downloads: Path, since: float, seen: set[str]) -> list[Path]:
    """FBX que aparecieron en Descargas después de `since` y ya terminaron de bajar."""
    found = []
    try:
        entries = list(downloads.iterdir())
    except OSError:
        return found
    for path in entries:
        if path.suffix.lower() != ".fbx" or str(path) in seen:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime < since or stat.st_size == 0:
            continue
        # Espera a que el tamaño deje de cambiar (descarga terminada).
        time.sleep(0.4)
        try:
            if path.stat().st_size != stat.st_size:
                continue
        except OSError:
            continue
        found.append(path)
    return sorted(found, key=lambda p: p.stat().st_mtime)


def load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        downloads = Path.home() / "Downloads"
        if not downloads.exists():
            downloads = Path.home() / "Descargas"
        guess = Path(__file__).resolve().parent.parent
        return {"project": str(guess) if (guess / "project.godot").exists() else "",
                "downloads": str(downloads)}


def save_config(config: dict) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps({**load_config(), **config}, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


# --- Ventana ---------------------------------------------------------------------------------------

def main() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    config = load_config()
    root = tk.Tk()
    root.title("Zombodia · Gestor de animaciones de Mixamo")
    root.geometry("980x680")

    project_var = tk.StringVar(value=os.environ["EDIE_GAME"])
    downloads_var = tk.StringVar(value=config.get("downloads", ""))
    character_var = tk.StringVar(value=list(CHARACTERS)[0])
    gun_var = tk.StringVar(value=GUN_VARIANTS[0])
    auto_var = tk.BooleanVar(value=True)
    detect_var = tk.BooleanVar(value=True)
    test_var = tk.StringVar()
    state = {"armed_action": "", "armed_since": 0.0, "seen": set(), "started": time.time() - 1.0, "asking": False}

    # Carpetas
    paths = ttk.Frame(root, padding=8)
    paths.pack(fill="x")
    for row, (label, var) in enumerate([("Proyecto (carpeta con project.godot):", project_var),
                                        ("Carpeta de Descargas:", downloads_var)]):
        ttk.Label(paths, text=label).grid(row=row, column=0, sticky="w")
        ttk.Entry(paths, textvariable=var, width=80).grid(row=row, column=1, sticky="we", padx=4)
        ttk.Button(paths, text="Elegir…", command=lambda v=var: pick_folder(v)).grid(row=row, column=2)
    paths.columnconfigure(1, weight=1)

    # Personaje
    top = ttk.Frame(root, padding=(8, 0))
    top.pack(fill="x")
    ttk.Label(top, text="Personaje:").pack(side="left")
    character_box = ttk.Combobox(top, textvariable=character_var, values=list(CHARACTERS), state="readonly", width=30)
    character_box.pack(side="left", padx=4)
    ttk.Label(top, text="Solo para un arma:").pack(side="left", padx=(16, 0))
    gun_box = ttk.Combobox(top, textvariable=gun_var, values=GUN_VARIANTS, state="readonly", width=12)
    gun_box.pack(side="left", padx=4)
    summary = ttk.Label(top, text="")
    summary.pack(side="right")

    # Lista
    table_frame = ttk.Frame(root, padding=8)
    table_frame.pack(fill="both", expand=True)
    columns = ("accion", "estado", "buscar", "archivo")
    table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
    for column, title, width in [("accion", "Movimiento", 170), ("estado", "Estado", 120),
                                 ("buscar", "Buscar en Mixamo (en español)", 330), ("archivo", "Nombre del archivo", 300)]:
        table.heading(column, text=title)
        table.column(column, width=width, anchor="w")
    table.tag_configure("falta", foreground="#b03030")
    table.tag_configure("ok", foreground="#2a8a3a")
    table.tag_configure("armado", background="#fff2b0")
    scroll = ttk.Scrollbar(table_frame, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")

    # Botones
    buttons = ttk.Frame(root, padding=8)
    buttons.pack(fill="x")
    wait_button = ttk.Button(buttons, text="▶ ESPERAR LA DESCARGA DE ESTE")
    wait_button.pack(side="left")
    ttk.Button(buttons, text="Copiar búsqueda", command=lambda: copy_search()).pack(side="left", padx=4)
    ttk.Button(buttons, text="Abrir Mixamo", command=lambda: webbrowser.open(MIXAMO_URL)).pack(side="left", padx=4)
    ttk.Button(buttons, text="Asignar un .fbx que ya tengo…", command=lambda: assign_manual()).pack(side="left", padx=4)
    ttk.Button(buttons, text="Abrir carpeta del personaje", command=lambda: open_folder()).pack(side="left", padx=4)
    ttk.Checkbutton(buttons, text="Al terminar, pasar al siguiente que falte", variable=auto_var).pack(side="right")

    detect_row = ttk.Frame(root, padding=(8, 0))
    detect_row.pack(fill="x")
    ttk.Checkbutton(detect_row, text="Detectar CUALQUIER descarga de Mixamo, adivinar qué es y preguntarme",
                    variable=detect_var).pack(side="left")
    ttk.Button(detect_row, text="📖 Diccionario", command=lambda: open_glossary()).pack(side="right", padx=(8, 0))
    ttk.Button(detect_row, text="¿Qué movimiento es?", command=lambda: test_name()).pack(side="right")
    ttk.Entry(detect_row, textvariable=test_var, width=32).pack(side="right", padx=4)
    ttk.Label(detect_row, text="Probar un nombre:").pack(side="right")

    tips = ttk.Label(root, padding=(8, 0), foreground="#555", text=(
        "En Mixamo: el personaje ya debe estar subido · animación \"Without Skin\" · marca \"In Place\" si aparece · "
        "FBX Binary, 30 fps."))
    tips.pack(fill="x")
    log = tk.Text(root, height=7, state="disabled", wrap="word")
    log.pack(fill="x", padx=8, pady=8)

    def write(message: str) -> None:
        log.configure(state="normal")
        log.insert("end", time.strftime("%H:%M:%S  ") + message + "\n")
        log.see("end")
        log.configure(state="disabled")

    def pick_folder(var: tk.StringVar) -> None:
        chosen = filedialog.askdirectory(initialdir=var.get() or str(Path.home()))
        if chosen:
            var.set(chosen)
            remember()
            refresh()

    def remember() -> None:
        save_config({"project": project_var.get(), "downloads": downloads_var.get()})

    def project() -> Path | None:
        path = Path(project_var.get())
        if not (path / "project.godot").exists():
            return None
        return path

    def gun() -> str:
        is_player = CHARACTERS[character_var.get()][2] == "jugador"
        return gun_var.get() if is_player else "(ninguna)"

    def refresh(select: str = "") -> None:
        selected = select or (table.selection()[0] if table.selection() else "")
        table.delete(*table.get_children())
        game = project()
        if game is None:
            summary.configure(text="Elige la carpeta del proyecto (la que tiene project.godot)")
            return
        folder_name, prefix, kind = CHARACTERS[character_var.get()]
        gun_box.configure(state="readonly" if kind == "jugador" else "disabled")
        actions = read_clip_names(game, kind)
        have = 0
        for action in actions:
            status = status_of(game, character_var.get(), action, gun())
            have += status.startswith("✔")
            tags = ["ok" if status.startswith("✔") else "falta"]
            if action == state["armed_action"]:
                tags.append("armado")
                status = "⏳ esperando descarga…"
            name = f"{folder_name}/{file_stem(prefix, action, gun())}.fbx"
            suggestion = SEARCH.get(action, "")
            if suggestion:
                suggestion += "  (" + translate(suggestion.lower())[0] + ")"
            table.insert("", "end", iid=action, values=(action, status, suggestion, name), tags=tags)
        summary.configure(text=f"Tienes {have} de {len(actions)}")
        if selected and table.exists(selected):
            table.selection_set(selected)
            table.see(selected)

    def current_action() -> str:
        return table.selection()[0] if table.selection() else ""

    def copy_search() -> None:
        action = current_action()
        if action:
            root.clipboard_clear()
            root.clipboard_append(SEARCH.get(action, action))
            write(f"Copiado: «{SEARCH.get(action, action)}» (pégalo en el buscador de Mixamo)")

    def arm() -> None:
        action = current_action()
        if not action:
            messagebox.showinfo("Elige uno", "Primero marca un movimiento de la lista.")
            return
        if project() is None:
            messagebox.showwarning("Proyecto", "Elige la carpeta del proyecto (la que tiene project.godot).")
            return
        state["armed_action"] = action
        state["armed_since"] = time.time() - 1.0
        copy_search()
        write(f"Esperando la descarga de «{action}». Descárgala de Mixamo y se colocará sola.")
        refresh(action)

    wait_button.configure(command=arm)

    def finish(source: Path, action: str, armed: bool = True) -> None:
        game = project()
        if game is None:
            return
        size = source.stat().st_size
        destination = install(source, game, character_var.get(), action, gun())
        write(f"✔ {source.name}  →  {destination.relative_to(game)}")
        if size > WITH_SKIN_SIZE:
            write("  ⚠ Es grande: puede que lo bajaras «With Skin». Para animaciones va mejor «Without Skin».")
        state["armed_action"] = ""
        next_action = action
        if armed and auto_var.get():
            for item in table.get_children():
                if item != action and status_of(game, character_var.get(), item, gun()).startswith("—"):
                    next_action = item
                    break
        refresh(next_action)
        if armed and auto_var.get() and next_action != action:
            arm()

    def assign_manual() -> None:
        action = current_action()
        if not action:
            messagebox.showinfo("Elige uno", "Primero marca un movimiento de la lista.")
            return
        chosen = filedialog.askopenfilename(initialdir=downloads_var.get(),
                                            filetypes=[("FBX / glTF", "*.fbx *.glb *.gltf")])
        if chosen:
            if messagebox.askyesno("Mover", f"¿Mover «{Path(chosen).name}» como «{action}»?"):
                finish(Path(chosen), action)

    def open_folder() -> None:
        game = project()
        if game is None:
            return
        folder = target_folder(game, CHARACTERS[character_var.get()][0])
        folder.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(folder)  # type: ignore[attr-defined]
        else:
            webbrowser.open(folder.as_uri())

    def all_actions() -> list[str]:
        game = project()
        if game is None:
            return []
        return list(dict.fromkeys(read_clip_names(game, "jugador") + read_clip_names(game, "soldado")))

    def test_name() -> None:
        name = test_var.get().strip()
        if not name:
            return
        character, gun_guess = guess_character(name + ".fbx")
        ranked = guess_actions(name + ".fbx", all_actions())
        if not ranked:
            spanish, notes = translate_name(name + ".fbx")
            write(f"«{name}»: no sé qué movimiento es (te preguntaría). En español: {spanish}")
            for note in notes[:4]:
                write("     " + note)
            return
        options = ", ".join(f"{action} ({points})" for action, points, _why in ranked[:4])
        who = character or "no se sabe (te preguntaría)"
        if gun_guess != "(ninguna)":
            who += f" · arma: {gun_guess}"
        write(f"«{name}» → {options} · personaje: {who} · palabras: {ranked[0][2]}")
        spanish, notes = translate_name(name + ".fbx")
        write(f"     En español: {spanish}")
        for note in notes[:4]:
            write("     " + note)

    def open_glossary() -> None:
        window = tk.Toplevel(root)
        window.title(f"Diccionario Mixamo · {len(GLOSSARY)} palabras")
        window.geometry("860x560")
        query = tk.StringVar()
        bar = ttk.Frame(window, padding=8)
        bar.pack(fill="x")
        ttk.Label(bar, text="Buscar (inglés o español):").pack(side="left")
        entry = ttk.Entry(bar, textvariable=query, width=40)
        entry.pack(side="left", padx=4)
        entry.focus_set()
        words = ttk.Treeview(window, columns=("en", "es", "nota"), show="headings")
        for column, title, width in [("en", "Inglés", 170), ("es", "Español", 220), ("nota", "Para qué sirve / aviso", 440)]:
            words.heading(column, text=title)
            words.column(column, width=width, anchor="w")
        words.tag_configure("aviso", foreground="#b03030")
        words.tag_configure("sirve", foreground="#2a7a3a")
        words.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        def fill(*_args: object) -> None:
            words.delete(*words.get_children())
            for english, spanish, note in search_glossary(query.get()):
                tag = "aviso" if "⚠" in note else ("sirve" if "✔" in note else "")
                words.insert("", "end", values=(english, spanish, note), tags=(tag,) if tag else ())

        query.trace_add("write", fill)
        fill()

    def ask_about(path: Path) -> None:
        """Ventana: qué movimiento y de qué personaje es una descarga nueva."""
        game = project()
        if game is None:
            return
        state["asking"] = True
        window = tk.Toplevel(root)
        window.title("Nueva animación descargada")
        window.transient(root)
        window.grab_set()
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        guess_char, guess_gun = guess_character(path.name)
        ranked = guess_actions(path.name, all_actions())
        ttk.Label(frame, text=f"Nueva descarga:  {path.name}", font=("", 11, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        spanish, notes = translate_name(path.name)
        ttk.Label(frame, text=f"En español:  {spanish}", foreground="#444").grid(row=1, column=0, columnspan=2, sticky="w")
        hint = f"Parece: {ranked[0][0]}  (por: {ranked[0][2]})" if ranked else "No reconozco el nombre: elige tú."
        ttk.Label(frame, text=hint, foreground="#2a6ab0").grid(row=8, column=0, columnspan=2, sticky="w", pady=(2, 4))
        for index, note in enumerate(notes[:4]):
            ttk.Label(frame, text="  " + note, wraplength=560,
                      foreground="#b03030" if "⚠" in note else "#2a7a3a").grid(row=9 + index, column=0, columnspan=2, sticky="w")
        char_choice = tk.StringVar(value=guess_char or character_var.get())
        gun_choice = tk.StringVar(value=guess_gun)
        action_choice = tk.StringVar()
        ttk.Label(frame, text="¿De qué personaje es?").grid(row=2, column=0, sticky="w")
        char_box = ttk.Combobox(frame, textvariable=char_choice, values=list(CHARACTERS), state="readonly", width=30)
        char_box.grid(row=2, column=1, sticky="we", pady=2)
        ttk.Label(frame, text="Solo para un arma:").grid(row=3, column=0, sticky="w")
        gun_choice_box = ttk.Combobox(frame, textvariable=gun_choice, values=GUN_VARIANTS, state="readonly", width=30)
        gun_choice_box.grid(row=3, column=1, sticky="we", pady=2)
        ttk.Label(frame, text="¿Qué movimiento es?").grid(row=4, column=0, sticky="w")
        action_box = ttk.Combobox(frame, textvariable=action_choice, state="readonly", width=30)
        action_box.grid(row=4, column=1, sticky="we", pady=2)
        destination_label = ttk.Label(frame, text="", foreground="#555")
        destination_label.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        if not guess_char:
            ttk.Label(frame, text="No sé de qué personaje es: revisa la primera casilla.",
                      foreground="#b06a00").grid(row=6, column=0, columnspan=2, sticky="w")

        def update_actions(keep: bool = False) -> None:
            character = char_choice.get()
            folder_name, prefix, kind = CHARACTERS[character]
            is_player = kind == "jugador"
            gun_choice_box.configure(state="readonly" if is_player else "disabled")
            if not is_player:
                gun_choice.set("(ninguna)")
            available = read_clip_names(game, kind)
            guesses = [action for action, _p, _w in guess_actions(path.name, available)][:5]
            values = guesses + ["──────────"] + [action for action in available if action not in guesses]
            action_box.configure(values=values)
            if not keep or action_choice.get() not in available:
                best = guesses[0] if guesses else available[0]
                action_choice.set(free_variant(game, character, best, gun_choice.get()))
            update_destination()

        def update_destination() -> None:
            character = char_choice.get()
            folder_name, prefix, _kind = CHARACTERS[character]
            action = action_choice.get()
            if action.startswith("─"):
                destination_label.configure(text="")
                return
            stem = file_stem(prefix, action, gun_choice.get())
            exists = find_existing(target_folder(game, folder_name), stem)
            note = "   (ya existe: la anterior se guarda como _anterior)" if exists else ""
            destination_label.configure(text=f"Se guardará como:  assets/modelos/{folder_name}/{stem}{path.suffix.lower()}{note}")

        def accept() -> None:
            action = action_choice.get()
            if not action or action.startswith("─"):
                return
            character_var.set(char_choice.get())
            gun_var.set(gun_choice.get())
            close()
            try:
                finish(path, action, armed=False)
            except OSError as error:
                write(f"✖ No se pudo copiar {path.name}: {error}")

        def close() -> None:
            state["asking"] = False
            window.grab_release()
            window.destroy()

        char_box.bind("<<ComboboxSelected>>", lambda _e: update_actions())
        gun_choice_box.bind("<<ComboboxSelected>>", lambda _e: update_actions(keep=True))
        action_box.bind("<<ComboboxSelected>>", lambda _e: update_destination())
        row = ttk.Frame(frame)
        row.grid(row=14, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(row, text="Ignorar", command=lambda: (write(f"Ignorado: {path.name}"), close())).pack(side="right", padx=4)
        ttk.Button(row, text="✔ COLOCAR", command=accept).pack(side="right")
        window.protocol("WM_DELETE_WINDOW", close)
        window.bind("<Return>", lambda _e: accept())
        update_actions()

    def watch() -> None:
        action = state["armed_action"]
        downloads = Path(downloads_var.get())
        if downloads_var.get().strip() and downloads.is_dir() and not state["asking"]:
            since = state["armed_since"] if action else state["started"]
            if action or detect_var.get():
                for path in new_downloads(downloads, since, state["seen"]):
                    state["seen"].add(str(path))
                    if action:
                        try:
                            finish(path, action)
                        except OSError as error:
                            write(f"✖ No se pudo copiar {path.name}: {error}")
                    else:
                        ask_about(path)
                    break
        root.after(1000, watch)

    character_box.bind("<<ComboboxSelected>>", lambda _e: (state.update(armed_action=""), refresh()))
    gun_box.bind("<<ComboboxSelected>>", lambda _e: refresh())
    table.bind("<Double-1>", lambda _e: arm())
    root.protocol("WM_DELETE_WINDOW", lambda: (remember(), root.destroy()))
    refresh()
    write("Marca un movimiento (o doble clic) y pulsa «ESPERAR LA DESCARGA DE ESTE».")
    watch()
    root.mainloop()


if __name__ == "__main__":
    main()
