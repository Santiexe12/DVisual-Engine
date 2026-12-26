#!/usr/bin/env python3
"""Genera las voces de relleno de los personajes en audio/voces/.

Cada frase de tools/frases.txt (sácalas con tools/extraer_frases.py) recibe un audio
<frase>.ogg con un murmullo genérico: sílabas sintetizadas que siguen las vocales de la
frase (más fuertes con ¡!, suben al final con ¿?). Sirven para probar; reemplázalas por
tus grabaciones con el MISMO nombre de archivo.

También crea audio/voces/_generico/murmullo_1..6.ogg (para frases sin archivo).
Necesita numpy y ffmpeg (con libvorbis). Uso:
    python3 tools/extraer_frases.py
    python3 tools/generar_voces.py           (no toca los audios que ya existen)
    python3 tools/generar_voces.py --todo    (los vuelve a crear todos)
"""
import hashlib, os, subprocess, sys, tempfile, wave
import numpy as np

SR = 22050
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ["EDIE_OUTPUT"]
GENERIC = os.path.join(OUT, "_generico")

# Formantes (F1, F2) de cada vocal.
FORMANTS = {"a": (800, 1250), "e": (480, 1900), "i": (310, 2300), "o": (520, 900), "u": (340, 780)}
VOWELS = {"a": "a", "á": "a", "e": "e", "é": "e", "i": "i", "í": "i", "y": "i",
          "o": "o", "ó": "o", "u": "u", "ú": "u", "ü": "u"}


def resonate(x, freq, bw):
    """Filtro resonante (formante) de segundo orden."""
    r = np.exp(-np.pi * bw / SR)
    theta = 2 * np.pi * freq / SR
    a1, a2 = -2 * r * np.cos(theta), r * r
    y = np.zeros_like(x)
    y1 = y2 = 0.0
    g = 1 - r
    for n in range(len(x)):
        v = g * x[n] - a1 * y1 - a2 * y2
        y[n] = v
        y2, y1 = y1, v
    return y


def syllable(vowel, f0, dur, loud, rng):
    n = int(SR * dur)
    t = np.arange(n) / SR
    contour = f0 * (1.0 + 0.06 * np.sin(np.pi * t / dur) + rng.uniform(-0.03, 0.03))
    phase = np.cumsum(contour) / SR
    pulse = (phase % 1.0) * 2 - 1          # diente de sierra = pulsos de la glotis
    pulse += rng.normal(0, 0.05, n)        # un poco de aire
    f1, f2 = FORMANTS[vowel]
    voice = resonate(pulse, f1, 90) * 1.0 + resonate(pulse, f2, 120) * 0.55
    env = np.clip(t / 0.02, 0, 1) * np.clip((dur - t) / 0.04, 0, 1)
    out = voice * env * loud
    # Consonante al empezar la sílaba: un soplo corto.
    burst = int(SR * rng.uniform(0.015, 0.035))
    if rng.uniform() < 0.75 and burst < n:
        noise = rng.normal(0, 1, burst) * np.linspace(1, 0, burst) * 0.35 * loud
        out[:burst] += np.diff(np.concatenate([[0], noise]))
    return out


def babble(text, seed_extra=""):
    digest = hashlib.md5((text + seed_extra).encode("utf-8")).digest()
    rng = np.random.default_rng(int.from_bytes(digest[:4], "little"))
    base = rng.uniform(105, 240)                       # cada frase, una voz distinta
    shout = "¡" in text or "!" in text or (text.isupper() and len(text) > 3)
    question = "¿" in text or "?" in text
    vowels = [VOWELS[c] for c in text.lower() if c in VOWELS]
    if not vowels:
        vowels = ["a", "e"]
    vowels = vowels[:34]
    pieces = [np.zeros(int(SR * 0.05))]
    count = len(vowels)
    for i, v in enumerate(vowels):
        progress = i / max(count - 1, 1)
        f0 = base * (1.25 if shout else 1.0)
        if question and progress > 0.7:
            f0 *= 1.0 + (progress - 0.7) * 1.2
        else:
            f0 *= 1.0 - 0.12 * progress                  # la frase baja al final
        dur = rng.uniform(0.085, 0.14) * (0.85 if shout else 1.0)
        loud = (1.2 if shout else 0.9) * rng.uniform(0.75, 1.0)
        pieces.append(syllable(v, f0, dur, loud, rng))
        if rng.uniform() < 0.18:                         # pausas entre "palabras"
            pieces.append(np.zeros(int(SR * rng.uniform(0.04, 0.09))))
    pieces.append(np.zeros(int(SR * 0.08)))
    x = np.concatenate(pieces)
    top = np.max(np.abs(x))
    return np.tanh(x / top * 1.2) * 0.85 if top > 0 else x


def write_ogg(x, path):
    data = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    with wave.open(tmp_path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(data.tobytes())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_path, "-c:a", "libvorbis", "-q:a", "1", path], check=True)
    os.remove(tmp_path)


def main():
    redo = "--todo" in sys.argv
    os.makedirs(GENERIC, exist_ok=True)
    for i in range(1, 7):
        path = os.path.join(GENERIC, "murmullo_%d.ogg" % i)
        if redo or not os.path.exists(path):
            write_ogg(babble("murmullo genérico número %d para cualquier frase" % i), path)
    lines = [l.strip() for l in open(os.environ["EDIE_LINES"], encoding="utf-8") if l.strip()]
    made = 0
    for line in lines:
        if any(ch in line for ch in ("/", chr(92), ":", chr(0))) or line in (".",".."): raise ValueError("Nombre de voz inválido")
        path = os.path.join(OUT, line + ".ogg")
        if not redo and any(os.path.exists(os.path.join(OUT, line + ext)) for ext in (".ogg", ".mp3", ".wav")):
            continue
        write_ogg(babble(line), path)
        made += 1
    print("Voces creadas:", made, "de", len(lines), "->", OUT)


if __name__ == "__main__":
    main()
