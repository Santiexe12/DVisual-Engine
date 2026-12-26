"""Interfaz para reducir modelos por carpeta con Blender."""
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Thread
from tkinter import BooleanVar, StringVar, Tk, filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
import json
import os
import shutil
import subprocess

SUPPORTED = {".fbx", ".glb", ".gltf", ".obj"}
PREFIX = "ZOMBO_MODELOS "
WORKER = Path(__file__).with_name("procesar_en_blender.py")


def find_blender():
    binary = shutil.which("blender")
    if binary:
        return binary
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        path = os.environ.get(variable)
        if not path:
            continue
        parent = Path(path) / "Blender Foundation"
        for candidate in sorted(parent.glob("Blender */blender.exe"), reverse=True):
            if candidate.is_file():
                return str(candidate)
    return ""


def collect(source, output, extension):
    claimed = set()
    files = []
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED:
            continue
        if path.resolve().is_relative_to(output):
            continue
        dest = (output / path.relative_to(source)).with_suffix(extension)
        if not dest.resolve().is_relative_to(output):raise ValueError("La salida redirige fuera de la carpeta elegida.")
        if dest.as_posix().casefold() in claimed:
            dest = dest.with_stem(dest.stem + "_" + path.suffix.lower()[1:])
            serial = 2
            while dest.as_posix().casefold() in claimed:
                dest = dest.with_name(f"{path.stem}_{path.suffix.lower()[1:]}_{serial}{extension}")
                serial += 1
        claimed.add(dest.as_posix().casefold())
        files.append((str(path), str(dest)))
    return files


def run_blender(binary, job, events):
    try:
        with TemporaryDirectory(prefix="zombodiac_lote_") as scratch:
            config = Path(scratch) / "config.json"
            config.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
            command = [binary, "--background", "--factory-startup", "--disable-autoexec",
                       "--python-exit-code", "1", "--python", str(WORKER), "--", str(config)]
            with subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process:
                last_lines = []
                finished = False
                for line in process.stdout:
                    if line.startswith(PREFIX):
                        result = json.loads(line[len(PREFIX):])
                        if result["state"] == "done":
                            finished = True
                        else:
                            events.put(result)
                    elif line.strip():
                        last_lines.append(line.strip())
                        del last_lines[:-8]
                if process.wait() != 0 or not finished:
                    events.put({"state": "fatal", "detail": "\n".join(last_lines)})
    except (OSError, ValueError) as error:
        events.put({"state": "fatal", "detail": str(error)})
    finally:
        events.put({"state": "done"})


def size(n):
    return f"{n / 1024**2:.2f} MB" if n >= 1024**2 else f"{n / 1024:.0f} KB"


class App:
    def __init__(self, window, embedded=False):
        self.window = window
        if not embedded:
            window.title("D’Visual · Optimization Studio · Lotes")
            window.minsize(650, 480)
        self.source = StringVar()
        self.output = StringVar()
        self.blender = StringVar(value=find_blender())
        self.format = StringVar(value="FBX")
        self.texture = StringVar(value="512")
        self.reduce = BooleanVar(value=True)
        self.triangles = StringVar(value="6000")
        self.status = StringVar(value="Selecciona la carpeta de tus modelos.")
        self.events = Queue()

        panel = ttk.Frame(window, padding=16)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(1, weight=1)
        panel.rowconfigure(7, weight=1)
        self.path_row(panel, 0, "Blender", self.blender, self.choose_blender)
        self.path_row(panel, 1, "Modelos originales", self.source, self.choose_source)
        self.path_row(panel, 2, "Carpeta de salida", self.output,
                      lambda: self.choose_folder(self.output))

        settings = ttk.Frame(panel)
        settings.grid(row=3, column=0, columnspan=3, sticky="w", pady=(12, 4))
        ttk.Label(settings, text="Formato").pack(side="left")
        ttk.Combobox(settings, textvariable=self.format, values=("FBX", "GLB"),
                     state="readonly", width=6).pack(side="left", padx=(6, 18))
        ttk.Label(settings, text="Tamaño máximo de textura").pack(side="left")
        ttk.Combobox(settings, textvariable=self.texture, values=("256", "512", "1024", "2048"),
                     state="readonly", width=6).pack(side="left", padx=(6, 18))
        ttk.Checkbutton(panel, text="Reducir mallas rígidas hacia este objetivo de triángulos",
                        variable=self.reduce).grid(row=4, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Entry(panel, textvariable=self.triangles, width=9).grid(row=4, column=2, sticky="w")
        self.button = ttk.Button(panel, text="Optimizar carpeta", command=self.start)
        self.button.grid(row=5, column=0, columnspan=3, sticky="w", pady=(9, 4))
        ttk.Label(panel, textvariable=self.status).grid(row=6, column=0, columnspan=3, sticky="w")
        self.log = ScrolledText(panel, wrap="word", height=12, state="disabled")
        self.log.grid(row=7, column=0, columnspan=3, sticky="nsew", pady=(8, 0))
        self.running = False
        if not embedded:
            window.protocol("WM_DELETE_WINDOW", self.close)

    def path_row(self, parent, row, label, variable, browse):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=4)
        ttk.Button(parent, text="Elegir…", command=browse).grid(row=row, column=2, padx=(8, 0))

    def choose_blender(self):
        chosen = filedialog.askopenfilename(title="Selecciona blender.exe o el ejecutable de Blender")
        if chosen:
            self.blender.set(chosen)

    def choose_folder(self, variable):
        chosen = filedialog.askdirectory()
        if chosen:
            variable.set(chosen)
        return chosen

    def choose_source(self):
        chosen = self.choose_folder(self.source)
        if chosen and not self.output.get():
            source = Path(chosen)
            self.output.set(str(source.parent / (source.name + "_optimizados")))

    def start(self):
        try:
            binary = Path(self.blender.get().strip())
            if not binary.is_file():
                raise ValueError("Selecciona el ejecutable de Blender 4.3 o posterior.")
            if not self.source.get().strip() or not self.output.get().strip():
                raise ValueError("Selecciona las carpetas de entrada y salida.")
            source = Path(self.source.get().strip()).resolve()
            output = Path(self.output.get().strip()).resolve()
            if not source.is_dir() or source.is_relative_to(output):
                raise ValueError("Usa una carpeta de salida distinta que no contenga la de entrada.")
            target = 0
            if self.reduce.get():
                raw = self.triangles.get().strip()
                if not raw.isdecimal() or int(raw) < 128:
                    raise ValueError("El objetivo de triángulos debe ser un número mayor o igual a 128.")
                target = int(raw)
            files = collect(source, output, "." + self.format.get().lower())
            if not files:
                raise ValueError("La carpeta no tiene modelos FBX, GLB, glTF u OBJ.")
            job = {"files": files, "max_side": int(self.texture.get()), "triangles": target}
        except (ValueError, OSError) as error:
            messagebox.showerror("Revisa las opciones", str(error))
            return

        self.total = len(files)
        self.counts = {"ok": 0, "skipped": 0, "error": 0}
        self.status.set(f"Procesando 0 de {self.total}…")
        self.button.state(["disabled"])
        self.running = True
        self.append(f"Salida: {output}")
        Thread(target=run_blender, args=(str(binary.resolve()), job, self.events), daemon=True).start()
        self.window.after(100, self.poll)

    def append(self, message):
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def poll(self):
        try:
            while True:
                event = self.events.get_nowait()
                state = event["state"]
                if state == "done":
                    self.running = False
                    self.button.state(["!disabled"])
                    self.status.set(
                        f'{self.counts["ok"]} guardados · {self.counts["skipped"]} omitidos · '
                        f'{self.counts["error"]} errores'
                    )
                    return
                if state in self.counts:
                    self.counts[state] += 1
                if state == "ok":
                    self.append(
                        f'{event["file"]}  |  {size(event["before_bytes"])} → {size(event["after_bytes"])}'
                        f'  |  {event["before_triangles"]:,} → {event["after_triangles"]:,} triángulos'
                        f'  |  {event["textures"]} texturas reducidas'
                    )
                    if event["protected"]:
                        self.append(f'  Mallas conservadas por deformación o modificadores: {event["protected"]}')
                    for warning in event["warnings"]:
                        self.append(f"  {warning}")
                else:
                    if state == "fatal":
                        self.counts["error"] += 1
                    self.append(f'{event.get("file", "Blender")}  |  {event["detail"]}')
                self.status.set(f"Procesando {min(self.total, sum(self.counts.values()))} de {self.total}…")
        except Empty:
            self.window.after(100, self.poll)

    def close(self):
        if self.running:
            messagebox.showinfo("Lote en curso", "Espera a que Blender termine de guardar los modelos.")
        else:
            self.window.destroy()


if __name__ == "__main__":
    root = Tk()
    app = App(root)
    root.mainloop()
