"""Asistente para crear un traje completo: doble clic y sigue las ventanas.
Pide 4 cosas (archivo del traje, jugador.fbx, carpeta de texturas y carpeta del proyecto),
reduce las texturas y deja el traje listo dentro de assets/modelos/ropa/.
Necesita:  pip install pillow numpy"""
import os
import re
import sys
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, simpledialog

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    raiz = tk.Tk()
    raiz.withdraw()
    try:
        import numpy  # noqa: F401
        import PIL  # noqa: F401
    except ImportError:
        messagebox.showerror("Falta instalar algo",
                             "Abre la consola (CMD) y escribe:\n\n    pip install pillow numpy\n\nLuego vuelve a abrir este programa.")
        return
    import traje_a_tres as T

    messagebox.showinfo("Paso 1 de 4", "Elige el archivo del traje con rig (por ejemplo RiggedFBX.fbx).")
    traje = filedialog.askopenfilename(title="Traje con rig (.fbx)", filetypes=[("FBX", "*.fbx")])
    if not traje:
        return
    messagebox.showinfo("Paso 2 de 4", "Elige el FBX original de tu jugador (jugador.fbx, dentro de assets de tu proyecto).")
    jugador = filedialog.askopenfilename(title="jugador.fbx", filetypes=[("FBX", "*.fbx")])
    if not jugador:
        return
    messagebox.showinfo("Paso 3 de 4", "Elige la CARPETA donde descomprimiste las texturas.\n"
                        "(Si no tienes texturas, cancela y saldrá de color liso.)")
    texturas = filedialog.askdirectory(title="Carpeta de texturas") or None
    proyecto = os.environ["EDIE_GAME"]
    if not proyecto:
        return
    if not os.path.exists(os.path.join(proyecto, "project.godot")):
        messagebox.showerror("Carpeta equivocada", "Esa carpeta no tiene project.godot. Elige la raíz del proyecto.")
        return
    nombre = simpledialog.askstring("Nombre", "¿Cómo se llamará el traje en la tienda?", initialvalue="Traje sci-fi")
    if not nombre:
        return
    archivo = "traje_" + (re.sub(r"[^a-z0-9]+", "_", nombre.lower()).strip("_") or "nuevo") + ".tres"
    salida = os.path.join(proyecto, "assets", "modelos", "ropa", archivo)
    if os.path.exists(salida):
        messagebox.showerror("Traje existente", "Usa un nombre distinto para conservar el traje anterior.")
        return
    try:
        resultado = T.generar(traje, jugador, salida, nombre, "8c99ad", texturas, 512)
    except SystemExit as e:
        messagebox.showerror("No se pudo", str(e))
        return
    except Exception:
        messagebox.showerror("Error", traceback.format_exc()[-1500:])
        return
    messagebox.showinfo("Terminado", resultado + "\n\nAbre el proyecto en Godot y búscalo en la tienda, pestaña Skins.")


if __name__ == "__main__":
    main()
