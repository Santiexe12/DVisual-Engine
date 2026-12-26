#!/usr/bin/env python3
"""Saca todas las frases que dicen los personajes (para las voces).

Adaptación de EDIE para D’Visual. La exportación se realiza desde el panel.
Busca en scripts/*.gd las listas de frases (constantes *_LINES, TALK, GREETINGS...)
y los textos que se pasan a bark(), _say(), shout(), _shopkeeper_says(), start_talk()
y Voces.speak(). El nombre de archivo de cada voz se calcula igual que en voices.gd.
"""
import os, re, sys, json
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CALLS = ("bark(", "_say(", "shout(", "_shopkeeper_says(", "start_talk(", "Voces.speak(", "_label(\"Nos")
CONST_NAMES = re.compile(r"^(?:const|var|static var)\s+(\w*(?:LINES|TALK|GREETINGS|CHEERS|HELP|COMMENTS)\w*)\b")
STRING = re.compile(r'"((?:[^"\\]|\\.)*)"(\s*:)?')
FORBIDDEN = ['\\', '/', ':', '*', '?', '"', '<', '>', '|', '«', '»', '\n', '\t']


def file_name(text):
    clean = text.strip()
    for c in FORBIDDEN:
        clean = clean.replace(c, " " if c == "\n" else "")
    while "  " in clean:
        clean = clean.replace("  ", " ")
    clean = clean.strip()
    while clean.endswith(".") or clean.endswith(" "):
        clean = clean[:-1]
    return clean


def statements(src):
    """Junta las líneas de cada sentencia (corchetes y paréntesis abiertos)."""
    out, buf, depth = [], [], 0
    for line in src.split("\n"):
        code = line.split("#")[0] if '"' not in line else line
        buf.append(line)
        in_str = False
        for i, ch in enumerate(code):
            if ch == '"' and (i == 0 or code[i - 1] != "\\"):
                in_str = not in_str
            elif not in_str:
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth -= 1
        if depth <= 0:
            out.append("\n".join(buf))
            buf, depth = [], 0
    if buf:
        out.append("\n".join(buf))
    return out


def is_line(text, is_key):
    if is_key or "%" in text or text.startswith("res://") or text.startswith("user://"):
        return False
    if re.sub(r"\*[^*]*\*", "", text).strip() == "":
        return False   # solo ruidos (*resopla*)
    if not re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", text):
        return False
    if re.fullmatch(r"[a-z_0-9]+", text):
        return False   # ids internos ("tendero", "chat"...)
    return True


SPEAKERS = {
    ("combat_fx.gd", "DEATH_LINES"): "Soldados · al morir",
    ("combat_fx.gd", "HURT_LINES"): "Soldados · heridos",
    ("combat_fx.gd", "PANIC_LINES"): "Soldados · en pánico",
    ("combat_fx.gd", "SPOT_LINES"): "Soldados · te descubren",
    ("combat_fx.gd", "SURRENDER_LINES"): "Soldados · se rinden",
    ("combat_marks.gd", "COMMENTS"): "Comentarios de la batalla",
    ("fire_archers.gd", ""): "Arqueros de fuego",
    ("soldier.gd", ""): "Soldados · tácticas",
    ("trojan_horse.gd", ""): "Caballo de Troya",
    ("village_raids.gd", ""): "Aviso de asalto a la aldea",
    ("villager.gd", "SMALL_TALK"): "Aldeanos · charla suelta",
    ("villager.gd", "CHEERS"): "Aldeanos · celebran",
    ("villager.gd", "HELP"): "Aldeanos · piden ayuda",
    ("villager.gd", "shout("): "Aldeanos · gritos",
    ("villager.gd", ""): "Aldeanos",
}


def speaker_of(script, const, key):
    """Quién dice la frase (para agrupar las voces en el gestor)."""
    if script == "villager.gd" and key and const in ("GREETINGS", "TALK"):
        return "Aldeano · " + key.capitalize() + (" (saluda)" if const == "GREETINGS" else "")
    if script == "town.gd":
        return "Tendero · " + key if key else "Tendero del pueblo"
    for probe in ((script, const), (script, "")):
        if probe in SPEAKERS:
            return SPEAKERS[probe]
    return script.replace(".gd", "").replace("_", " ").capitalize()


def extract(root):
    found = []
    info = {}
    seen = set()
    scripts = os.path.join(root, "scripts")
    for name in sorted(os.listdir(scripts)):
        if not name.endswith(".gd") or name in ("voices.gd",):
            continue
        src = (Path(scripts) / name).read_text(encoding="utf-8-sig")
        src = re.sub(r'"(?:[^"\\\n]|\\.)*"|#[^\n]*', lambda m: "" if m[0].startswith("#") else m[0], src)
        for stmt in statements(src):
            first = stmt.strip()
            wanted = CONST_NAMES.match(first) or any(c in stmt for c in CALLS) \
                or re.search(r"\blines\s*:?=\s*[\[{]", stmt)
            if not wanted or first.startswith("func ") and not any(c in stmt for c in CALLS):
                continue
            const_name = CONST_NAMES.match(first).group(1) if CONST_NAMES.match(first) else \
                next((c for c in CALLS if c in stmt), "")
            last_key = ""
            for m in STRING.finditer(stmt):
                raw = m.group(1)
                if m.group(2):
                    last_key = raw
                try:
                    text = json.loads('"'+raw+'"') if "\\" in raw else raw
                except ValueError:
                    text = raw
                if not is_line(text, bool(m.group(2))):
                    continue
                key = file_name(text)
                if key and key not in seen:
                    seen.add(key)
                    found.append((key, text, name))
                    info[key] = {"texto": text, "quien": speaker_of(name, const_name, last_key)}
    return found, info
