"""Edición de posición y tamaño de los controles que crea Godot."""
import json
from hud_catalog import GROUPS, ROULETTE_PREFIX, ROULETTE_LAYERS
from pathlib import Path
from PIL import Image, ImageTk
import tkinter as tk
from tkinter import ttk

SCREENS = {
    "hud": ("HUD de partida", {
        "vida": ("VIDA", (24, 22, 370, 64)),
        "estadisticas": ("ENEMIGOS / ELIMINADOS", (1050, 92, 200, 66)),
        "altar": ("OBJETIVO", (380, 18, 520, 56)),
        "avisos": ("AVISOS", (490, 600, 300, 44)),
        "fps": ("FPS", (1030, 100, 240, 118)),
        "municion": ("MUNICIÓN", (1036, 616, 210, 74)),
    }),
    "inicio": ("Inicio", {
        "fondo": ("Fondo", (0, 0, 1280, 720)),
        "titulo": ("Título", (250, 76, 780, 166)),
        "subtitulo": ("Subtítulo", (330, 255, 620, 46)),
        "separador": ("Separador", (430, 310, 420, 18)),
        "empezar": ("EMPEZAR JUEGO", (400, 379, 480, 86)),
        "opciones": ("OPCIONES", (450, 495, 380, 62)),
        "salir": ("SALIR", (450, 587, 380, 62)),
        "mundo_test": ("MUNDO TEST", (28, 648, 200, 48)),
        "panel_opciones": ("Panel de opciones (al abrirlo)", (240, 110, 800, 500)),
    }),
    "menu2": ("Menú 2 · Elige un modo", {
        "fondo": ("Fondo", (0, 0, 1280, 720)),
        "titulo": ("ELIGE UN MODO", (280, 12, 720, 48)),
        "separador": ("Separador", (530, 65, 220, 12)),
        "historia": ("HISTORIA", (141, 101, 310, 430)),
        "coop": ("CO-OP", (485, 101, 310, 430)),
        "zombies": ("ZOMBIES", (829, 101, 310, 430)),
        "ruleta": ("RULETA", (330, 554, 300, 44)),
        "legado": ("LEGADO Y RETOS", (650, 554, 300, 44)),
        "reto_diario": ("RETO DIARIO", (330, 604, 620, 44)),
        "volver": ("VOLVER", (540, 663, 200, 44)),
        "continuar": ("CONTINUAR (si hay partida)", (520, 650, 240, 44)),
        "prueba_mundo2": ("PRUEBA · MUNDO 2 (desarrollo)", (330, 610, 620, 44)),
    }),
}
SCALE = .5
TINT = {"historia": "#896038", "coop": "#387363", "zombies": "#824154"}
CONDITIONAL = {"panel_opciones", "continuar", "prueba_mundo2"}


class LayoutView:
    def __init__(self, root, data, mark_dirty, save, hud_zone, zone_names, initial, project=None):
        self.screens = dict(SCREENS)
        for group, (title, rows) in GROUPS.items():
            self.screens[group] = (title, {key: (name, box) for key,name,box in rows})
        if project:
            try:
                items = json.loads((project / ".godot/zombodiac-hud.json").read_text(encoding="utf-8"))
            except (ValueError, OSError):
                items = {}
            for key, (caption, rect) in items.items():
                if not key.startswith("node:"):
                    continue
                owner = key[5:].split("/")[0]
                group = "extra:" + owner
                objects = self.screens.setdefault(group, ("En juego · " + owner, {}))[1]
                objects[key] = (caption + " · " + key.split("/")[-1], rect)
        self.project = project
        self.preview_art = {}
        self.data, self.mark_dirty, self.save = data, mark_dirty, save
        self.hud_zone = hud_zone
        self.zone_names = zone_names
        self.screen = initial if initial in self.screens else "hud"
        self.selection = None
        self.drag = None
        self.window = tk.Toplevel(root)
        self.window.title("ZOMBODIAC · Distribución")
        self.window.resizable(False, False)

        bar = ttk.Frame(self.window, padding=(10, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Pantalla").pack(side="left")
        self.screen_box = ttk.Combobox(bar, state="readonly", width=24,
                                       values=[value[0] for value in self.screens.values()])
        self.screen_box.pack(side="left", padx=6)
        self.screen_box.current(list(self.screens).index(self.screen))
        self.screen_box.bind("<<ComboboxSelected>>", self.change_screen)
        self.context = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Ver HUD de referencia", variable=self.context, command=self.draw).pack(side="left")
        self.zone_label = ttk.Label(bar)
        self.zone_label.pack(side="left", padx=7)
        ttk.Button(bar, text="Guardar en el juego", command=self.commit).pack(side="right")

        preview = ttk.Frame(self.window, padding=(10, 0, 10, 10))
        preview.pack(fill="both")
        self.canvas = tk.Canvas(preview, width=640, height=360, bg="#1b121c", highlightthickness=0)
        self.canvas.pack(side="left")
        for key, dx, dy in (("Left",-1,0),("Right",1,0),("Up",0,-1),("Down",0,1)):
            self.canvas.bind("<"+key+">", lambda e,x=dx,y=dy: self.nudge(x,y,10 if e.state & 1 else 1))
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)

        fields = ttk.Frame(preview, padding=(12, 0, 0, 0))
        fields.pack(side="left", anchor="n")
        ttk.Label(fields, text="Elemento").pack(anchor="w")
        self.item_box = ttk.Combobox(fields, state="readonly", width=33)
        self.item_box.pack(fill="x", pady=(3, 10))
        self.item_box.bind("<<ComboboxSelected>>", self.change_item)
        self.coords = [tk.StringVar() for _ in range(4)]
        grid = ttk.Frame(fields)
        grid.pack(fill="x")
        for i, name in enumerate(("X", "Y", "Ancho", "Alto")):
            ttk.Label(grid, text=name).grid(row=i, column=0, sticky="w", pady=2)
            entry = ttk.Entry(grid, width=9, textvariable=self.coords[i])
            entry.grid(row=i, column=1, padx=10, pady=2)
            entry.bind("<Return>", lambda _event: self.apply_fields())
        ttk.Button(fields, text="Aplicar medidas", command=self.apply_fields).pack(anchor="w", pady=5)
        arrows = ttk.Frame(fields)
        arrows.pack(fill="x", pady=4)
        ttk.Label(arrows, text="Mover 1 px").pack(side="left")
        for arrow, dx, dy in (("←",-1,0),("→",1,0),("↑",0,-1),("↓",0,1)):
            ttk.Button(arrows, text=arrow, width=3,
                       command=lambda x=dx,y=dy: self.nudge(x,y,1)).pack(side="left")
        layers = ttk.Frame(fields)
        layers.pack(fill="x")
        ttk.Button(layers, text="Al fondo", command=lambda: self.reorder(False)).pack(side="left")
        ttk.Button(layers, text="Al frente", command=lambda: self.reorder(True)).pack(side="left", padx=4)
        ttk.Button(fields, text="Restablecer elemento", command=self.restore).pack(anchor="w", pady=(8, 0))
        self.readout = ttk.Label(fields, wraplength=255)
        self.readout.pack(anchor="w", pady=8)
        ttk.Label(self.window, padding=(10,0), text="Arrastra el centro para mover. Tirador derecho = ancho · inferior = alto · esquina = ambos.").pack(anchor="w")
        self.status = ttk.Label(self.window, padding=(10, 0, 10, 10), wraplength=830,
                                text="Las medidas usan una pantalla de 1280 × 720. X crece hacia la derecha e Y hacia abajo.")
        self.status.pack(fill="x")
        self.window.bind("<Control-s>", lambda _event: self.commit())
        self.change_screen()

    def is_hud(self):
        return self.screen not in ("inicio", "menu2")

    def section(self):
        return self.hud_zone if self.is_hud() else self.screen

    def defaults(self):
        return self.screens[self.screen][1]

    def args(self, key):
        attrs = {}
        if self.is_hud() and self.hud_zone != "todos":
            attrs.update(self.data.get("todos", {}).get("distribucion", {}).get(key, {}))
        attrs.update(self.data.get(self.section(), {}).get("distribucion", {}).get(key, {}))
        return attrs

    def hud_sections(self):
        return ("todos", self.hud_zone) if self.hud_zone != "todos" else ("todos",)

    def roulette_asset(self, key):
        slot = key.removeprefix(ROULETTE_PREFIX)
        target = "roulette_" + slot
        for section in reversed(self.hud_sections()):
            for item in reversed(self.data.get(section, {}).get("adornos", [])):
                if item.get("destino") == target:
                    return item
        return {}

    def roulette_rect(self, key, rect):
        if key.endswith(".backdrop"):
            return rect
        config = self.data.get("todos", {}).get("efecto_ruleta", {})
        zoom = min(2, max(1, float(config.get("zoom", 1.45))))
        wheel = self.args("ruleta._wheel").get("rect", (554, 73, 172, 188))
        pivot = (wheel[0] + wheel[2]/2, wheel[1] + wheel[3]*102/188)
        slot = key.removeprefix(ROULETTE_PREFIX)
        old = {"wheel": "ruleta._wheel", "title": "ruleta._title", "text": "ruleta._text"}.get(slot)
        if old:
            rect = self.args(old).get("rect", rect)
        else:
            factor = float(self.roulette_asset(key).get("escala", 1))
            x, y, w, h = rect
            rect = (x + (1-factor)*w/2, y + (1-factor)*h/2, w*factor, h*factor)
        x, y, w, h = rect
        box = (
            pivot[0] + (x-640 if not old else x-pivot[0])*zoom,
            pivot[1] + (y-175 if not old else y-pivot[1])*zoom, w*zoom, h*zoom,
        )
        if not old:
            focus = self.args(ROULETTE_PREFIX + "wheel").get("rect")
            if focus:
                base = self.roulette_rect(ROULETTE_PREFIX + "wheel", (554, 73, 172, 188))
                sx, sy = focus[2]/base[2], focus[3]/base[3]
                bx, by, bw, bh = box
                box = (focus[0] + (bx-base[0])*sx, focus[1] + (by-base[1])*sy, bw*sx, bh*sy)
        return tuple(round(v) for v in box)

    def rect(self, key):
        saved = self.args(key).get("rect")
        if isinstance(saved, (list, tuple)) and len(saved) == 4:
            return tuple(saved)
        if key.startswith(ROULETTE_PREFIX):
            return self.roulette_rect(key, self.defaults()[key][1])
        x, y, w, h = self.defaults()[key][1]
        if self.is_hud():
            for section in self.hud_sections():
                offset = self.data.get(section, {}).get("elementos", {}).get(key, {}).get("mover", [0, 0])
                x, y = x + offset[0], y + offset[1]
        return (x, y, w, h)

    def layer(self, key):
        inherited = ROULETTE_LAYERS.get(key, 0)
        if self.is_hud():
            for section in self.hud_sections():
                inherited = self.data.get(section, {}).get("elementos", {}).get(key, {}).get("capa", inherited)
        return self.args(key).get("capa", inherited)

    def set_item(self, key, **values):
        local = self.data.setdefault(self.section(), {}).setdefault("distribucion", {})
        local.setdefault(key, {}).update(values)
        self.mark_dirty()

    def change_screen(self, _event=None):
        self.screen = list(self.screens)[self.screen_box.current()]
        self.zone_label.configure(text=self.zone_names[self.hud_zone] if self.is_hud() else "")
        keys = list(self.defaults())
        self.item_box["values"] = [self.defaults()[key][0] for key in keys]
        target = ROULETTE_PREFIX + "wheel" if self.screen == "roulette_focus" else "vida" if self.is_hud() else "titulo"
        self.select(target if target in keys else keys[0])

    def change_item(self, _event=None):
        self.select(list(self.defaults())[self.item_box.current()])

    def select(self, key):
        self.selection = key
        self.item_box.current(list(self.defaults()).index(key))
        self.draw()

    def paint_asset(self, key, x, y, width, height):
        if self.project is None:
            return False
        item = self.roulette_asset(key)
        path = item.get("imagen", "")
        if not path.startswith("res://"):
            return False
        size = (max(1, round(width)), max(1, round(height)))
        if size[0] > 2000 or size[1] > 2000:
            return False
        try:
            with Image.open(Path(self.project) / path.removeprefix("res://")) as atlas:
                anim = item.get("anim", {})
                w = atlas.width // max(1, int(anim.get("columnas", 1)))
                h = atlas.height // max(1, int(anim.get("filas", 1)))
                frame = atlas.crop((0, 0, w, h)).convert("RGBA")
                if not self.args(key).get("rect"):
                    frame.thumbnail(size, Image.Resampling.NEAREST)
                else:
                    frame = frame.resize(size, Image.Resampling.NEAREST)
                photo = ImageTk.PhotoImage(frame)
        except (OSError, ValueError):
            return False
        self.preview_art[key] = photo
        self.canvas.create_image(x+width/2, y+height/2, image=photo)
        return True

    def draw(self):
        c = self.canvas
        c.delete("all")
        self.preview_art.clear()
        for x in range(0, 640, 40):
            c.create_line(x, 0, x, 360, fill="#2b1d2a")
        for y in range(0, 360, 40):
            c.create_line(0, y, 640, y, fill="#2b1d2a")
        if self.context.get() and self.is_hud() and self.screen != "hud":
            for key, (label, default) in SCREENS["hud"][1].items():
                rect = self.args(key).get("rect", default)
                x,y,w,h = [v*SCALE for v in rect]
                c.create_rectangle(x,y,x+w,y+h,outline="#6d5662",dash=(3,4))
                c.create_text(x+3,y+1,text=label,anchor="nw",fill="#9b868e",font=("Segoe UI",7))
        ordered = sorted(self.defaults(), key=lambda key: (self.layer(key), key in CONDITIONAL))
        self.hit_boxes = []
        for key in ordered:
            if self.screen == "roulette_focus":
                opposite = "spin" if self.selection == ROULETTE_PREFIX + "result" else "result"
                if key == ROULETTE_PREFIX + opposite:
                    continue
            if key in CONDITIONAL and key != self.selection:
                continue
            x, y, w, h = [v*SCALE for v in self.rect(key)]
            self.hit_boxes.append((key,x,y,w,h))
            has_art = key.startswith(ROULETTE_PREFIX) and self.paint_asset(key,x,y,w,h)
            fill = "" if has_art or key in ("fondo", ROULETTE_PREFIX + "backdrop") else "#342535"
            c.create_rectangle(x, y, x+w, y+h, fill=fill, outline=TINT.get(key, "#836578"))
            if key in ("ruleta._wheel", ROULETTE_PREFIX + "wheel"):
                for i, color in enumerate(("#874857", "#658374", "#b98947", "#684c76") * 2):
                    c.create_arc(x,y+0.08*h,x+w,y+h,start=i*45,extent=45,fill=color,outline="#30232c")
                c.create_polygon(x+w*.44,y,x+w*.56,y,x+w*.5,y+h*.14,fill="#ffda86")
            if self.screen == "stats" and h < 13 or key == "survival._event_fill^":
                c.create_rectangle(x,y,x+w*.64,y+max(2,h),fill="#a36754",outline="")
            if not has_art and key not in ("fondo", ROULETTE_PREFIX + "backdrop") and h >= 14:
                c.create_text(x+w/2, y+h/2, text=self.defaults()[key][0],
                              fill="#f1dcc3", font=("Segoe UI", 9, "bold"))
        rect = self.rect(self.selection)
        x, y, w, h = [v*SCALE for v in rect]
        c.create_rectangle(x, y, x+w, y+h, outline="#f1b76d", width=2)
        cx,cy=x+w/2,y+h/2
        # Keep the move grip distinct even on a two-pixel-tall progress bar.
        def grip(value, far_edge):
            return min(far_edge-6, max(6, value))
        cx, cy = grip(cx,640), grip(cy,360)
        self.grips = [("move",cx,cy)]
        right = grip(x+w if w >= 32 else cx+16,640)
        bottom = grip(y+h if h >= 32 else cy+16,360)
        if abs(right-cx) < 12: right = cx-16 if cx>320 else cx+16
        if abs(bottom-cy) < 12: bottom = cy-16 if cy>180 else cy+16
        self.grips.extend([("width",right,cy), ("height",cx,bottom), ("both",right,bottom)])
        c.create_oval(cx-5,cy-5,cx+5,cy+5,fill="#fff1be",outline="#402b34")
        for axis, px, py in self.grips[1:]:
            c.create_rectangle(px-4, py-4, px+4, py+4, fill="#f1b76d", outline="#381923")
        self.readout.configure(text=f"{self.defaults()[self.selection][0]}\nDesde la izquierda {rect[0]} px · desde arriba {rect[1]} px\nTamaño {rect[2]} × {rect[3]} px · capa {self.layer(self.selection)}")
        for variable, value in zip(self.coords, rect):
            variable.set(str(value))

    def press(self, event):
        for axis, x, y in self.grips:
            if abs(event.x-x) <= 6 and abs(event.y-y) <= 6:
                return self.start(event, self.selection, axis)
        for key, x, y, w, h in reversed(self.hit_boxes):
            if x-2 <= event.x <= x+w+2 and y-2 <= event.y <= y+h+2:
                return self.start(event, key, "move")

    def start(self, event, key, axis):
        self.select(key)
        self.canvas.focus_set()
        self.drag = (axis, event.x, event.y, self.rect(key))
        return "break"

    def motion(self, event):
        if self.drag is None:
            return
        axis, start_x, start_y, rect = self.drag
        x, y, w, h = rect
        dx, dy = (event.x-start_x)/SCALE, (event.y-start_y)/SCALE
        if axis == "move":
            x, y = min(1270, max(10-w, x+dx)), min(710, max(10-h, y+dy))
        else:
            if axis in ("width", "both"):
                w = max(8, w+dx)
            if axis in ("height", "both"):
                h = max(8, h+dy)
        result = [round(value) for value in (x, y, w, h)]
        if tuple(result) != self.rect(self.selection):
            self.set_item(self.selection, rect=result)
            self.draw()
            labels = {"move":"Mover", "both":"Cambiar tamaño", "width":"Cambiar ancho", "height":"Cambiar alto"}
            change = [a-b for a,b in zip(result,rect)]
            self.status.configure(text=f"{labels[axis]} · desplazamiento X {change[0]:+} / Y {change[1]:+} px · ancho {change[2]:+} / alto {change[3]:+} px")

    def nudge(self, dx, dy, step):
        x,y,w,h = self.rect(self.selection)
        self.set_item(self.selection, rect=[x+step*dx,y+step*dy,w,h])
        self.draw()
        self.status.configure(text=f"Movimiento preciso · X {dx*step:+} px · Y {dy*step:+} px")
        return "break"

    def release(self, _event):
        self.drag = None

    def apply_fields(self):
        if [v.get() for v in self.coords] == [str(v) for v in self.rect(self.selection)]:
            return True
        try:
            values = [int(variable.get()) for variable in self.coords]
            if min(values[2:]) <= 0:
                raise ValueError
        except ValueError:
            self.status.configure(text="Usa números enteros y un ancho y alto mayores que cero.")
            return False
        self.set_item(self.selection, rect=values)
        self.draw()
        return True

    def commit(self):
        if self.apply_fields() and self.save():
            self.status.configure(text="Distribución guardada. Vuelve a abrir la pantalla o partida en Godot.")

    def reorder(self, front):
        layers = [self.layer(key) for key in self.defaults() if key != self.selection]
        if self.is_hud() and self.screen != "roulette_focus":
            layers.extend(int(item.get("capa", 0)) for section in self.hud_sections()
                          for item in self.data.get(section, {}).get("adornos", [])
                          if item.get("destino", "hud") == "hud")
        edge = max(layers, default=0) if front else min(layers, default=0)
        current = self.layer(self.selection)
        if (front and current > edge) or (not front and current < edge):
            return
        value = edge + (1 if front else -1)
        self.set_item(self.selection, capa=max(-4096, min(4096, value)))
        self.draw()

    def restore(self):
        current = self.data.get(self.section(), {}).get("distribucion", {})
        if self.selection in current:
            del current[self.selection]
            self.mark_dirty()
            self.draw()
