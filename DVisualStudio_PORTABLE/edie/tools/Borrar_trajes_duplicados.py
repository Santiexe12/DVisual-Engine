"""Borra los trajes repetidos de assets/modelos/ropa/ (doble clic y elige la carpeta del proyecto).

Un traje sobra cuando:
  - tiene la misma forma y las mismas texturas que otro (copia exacta), o
  - es la versión lisa (sin texturas) de un traje que sí las tiene.
Los trajes con la misma forma pero texturas distintas (por ejemplo, un rojo y un azul) se conservan.
También avisa de carpetas «_tex» huérfanas (sin su traje). Antes de borrar pide confirmación."""
import hashlib
import os
import re
import shutil
import tkinter as tk
from tkinter import filedialog, messagebox

CARPETA = os.path.join("assets", "modelos", "ropa")


def _hash_archivo(ruta):
    try:
        with open(ruta, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except OSError:
        return "?"


def leer_traje(ruta, raiz):
    texto = open(ruta, encoding="utf-8", errors="replace").read()
    forma = hashlib.md5()
    for campo in ("vertices", "indices", "bones", "weights"):
        m = re.search(r"^%s = [^\n]*" % campo, texto, re.M)
        forma.update((m.group(0) if m else campo).encode())
    if not all(re.search(r"^%s = .+" % k,texto,re.M) for k in ("vertices","indices","bones","weights")): forma.update(ruta.encode())
    texturas = []
    for res in re.findall(r'type="Texture2D" path="res://([^"]+)"', texto):
        texturas.append(_hash_archivo(os.path.join(raiz, *res.split("/"))))
    if "?" in texturas: forma.update(ruta.encode())
    return {"ruta": ruta, "forma": forma.hexdigest(), "texturas": tuple(sorted(texturas)),
            "fecha": os.path.getmtime(ruta), "tex_dir": os.path.splitext(ruta)[0] + "_tex"}


def analizar(raiz):
    """Devuelve (sobran, huerfanas, conservados). Cada elemento de sobran es (traje, motivo)."""
    carpeta = os.path.join(raiz, CARPETA)
    if not os.path.isdir(carpeta):
        return [], [], []
    trajes = [leer_traje(os.path.join(carpeta, f), raiz) for f in sorted(os.listdir(carpeta))
              if f.lower().startswith("traje_") and f.lower().endswith(".tres")]
    grupos = {}
    for t in trajes:
        grupos.setdefault(t["forma"], []).append(t)
    sobran, conservados = [], []
    for grupo in grupos.values():
        con_tex = [t for t in grupo if t["texturas"]]
        vistos = {}
        # el más reciente de cada juego de texturas es el que se queda
        for t in sorted(con_tex, key=lambda x: -x["fecha"]):
            if t["texturas"] in vistos:
                sobran.append((t, "copia exacta de %s" % os.path.basename(vistos[t["texturas"]]["ruta"])))
            else:
                vistos[t["texturas"]] = t
                conservados.append(t)
        for t in grupo:
            if not t["texturas"]:
                if con_tex:
                    sobran.append((t, "versión lisa de %s" % os.path.basename(sorted(con_tex, key=lambda x: -x["fecha"])[0]["ruta"])))
                else:
                    sobran_igual = [x for x in grupo if not x["texturas"]]
                    if t is not sorted(sobran_igual, key=lambda x: -x["fecha"])[0]:
                        sobran.append((t, "copia exacta lisa"))
                    else:
                        conservados.append(t)
    nombres = {os.path.splitext(os.path.basename(t["ruta"]))[0] for t in trajes}
    huerfanas = [os.path.join(carpeta, d) for d in sorted(os.listdir(carpeta))
                 if d.lower().startswith("traje_") and d.endswith("_tex") and os.path.isdir(os.path.join(carpeta, d))
                 and d[:-4] not in nombres]
    return sobran, huerfanas, conservados


