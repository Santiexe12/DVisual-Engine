"""Ventana de carteles y voces de ronda."""
from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from round_assets import (
    ART_TYPES, AUDIO_TYPES, POSTERS, VOICES, first_file, import_poster,
    import_voice, install_rounds, round_numbers, stem, surface_rounds,
)


class RoundEditor(tk.Toplevel):
    def __init__(self, master, project):
        super().__init__(master)
        self.project = project
        self.title("Zombodiac · Rondas")
        if master.state() != "withdrawn": self.transient(master)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.preview_job = None
        self.current = 1
        self.route = surface_rounds(project)
        self.number = tk.StringVar(value="1")
        row = ttk.Frame(self, padding=10)
        row.pack(fill="x")
        ttk.Label(row, text="Número global de ronda").pack(side="left")
        ttk.Button(row, text="−", width=3, command=lambda: self.step(-1)).pack(side="left", padx=(8, 2))
        entry = ttk.Entry(row, textvariable=self.number, width=8)
        entry.pack(side="left")
        entry.bind("<Return>", lambda _: self.refresh())
        ttk.Button(row, text="+", width=3, command=lambda: self.step(1)).pack(side="left", padx=2)
        ttk.Button(row, text="Ver ronda", command=self.refresh).pack(side="left", padx=6)
        self.catalog = ttk.Combobox(row, state="readonly", width=20)
        self.catalog.pack(side="right", padx=(15, 0))
        self.catalog.bind("<<ComboboxSelected>>", self.select_saved)
        self.canvas = tk.Canvas(self, width=610, height=190, bg="#211722", highlightthickness=0)
        self.canvas.pack(padx=10)
        self.details = ttk.Label(self, padding=(10, 6), justify="left")
        self.details.pack(fill="x")
        actions = ttk.Frame(self, padding=(10, 0, 10, 8))
        actions.pack(fill="x")
        ttk.Button(actions, text="Asignar GIF o imagen…", command=self.choose_poster).pack(side="left")
        ttk.Button(actions, text="Asignar voz…", command=self.choose_voice).pack(side="left", padx=8)
        ttk.Button(actions, text="Vincular archivos al juego", command=self.link).pack(side="right")
        self.status = ttk.Label(self, padding=(10, 0, 10, 10), wraplength=610)
        self.status.pack(fill="x")
        self.refresh()

    def close(self):
        self.cancel_preview()
        self.destroy()

    def cancel_preview(self):
        if self.preview_job:
            self.after_cancel(self.preview_job)
            self.preview_job = None

    def read_number(self):
        try:
            number = int(self.number.get())
            if number > 0:
                return number
        except ValueError:
            pass
        self.status.configure(text="Escribe un número de ronda a partir de 1.")
        return None

    def step(self, change):
        self.number.set(str(max(1, (self.read_number() or self.current) + change)))
        self.refresh()

    def select_saved(self, _event):
        self.number.set(self.catalog.get().split()[-1])
        self.refresh()

    def refresh(self):
        number = self.read_number()
        if number is None:
            return
        self.current = number
        name = stem(number)
        found = sorted(set(round_numbers(self.project)) | self.route.keys())
        self.catalog["values"] = [f"Ronda {n:02d}" for n in found]
        self.catalog.set("Rondas del proyecto" if number not in found else f"Ronda {number:02d}")
        poster = first_file(self.project / POSTERS, name, ART_TYPES)
        audio = first_file(self.project / VOICES, name, AUDIO_TYPES)
        fallback = first_file(self.project / VOICES, "round", AUDIO_TYPES)
        voice = audio.name if audio else f"{fallback.name} (voz genérica)" if fallback else "Sin grabación"
        location = self.route.get(number, "Ronda personalizada")
        self.details.configure(text=f"{location}\nCartel   {poster.name if poster else 'Texto del juego'}\nVoz       {voice}")
        self.status.configure(text="Usa el número acumulado de la partida. Las olas dentro de cada arena se cuentan por separado.")
        self.cancel_preview()
        self.canvas.delete("all")
        self.preview(poster, number)

    def preview(self, poster, number):
        self.frames = []
        if poster and poster.suffix == ".tres":
            try:
                source = poster.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError):
                source = ""
            paths = dict((ref, path) for path, ref in re.findall(
                r'path="res://([^"]+)"[^\n]*id="([^"]+)"', source))
            order = re.findall(r'frame_(\d+)/texture = ExtResource\("([^"]+)"\)', source)
            durations = dict(re.findall(r'frame_(\d+)/duration = ([0-9.]+)', source))
            self.frames = [(self.project / paths[ref], max(20, round(float(durations.get(index, ".1")) * 1000)))
                           for index, ref in order if ref in paths]
        elif poster and poster.suffix != ".svg":
            self.frames = [(poster, 0)]
        if self.frames:
            try:
                if self.draw_frame(0):
                    return
            except (OSError, ValueError):
                pass
        self.canvas.create_text(305, 95, text=f"RONDA {number:02d}",
                                fill="#eed0ab", font=("Segoe UI", 36, "bold"))

    def draw_frame(self, index):
        self.preview_job = None
        path, delay = self.frames[index]
        try:
            with Image.open(path) as source:
                frame = source.convert("RGBA")
                frame.thumbnail((590, 174), Image.Resampling.LANCZOS)
                self.photo = ImageTk.PhotoImage(frame, master=self)
        except (OSError, ValueError):
            return
        self.canvas.delete("all")
        self.canvas.create_image(305, 95, image=self.photo)
        if len(self.frames) > 1:
            self.preview_job = self.after(delay, self.draw_frame, (index + 1) % len(self.frames))
        return True

    def link(self):
        try:
            if not messagebox.askyesno("Vincular rondas","¿Actualizar survival.gd y waves.gd con respaldo?",parent=self):return
            report=install_rounds(self.project)
            messagebox.showinfo("Rondas",report,parent=self)
        except (OSError, ValueError) as error:
            messagebox.showerror("Rondas", str(error), parent=self)

    def choose_poster(self):
        self.choose("Cartel", "*.gif *.png *.webp *.jpg *.jpeg", import_poster)

    def choose_voice(self):
        self.choose("Grabación", "*.ogg *.wav *.mp3", import_voice)

    def choose(self, label, extensions, importer):
        number = self.read_number()
        if number is None:
            return
        path = filedialog.askopenfilename(parent=self, title=f"{label} de la ronda {number}",
                                          filetypes=[(label, extensions)])
        if not path:
            return
        try:
            importer(self.project, number, Path(path))
            self.refresh()
            self.status.configure(text=f"{label} asignado a la ronda {number}. Usa Vincular si el juego todavía no lee los carteles.")
        except (OSError, ValueError) as error:
            messagebox.showerror("Rondas", str(error), parent=self)
