"""Creador de personajes (skins) para Zombodia: doble clic y listo.

1. Elige el modelo (.fbx, o .blend/.glb/.gltf/.obj/.dae si tienes Blender instalado).
2. El programa revisa solo si tiene rig, qué tipo es, sus piezas y sus texturas.
3. Pulsa «Crear personaje»: ajusta tamaño y proporciones al jugador, le pasa su esqueleto y
   animaciones, reduce las texturas y deja el traje en assets/modelos/ropa/ (aparece en la tienda, Skins).

Va dentro de la carpeta tools/ del proyecto. Necesita:  pip install pillow numpy"""
import glob
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import webbrowser
import zipfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
AJUSTES = os.path.join(os.environ["EDIE_STATE"], "crear_personaje.json")
FORMATOS_BLENDER = (".blend", ".glb", ".gltf", ".obj", ".dae")
CALIDADES = {"Ligera (256)": 256, "Media (512)": 512, "Alta (1024)": 1024}
COMPRIMIDOS = (".zip", ".rar", ".7z")
IMAGENES = (".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".webp")
# Fiel: el modelo conserva su anatomía y lleva su propio esqueleto, que copia al jugador (recomendado).
# Adaptar: método antiguo, deforma el modelo para encajarlo en el esqueleto del jugador.
PROPORCIONES = {"Fiel al modelo (recomendado)": ("fiel", None), "Adaptar al jugador (antiguo)": ("adaptar", None)}

SCRIPT_BLENDER = r'''
import bpy, os, sys
src, dst = sys.argv[sys.argv.index("--") + 1:][:2]
ext = os.path.splitext(src)[1].lower()
if ext != ".blend":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=src)
    elif ext == ".obj":
        (bpy.ops.wm.obj_import if hasattr(bpy.ops.wm, "obj_import") else bpy.ops.import_scene.obj)(filepath=src)
    elif ext == ".dae":
        bpy.ops.wm.collada_import(filepath=src)
    else:
        bpy.ops.import_scene.fbx(filepath=src)
bpy.ops.export_scene.fbx(filepath=dst, use_selection=False, object_types={"ARMATURE", "MESH"},
                         add_leaf_bones=False, bake_anim=False, path_mode="ABSOLUTE")
'''


def cargar_ajustes():
    try:
        with open(AJUSTES, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def guardar_ajustes(datos):
    try:
        with open(AJUSTES, "w", encoding="utf-8") as f:
            json.dump(datos, f, indent=1)
    except Exception:
        pass


def es_fbx_binario(ruta):
    try:
        with open(ruta, "rb") as f:
            return f.read(18) == b"Kaydara FBX Binary"
    except Exception:
        return False


def buscar_blender(guardado):
    if guardado and os.path.isfile(guardado):
        return guardado
    encontrado = shutil.which("blender")
    if encontrado:
        return encontrado
    patrones = [r"C:\Program Files\Blender Foundation\Blender*\blender.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\Programs\Blender Foundation\Blender*\blender.exe"),
                r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"]
    for patron in patrones:
        hallados = sorted(glob.glob(patron))
        if hallados:
            return hallados[-1]
    return None


def buscar_jugador(proyecto):
    preferido = os.path.join(proyecto, "assets", "modelos", "personajes", "jugador.fbx")
    if os.path.isfile(preferido):
        return preferido
    for raiz, _d, archivos in os.walk(os.path.join(proyecto, "assets")):
        for f in archivos:
            if f.lower() == "jugador.fbx":
                return os.path.join(raiz, f)
    return ""


def buscar_descompresor():
    """7-Zip, WinRAR o el tar de Windows (que en Windows 11 también abre .rar)."""
    candidatos = [shutil.which("7z"), shutil.which("7za"), r"C:\Program Files\7-Zip\7z.exe",
                  r"C:\Program Files (x86)\7-Zip\7z.exe", shutil.which("unrar"),
                  r"C:\Program Files\WinRAR\UnRAR.exe", r"C:\Program Files (x86)\WinRAR\UnRAR.exe"]
    for c in candidatos:
        if c and os.path.isfile(c):
            return c
    return shutil.which("tar")


def abrir_comprimido(ruta, avisar):
    """Saca solo las imágenes del comprimido (con todas sus subcarpetas) a una carpeta temporal.
    La segunda vez reutiliza lo ya sacado."""
    destino = os.path.join(tempfile.gettempdir(), "zombodia_tex",
                           re.sub(r"\W+", "_", os.path.basename(ruta)) + "_%d" % os.path.getsize(ruta))
    listo = os.path.join(destino, ".listo")
    if os.path.isfile(listo):
        return destino
    os.makedirs(destino, exist_ok=True)
    avisar("Sacando las texturas de %s (solo la primera vez, puede tardar)…\n" % os.path.basename(ruta))
    if ruta.lower().endswith(".zip"):
        with zipfile.ZipFile(ruta) as z:
            for info in z.infolist():
                if info.filename.lower().endswith(IMAGENES) and ".." not in info.filename:
                    z.extract(info, destino)
    else:
        programa = buscar_descompresor()
        if not programa:
            raise SystemExit("Para abrir .rar o .7z necesito 7-Zip (gratis: 7-zip.org) o WinRAR instalado.\n"
                             "También puedes descomprimirlo tú y elegir la carpeta.")
        nombre = os.path.basename(programa).lower()
        filtros = ["*" + e for e in IMAGENES]
        if nombre.startswith("7z"):
            orden = [programa, "x", "-y", "-o" + destino, ruta] + filtros + ["-r"]
        elif "unrar" in nombre:
            orden = [programa, "x", "-y", "-o+", ruta] + filtros + [destino + os.sep]
        else:
            orden = [programa, "-xf", ruta, "-C", destino]
        extra = {"creationflags": 0x08000000} if os.name == "nt" else {}
        r = subprocess.run(orden, capture_output=True, text=True, errors="replace", **extra)
        hay = any(f.lower().endswith(IMAGENES) for _r, _d, fs in os.walk(destino) for f in fs)
        if not hay:
            raise SystemExit("No pude sacar las imágenes de %s.\n\n%s" % (os.path.basename(ruta), (r.stdout + r.stderr)[-600:]))
    open(listo, "w").close()
    return destino


class App:
    def __init__(self, raiz, T):
        self.T = T
        self.raiz = raiz
        self.cola = queue.Queue()
        self.ajustes = cargar_ajustes()
        self.fbx = None          # FBX binario que se convierte (el original o el exportado por Blender)
        self.informe = None
        self.piezas = {}         # nombre -> BooleanVar
        self.etiquetas = {}      # nombre -> Label con la textura que le tocó
        self.manual = {}         # nombre -> imagen de color elegida a mano
        self.carpeta_lista = None   # (origen elegido, carpeta ya lista con las imágenes)
        raiz.title("Zombodia - Creador de personajes")
        raiz.geometry("760x680")

        proyecto = os.environ["EDIE_GAME"]
        if not os.path.isfile(os.path.join(proyecto, "project.godot")):
            proyecto = ""
        self.v_modelo = tk.StringVar()
        self.v_texturas = tk.StringVar()
        self.v_proyecto = tk.StringVar(value=proyecto)
        self.v_jugador = tk.StringVar(value=(buscar_jugador(proyecto) if proyecto else "") or (self.ajustes.get("jugador","") if self.ajustes.get("proyecto")==proyecto else ""))
        self.v_nombre = tk.StringVar()
        self.v_calidad = tk.StringVar(value=self.ajustes.get("calidad", "Media (512)"))
        self.v_prop = tk.StringVar(value="Fiel al modelo (recomendado)")

        marco = ttk.Frame(raiz, padding=8)
        marco.pack(fill="both", expand=True)
        filas = [("Modelo:", self.v_modelo, self.elegir_modelo),
                 ("Texturas:", self.v_texturas, self.elegir_texturas),
                 ("Proyecto Godot:", self.v_proyecto, self.elegir_proyecto),
                 ("jugador.fbx:", self.v_jugador, self.elegir_jugador)]
        for i, (texto, var, accion) in enumerate(filas):
            ttk.Label(marco, text=texto).grid(row=i, column=0, sticky="w", pady=2)
            ttk.Entry(marco, textvariable=var).grid(row=i, column=1, sticky="ew", padx=4)
            ttk.Button(marco, text="Elegir…", command=accion).grid(row=i, column=2)
        ttk.Button(marco, text="Comprimido…", command=self.elegir_comprimido).grid(row=1, column=3, padx=(4, 0))
        ttk.Label(marco, text="Nombre en la tienda:").grid(row=4, column=0, sticky="w", pady=2)
        ttk.Entry(marco, textvariable=self.v_nombre).grid(row=4, column=1, sticky="ew", padx=4)
        opciones = ttk.Frame(marco)
        opciones.grid(row=5, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Label(opciones, text="Texturas:").pack(side="left")
        ttk.Combobox(opciones, textvariable=self.v_calidad, values=list(CALIDADES), width=13,
                     state="readonly").pack(side="left", padx=4)
        ttk.Label(opciones, text="   Proporciones:").pack(side="left")
        ttk.Combobox(opciones, textvariable=self.v_prop, values=list(PROPORCIONES), width=28,
                     state="readonly").pack(side="left", padx=4)
        marco.columnconfigure(1, weight=1)

        ttk.Label(marco, text="Piezas (desmarca las que no quieras, por ejemplo armas):").grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(6, 0))
        caja = ttk.Frame(marco)
        caja.grid(row=7, column=0, columnspan=3, sticky="nsew")
        self.lienzo = tk.Canvas(caja, height=150, highlightthickness=0)
        barra = ttk.Scrollbar(caja, orient="vertical", command=self.lienzo.yview)
        self.lista = ttk.Frame(self.lienzo)
        self.lista.bind("<Configure>", lambda _e: self.lienzo.configure(scrollregion=self.lienzo.bbox("all")))
        self.lienzo.create_window((0, 0), window=self.lista, anchor="nw")
        self.lienzo.configure(yscrollcommand=barra.set)
        self.lienzo.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")

        botones = ttk.Frame(marco)
        botones.grid(row=8, column=0, columnspan=3, sticky="ew", pady=6)
        self.b_crear = ttk.Button(botones, text="Crear personaje", command=self.crear, state="disabled")
        self.b_crear.pack(side="left")
        self.b_mixamo = ttk.Button(botones, text="Abrir Mixamo (para modelos sin rig)",
                                   command=lambda: webbrowser.open("https://www.mixamo.com"))
        self.b_mixamo.pack(side="left", padx=6)

        self.texto = tk.Text(marco, height=14, wrap="word")
        self.texto.grid(row=9, column=0, columnspan=3, sticky="nsew")
        marco.rowconfigure(9, weight=1)
        marco.rowconfigure(7, weight=1)
        self.escribir("Elige el modelo de tu personaje para empezar.\n")
        self.raiz.after(100, self.revisar_cola)

    # ---------- utilidades
    def escribir(self, linea):
        self.texto.insert("end", linea)
        self.texto.see("end")

    def revisar_cola(self):
        try:
            while True:
                tipo, dato = self.cola.get_nowait()
                if tipo == "log":
                    self.escribir(dato)
                elif tipo == "informe":
                    self.mostrar_informe(dato)
                elif tipo == "texturas":
                    self.mostrar_texturas(dato)
                elif tipo == "fin":
                    self.b_crear.configure(state="normal")
                    messagebox.showinfo("Terminado", dato)
                elif tipo == "error":
                    self.b_crear.configure(state="normal" if self.informe and self.informe["sirve"] else "disabled")
                    messagebox.showerror("No se pudo", dato)
        except queue.Empty:
            pass
        self.raiz.after(100, self.revisar_cola)

    def en_hilo(self, trabajo):
        def correr():
            try:
                trabajo()
            except SystemExit as e:
                self.cola.put(("log", "\n" + str(e) + "\n"))
                self.cola.put(("error", str(e)))
            except Exception:
                detalle = traceback.format_exc()
                self.cola.put(("log", "\n" + detalle + "\n"))
                self.cola.put(("error", detalle[-1200:]))
        threading.Thread(target=correr, daemon=True).start()

    def elegir_carpeta(self, var, titulo):
        ruta = filedialog.askdirectory(title=titulo)
        if ruta:
            var.set(ruta)

    def elegir_comprimido(self):
        ruta = filedialog.askopenfilename(title="Texturas comprimidas",
                                          filetypes=[("Comprimidos", "*.zip *.rar *.7z"), ("Todos", "*.*")])
        if ruta:
            self.v_texturas.set(ruta)
            self.revisar_texturas()

    def elegir_texturas(self):
        ruta = filedialog.askdirectory(title="Carpeta de texturas")
        if ruta:
            self.v_texturas.set(ruta)
            self.revisar_texturas()

    def revisar_texturas(self):
        """Prepara las imágenes (saca las del comprimido) y muestra qué textura le tocó a cada pieza."""
        origen = self.v_texturas.get().strip()
        if not origen or not self.informe:
            return
        piezas = [(p[0], p[1], p[2]) for p in self.informe["piezas"]]
        self.escribir("\nBuscando la textura de cada pieza…\n")

        def trabajo():
            carpeta = origen
            if os.path.isfile(origen) and origen.lower().endswith(COMPRIMIDOS):
                carpeta = abrir_comprimido(origen, lambda t: self.cola.put(("log", t)))
            resultado = self.T.emparejar_texturas(piezas, carpeta)
            planas = {n: self.T._plana(t["albedo"]) for n, t in resultado.items() if t.get("albedo")}
            self.cola.put(("texturas", (origen, carpeta, resultado, planas)))
        self.en_hilo(trabajo)

    def mostrar_texturas(self, datos):
        origen, carpeta, resultado, planas = datos
        self.carpeta_lista = (origen, carpeta)
        faltan = 0
        for nombre, etiqueta in self.etiquetas.items():
            if nombre in self.manual:
                etiqueta.configure(text="color: %s (elegida a mano)" % os.path.basename(self.manual[nombre]))
                continue
            tex = resultado.get(nombre, {})
            if tex.get("albedo"):
                extra = "  ⚠ un solo color, puede ser un relleno" if planas.get(nombre) else ""
                etiqueta.configure(text="color: %s%s" % (os.path.basename(tex["albedo"]), extra))
                faltan += 1 if planas.get(nombre) else 0
            else:
                etiqueta.configure(text="⚠ sin color (saldrá gris): pulsa «Color…»")
                faltan += 1
        self.escribir("Texturas revisadas.%s\n" % (
            " %d pieza(s) con aviso: si se ven mal, elige su color con «Color…»." % faltan if faltan else ""))

    def asignar_color(self, nombre):
        inicio = self.carpeta_lista[1] if self.carpeta_lista else None
        ruta = filedialog.askopenfilename(title="Color de «%s»" % nombre, initialdir=inicio,
                                          filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.tga *.bmp *.webp *.tif *.tiff")])
        if ruta:
            self.manual[nombre] = ruta
            self.etiquetas[nombre].configure(text="color: %s (elegida a mano)" % os.path.basename(ruta))

    def elegir_proyecto(self):
        ruta = filedialog.askdirectory(title="Carpeta del proyecto (la que tiene project.godot)")
        if not ruta:
            return
        if not os.path.isfile(os.path.join(ruta, "project.godot")):
            messagebox.showerror("Carpeta equivocada", "Esa carpeta no tiene project.godot.")
            return
        self.v_proyecto.set(ruta)
        if not self.v_jugador.get():
            self.v_jugador.set(buscar_jugador(ruta))

    def elegir_jugador(self):
        ruta = filedialog.askopenfilename(title="jugador.fbx", filetypes=[("FBX", "*.fbx")])
        if ruta:
            self.v_jugador.set(ruta)

    # ---------- paso 1: elegir y revisar el modelo
    def elegir_modelo(self):
        ruta = filedialog.askopenfilename(
            title="Modelo del personaje",
            filetypes=[("Modelos 3D", "*.fbx *.blend *.glb *.gltf *.obj *.dae"), ("Todos", "*.*")])
        if not ruta:
            return
        self.v_modelo.set(ruta)
        self.v_texturas.set("")   # las texturas las eliges tú cada vez (carpeta o comprimido)
        base = os.path.splitext(os.path.basename(ruta))[0]
        self.v_nombre.set(re.sub(r"[_\-]+", " ", base).strip().capitalize())
        self.b_crear.configure(state="disabled")
        for w in self.lista.winfo_children():
            w.destroy()
        self.piezas = {}
        self.etiquetas = {}
        self.manual = {}
        self.carpeta_lista = None
        self.texto.delete("1.0", "end")
        self.escribir("Revisando %s …\n" % os.path.basename(ruta))
        blender = None
        if not (ruta.lower().endswith(".fbx") and es_fbx_binario(ruta)):
            blender = buscar_blender(self.ajustes.get("blender"))
            if not blender:
                messagebox.showinfo("Hace falta Blender",
                                    "Este archivo necesita Blender para convertirse (es gratis: blender.org).\n"
                                    "Si ya lo tienes, elige blender.exe en la siguiente ventana.")
                blender = filedialog.askopenfilename(title="blender.exe", filetypes=[("Blender", "blender*")])
                if not blender:
                    return
            self.ajustes["blender"] = blender
            guardar_ajustes(self.ajustes)
        jugador = self.v_jugador.get()
        self.en_hilo(lambda: self.revisar(ruta, blender, jugador))

    def convertir_con_blender(self, ruta, blender):
        self._conversion = tempfile.TemporaryDirectory(prefix="edie-")
        destino = os.path.join(self._conversion.name, "zombodia_" + re.sub(r"\W+", "_", os.path.basename(ruta)) + ".fbx")
        script = os.path.join(self._conversion.name, "zombodia_exportar.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(SCRIPT_BLENDER)
        orden = [blender, "--disable-autoexec", "-b"] + ([ruta] if ruta.lower().endswith(".blend") else []) + \
                ["--python", script, "--", ruta, destino]
        self.cola.put(("log", "Convirtiendo con Blender (puede tardar un minuto)…\n"))
        extra = {"creationflags": 0x08000000} if os.name == "nt" else {}   # sin ventana negra
        r = subprocess.run(orden, capture_output=True, text=True, errors="replace", **extra)
        if not os.path.isfile(destino) or not es_fbx_binario(destino):
            raise SystemExit("Blender no pudo exportar el modelo.\n\n" + (r.stdout + r.stderr)[-800:])
        return destino

    def revisar(self, ruta, blender, jugador):
        fbx = self.convertir_con_blender(ruta, blender) if blender else ruta
        informe = self.T.analizar(fbx, jugador if jugador and os.path.isfile(jugador) else None)
        informe["fbx"] = fbx
        self.cola.put(("informe", informe))

    def mostrar_informe(self, inf):
        self.informe = inf
        self.fbx = inf["fbx"]
        e = self.escribir
        e("\nTipo de rig: %s\n" % inf["tipo"])
        e("Huesos: %d   Piezas con skin: %d\n" % (inf["huesos"], len(inf["piezas"])))
        if inf["sin_skin"]:
            e("Piezas sin esqueleto (se ignoran): %s\n" % ", ".join(inf["sin_skin"][:12]))
        if inf["faltan"]:
            e("Huesos que no encontré: %s\n" % ", ".join(inf["faltan"]))
        sin_tex = [p[0] for p in inf["piezas"] if not p[2]]
        if inf["piezas"] and len(sin_tex) == len(inf["piezas"]):
            e("El modelo no dice qué texturas usa: se buscarán por nombre (albedo, normal…) en la carpeta.\n")
        armas = re.compile(self.T.EXCLUIR, re.I)
        for nombre, material, tex, nv in inf["piezas"]:
            var = tk.BooleanVar(value=armas.search(nombre) is None)
            self.piezas[nombre] = var
            fila = ttk.Frame(self.lista)
            fila.pack(fill="x", anchor="w")
            ttk.Checkbutton(fila, text="%s (%d vért.)" % (nombre, nv), variable=var, width=30).pack(side="left")
            ttk.Button(fila, text="Color…", width=7,
                       command=lambda n=nombre: self.asignar_color(n)).pack(side="left", padx=4)
            self.etiquetas[nombre] = ttk.Label(fila, text="(elige las texturas arriba)")
            self.etiquetas[nombre].pack(side="left")
        if inf["sirve"]:
            e("\n✔ Sirve. Elige las texturas (carpeta o «Comprimido…»), revisa las piezas y pulsa «Crear personaje».\n")
            if inf.get("diferencia", 0) > 0.05:
                e("  Su cuerpo es distinto al del jugador (%d %%): en modo fiel conserva su anatomía y usa\n"
                  "  su propio esqueleto, que copia los movimientos del jugador.\n" % round(inf["diferencia"] * 100))
            self.b_crear.configure(state="normal")
        elif inf["huesos"] == 0 or not inf["piezas"]:
            e("\n✘ No tiene rig. Pásalo gratis por Mixamo:\n"
              "  1) Pulsa «Abrir Mixamo», entra con tu cuenta y pulsa «Upload Character».\n"
              "  2) Sube el FBX u OBJ, coloca los puntos (barbilla, muñecas, codos, rodillas, ingle).\n"
              "  3) Descárgalo: formato FBX Binary, «T-pose», con skin.\n"
              "  4) Abre ese archivo aquí.\n")
        else:
            e("\n✘ El esqueleto no es humanoide o le faltan huesos principales. Pásalo por Mixamo (botón de abajo).\n")

    # ---------- paso 2: crear
    def crear(self):
        proyecto, jugador = self.v_proyecto.get(), self.v_jugador.get()
        if not os.path.isfile(os.path.join(proyecto, "project.godot")):
            messagebox.showerror("Falta el proyecto", "Elige la carpeta del proyecto (la que tiene project.godot).")
            return
        if not os.path.isfile(jugador):
            messagebox.showerror("Falta jugador.fbx", "Elige el FBX original de tu jugador.")
            return
        nombre = self.v_nombre.get().strip() or "Nuevo"
        archivo = "traje_" + (re.sub(r"[^a-z0-9]+", "_", nombre.lower()).strip("_") or "nuevo") + ".tres"
        salida = os.path.join(proyecto, "assets", "modelos", "ropa", archivo)
        if os.path.exists(salida) and not messagebox.askyesno("Ya existe", "%s ya existe. ¿Reemplazarlo?" % archivo):
            return
        excluir = {n for n, v in self.piezas.items() if not v.get()}
        if len(excluir) == len(self.piezas):
            messagebox.showerror("Sin piezas", "Marca al menos una pieza.")
            return
        texturas = self.v_texturas.get().strip() or None
        if texturas and not os.path.exists(texturas):
            messagebox.showerror("Texturas", "No encuentro esa carpeta o archivo de texturas.")
            return
        if not texturas and not messagebox.askyesno(
                "Sin texturas", "No elegiste texturas: el personaje saldrá de un solo color.\n¿Seguir así?"):
            return
        tile = CALIDADES.get(self.v_calidad.get(), 512)
        modo, estirar = PROPORCIONES.get(self.v_prop.get(), ("fiel", None))
        self.ajustes.update({"proyecto": proyecto, "jugador": jugador, "calidad": self.v_calidad.get()})
        guardar_ajustes(self.ajustes)
        self.b_crear.configure(state="disabled")
        self.escribir("\nCreando «%s»… (con texturas grandes puede tardar un par de minutos)\n" % nombre)
        fbx = self.fbx
        lista = self.carpeta_lista
        asignadas = {n: {"albedo": r} for n, r in self.manual.items()}
        if asignadas and not texturas:
            messagebox.showerror("Texturas", "Elegiste colores a mano: elige también la carpeta o comprimido de texturas.")
            self.b_crear.configure(state="normal")
            return

        def trabajo():
            carpeta = texturas
            if lista and lista[0] == texturas:
                carpeta = lista[1]
            elif carpeta and os.path.isfile(carpeta) and carpeta.lower().endswith(COMPRIMIDOS):
                carpeta = abrir_comprimido(carpeta, lambda t: self.cola.put(("log", t)))
            r = self.T.generar(fbx, jugador, salida, nombre, "8c99ad", carpeta, tile, excluir, estirar, modo,
                               asignadas)
            self.cola.put(("log", r + "\n"))
            self.cola.put(("fin", r + "\n\nAbre Godot: aparece en la tienda, pestaña Skins."))
        self.en_hilo(trabajo)


def main():
    raiz = tk.Tk()
    try:
        import numpy  # noqa: F401
        import PIL  # noqa: F401
    except ImportError:
        raiz.withdraw()
        messagebox.showerror("Falta instalar algo", "Abre la consola (CMD) y escribe:\n\n    pip install pillow numpy\n\n"
                             "Luego vuelve a abrir este programa.")
        return
    import traje_a_tres as T
    App(raiz, T)
    raiz.mainloop()


if __name__ == "__main__":
    main()
