#!/usr/bin/env python3
"""Editor visual del HUD de Zombodia para proyectos Godot."""

import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageSequence, ImageTk

REF_W, REF_H = 1280, 720          # resolución de referencia del editor
MIN_LAYER, MAX_LAYER = -4096, 4096
SCALE = 0.5                       # el lienzo es la mitad (640x360)
ADORNOS_REL = "hud/adornos"       # dentro del proyecto -> res://hud/adornos
CONFIG_OUT = "hud_personalizado.json"
LEGACY_EDITOR_CFG = Path(__import__("os").environ["EDIE_STATE"]).joinpath("hud_editor_cfg.json")
if os.name == "nt":
    EDITOR_CFG = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Zombodiac" / "HudEditor" / "settings.json"
else:
    EDITOR_CFG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "zombodiac" / "hud-editor.json"

ANCLAS = [
    ("Arriba a la izquierda", 0.0, 0.0), ("Arriba al centro", 0.5, 0.0), ("Arriba a la derecha", 1.0, 0.0),
    ("Al centro, a la izquierda", 0.0, 0.5), ("En el centro", 0.5, 0.5), ("Al centro, a la derecha", 1.0, 0.5),
    ("Abajo a la izquierda", 0.0, 1.0), ("Abajo al centro", 0.5, 1.0), ("Abajo a la derecha", 1.0, 1.0),
]


def nombre_ancla(ax: float, ay: float) -> str:
    for nombre, x, y in ANCLAS:
        if abs(x - ax) < 0.01 and abs(y - ay) < 0.01:
            return nombre
    return ANCLAS[0][0]


PARTES = ["todos", "surface", "torre", "catacombs", "arena", "fortaleza", "tester"]
PARTE_NOMBRE = {
    "todos": "Todas las partes", "surface": "Mundo 1 · Superficie", "torre": "Mundo 2 · La Torre",
    "catacombs": "Gulag · Catacumbas", "arena": "Arena", "fortaleza": "Fortaleza", "tester": "Mundo test",
}

# Cada muestra usa el espacio aproximado del control a resolución 1280 × 720.
DESTINOS = {
    "hud": ("HUD libre", None),
    "roulette_frame": ("Ruleta · marco animado", (543, 78, 194, 194)),
    "roulette_disk": ("Ruleta · disco sobre las casillas", (554, 89, 172, 172)),
    "roulette_pointer": ("Ruleta · flecha", (626, 71, 28, 28)),
    "roulette_hub": ("Ruleta · centro", (624, 159, 32, 32)),
    "roulette_left": ("Ruleta · adorno izquierdo", (455, 134, 82, 82)),
    "roulette_right": ("Ruleta · adorno derecho", (743, 134, 82, 82)),
    "roulette_spin": ("Ruleta · aviso mientras gira", (612, 249, 56, 56)),
    "roulette_result": ("Ruleta · insignia del resultado", (612, 249, 56, 56)),
    "roulette_backdrop": ("Ruleta · efecto sobre el fondo", (0, 0, 1280, 720)),
    "hotbar_slot": ("Inventario · ranuras normales", (468, 636, 64, 64)),
    "hotbar_selected": ("Inventario · ranura elegida", (608, 636, 64, 64)),
    "move_stick": ("Stick táctil · movimiento", (106, 546, 68, 68)),
    "aim_stick": ("Stick táctil · apuntar (vista aérea)", (916, 182, 68, 68)),
    "touch_fire": ("Botón táctil · disparar", (1030, 455, 160, 160)),
    "touch_jump": ("Botón táctil · saltar", (878, 563, 104, 104)),
    "touch_melee": ("Botón táctil · golpe", (1062, 322, 96, 96)),
    "touch_use": ("Botón táctil · usar", (886, 411, 88, 88)),
    "touch_pause": ("Botón táctil · pausa", (1194, 120, 60, 60)),
}


INICIO_DESTINOS = {
    "inicio/fondo": ("1. Fondo de pantalla", (0, 0, 1280, 720)),
    "inicio/titulo": ("2. Título o logo", (280, 68, 720, 200)),
    "inicio/vineta": ("3. Viñeta de los bordes", (0, 0, 1280, 720)),
    "inicio/separador": ("4. Separador", (430, 290, 420, 52)),
    "inicio/boton": ("5. Botón normal", (400, 356, 480, 86)),
    "inicio/boton_hover": ("6. Botón con el ratón encima", (400, 356, 480, 86)),
    "inicio/boton_pulsado": ("7. Botón pulsado", (400, 356, 480, 86)),
    "inicio/panel": ("8. Panel de opciones y ventanas", (350, 190, 580, 350)),
}
MENU2_DESTINOS = {
    "menu2/fondo": ("1. Fondo de Elige un modo", (0, 0, 1280, 720)),
    "menu2/titulo": ("2. Título Elige un modo", (280, 0, 720, 54)),
    "menu2/separador": ("3. Separador", (530, 47, 220, 54)),
    "menu2/historia": ("4. Captura · Modo Historia", (144, 113, 286, 310)),
    "menu2/coop": ("5. Captura · Co-op", (488, 113, 286, 310)),
    "menu2/zombies": ("6. Captura · Modo Zombies", (832, 113, 286, 310)),
    "menu2/historia_tarjeta": ("7. Historia · Marco normal", (132, 101, 310, 430)),
    "menu2/historia_tarjeta_hover": ("8. Historia · Marco resaltado", (132, 101, 310, 430)),
    "menu2/coop_tarjeta": ("9. Co-op · Marco normal", (476, 101, 310, 430)),
    "menu2/coop_tarjeta_hover": ("10. Co-op · Marco resaltado", (476, 101, 310, 430)),
    "menu2/zombies_tarjeta": ("11. Zombies · Marco normal", (820, 101, 310, 430)),
    "menu2/zombies_tarjeta_hover": ("12. Zombies · Marco resaltado", (820, 101, 310, 430)),
    "menu2/boton": ("13. Botón inferior normal", (342, 568, 300, 44)),
    "menu2/boton_hover": ("14. Botón inferior resaltado", (342, 568, 300, 44)),
    "menu2/boton_pulsado": ("15. Botón inferior pulsado", (342, 568, 300, 44)),
}
SECCION_DESTINOS = {"hud": DESTINOS, "inicio": INICIO_DESTINOS, "menu2": MENU2_DESTINOS}
TODOS_DESTINOS = DESTINOS | INICIO_DESTINOS | MENU2_DESTINOS
def escalable(target: str) -> bool:
    return target == "hud" or (target.startswith("roulette_") and target != "roulette_backdrop")


BOX_DESTINOS = {
    "inicio/boton", "inicio/boton_hover", "inicio/boton_pulsado", "inicio/panel",
    "menu2/boton", "menu2/boton_hover", "menu2/boton_pulsado",
    "menu2/historia_tarjeta", "menu2/historia_tarjeta_hover",
    "menu2/coop_tarjeta", "menu2/coop_tarjeta_hover",
    "menu2/zombies_tarjeta", "menu2/zombies_tarjeta_hover",
}


# Elementos que ya existen y se pueden mover: caja por defecto (en píxeles de 1280x720).
ELEMENTOS = {
    "vida": {"label": "VIDA", "rect": (24, 22, 280, 64)},
    "municion": {"label": "MUNICIÓN", "rect": (REF_W - 34 - 210, REF_H - 30 - 74, 210, 74)},
    "avisos": {"label": "AVISOS", "rect": (REF_W / 2 - 150, REF_H - 120, 300, 44)},
    "estadisticas": {"label": "CO-OP", "rect": (REF_W - 230, 92, 200, 66)},
    "altar": {"label": "ALTAR", "rect": (REF_W / 2 - 260, 18, 520, 56)},
    "fps": {"label": "FPS", "rect": (REF_W - 250, 100, 240, 118)},
}


# --- Importación de adornos ---------------------------------------------------
def guardar_png(imagen: Image.Image, destino: Path) -> None:
    with tempfile.NamedTemporaryFile(dir=destino.parent, suffix=".png", delete=False) as archivo:
        temporal = Path(archivo.name)
    try:
        imagen.save(temporal, format="PNG")
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)


def importar_imagen(origen: Path, project: Path, destino_ui: str = "") -> dict:
    section = destino_ui.partition("/")[0]
    menu = section in ("inicio", "menu2")
    directorio = f"assets/ui/{section}" if menu else ADORNOS_REL
    destino_dir = project / directorio
    destino_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(origen) as original:
        animado = original.format == "GIF" and original.is_animated
        if menu:
            base = f"{destino_ui.split('/')[-1]}_editor"
        else:
            base = origen.stem
        if animado:
            base += "_tira"
        destino = destino_dir / f"{base}.png"
        numero = 2
        while destino.exists():
            destino = destino_dir / f"{base}_{numero}.png"
            numero += 1

        if not animado:
            imagen = original.convert("RGBA")
            ancho, alto = imagen.size
            if destino_ui in BOX_DESTINOS and min(ancho, alto) < 49:
                raise ValueError("Usa una imagen de al menos 49 × 49 px para conservar las esquinas de 24 px.")
            guardar_png(imagen, destino)
            anim = None
        else:
            cuadros = original.n_frames
            columnas = math.ceil(math.sqrt(cuadros))
            if menu:
                # Una cuadrícula ajustada a la proporción conserva más resolución.
                columnas = min(cuadros, max(1, round(math.sqrt(cuadros * original.height / original.width))))
            filas = math.ceil(cuadros / columnas)
            factor = min(1, 4096 / (columnas * original.width),
                         4096 / (filas * original.height))
            ancho = max(1, int(original.width * factor))
            alto = max(1, int(original.height * factor))
            if destino_ui in BOX_DESTINOS and min(ancho, alto) < 49:
                raise ValueError("Para conservar las esquinas de 24 px, usa un GIF con cuadros de 49 × 49 px o más después de importar. Un GIF más corto puede conservar más resolución.")
            if columnas * ancho > 4096 or filas * alto > 4096:
                raise ValueError("El GIF tiene demasiados cuadros para una sola textura.")

            tira = Image.new("RGBA", (ancho * columnas, alto * filas))
            duracion = 0
            for indice, cuadro in enumerate(ImageSequence.Iterator(original)):
                duracion += max(10, cuadro.info.get("duration") or 100)
                imagen = cuadro.convert("RGBA")
                if imagen.size != (ancho, alto):
                    imagen = imagen.resize((ancho, alto), Image.Resampling.NEAREST)
                tira.paste(imagen, ((indice % columnas) * ancho, (indice // columnas) * alto))
            guardar_png(tira, destino)
            fps = max(1, min(60, round(1000 * cuadros / duracion)))
            anim = {"cuadros": cuadros, "columnas": columnas, "filas": filas, "fps": fps}

    escala = max(0.01, min(1.0, 320 / ancho, 240 / alto))
    adorno = {"imagen": f"res://{directorio}/{destino.name}",
              "anchor": [0.0, 0.0], "pos": [48, 120], "escala": round(escala, 3)}
    if anim:
        adorno["anim"] = anim
    return adorno


# --- modelo / archivo de salida ----------------------------------------------
def cargar_config(project: Path) -> dict:
    path = project / CONFIG_OUT
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or any(not isinstance(seccion, dict) for seccion in data.values()):
        raise ValueError("El archivo del HUD debe contener secciones JSON válidas.")
    for seccion in data.values():
        if not isinstance(seccion.get("elementos", {}), dict) or not isinstance(seccion.get("adornos", []), list):
            raise ValueError("Hay una sección del HUD con un formato inválido.")
        if any(not isinstance(adorno, dict) for adorno in seccion.get("adornos", [])):
            raise ValueError("Hay un adorno con un formato inválido.")
    return data


def guardar_config(project: Path, data: dict) -> None:
    salida = {}
    for parte, seccion in data.items():
        bloque = dict(seccion)
        if bloque.get("distribucion") == {}:
            bloque.pop("distribucion")
        elementos = {k: v for k, v in bloque.pop("elementos", {}).items() if v}
        adornos = [{k: v for k, v in adorno.items() if not k.startswith("_")}
                   for adorno in bloque.pop("adornos", [])]
        if elementos:
            bloque["elementos"] = elementos
        if adornos:
            bloque["adornos"] = adornos
        if bloque:
            salida[parte] = bloque

    from storage import snapshot
    snapshot(project/CONFIG_OUT)
    _guardar_json(project / CONFIG_OUT, salida)


def _guardar_json(destino: Path, data: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destino.parent,
                                     suffix=".tmp", delete=False) as archivo:
        temporal = Path(archivo.name)
    try:
        temporal.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)


def _load_editor_cfg() -> dict:
    for path in (EDITOR_CFG, LEGACY_EDITOR_CFG):
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(config, dict) and isinstance(config.get("project"), str):
            return config
    return {}


def _save_editor_cfg(data: dict) -> None:
    EDITOR_CFG.parent.mkdir(parents=True, exist_ok=True)
    _guardar_json(EDITOR_CFG, data)


# --- interfaz ----------------------------------------------------------------
def verificar_enlace(game):
    if not (game / 'scripts/hud_observer.gd').is_file():
        from tkinter import messagebox
        if not messagebox.askokcancel('HUD sin vincular','Puedes guardar el diseño. Para aplicarlo al juego, usa Vincular HUD en EDIE. ¿Continuar?'):
            raise ValueError('Operación cancelada.')


def main(default_project: str = "") -> None:
    import tkinter as tk
    from tkinter import colorchooser, filedialog, messagebox, ttk
    from hud_distribution import LayoutView

    cfg = _load_editor_cfg()
    project_path = default_project or cfg.get("project", "")

    root = tk.Tk()
    root.title("D’Visual · Interface Studio")
    root.geometry("1020x625")

    data: dict = {}            # parte -> {"elementos": {...}, "adornos": [...]}
    images: dict = {}          # id de canvas -> PhotoImage (para que no se borre)
    state = {"sel": None, "drag": None, "resize": None, "part": "todos", "dirty": False, "target": "hud", "section": "hud"}
    loaded_project = None
    distribution_view = None
    textures: dict[Path, Image.Image] = {}
    layout_boxes = {}
    choices = []
    animations: list = []
    animation_start = time.monotonic()
    animation_timer = None

    def project() -> Path | None:
        return loaded_project

    def parte() -> dict:
        section = state["part"] if state["section"] == "hud" else state["section"]
        return data.setdefault(section, {"elementos": {}, "adornos": []})

    def preparar_salida() -> bool:
        aplicar_prop()
        if not state["dirty"]:
            return True
        choice = messagebox.askyesnocancel(
            "Cambios sin guardar",
            "¿Guardar los cambios en el juego antes de continuar?")
        if choice is None:
            return False
        return guardar() if choice else True

    def recordar_vista() -> None:
        if project() is None:
            return
        try:
            _save_editor_cfg({"project": str(project()), "section": state["section"],
                              "part": state["part"], "target": state["target"]})
        except OSError:
            aviso = "No se pudo recordar el proyecto para la próxima vez."
            if aviso not in status.cget("text"):
                status.configure(text=f"{status.cget('text')} {aviso}")

    banner = tk.Frame(root, bg="#1b2330")
    banner.pack(fill="x")
    tk.Label(banner, text="Interface Studio · HUD y menús", bg="#1b2330", fg="#eaf3ff",
             font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=12, pady=(8, 0))
    tk.Label(banner, text="Elige HUD, Inicio o Menú 2, añade un GIF y guarda en el juego.",
             bg="#1b2330", fg="#b7c9df", font=("Segoe UI", 10)).pack(anchor="w", padx=12, pady=(1, 8))

    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")

    add_gif = ttk.Button(top, text="Añadir GIF…", command=lambda: anadir_adorno(solo_gif=True))
    add_gif.pack(side="left", padx=(8, 0))
    add_image = ttk.Button(top, text="Añadir imagen…", command=lambda: anadir_adorno())
    add_image.pack(side="left", padx=(6, 0))
    save_button = ttk.Button(top, text="Guardar en el juego", command=lambda: guardar())
    save_button.pack(side="left", padx=(10, 0))
    ttk.Label(top, text="Zona del juego").pack(side="left", padx=(10, 5))
    part_var = tk.StringVar(value=PARTE_NOMBRE["todos"])
    part_box = ttk.Combobox(top, textvariable=part_var, state="readonly", width=23,
                            values=[PARTE_NOMBRE[p] for p in PARTES])
    part_box.pack(side="left")

    round_view = None

    def open_rounds() -> None:
        nonlocal round_view
        if project() is None:
            return
        if round_view is not None and round_view.winfo_exists():
            round_view.lift()
            return
        from round_editor import RoundEditor
        round_view = RoundEditor(root, project())

    rounds_button = ttk.Button(top, text="Rondas…", command=open_rounds)
    rounds_button.pack(side="left", padx=(8, 0))

    def open_distribution(initial=None) -> None:
        nonlocal distribution_view
        if project() is None:
            return
        if distribution_view is not None and distribution_view.window.winfo_exists():
            if initial in distribution_view.screens:
                distribution_view.screen_box.current(list(distribution_view.screens).index(initial))
                distribution_view.change_screen()
            distribution_view.window.lift()
            return
        def mark_dirty():
            state["dirty"] = True
        distribution_view = LayoutView(root, data, mark_dirty, guardar, state["part"],
                                       PARTE_NOMBRE, initial or state["section"], project())

    def editar_efecto_ruleta():
        game = project()
        if game is None:
            return
        dialog = tk.Toplevel(root)
        dialog.title("Efecto de la ruleta")
        dialog.transient(root)
        dialog.grab_set()
        settings = data.get("todos", {}).get("efecto_ruleta", {})
        ranges = (
            ("zoom", "Zoom", 1.0, 2.0, 0.05, 1.45),
            ("blur", "Desenfoque", 0, 5, 0.25, 2.5),
            ("shade", "Oscurecimiento", 0, 0.9, 0.05, 0.38),
        )
        fields = {}
        for row, (key, label, minimum, maximum, step, default) in enumerate(ranges):
            field = tk.StringVar(value=str(settings.get(key, default)))
            fields[key] = field
            ttk.Label(dialog, text=label).grid(row=row, column=0, sticky="w", padx=12, pady=6)
            ttk.Spinbox(dialog, from_=minimum, to=maximum, increment=step,
                        textvariable=field, width=10).grid(row=row, column=1, padx=12, pady=6)

        def apply_settings():
            try:
                values = {key: float(fields[key].get().replace(",", ".")) for key in fields}
                for key, label, minimum, maximum, _, _ in ranges:
                    if not minimum <= values[key] <= maximum:
                        raise ValueError(f"{label} debe estar entre {minimum} y {maximum}.")
                from hud_install import install
                verificar_enlace(game)
            except (ValueError, OSError) as error:
                messagebox.showerror("Efecto de la ruleta", str(error), parent=dialog)
                return
            data.setdefault("todos", {})["efecto_ruleta"] = values
            state["dirty"] = True
            dialog.destroy()
            guardar()

        def reset_settings():
            for key, _, _, _, _, default in ranges:
                fields[key].set(str(default))

        ttk.Button(dialog, text="Restablecer valores", command=reset_settings).grid(row=3, column=0, padx=12, pady=10)
        ttk.Button(dialog, text="Guardar efecto", command=apply_settings).grid(row=3, column=1, padx=12, pady=10)

    distribution_button = ttk.Button(top, text="Distribución…", command=open_distribution)
    distribution_button.pack(side="left", padx=(8, 0))

    targets_bar = ttk.Frame(root, padding=(8, 0, 8, 5))
    targets_bar.pack(fill="x")
    section_var = tk.StringVar(value="hud")

    def cambiar_seccion() -> None:
        aplicar_prop()
        section = section_var.get()
        menu = section != "hud"
        choices = SECCION_DESTINOS[section]
        destino_box.configure(values=[item[0] for item in choices.values()])
        part_box.configure(state="disabled" if menu else "readonly")
        state.update(section=section, target=next(iter(choices)), sel=None, drag=None, resize=None)
        destino_box.current(0)
        actualizar_destino()

    for key, label in (("hud", "HUD"), ("inicio", "Inicio"), ("menu2", "Menú 2")):
        ttk.Radiobutton(targets_bar, text=label, variable=section_var,
                        value=key, command=cambiar_seccion).pack(side="left", padx=(0, 8))
    ttk.Label(targets_bar, text="Destino").pack(side="left")
    destino_var = tk.StringVar(value=DESTINOS["hud"][0])
    destino_box = ttk.Combobox(targets_bar, textvariable=destino_var, state="readonly",
                               width=34, values=[info[0] for info in DESTINOS.values()])
    destino_box.pack(side="left", padx=6)
    roulette_button = ttk.Button(targets_bar, text="Efecto de ruleta…", command=editar_efecto_ruleta)
    roulette_button.pack(side="left", padx=(0, 6))
    roulette_layout_button = ttk.Button(targets_bar, text="Distribuir ruleta…",
                                         command=lambda: open_distribution("roulette_focus"))
    roulette_layout_button.pack(side="left", padx=(0, 6))
    def editar_tipografia():
        if project() is None:
            return
        dialog = tk.Toplevel(root)
        dialog.title("Tipografía del juego")
        dialog.transient(root)
        dialog.grab_set()
        settings = data.get("todos", {}).get("tipografia", {})
        enabled = tk.BooleanVar(value=settings.get("activa", True))
        animated = tk.BooleanVar(value=settings.get("animada", True))
        ttk.Checkbutton(dialog, text="Tipografía Zombodiac", variable=enabled).pack(anchor="w", padx=16, pady=(14, 6))
        ttk.Checkbutton(dialog, text="Brillo suave en títulos y avisos grandes", variable=animated).pack(anchor="w", padx=16, pady=6)

        def apply_typography():
            data.setdefault("todos", {})["tipografia"] = {"activa": enabled.get(), "animada": animated.get()}
            state["dirty"] = True
            if guardar():
                dialog.destroy()
                status.configure(text="Tipografía guardada. Vuelve a abrir el proyecto en Godot para aplicarla.")

        ttk.Button(dialog, text="Guardar tipografía", command=apply_typography).pack(anchor="e", padx=16, pady=(6, 14))

    typography_button = ttk.Button(targets_bar, text="Tipografía…", command=editar_tipografia)
    typography_button.pack(side="left", padx=(0, 6))
    destino_hint = ttk.Label(targets_bar, text="Arrastra el GIF para colocarlo en la pantalla.")
    destino_hint.pack(side="left", padx=6)

    def cambiar_destino(_event=None):
        aplicar_prop()
        state["target"] = next(key for key, (label, _) in TODOS_DESTINOS.items()
                               if label == destino_var.get())
        state.update(sel=None, drag=None, resize=None)
        actualizar_destino()

    destino_box.bind("<<ComboboxSelected>>", cambiar_destino)

    project_label = ttk.Label(root, padding=(10, 0, 10, 5))
    project_label.pack(anchor="w")
    status = ttk.Label(root, padding=8, wraplength=950)
    status.pack(side="bottom", fill="x")

    def cambiar_parte(_event: object = None) -> None:
        for key, nombre in PARTE_NOMBRE.items():
            if nombre == part_var.get():
                state["part"] = key
                break
        state.update(sel=None, drag=None, resize=None)
        actualizar_destino()

    part_box.bind("<<ComboboxSelected>>", cambiar_parte)

    # ---- cuerpo: lienzo + panel derecho
    body = ttk.Frame(root, padding=(8, 0))
    body.pack(fill="both", expand=True)

    canvas_col = ttk.Frame(body)
    canvas_col.pack(side="left")
    canvas_caption = ttk.Label(canvas_col, text="Vista previa del HUD",
                               font=("Segoe UI", 10, "bold"))
    canvas_caption.pack(anchor="w", pady=(6, 2))
    canvas = tk.Canvas(canvas_col, width=REF_W * SCALE, height=REF_H * SCALE, bg="#201d1a",
                       highlightthickness=1, highlightbackground="#555")
    canvas.pack()
    canvas_help = ttk.Label(canvas_col, foreground="#656565", wraplength=REF_W * SCALE, justify="left",
                            text="Arrastra un adorno o un elemento del HUD para colocarlo.")
    canvas_help.pack(anchor="w", pady=(2, 0))

    panel = ttk.Frame(body, padding=10)
    panel.pack(side="left", fill="both", expand=True)

    ttk.Label(panel, text="Lo que tienes elegido", font=("Segoe UI", 11, "bold")).pack(anchor="w")
    sel_label = ttk.Label(panel, text="Haz clic en algo de la vista para elegirlo.",
                          foreground="#555", wraplength=280, justify="left")
    sel_label.pack(anchor="w", pady=(0, 8))

    layout_tools = ttk.Frame(panel)
    layout_tools.pack(fill="x", pady=(0, 6))
    ttk.Label(layout_tools, text="Elementos del HUD").pack(anchor="w")
    layer_select = ttk.Combobox(layout_tools, width=28, state="readonly")
    layer_select.pack(fill="x", pady=(2, 4))

    def seleccionar_capa(_event: object = None) -> None:
        idx = layer_select.current()
        if 0 <= idx < len(choices):
            apply_selection(choices[idx])

    layer_select.bind("<<ComboboxSelected>>", seleccionar_capa)
    back_button = ttk.Button(layout_tools, text="Al fondo", command=lambda: poner_capa(False))
    back_button.pack(side="left")
    front_button = ttk.Button(layout_tools, text="Al frente", command=lambda: poner_capa(True))
    front_button.pack(side="left", padx=(5, 0))

    # ¿a qué parte de la pantalla se pega? (solo adornos)
    anchor_frame = ttk.LabelFrame(panel, text="¿A qué parte de la pantalla se pega?", padding=6)
    anchor_frame.pack(fill="x", pady=4)
    anchor_var = tk.StringVar(value=ANCLAS[0][0])
    anchor_combo = ttk.Combobox(anchor_frame, textvariable=anchor_var, state="readonly",
                                values=[nombre for nombre, _x, _y in ANCLAS], width=24)
    anchor_combo.pack(fill="x")

    def _anchor_elegido(_e: object = None) -> None:
        for nombre, ax, ay in ANCLAS:
            if nombre == anchor_var.get():
                set_anchor(ax, ay)
                break

    anchor_combo.bind("<<ComboboxSelected>>", _anchor_elegido)

    escala_var = tk.DoubleVar(value=1.0)
    ttk.Label(panel, text="Tamaño del adorno:", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 0))
    ttk.Label(panel, text="1 = normal · 2 = doble · 0.5 = mitad", foreground="#777").pack(anchor="w")
    escala_spin = ttk.Spinbox(panel, from_=0.01, to=8.0, increment=0.1, textvariable=escala_var,
                              width=8, command=lambda: aplicar_prop())
    escala_spin.pack(anchor="w")

    fps_var = tk.IntVar(value=12)
    ttk.Label(panel, text="Velocidad de la animación (solo gifs):", font=("Segoe UI", 10, "bold")).pack(
        anchor="w", pady=(10, 0))
    fps_spin = ttk.Spinbox(panel, from_=1, to=60, textvariable=fps_var, width=8,
                           command=lambda: aplicar_prop())
    fps_spin.pack(anchor="w")

    def elegir_color() -> None:
        item = seleccion()
        if item is None:
            return
        actual = item.get("color", "#ffffffff")
        rgb, _hexv = colorchooser.askcolor(color=actual[:7] if actual else "#ffffff")
        if rgb is not None:
            item["color"] = f"#{int(rgb[0]):02x}{int(rgb[1]):02x}{int(rgb[2]):02x}ff"
            state["dirty"] = True
            redraw()

    color_button = ttk.Button(panel, text="Cambiar el color…", command=elegir_color)
    color_button.pack(anchor="w", pady=(10, 0))

    def quitar_color() -> None:
        item = seleccion()
        if item is not None and "color" in item:
            del item["color"]
            state["dirty"] = True
            redraw()

    reset_color = ttk.Button(panel, text="Dejar el color original", command=quitar_color)
    reset_color.pack(anchor="w", pady=2)

    def borrar_sel() -> None:
        sel = state["sel"]
        if sel is None:
            return
        if sel[0] == "adorno":
            adornos = parte().get("adornos", [])
            if 0 <= sel[1] < len(adornos):
                adornos.pop(sel[1])
        else:
            parte().get("elementos", {}).pop(sel[1], None)
        state.update(sel=None, drag=None, resize=None)
        state["dirty"] = True
        redraw()

    remove_button = ttk.Button(panel, text="Quitar seleccionado", command=borrar_sel)
    remove_button.pack(anchor="w", pady=(14, 0))

    ttk.Button(panel, text="Recargar desde disco",
               command=lambda: project() and preparar_salida() and recargar(project())).pack(
                   anchor="w", pady=(10, 0))

    # ---- helpers de selección / propiedades
    def seleccion() -> dict | None:
        sel = state["sel"]
        if sel is None:
            return None
        if sel[0] == "adorno":
            adornos = parte().get("adornos", [])
            return adornos[sel[1]] if 0 <= sel[1] < len(adornos) else None
        return parte().setdefault("elementos", {}).setdefault(sel[1], {})

    def set_anchor(ax: float, ay: float) -> None:
        item = seleccion()
        if item is not None and state["sel"][0] == "adorno":
            # mantener la posición en pantalla al cambiar de ancla
            old = item.get("anchor", [0.0, 0.0])
            abs_x = old[0] * REF_W + item.get("pos", [0, 0])[0]
            abs_y = old[1] * REF_H + item.get("pos", [0, 0])[1]
            item["anchor"] = [ax, ay]
            item["pos"] = [round(abs_x - ax * REF_W), round(abs_y - ay * REF_H)]
            state["dirty"] = True
            anchor_var.set(nombre_ancla(ax, ay))
            redraw()

    def aplicar_prop(_event: object = None) -> None:
        item = seleccion()
        if item is None or state["sel"][0] != "adorno":
            return
        try:
            escala = float(escala_var.get()) if escalable(state["target"]) else item.get("escala", 1.0)
            fps = int(fps_var.get()) if "anim" in item else 0
            if not math.isfinite(escala) or not 0.01 <= escala <= 8 or ("anim" in item and not 1 <= fps <= 60):
                raise ValueError
        except (ValueError, tk.TclError):
            status.configure(text="Usa un tamaño entre 0.01 y 8 y una velocidad entre 1 y 60 FPS.")
            sync_panel()
            return
        if escala != item.get("escala", 1.0) or ("anim" in item and fps != item["anim"].get("fps", 12)):
            item["escala"] = round(escala, 3)
            if "anim" in item:
                item["anim"]["fps"] = fps
            state["dirty"] = True
            redraw()

    for control in (escala_spin, fps_spin):
        control.bind("<Return>", aplicar_prop)
        control.bind("<FocusOut>", aplicar_prop)

    def datos_elemento(nombre: str) -> tuple[dict, dict]:
        base = data.get("todos", {}).get("elementos", {}).get(nombre, {})
        actual = parte().get("elementos", {}).get(nombre, {})
        return (base, actual) if state["part"] != "todos" else ({}, actual)

    def datos_adorno(item: tuple) -> dict:
        scope = data.get("todos", {}) if item[0] == "heredado" else parte()
        return scope["adornos"][item[1]]

    def capa(item: tuple) -> int:
        if item[0] == "elemento":
            base, actual = datos_elemento(item[1])
            return int(actual.get("capa", base.get("capa", 0)))
        return int(datos_adorno(item).get("capa", 0))

    def items_hud() -> list:
        orden = ("vida", "estadisticas", "altar", "avisos", "fps", "municion")
        items = [("elemento", nombre) for nombre in orden]
        if state["part"] != "todos":
            items += [("heredado", i) for i, decor in enumerate(data.get("todos", {}).get("adornos", []))
                      if decor.get("destino", "hud") == "hud"]
        items += [("adorno", i) for i, decor in enumerate(parte().get("adornos", []))
                  if decor.get("destino", "hud") == "hud"]
        return sorted(items, key=capa)

    def apply_selection(item: tuple) -> None:
        if item != state["sel"]:
            aplicar_prop()
        state.update(sel=item, drag=None, resize=None)
        redraw()

    def poner_capa(frente: bool) -> None:
        item = seleccion()
        if item is None or state["target"] != "hud":
            return
        sel = state["sel"]
        items = items_hud()
        if sel == (items[-1] if frente else items[0]):
            return
        extremos = [capa(otro) for otro in items if otro != sel]
        valor = max(extremos) + 1 if frente else min(extremos) - 1
        if MIN_LAYER <= valor <= MAX_LAYER:
            item["capa"] = valor
            state["dirty"] = True
            redraw()

    def sync_panel() -> None:
        item = seleccion()
        adorno_elegido = item is not None and state["sel"][0] == "adorno"
        libre = state["target"] == "hud"
        choices.clear()
        if libre and project() is not None:
            choices.extend(obj for obj in reversed(items_hud()) if obj[0] != "heredado")
        labels = []
        for obj in choices:
            if obj[0] == "elemento":
                label = ELEMENTOS[obj[1]]["label"]
            else:
                label = Path(str(datos_adorno(obj).get("imagen", ""))).stem
            labels.append(f"{len(labels)+1}. {label}")
        layer_select.configure(state="readonly" if choices else "disabled", values=labels)
        if state["sel"] in choices:
            layer_select.current(choices.index(state["sel"]))
        else:
            layer_select.set("")
        for button in (back_button, front_button):
            button.configure(state="normal" if item is not None and libre else "disabled")
        anchor_combo.configure(state="readonly" if adorno_elegido and libre else "disabled")
        escala_spin.configure(state="normal" if adorno_elegido and escalable(state["target"]) else "disabled")
        for boton in (color_button, reset_color):
            boton.configure(state="normal" if item is not None and libre else "disabled")
        remove_button.configure(state="normal" if item is not None else "disabled")
        fps_spin.configure(state="normal" if adorno_elegido and "anim" in item else "disabled")
        if item is None:
            sel_label.configure(text="Haz clic en un adorno o elemento del HUD." if libre
                                else "Añade un GIF para personalizar este control.")
            return
        if state["sel"][0] == "adorno":
            nombre = Path(str(item.get("imagen", ""))).name
            sel_label.configure(text=f"Adorno: {nombre}" + ("  (animado)" if "anim" in item else ""))
            escala_var.set(float(item.get("escala", 1.0)))
            anchor = item.get("anchor", [0.0, 0.0])
            anchor_var.set(nombre_ancla(anchor[0], anchor[1]))
            if "anim" in item:
                fps_var.set(int(item["anim"].get("fps", 12)))
        else:
            etq = ELEMENTOS.get(state["sel"][1], {}).get("label", state["sel"][1])
            sel_label.configure(text=f"Elemento del juego: {etq}")

    # ---- Vista previa y arrastre
    def textura(adorno: dict) -> Image.Image:
        ruta = str(adorno["imagen"]).removeprefix("res://")
        archivo = project() / ruta
        if archivo not in textures:
            with Image.open(archivo) as original:
                textures[archivo] = original.convert("RGBA")
        return textures[archivo]

    def mostrar_cuadro(tira, columnas, ancho, alto, color, indice, destino, recorte):
        x = (indice % columnas) * ancho
        y = (indice // columnas) * alto
        cuadro = tira.crop((x, y, x + ancho, y + alto))
        if color != "#ffffff":
            alfa = cuadro.getchannel("A")
            cuadro = ImageChops.multiply(cuadro.convert("RGB"), Image.new("RGB", cuadro.size, color))
            cuadro.putalpha(alfa)
        w, h = destino
        x1, y1, x2, y2 = recorte
        box = (x1 * ancho/w, y1 * alto/h, x2 * ancho/w, y2 * alto/h)
        return ImageTk.PhotoImage(cuadro.resize((x2-x1, y2-y1), Image.Resampling.NEAREST, box))

    def animar() -> None:
        nonlocal animation_timer
        segundos = time.monotonic() - animation_start
        for vista in animations:
            indice = int(segundos * vista["fps"]) % vista["cuadros"]
            if indice != vista["indice"]:
                foto = mostrar_cuadro(*vista["textura"], indice, vista["tam"], vista["recorte"])
                canvas.itemconfigure(vista["id"], image=foto)
                images[vista["id"]] = foto
                vista["indice"] = indice
        animation_timer = root.after(25, animar)

    def posicion(item: tuple) -> tuple:
        tipo, clave = item
        if tipo in ("adorno", "heredado"):
            adorno = datos_adorno(item)
            x, y = adorno.get("pos", [0, 0])
            ax, ay = adorno.get("anchor", [0, 0])
            return x + ax * REF_W, y + ay * REF_H
        x, y, _, _ = ELEMENTOS[clave]["rect"]
        base, actual = datos_elemento(clave)
        dx, dy = actual.get("mover", [0, 0])
        bx, by = base.get("mover", [0, 0])
        return x + bx + dx, y + by + dy

    def empezar_arrastre(event, item, tag):
        if project() is None:
            return
        if state["target"] != "hud":
            state["sel"] = item
            redraw()
            return
        if state["sel"] != item:
            aplicar_prop()
        state["sel"] = item
        x, y = posicion(item)
        state["resize"] = None
        state["drag"] = (item, tag, x, y, event.x, event.y)
        redraw()

    def empezar_tamano(event, item):
        x, y, w, h = layout_boxes[item]
        state["drag"] = None
        state["resize"] = (item, float(datos_adorno(item).get("escala", 1.0)),
                           w, h, event.x, event.y)
        return "break"

    def arrastrar(event):
        if state["resize"] is not None:
            item, escala, w, h, mouse_x, mouse_y = state["resize"]
            delta = ((event.x - mouse_x) * w + (event.y - mouse_y) * h) / (w*w + h*h)
            zoom = round(min(8, max(0.01, escala * (1 + delta))), 3)
            adorno = datos_adorno(item)
            if zoom != adorno.get("escala", 1.0):
                adorno["escala"] = zoom
                state["dirty"] = True
                redraw()
            return
        if state["drag"] is None:
            return
        item, tag, x, y, mouse_x, mouse_y = state["drag"]
        if (mouse_x, mouse_y) == (event.x, event.y) and posicion(item) == (x, y):
            return
        nuevo_x = x + (event.x - mouse_x) / SCALE
        nuevo_y = y + (event.y - mouse_y) / SCALE
        actual_x, actual_y = posicion(item)
        tipo, clave = item
        if tipo == "adorno":
            adorno = parte()["adornos"][clave]
            ax, ay = adorno.get("anchor", [0, 0])
            adorno["pos"] = [round(nuevo_x - ax * REF_W), round(nuevo_y - ay * REF_H)]
        else:
            rx, ry, _, _ = ELEMENTOS[clave]["rect"]
            base, _ = datos_elemento(clave)
            bx, by = base.get("mover", [0, 0])
            parte().setdefault("elementos", {}).setdefault(clave, {})["mover"] = [
                round(nuevo_x - rx - bx), round(nuevo_y - ry - by)]
        final_x, final_y = posicion(item)
        dx, dy = (final_x - actual_x) * SCALE, (final_y - actual_y) * SCALE
        if tipo == "adorno":
            redraw()
        else:
            canvas.move(tag, dx, dy)
            canvas.move("selection-overlay", dx, dy)
        state["dirty"] = True

    def terminar_arrastre(_event):
        if state["drag"] is not None or state["resize"] is not None:
            state.update(drag=None, resize=None)
            redraw()

    canvas.bind("<B1-Motion>", arrastrar)
    canvas.bind("<ButtonRelease-1>", terminar_arrastre)

    def redraw() -> None:
        canvas.delete("all")
        images.clear()
        animations.clear()
        layout_boxes.clear()
        if state["target"] == "hud":
            for item in items_hud():
                if item[0] == "elemento":
                    dibujar_elemento(item)
                else:
                    dibujar_adorno(item, datos_adorno(item))
            if state["sel"] in layout_boxes:
                dibujar_seleccion(state["sel"])
        else:
            for idx, adorno in enumerate(parte().get("adornos", [])):
                if adorno.get("destino", "hud") == state["target"]:
                    dibujar_adorno(("adorno", idx), adorno)
        target_bounds = TODOS_DESTINOS[state["target"]][1]
        if target_bounds is not None:
            x, y, w, h = (value * SCALE for value in target_bounds)
            canvas.create_rectangle(x, y, x + w, y + h, outline="#875b58", dash=(3, 3))
            if y >= 24:
                canvas.create_text(x + w / 2, y - 8, text=TODOS_DESTINOS[state["target"]][0],
                                   anchor="s", fill="#b7c9df", font=("Segoe UI", 9))
        sync_panel()

    def dibujar_elemento(item: tuple) -> None:
        nombre = item[1]
        info = ELEMENTOS[nombre]
        x, y = (valor * SCALE for valor in posicion(item))
        _, _, ancho, alto = info["rect"]
        w, h = ancho * SCALE, alto * SCALE
        tag = f"elemento-{nombre}"
        base, props = datos_elemento(nombre)
        color = props.get("color", base.get("color", "#cbb9a6"))[:7]
        canvas.create_rectangle(x, y, x + w, y + h, outline="#6b5e52",
                                fill="#2c2824", tags=(tag,))
        canvas.create_text(x + w/2, y + h/2, text=info["label"], fill=color,
                           font=("Segoe UI", 8), tags=(tag,))
        canvas.tag_bind(tag, "<Button-1>", lambda e: empezar_arrastre(e, item, tag))
        layout_boxes[item] = (x, y, w, h)

    def dibujar_seleccion(item: tuple) -> None:
        x, y, w, h = layout_boxes[item]
        canvas.create_rectangle(x, y, x+w, y+h, outline="#e99d60", width=2,
                                tags=("selection-overlay",))
        if item[0] == "adorno":
            handle = canvas.create_rectangle(x+w-5, y+h-5, x+w+5, y+h+5,
                                             fill="#ffd58d", outline="#381423",
                                             tags=("selection-overlay", "resize-handle"))
            canvas.tag_bind(handle, "<Button-1>", lambda e: empezar_tamano(e, item))
            canvas.tag_bind(handle, "<Enter>", lambda _e: canvas.configure(cursor="sizing"))
            canvas.tag_bind(handle, "<Leave>", lambda _e: canvas.configure(cursor=""))

    def dibujar_adorno(item: tuple, adorno: dict) -> None:
        bounds = TODOS_DESTINOS[state["target"]][1]
        ubicacion = bounds[:2] if bounds else posicion(item)
        x, y = (valor * SCALE for valor in ubicacion)
        tag = f"{item[0]}-{item[1]}"
        anim = adorno.get("anim", {})
        w, h = 48, 32
        try:
            tira = textura(adorno)
            columnas = max(1, int(anim.get("columnas", 1)))
            filas = max(1, int(anim.get("filas", 1)))
            ancho, alto = tira.width // columnas, tira.height // filas
            if ancho < 1 or alto < 1:
                raise ValueError("Dimensiones de animación inválidas")
            cuadros = max(1, min(columnas * filas, int(anim.get("cuadros", 1))))
            fps = max(1, int(anim.get("fps", 12)))
            escala = float(adorno.get("escala", 1.0))
            bounds = TODOS_DESTINOS[state["target"]][1]
            if bounds is not None:
                bx, by, bw, bh = bounds
                fit = min(bw / ancho, bh / alto)
                if state["target"] == "roulette_backdrop":
                    fit = max(bw / ancho, bh / alto)
                escala = fit * (escala if escalable(state["target"]) else 1.0)
                x = (bx + (bw - ancho * escala) / 2) * SCALE
                y = (by + (bh - alto * escala) / 2) * SCALE
            w = max(1, round(ancho * escala * SCALE))
            h = max(1, round(alto * escala * SCALE))
            imagen = (tira, columnas, ancho, alto, adorno.get("color", "#ffffff")[:7])
            indice = int((time.monotonic() - animation_start) * fps) % cuadros
            x1, y1 = max(0, math.floor(-x)), max(0, math.floor(-y))
            x2 = min(w, math.ceil(REF_W * SCALE - x))
            y2 = min(h, math.ceil(REF_H * SCALE - y))
            if x2 > x1 and y2 > y1:
                recorte = (x1, y1, x2, y2)
                foto = mostrar_cuadro(*imagen, indice, (w, h), recorte)
                id_img = canvas.create_image(x+x1, y+y1, image=foto, anchor="nw", tags=(tag,))
                images[id_img] = foto
                if cuadros > 1:
                    animations.append({"id": id_img, "textura": imagen, "tam": (w, h),
                                       "recorte": recorte, "cuadros": cuadros, "fps": fps, "indice": indice})
        except (KeyError, OSError, ValueError, tk.TclError):
            canvas.create_rectangle(x, y, x + w, y + h, fill="#401326", tags=(tag,))
            canvas.create_text(x+4, y+4, anchor="nw", text="Sin imagen", fill="#ffd7ce", tags=(tag,))
        activo = state["sel"] == item and bounds is not None
        outline = "#e99d60" if activo else ("#645366" if item[0] == "heredado" else "#566849")
        canvas.create_rectangle(x, y, x + w, y + h, outline=outline,
                                width=2 if activo else 1, tags=(tag,))
        if item[0] != "heredado":
            canvas.tag_bind(tag, "<Button-1>", lambda e: empezar_arrastre(e, item, tag))
            layout_boxes[item] = (x, y, w, h)

    # ---- Importar y guardar
    def anadir_adorno(solo_gif: bool = False) -> None:
        game = project()
        if game is None:
            return
        tipos = [("GIF animado", "*.gif")] if solo_gif else [
            ("Imagen", "*.png *.webp *.jpg *.jpeg")]
        picked = filedialog.askopenfilename(title="Elige el GIF o la imagen", filetypes=tipos)
        if not picked:
            return
        try:
            if state["target"].startswith("roulette_"):
                from hud_install import install
                verificar_enlace(game)
            adorno = importar_imagen(Path(picked), game, state["target"])
        except (OSError, ValueError) as error:
            messagebox.showerror("No se pudo añadir", str(error))
            return
        adornos = parte().setdefault("adornos", [])
        destino = state["target"]
        if destino != "hud":
            adorno["destino"] = destino
            adornos[:] = [a for a in adornos if a.get("destino") != destino]
        adornos.append(adorno)
        state["sel"] = ("adorno", len(adornos) - 1)
        state["dirty"] = True
        if destino == "hud":
            status.configure(text="Adorno añadido. Arrástralo y guarda.")
        else:
            status.configure(text=f"Asignado a {TODOS_DESTINOS[destino][0]}. Guarda para aplicarlo.")
        redraw()

    def recargar(game: Path) -> bool:
        nonlocal loaded_project
        try:
            if not (game / "project.godot").is_file():
                raise ValueError("Selecciona la carpeta que contiene project.godot.")
            nuevo = cargar_config(game)
        except (OSError, ValueError) as error:
            messagebox.showerror("No se pudo abrir el proyecto", str(error))
            return False

        if distribution_view is not None and distribution_view.window.winfo_exists():
            distribution_view.window.destroy()
        if round_view is not None and round_view.winfo_exists():
            round_view.close()
        data.clear()
        data.update(nuevo)
        textures.clear()
        loaded_project = game
        project_label.configure(text=f"Proyecto: {game}")
        state.update(sel=None, drag=None, resize=None, dirty=False)
        for control in (add_gif, add_image, save_button, distribution_button, roulette_button, typography_button, roulette_layout_button, rounds_button):
            control.configure(state="normal")
        recursos = sum(len(seccion.get("adornos", [])) for seccion in nuevo.values())
        if (game / CONFIG_OUT).is_file():
            status.configure(text=f"Diseño guardado cargado · {recursos} recursos entre HUD e inicio.")
        else:
            status.configure(text="Esta carpeta no contiene hud_personalizado.json. Si ya guardaste un diseño, abre el proyecto original.")
        actualizar_destino()
        return True

    def actualizar_destino():
        destino = state["target"]
        menu = state["section"] != "hud"
        vista = {"hud": "HUD", "inicio": "Inicio", "menu2": "Menú 2"}[state["section"]]
        canvas_caption.configure(text=f"Vista previa · {vista}")
        canvas_help.configure(text="Cambia de destino para ver otro recurso de esta pantalla." if menu
                              else "Arrastra para mover. Tira del cuadrado dorado para cambiar el tamaño del GIF." if destino == "hud"
                              else "Este recurso aparece junto al control elegido.")
        if menu:
            destino_hint.configure(text="El juego coloca este recurso automáticamente.")
        elif destino == "hud":
            destino_hint.configure(text="Mueve, cambia el tamaño y ajusta las capas en la vista previa.")
        else:
            destino_hint.configure(text="El GIF sigue al control.")
        if destino != "hud":
            adornos = parte().get("adornos", [])
            for i in range(len(adornos) - 1, -1, -1):
                if adornos[i].get("destino") == destino:
                    state["sel"] = ("adorno", i)
                    break
        redraw()

    def guardar(_event: object = None) -> bool:
        game = project()
        if game is None:
            return False
        aplicar_prop()
        try:
            if any(section.get("tipografia") or section.get("efecto_ruleta") or any(
                item.get("destino", "").startswith("roulette_") for item in section.get("adornos", [])
            ) for section in data.values()):
                from hud_install import install
                verificar_enlace(game)
            guardar_config(game, data)
        except (OSError, ValueError) as error:
            messagebox.showerror("No se pudo guardar", str(error))
            return False
        state["dirty"] = False
        hud = game / "scripts/hud.gd"
        try:
            hud_text = hud.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            hud_text = ""
        mensaje = f"Guardado: {CONFIG_OUT}. Vuelve a Godot y ejecuta el juego."
        if state["section"] != "hud":
            try:
                assets_text = (game / "scripts/assets.gd").read_text(encoding="utf-8-sig")
                key = "menu2/historia_tarjeta" if state["section"] == "menu2" else "INICIO_TARGETS"
                configurado = key in assets_text
            except (OSError, UnicodeError):
                configurado = False
            if not configurado:
                mensaje += " El menú requiere el lector de imágenes del juego."
        elif CONFIG_OUT not in hud_text:
            mensaje += " No se encontró la referencia al JSON en scripts/hud.gd."
        elif 'd.has("capa")' not in hud_text:
            mensaje += " El hud.gd del proyecto no declara soporte de capas."
        if any(s.get("distribucion") for s in data.values()) and not (game / "scripts/hud_observer.gd").is_file():
            mensaje += " Usa Vincular HUD en el Taller."
        if any(a.get("destino", "hud") != "hud" for seccion in data.values()
               for a in seccion.get("adornos", [])) and not (game / "scripts/hud_skin.gd").is_file():
            mensaje += " Los GIF de controles específicos requieren el hud_skin.gd del juego."
        status.configure(text=mensaje)
        recordar_vista()
        return True

    def cerrar() -> None:
        if not preparar_salida():
            return
        recordar_vista()
        if animation_timer is not None:
            root.after_cancel(animation_timer)
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", cerrar)
    root.bind("<Control-s>", guardar)
    project_label.configure(text="Abre el archivo project.godot de tu juego para empezar.")
    status.configure(text="Para el HUD principal, deja seleccionada la zona «Todas las partes».")
    for control in (add_gif, add_image, save_button, distribution_button, roulette_button, typography_button, roulette_layout_button, rounds_button):
        control.configure(state="disabled")
    if project_path:
        ruta = Path(project_path)
        if not (ruta / "project.godot").is_file():
            status.configure(text="No se encontró el último proyecto. Pulsa «Abrir proyecto…» y busca su project.godot.")
        elif recargar(ruta):
            if ruta == Path(cfg.get("project", "")):
                seccion = cfg.get("section")
                if isinstance(seccion, str) and seccion in SECCION_DESTINOS:
                    section_var.set(seccion)
                    cambiar_seccion()
                zona = cfg.get("part")
                if isinstance(zona, str) and zona in PARTE_NOMBRE:
                    part_var.set(PARTE_NOMBRE[zona])
                    cambiar_parte()
                destino = cfg.get("target")
                if isinstance(destino, str) and destino in SECCION_DESTINOS[state["section"]]:
                    destino_var.set(TODOS_DESTINOS[destino][0])
                    cambiar_destino()
            recordar_vista()
    redraw()
    animation_timer = root.after(25, animar)
    root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
