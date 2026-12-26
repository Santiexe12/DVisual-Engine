"""BIBLIOTECA DE ANIMACIONES para Zombodia: elige sola las mejores para cada personaje.

Cómo funciona:
  1. Descargas de Mixamo todos los packs que quieras (zip o fbx sueltos) en UNA carpeta, tu
     "biblioteca". No hace falta renombrar nada ni ordenar.
  2. Abres este programa, eliges la biblioteca y pulsas ANALIZAR. Lee cada archivo (también
     dentro de los zip): su nombre (con el diccionario de 400 palabras), cuánto dura, si avanza
     o es "In Place", si trae malla...
  3. Para cada personaje y cada movimiento que le falte, propone la mejor animación y dos
     alternativas, con una nota de por qué. No repite la misma animación en un personaje.
  4. Revisas la lista (doble clic para cambiar una), y APLICAR copia las elegidas al juego con
     su nombre correcto. La biblioteca no se toca (se copian, no se mueven).

Uso:  python tools/biblioteca_mixamo.py   (doble clic también sirve). Python 3.10 o más nuevo.
"""

import json
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gestor_mixamo as gm  # noqa: E402
import lector_fbx  # noqa: E402
from diccionario_mixamo import translate  # noqa: E402

CACHE_FILE = Path(__import__("os").environ["EDIE_STATE"]).joinpath("biblioteca_cache.json")
CONFIG_KEY = "library"
MIN_SCORE = 10                 ## por debajo no se propone (mejor nada que algo absurdo)

## Movimientos que se repiten en bucle (para la duración ideal) y los que avanzan.
LOCOMOTION = {"caminar", "caminar_adelante", "caminar_atras", "caminar_izquierda", "caminar_derecha",
              "correr", "panico", "disparar_adelante", "disparar_atras", "disparar_izquierda",
              "disparar_derecha"}
## Duración ideal (segundos) por movimiento: [mínimo, máximo].
IDEAL_DURATION = {
    "reposo": (1.5, 12.0), "reposo_arma": (1.0, 12.0), "en_guardia": (1.0, 8.0),
    "dano": (0.3, 1.6), "dano_correr": (0.3, 1.6), "dano_espalda": (0.3, 1.8), "dano_fuerte": (0.5, 2.5),
    "aturdido": (0.8, 4.0), "morir": (1.0, 5.0), "morir_espalda": (1.0, 5.0), "levantarse": (0.8, 4.0),
    "golpe": (0.4, 1.8), "atacar": (0.4, 2.0), "preparar": (0.3, 2.0), "disparar": (0.1, 1.2),
    "recargar": (1.0, 4.0), "saltar": (0.4, 2.0), "aterrizar": (0.3, 2.0), "esquivar": (0.3, 1.6),
    "alertar": (0.8, 4.0), "celebrar": (1.0, 8.0), "rendirse": (1.0, 6.0),
}
## Palabras que gustan (+) o no (-) a cada tipo de personaje.
CHARACTER_TASTE = {
    "jugador": {"GUN": 6, "SHOOT": 3, "AIM": 3, "RELOAD": 3, "BOW": -12, "SWORD": -10, "SHIELD": -10, "SPEAR": -10},
    "espartano": {"SHIELD": 10, "SPEAR": 8, "SWORD": 4, "GUN": -15, "BOW": -10, "RELOAD": -15, "SHOOT": -10, "AIM": -6},
    "guerrero": {"SWORD": 9, "BLADE": 4, "SHIELD": 2, "GUN": -15, "BOW": -10, "RELOAD": -15, "SHOOT": -10, "AIM": -6},
    "arquero": {"BOW": 12, "GUN": -15, "SHIELD": -12, "SWORD": -6, "RELOAD": -15},
    "soldado": {"SWORD": 5, "SHIELD": 5, "SPEAR": 4, "BLADE": 3, "GUN": -15, "BOW": -4, "RELOAD": -15},
}
## Para "reposo" y "caminar" el protagonista los quiere SIN arma (las de arma son reposo_arma...).
UNARMED_ACTIONS = {"reposo", "caminar"}
## Movimientos que un personaje no usa (no se le proponen).
SKIP = {
    "espartano": {"apuntar", "disparar", "disparar_2", "recargar"},
    "guerrero": {"apuntar", "disparar", "disparar_2", "recargar", "bloquear", "bloquear_golpe", "guardia_rota"},
    "arquero": {"bloquear", "bloquear_golpe", "guardia_rota", "preparar", "atacar", "atacar_2", "atacar_3", "atacar_4"},
}
## Movimientos del protagonista que van con el arma en las manos: si la animación no lleva arma, resta.
GUN_ACTIONS = {"reposo_arma", "caminar_adelante", "disparar", "disparar_adelante", "disparar_atras",
               "disparar_izquierda", "disparar_derecha", "recargar", "cambiar_arma", "equipar"}


# --- Biblioteca ---------------------------------------------------------------------------------

class Clip:
    """Una animación de la biblioteca (un .fbx suelto o dentro de un zip)."""

    def __init__(self, source: Path, member: str = ""):
        self.source = source
        self.member = member          # nombre dentro del zip ("" si es un archivo suelto)
        self.info: dict | None = None
        self.concepts: dict = {}
        self.warnings: list[str] = []
        self.scores: dict[str, tuple[int, str]] = {}

    @property
    def name(self) -> str:
        return Path(self.member).name if self.member else self.source.name

    @property
    def key(self) -> str:
        return f"{self.source}::{self.member}" if self.member else str(self.source)

    def read(self) -> bytes:
        if self.member:
            with zipfile.ZipFile(self.source) as archive:
                return archive.read(self.member)
        return self.source.read_bytes()


def find_clips(library: Path) -> list[Clip]:
    clips: list[Clip] = []
    for path in sorted(library.rglob("*")):
        suffix = path.suffix.lower()
        if suffix == ".fbx":
            clips.append(Clip(path))
        elif suffix == ".zip":
            try:
                with zipfile.ZipFile(path) as archive:
                    for member in archive.namelist():
                        if member.lower().endswith(".fbx") and not member.endswith("/"):
                            clips.append(Clip(path, member))
            except zipfile.BadZipFile:
                continue
    return clips


def analyze_all(clips: list[Clip], progress=None) -> None:
    """Lee cada animación (usando la caché si el archivo no cambió)."""
    try:
        cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    actions = _all_actions()
    for index, clip in enumerate(clips):
        stat = clip.source.stat()
        stamp = f"{stat.st_size}:{int(stat.st_mtime)}"
        cached = cache.get(clip.key)
        if cached and cached.get("stamp") == stamp:
            clip.info = cached.get("info")
        else:
            try:
                clip.info = lector_fbx.analyze(clip.read())
            except (OSError, zipfile.BadZipFile, KeyError):
                clip.info = None
            cache[clip.key] = {"stamp": stamp, "info": clip.info}
        clip.concepts = gm.concepts_in(clip.name)
        _spanish, notes = gm.translate_name(clip.name)
        clip.warnings = [note for note in notes if "⚠" in note]
        clip.scores = {action: (points, why) for action, points, why in gm.guess_actions(clip.name, actions)}
        if progress is not None and index % 20 == 0:
            progress(index + 1, len(clips))
    try:
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _all_actions() -> list[str]:
    names: list[str] = []
    for kind in ("jugador", "soldado"):
        for action in gm.FALLBACK_PLAYER + gm.FALLBACK_SOLDIER:
            if action not in names:
                names.append(action)
    for extra in gm.SEARCH:
        if extra not in names:
            names.append(extra)
    return names


# --- Puntuación ---------------------------------------------------------------------------------

def taste_of(character: str) -> dict:
    _folder, prefix, kind = gm.CHARACTERS[character]
    return CHARACTER_TASTE.get(prefix if prefix in CHARACTER_TASTE else kind, {})


def score(clip: Clip, action: str, character: str) -> tuple[int, list[str]]:
    """Puntos de `clip` para `action` en `character`, y las razones."""
    base_action = action.rsplit("_", 1)[0] if action[-1:].isdigit() else action
    if base_action not in clip.scores:
        return -999, []
    points, why = clip.scores[base_action]
    reasons = [f"nombre: {why}" if why else "nombre"]
    # Gustos del personaje (con arma de fuego, con escudo, con arco...).
    for concept, bonus in taste_of(character).items():
        if concept in clip.concepts:
            if base_action in UNARMED_ACTIONS and concept == "GUN" and bonus > 0:
                points -= 8
                reasons.append("lleva arma (aquí va sin arma)")
                continue
            points += bonus
            if abs(bonus) >= 6:
                reasons.append(("encaja: " if bonus > 0 else "no encaja: ") + concept.lower())
    if gm.CHARACTERS[character][2] == "jugador" and base_action in GUN_ACTIONS and "GUN" not in clip.concepts:
        points -= 6
        reasons.append("sin arma de fuego")
    # Palabras problemáticas (Arc, Turn, Crouch, transiciones...).
    for warning in clip.warnings:
        word = warning.split(":", 1)[0]
        if base_action == "deslizar" and word in ("slide", "sliding"):
            continue
        points -= 15
        reasons.append("⚠ " + word)
    info = clip.info
    if info:
        duration = float(info.get("duration", 0.0))
        travel = float(info.get("travel", 0.0))
        if base_action in LOCOMOTION:
            if travel < 0.3:
                points += 5
                reasons.append("In Place")
            else:
                points -= 2   # el juego quita el avance, pero mejor In Place
            if not 0.4 <= duration <= 3.0:
                points -= 4
                reasons.append(f"dura {duration:.1f} s")
        elif base_action in IDEAL_DURATION:
            low, high = IDEAL_DURATION[base_action]
            if duration and not low <= duration <= high:
                points -= 5
                reasons.append(f"dura {duration:.1f} s")
        if not info.get("mixamo", True):
            points -= 6
            reasons.append("esqueleto que no es de Mixamo")
    return points, reasons


def propose(clips: list[Clip], character: str, actions: list[str], gun: str = "(ninguna)",
            project: Path | None = None, replace: bool = False) -> list[dict]:
    """Propuesta para un personaje: [{action, clip, score, reasons, alternatives, exists}]."""
    used: set[str] = set()
    prefix = gm.CHARACTERS[character][1]
    actions = [action for action in actions if action not in SKIP.get(prefix, set())]
    # Primero los más concretos (dano_fuerte antes que dano, y las variantes _2, _3 al final),
    # para que una animación muy concreta no se gaste en un hueco genérico.
    def priority(action: str) -> tuple[int, int]:
        variant = 1 if action[-1:].isdigit() else 0
        return (variant, -action.count("_"))
    rows_by_action = {}
    for action in sorted(actions, key=priority):
        exists = False
        if project is not None:
            exists = gm.status_of(project, character, action, gun).startswith("✔ LA TIENES")
        ranked = []
        for clip in clips:
            points, reasons = score(clip, action, character)
            if points >= MIN_SCORE:
                ranked.append((points, clip, reasons))
        ranked.sort(key=lambda item: (-item[0], item[1].name))
        choice = next((item for item in ranked if item[1].key not in used), None)
        alternatives = [item for item in ranked if choice is None or item[1].key != choice[1].key][:6]
        if choice is not None and (replace or not exists):
            used.add(choice[1].key)
        rows_by_action[action] = {"action": action, "choice": choice, "alternatives": alternatives,
                                  "exists": exists, "apply": choice is not None and (replace or not exists)}
    return [rows_by_action[action] for action in actions]


def install_clip(clip: Clip, project: Path, character: str, action: str, gun: str) -> Path:
    """Copia la animación al juego con su nombre (la biblioteca no se toca)."""
    folder_name, prefix, _kind = gm.CHARACTERS[character]
    folder = gm.target_folder(project, folder_name)
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / (gm.file_stem(prefix, action, gun) + ".fbx")
    from storage import save_clip
    if not destination.resolve().is_relative_to(project.resolve()):raise ValueError("Nombre de animación no válido")
    return save_clip(destination, clip.read())


# --- Ventana ---------------------------------------------------------------------------------------

def main() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    config = gm.load_config()
    root = tk.Tk()
    root.title("Zombodia · Biblioteca de animaciones (elige sola las mejores)")
    root.geometry("1180x720")
    project_var = tk.StringVar(value=os.environ["EDIE_GAME"])
    library_var = tk.StringVar(value=config.get(CONFIG_KEY, ""))
    replace_var = tk.BooleanVar(value=False)
    gun_var = tk.StringVar(value=gm.GUN_VARIANTS[0])
    character_checks = {name: tk.BooleanVar(value=name in ("Protagonista (jugador)", "Todos los soldados (soldado_)"))
                        for name in gm.CHARACTERS}
    state = {"clips": [], "rows": {}}

    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    for row, (label, var) in enumerate([("Proyecto (carpeta con project.godot):", project_var),
                                        ("Biblioteca (carpeta con tus packs de Mixamo):", library_var)]):
        ttk.Label(top, text=label).grid(row=row, column=0, sticky="w")
        ttk.Entry(top, textvariable=var, width=90).grid(row=row, column=1, sticky="we", padx=4)
        ttk.Button(top, text="Elegir…", command=lambda v=var: pick(v)).grid(row=row, column=2)
    top.columnconfigure(1, weight=1)

    options = ttk.Frame(root, padding=(8, 0))
    options.pack(fill="x")
    ttk.Label(options, text="Rellenar:").pack(side="left")
    for name, var in character_checks.items():
        ttk.Checkbutton(options, text=name, variable=var).pack(side="left", padx=4)
    second = ttk.Frame(root, padding=(8, 4))
    second.pack(fill="x")
    ttk.Checkbutton(second, text="Reemplazar también las que ya tengo", variable=replace_var).pack(side="left")
    ttk.Label(second, text="   Protagonista, solo para un arma:").pack(side="left")
    ttk.Combobox(second, textvariable=gun_var, values=gm.GUN_VARIANTS, state="readonly", width=12).pack(side="left")
    ttk.Button(second, text="Modelos, texturas y sonidos…", command=lambda: open_assets()).pack(side="left", padx=8)
    analyze_button = ttk.Button(second, text="① ANALIZAR Y PROPONER")
    analyze_button.pack(side="right")
    status = ttk.Label(second, text="")
    status.pack(side="right", padx=8)

    frame = ttk.Frame(root, padding=8)
    frame.pack(fill="both", expand=True)
    columns = ("usar", "personaje", "movimiento", "elegida", "puntos", "por_que")
    table = ttk.Treeview(frame, columns=columns, show="headings")
    for column, title, width in [("usar", "Usar", 50), ("personaje", "Personaje", 170), ("movimiento", "Movimiento", 140),
                                 ("elegida", "Animación elegida (y en español)", 420), ("puntos", "Puntos", 60),
                                 ("por_que", "Por qué", 330)]:
        table.heading(column, text=title)
        table.column(column, width=width, anchor="w")
    table.tag_configure("off", foreground="#999")
    table.tag_configure("none", foreground="#b03030")
    table.tag_configure("have", foreground="#2a7a3a")
    scroll = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")

    bottom = ttk.Frame(root, padding=8)
    bottom.pack(fill="x")
    ttk.Label(bottom, foreground="#555", text="Clic en «Usar» para activar/desactivar · doble clic en una fila para elegir otra animación").pack(side="left")
    apply_button = ttk.Button(bottom, text="② APLICAR LAS MARCADAS")
    apply_button.pack(side="right")

    def open_assets() -> None:
        import biblioteca_assets
        biblioteca_assets.main(root)

    def pick(var: tk.StringVar) -> None:
        chosen = filedialog.askdirectory(initialdir=var.get() or str(Path.home()))
        if chosen:
            var.set(chosen)
            remember()

    def remember() -> None:
        data = gm.load_config()
        data["project"] = project_var.get()
        data[CONFIG_KEY] = library_var.get()
        gm.save_config(data)

    def project() -> Path | None:
        path = Path(project_var.get())
        return path if (path / "project.godot").exists() else None

    def label_of(clip: Clip | None) -> str:
        if clip is None:
            return "— no hay ninguna buena en tu biblioteca"
        spanish, _notes = gm.translate_name(clip.name)
        where = f"  [{clip.source.name}]" if clip.member else ""
        return f"{Path(clip.name).stem}  ({spanish}){where}"

    def analyze() -> None:
        game = project()
        library = Path(library_var.get())
        if game is None:
            messagebox.showwarning("Proyecto", "Elige la carpeta del proyecto (la que tiene project.godot).")
            return
        if not library.is_dir():
            messagebox.showwarning("Biblioteca", "Elige la carpeta donde guardas los packs de Mixamo.")
            return
        remember()
        status.configure(text="Buscando animaciones…")
        root.update()
        clips = find_clips(library)

        def progress(done: int, total: int) -> None:
            status.configure(text=f"Leyendo {done} de {total}…")
            root.update()

        analyze_all(clips, progress)
        state["clips"] = clips
        table.delete(*table.get_children())
        state["rows"].clear()
        total = 0
        for character, var in character_checks.items():
            if not var.get():
                continue
            kind = gm.CHARACTERS[character][2]
            gun = gun_var.get() if kind == "jugador" else "(ninguna)"
            actions = gm.read_clip_names(game, kind)
            for row in propose(clips, character, actions, gun, game, replace_var.get()):
                row["character"] = character
                row["gun"] = gun
                iid = f"{character}|{row['action']}"
                state["rows"][iid] = row
                table.insert("", "end", iid=iid)
                draw(iid)
                total += 1 if row["apply"] else 0
        status.configure(text=f"{len(clips)} animaciones en tu biblioteca · {total} propuestas")

    def draw(iid: str) -> None:
        row = state["rows"][iid]
        choice = row["choice"]
        if row["exists"] and not row["apply"]:
            tag, text = "have", "✔ ya la tienes" + (f" (mejor opción: {label_of(choice[1])})" if choice else "")
        elif choice is None:
            tag, text = "none", label_of(None)
        else:
            tag, text = ("" if row["apply"] else "off"), label_of(choice[1])
        points = str(choice[0]) if choice else ""
        why = ", ".join(choice[2][:4]) if choice else ""
        table.item(iid, values=("☑" if row["apply"] else "☐", row["character"], row["action"], text, points, why),
                   tags=(tag,) if tag else ())

    def toggle(event: tk.Event) -> None:
        iid = table.identify_row(event.y)
        if not iid or table.identify_column(event.x) != "#1":
            return
        row = state["rows"][iid]
        if row["choice"] is not None:
            row["apply"] = not row["apply"]
            draw(iid)

    def choose_other(_event: tk.Event) -> None:
        iid = table.focus()
        if not iid:
            return
        row = state["rows"][iid]
        options_list = ([row["choice"]] if row["choice"] else []) + row["alternatives"]
        if not options_list:
            messagebox.showinfo("Sin opciones", "Tu biblioteca no tiene nada que sirva para este movimiento.")
            return
        window = tk.Toplevel(root)
        window.title(f"{row['character']} · {row['action']}")
        window.transient(root)
        listbox = tk.Listbox(window, width=110, height=min(12, len(options_list)))
        for points, clip, reasons in options_list:
            listbox.insert("end", f"{points:>4}  {label_of(clip)}   — {', '.join(reasons[:3])}")
        listbox.pack(fill="both", expand=True, padx=8, pady=8)
        listbox.selection_set(0)

        def accept() -> None:
            selection = listbox.curselection()
            if selection:
                row["choice"] = options_list[selection[0]]
                row["apply"] = True
                draw(iid)
            window.destroy()

        ttk.Button(window, text="Usar esta", command=accept).pack(pady=(0, 8))
        listbox.bind("<Double-1>", lambda _e: accept())

    def apply() -> None:
        game = project()
        if game is None:
            return
        chosen = [row for row in state["rows"].values() if row["apply"] and row["choice"]]
        if not chosen:
            messagebox.showinfo("Nada que aplicar", "Marca alguna fila en la columna «Usar».")
            return
        if not messagebox.askyesno("Aplicar", f"¿Copiar {len(chosen)} animaciones al juego?"):
            return
        done = 0
        for row in chosen:
            try:
                install_clip(row["choice"][1], game, row["character"], row["action"], row["gun"])
                done += 1
            except (OSError, KeyError, zipfile.BadZipFile) as error:
                messagebox.showerror("Error", f"{row['action']}: {error}")
        status.configure(text=f"✔ {done} animaciones copiadas. Vuelve a Godot para que las importe.")
        analyze()

    analyze_button.configure(command=analyze)
    apply_button.configure(command=apply)
    table.bind("<Button-1>", toggle, add="+")
    table.bind("<Double-1>", choose_other)
    root.protocol("WM_DELETE_WINDOW", lambda: (remember(), root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main()
