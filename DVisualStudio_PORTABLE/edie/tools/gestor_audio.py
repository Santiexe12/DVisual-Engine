"""GESTOR DE AUDIO de Zombodia: efectos, música y voces. Hermano de la biblioteca de assets.

  1. BIBLIOTECA DE SONIDOS: guardas lo que descargues (freesound, tus grabaciones, música...) en una
     carpeta, con el nombre que traiga ("pistol_shot_03.wav", "epic_battle_loop.ogg"). El programa
     lo lee (duración), lo entiende con su diccionario (inglés → español) y propone a qué hueco del
     juego va cada uno: efectos (sfx), música y voces. APLICAR copia con el nombre exacto; lo que
     había se guarda en _respaldo_assets/ y DESHACER lo deja como estaba.
  2. MEZCLA: mide el volumen de cada sonido que tienes y escribe audio/mezcla.json con cuánto
     subir o bajar cada uno para que ninguno suene mucho más fuerte que los demás (el juego lo lee
     solo, sin tocar tus archivos). Los ajustes a mano van en la sección "manual" del mismo archivo.
  3. FALTANTES: lista lo que el juego pide y todavía no tiene archivo.

Uso:
  python tools/gestor_audio.py                 ventana
  python tools/gestor_audio.py --mezcla        calcula audio/mezcla.json
  python tools/gestor_audio.py --faltantes     lista de huecos sin archivo
  python tools/gestor_audio.py --informe RUTA_BIBLIOTECA   propuesta en texto
Para medir ogg/mp3 hace falta ffmpeg; los .wav de 16 bits se miden solos.
"""

import array
import json
import math
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import biblioteca_assets as bib  # noqa: E402
import catalogo_audio  # noqa: E402

MEZCLA_FILE = "mezcla.json"
MAX_TRIM = 6.0
DEAD_ZONE = 2.5        # diferencias menores que esto no se tocan
STRENGTH = 0.6         # corrige solo una parte (los golpes cortos suenan más bajos por naturaleza)
SKIP_WORDS = ("ambient", "birds", "crowd", "heartbeat")   # ambientes y bucles: se dejan como están
SOUND_EXT = {".ogg", ".mp3", ".wav"}

# El catálogo y la puntuación de la biblioteca de assets, pero solo de audio.
bib.catalogo.build = catalogo_audio.build
bib.CONFIG_KEY = "audio_library"
_original_quality = bib._quality


def _quality(item, slot):
    key = slot["key"]
    seconds = item.info.get("seconds")
    if slot["kind"] == "sonido" and seconds:
        if key.startswith("musica/"):
            if seconds >= 40:
                return 8, [f"{seconds:.0f} s: pista larga (bien para música)"]
            if seconds <= 15:
                return -15, [f"{seconds:.1f} s: muy corta para música"]
            return 0, []
        if key.startswith("voces/"):
            if 0.4 <= seconds <= 9:
                return 4, [f"{seconds:.1f} s (bien para una frase)"]
            return -10, [f"{seconds:.1f} s: no parece una frase"]
    return _original_quality(item, slot)


bib._quality = _quality


# --- Volumen --------------------------------------------------------------------------------------

def measure(path: Path) -> float | None:
    """Volumen medio (RMS) en dB, o None si no se pudo medir."""
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wav:
                if wav.getsampwidth() == 2:
                    frames = wav.readframes(wav.getnframes())
                    samples = array.array("h")
                    samples.frombytes(frames[: len(frames) // 2 * 2])
                    if sys.byteorder == "big":
                        samples.byteswap()
                    step = max(len(samples) // 200000, 1)
                    picked = samples[::step]
                    if not picked:
                        return None
                    mean_square = sum(x * x for x in picked) / len(picked)
                    return round(20 * math.log10(max(math.sqrt(mean_square), 1.0) / 32768.0), 1)
        except (wave.Error, OSError, EOFError):
            pass
    if shutil.which("ffmpeg"):
        try:
            out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "volumedetect",
                                  "-f", "null", "-"], capture_output=True, text=True, timeout=60).stderr
            found = re.search(r"mean_volume:\s*(-?[\d.]+) dB", out)
            if found:
                return float(found.group(1))
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def compute_mix(project: Path) -> tuple[dict, list[str]]:
    """{grupo: {nombre: dB}} para igualar volúmenes, y las líneas del informe."""
    audio = project / "audio"
    groups = {
        "sfx": [p for p in (audio / "sfx").glob("*") if p.suffix.lower() in SOUND_EXT],
        "voces": [p for p in (audio / "voces").glob("*") if p.suffix.lower() in SOUND_EXT],
        "musica": [p for p in audio.glob("*") if p.suffix.lower() in SOUND_EXT],
    }
    result: dict[str, dict[str, float]] = {}
    lines: list[str] = []
    for group, files in groups.items():
        loud: dict[str, float] = {}
        # Si hay varios formatos con el mismo nombre, el juego usa ogg > mp3 > wav.
        priority = {".ogg": 0, ".mp3": 1, ".wav": 2}
        for path in sorted(files, key=lambda p: priority[p.suffix.lower()], reverse=True):
            db = measure(path)
            if db is not None:
                loud[path.stem] = db
        result[group] = {}
        if len(loud) < 3:
            lines.append(f"{group}: solo {len(loud)} medidos (hace falta ffmpeg para ogg/mp3); no se ajusta.")
            continue
        target = _median(list(loud.values()))
        for name, db in loud.items():
            trim = max(-MAX_TRIM, min(MAX_TRIM, target - db))
            if abs(trim) >= DEAD_ZONE:
                result[group][name] = round(trim * 2) / 2
        lines.append(f"{group}: {len(loud)} medidos, volumen típico {target:.1f} dB, {len(result[group])} ajustados.")
        for name, trim in sorted(result[group].items(), key=lambda kv: -abs(kv[1]))[:6]:
            lines.append(f"    {name:28} {loud[name]:6.1f} dB  → {trim:+.1f} dB")
    return result, lines


def write_mix(project: Path) -> list[str]:
    file = project / "audio" / MEZCLA_FILE
    manual = {"sfx": {}, "voces": {}, "musica": {}}
    try:
        old = json.loads(file.read_text(encoding="utf-8"))
        manual.update(old.get("manual", {}))
    except (OSError, ValueError):
        pass
    auto, lines = compute_mix(project)
    document = {
        "_nota": "'auto' lo calcula tools/gestor_audio.py (no lo edites). 'manual' es tuyo: dB que se SUMAN "
                 "(+3 más fuerte, -6 más bajo) por nombre de sonido, voz (nombre del archivo) o pista.",
        "auto": auto,
        "manual": manual,
    }
    from storage import snapshot
    from hud_install import write
    snapshot(file)
    write(file,json.dumps(document,indent=2,ensure_ascii=False).encode("utf8"))
    lines.append(f"Escrito {file}")
    return lines


# --- Faltantes e informe ---------------------------------------------------------------------------

def missing_text(project: Path) -> str:
    slots = catalogo_audio.build(project)
    lines = []
    for group in ("sfx", "musica", "voces"):
        absent = [s for k, s in slots.items() if k.startswith(group + "/") and not s["have"]]
        total = sum(1 for k in slots if k.startswith(group + "/"))
        lines.append(f"{group.upper()}: {total - len(absent)}/{total} con archivo")
        for slot in absent:
            lines.append(f"   {slot['name']:34} {slot['desc'][:70]}")
    return "\n".join(lines)


def report(library: Path, project: Path) -> str:
    return bib.report(library, project)


# --- Ventana ---------------------------------------------------------------------------------------

def main() -> None:
    import tkinter as tk
    from tkinter import ttk

    config = bib._load_config()
    root = tk.Tk()
    root.title("Zombodia · Gestor de audio")
    root.geometry("760x520")
    project = Path(os.environ["EDIE_GAME"])
    frame = ttk.Frame(root, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="GESTOR DE AUDIO", font=("", 14, "bold")).pack(anchor="w")
    ttk.Label(frame, text=f"Proyecto: {project}", foreground="#b5c4d5").pack(anchor="w", pady=(0, 8))
    log = tk.Text(frame, height=18, wrap="word")

    def show(text: str) -> None:
        log.delete("1.0", "end")
        log.insert("end", text)

    def need_project() -> bool:
        if not (project / "project.godot").exists():
            show("No encuentro el proyecto. Abre antes la biblioteca de assets y elige la carpeta del proyecto.")
            return False
        return True

    def open_library() -> None:
        bib.main(parent=root, title="Zombodia · Biblioteca de sonidos (efectos, música y voces)", kinds=("sonido",))

    def do_mix() -> None:
        if need_project():
            show("\n".join(write_mix(project)))

    def do_missing() -> None:
        if need_project():
            show(missing_text(project))

    ttk.Button(frame, text="① BIBLIOTECA DE SONIDOS  (proponer y aplicar tus descargas)", command=open_library).pack(fill="x", pady=2)
    ttk.Button(frame, text="② MEZCLA  (igualar volúmenes → audio/mezcla.json)", command=do_mix).pack(fill="x", pady=2)
    ttk.Button(frame, text="③ FALTANTES  (qué sonidos pide el juego y no tienes)", command=do_missing).pack(fill="x", pady=2)
    log.pack(fill="both", expand=True, pady=(8, 0))
    show("Elige una opción.")
    root.mainloop()


if __name__ == "__main__":
    args = sys.argv[1:]
    here = Path(__file__).resolve().parent.parent
    if args[:1] == ["--mezcla"]:
        print("\n".join(write_mix(here)))
    elif args[:1] == ["--faltantes"]:
        print(missing_text(here))
    elif args[:1] == ["--informe"] and len(args) > 1:
        print(report(Path(args[1]), here))
    else:
        main()
