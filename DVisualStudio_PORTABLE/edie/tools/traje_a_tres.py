#!/usr/bin/env python3
"""Convierte un traje/personaje con rig FBX (otro esqueleto humanoide) en un
recurso .tres que el juego pone sobre el jugador, con SU esqueleto y SUS animaciones.

Uso:
    python tools/traje_a_tres.py RiggedFBX.fbx jugador.fbx assets/modelos/ropa/traje_scifi.tres [--nombre "Traje sci-fi"] [--color 8c99ad]

  1er archivo: el traje con rig (huesos humanoides: Hips, Spine, LeftArm...).
  2º archivo : el FBX original del jugador (para copiar su pose y sus huesos).
Texturas (opcional): añade  --texturas CARPETA  [--tile 512]  y el programa une los mosaicos
UDIM (.1001, .1002, .1011...) en un atlas, los reduce y los guarda junto al .tres.
Requiere numpy (y pillow si usas --texturas)."""
import argparse
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lector_fbx as L  # noqa: E402

PADRE = {"Hips": None, "Spine": "Hips", "Spine1": "Spine", "Spine2": "Spine1", "Neck": "Spine2", "Head": "Neck"}
for _l in ("Left", "Right"):
    PADRE[_l + "Shoulder"] = "Spine2"
    PADRE[_l + "Arm"] = _l + "Shoulder"
    PADRE[_l + "ForeArm"] = _l + "Arm"
    PADRE[_l + "Hand"] = _l + "ForeArm"
    for _f in ("Thumb", "Index", "Middle", "Ring", "Pinky"):
        _p = _l + "Hand"
        for _i in range(1, 5):
            PADRE[f"{_l}Hand{_f}{_i}"] = _p
            _p = f"{_l}Hand{_f}{_i}"
    PADRE[_l + "UpLeg"] = "Hips"
    PADRE[_l + "Leg"] = _l + "UpLeg"
    PADRE[_l + "Foot"] = _l + "Leg"
    PADRE[_l + "ToeBase"] = _l + "Foot"
HIJOS = {}
METAL_MAX = 0.45
TRONCO = ("Hips", "Spine", "Spine1", "Spine2", "Neck", "Head")
EXCLUIR = r"katana|wakiza|saya|sword|espada|weapon"   # armas: no forman parte del traje
for _k, _p in PADRE.items():
    if _p:
        HIJOS.setdefault(_p, []).append(_k)


def norma(nombre):
    """'Character1_Hips' y 'mixamorig:Hips' -> 'Hips'. Los huesos DEF- de Blender Rigify se traducen."""
    n = nombre.split("\x00")[0].split(":")[-1]
    if n.startswith("DEF-"):
        return rigify(n)[0]
    for pre in ("Character1_", "mixamorig_", "mixamorig"):
        if n.startswith(pre):
            n = n[len(pre):]
    return n


_COLUMNA = {"spine": "Hips", "pelvis": "Hips", "spine.001": "Spine", "spine.002": "Spine1", "spine.003": "Spine2",
            "spine.004": "Neck", "spine.005": "Neck", "spine.006": "Head"}
_LADO = {"shoulder": "Shoulder", "upper_arm": "Arm", "forearm": "ForeArm", "hand": "Hand", "thigh": "UpLeg",
         "shin": "Leg", "foot": "Foot", "toe": "ToeBase", "breast": "Spine2"}
_DEDOS = {"index": "Index", "middle": "Middle", "ring": "Ring", "pinky": "Pinky"}
_CARA = ("forehead", "temple", "brow", "lid", "ear", "tongue", "chin", "jaw", "cheek", "nose", "lip", "teeth", "eye")


def rigify(nombre):
    """Hueso DEF- de Rigify -> (hueso humanoide, es_el_principal). Los huesos extra (.001, palmas, cara)
    se funden en el hueso humanoide más cercano; solo el principal fija la pose."""
    s = nombre[4:]
    m = re.search(r"\.(L|R)(\.\d+)?$", s)
    lado, extra = (("Left" if m.group(1) == "L" else "Right"), bool(m.group(2))) if m else ("", False)
    base = s[:m.start()] if m else s
    if not m:
        if base in _COLUMNA:
            return _COLUMNA[base], base in ("spine", "spine.001", "spine.002", "spine.003", "spine.004", "spine.006")
        base = base.split(".")[0]
        return ("Head" if base in _CARA else nombre), False
    if base in _LADO:
        return lado + _LADO[base], (not extra) and base != "breast"
    d = re.match(r"f_(index|middle|ring|pinky)\.0([123])$", base)
    if d:
        return f"{lado}Hand{_DEDOS[d.group(1)]}{d.group(2)}", not extra
    d = re.match(r"thumb\.0([123])$", base)
    if d:
        return f"{lado}HandThumb{d.group(1)}", not extra
    if base.startswith("palm"):
        return lado + "Hand", False
    return ("Head" if base.split(".")[0] in _CARA else nombre), False


def _euler(rot, esc):
    a, b, c = np.radians(rot)
    rx = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    ry = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    rz = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    return (rz @ ry @ rx) * np.asarray(esc, float)


def _excluida(nombre, excluir):
    if not excluir:
        return False
    if isinstance(excluir, str):
        return re.search(excluir, nombre, re.I) is not None
    return nombre in excluir


_PROP_TIPO = {"DiffuseColor": "albedo", "NormalMap": "normal", "Bump": "normal", "ReflectionFactor": "metal",
              "EmissiveColor": "emision", "ShininessExponent": "rough", "AmbientColor": "ao"}


def leer(ruta, excluir=None):
    """Devuelve las mallas con skin. Deja en leer.piezas (nombre, material, texturas) alineado con ellas,
    en leer.crudos los nombres originales de los huesos y en leer.sin_skin las mallas sin esqueleto."""
    leer.hubo_rigify = False
    leer.piezas, leer.sin_skin = [], []
    nodos = L.parse(open(ruta, "rb").read())
    obj = [n for n in nodos if n.name == "Objects"][0]
    con = [n for n in nodos if n.name == "Connections"][0]
    por_id = {n.props[0]: n for n in obj.children}
    huesos = {i: norma(n.props[1]) for i, n in por_id.items() if n.name == "Model" and n.props[2] == "LimbNode"}
    crudos = {i: n.props[1].split("\x00")[0].split(":")[-1] for i, n in por_id.items() if n.name == "Model" and n.props[2] == "LimbNode"}
    destino = {}
    for c in con.children:
        if c.props[0] == "OO":
            destino.setdefault(c.props[2], []).append(c.props[1])
    leer.crudos = sorted(set(crudos.values()))
    texturas_de = {}   # material -> {tipo: ruta original}
    material_de = {}   # modelo -> material
    for c in con.children:
        s_, t_ = c.props[1], c.props[2]
        if s_ not in por_id or t_ not in por_id:
            continue
        if por_id[s_].name == "Texture" and por_id[t_].name == "Material" and len(c.props) > 3:
            fn = por_id[s_].child("FileName") or por_id[s_].child("RelativeFilename")
            ruta_t = fn.props[0] if fn is not None else ""
            tipo = next((t for t, rx in TIPOS if re.search(rx, os.path.basename(ruta_t).lower())), None) \
                or _PROP_TIPO.get(c.props[3])
            if ruta_t and tipo:
                texturas_de.setdefault(t_, {}).setdefault(tipo, ruta_t)
        if por_id[s_].name == "Material" and por_id[t_].name == "Model":
            material_de.setdefault(t_, s_)
    mallas = []
    for gid, g in por_id.items():
        if g.name != "Geometry" or g.props[2] != "Mesh":
            continue
        pieles = [s for s in destino.get(gid, []) if s in por_id and por_id[s].name == "Deformer" and por_id[s].props[2] == "Skin"]
        if not pieles:
            dueno = [m.props[2] for m in con.children if m.props[0] == "OO" and m.props[1] == gid and m.props[2] in por_id]
            nom = por_id[dueno[0]].props[1].split("\x00")[0] if dueno else "?"
            if not nom.startswith("WGT"):
                leer.sin_skin.append(nom)
            continue
        modelo = [m for m in con.children if m.props[0] == "OO" and m.props[1] == gid and m.props[2] in por_id
                  and por_id[m.props[2]].name == "Model"]
        modelo = por_id[modelo[0].props[2]] if modelo else None
        nom_malla = modelo.props[1].split("\x00")[0] if modelo is not None else ""
        if _excluida(nom_malla, excluir):
            continue
        v = np.array(g.child("Vertices").props[0], float).reshape(-1, 3)
        if v.size == 0:
            continue
        if modelo is not None:   # Blender: malla en metros con giro de -90° en X y escala 100 en el modelo
            pr = {p.props[0]: p.props[4:7] for p in modelo.child("Properties70").children if p.props[0].startswith("Lcl")}
            rot, esc_m = pr.get("Lcl Rotation", [0, 0, 0]), pr.get("Lcl Scaling", [1, 1, 1])
            if np.ptp(v, axis=0).max() < 20 and (np.abs(rot).max() > 1e-3 or abs(esc_m[0] - 1) > 1e-3):
                v = v @ _euler(rot, esc_m).T
        pv = np.array(g.child("PolygonVertexIndex").props[0])
        tris, poli, esq = [], [], []     # tris: triángulos de ESQUINAS (índices en pv)
        for pos, k in enumerate(pv):
            poli.append(pos)
            if k < 0:
                for j in range(1, len(poli) - 1):
                    tris.append((poli[0], poli[j], poli[j + 1]))
                poli = []
        cp_de_esquina = np.where(pv < 0, ~pv, pv).astype(int)
        uv_de_esquina = np.zeros((len(pv), 2))
        capa = g.child("LayerElementUV")
        if capa is not None and capa.child("UV") is not None:
            uv = np.array(capa.child("UV").props[0], float).reshape(-1, 2)
            idx = capa.child("UVIndex")
            mapa = capa.child("MappingInformationType").props[0]
            if mapa == "ByPolygonVertex":
                uv_de_esquina = uv[np.array(idx.props[0], int)] if idx is not None else uv[:len(pv)]
            else:
                uv_de_esquina = uv[cp_de_esquina]
        infl = []
        for cid in destino.get(pieles[0], []):
            cl = por_id.get(cid)
            if cl is None or cl.name != "Deformer":
                continue
            hueso = [b for b in destino.get(cid, []) if b in huesos]
            if not hueso or cl.child("Indexes") is None:
                continue
            crudo = crudos[hueso[0]]
            principal = rigify(crudo)[1] if crudo.startswith("DEF-") else True
            leer.hubo_rigify = leer.hubo_rigify or crudo.startswith("DEF-")
            infl.append((huesos[hueso[0]], np.array(cl.child("Indexes").props[0], int),
                         np.array(cl.child("Weights").props[0], float),
                         np.array(cl.child("TransformLink").props[0], float).reshape(4, 4), principal))
        mallas.append((v, np.array(tris, int), infl, cp_de_esquina, uv_de_esquina))
        mat = material_de.get(modelo.props[0]) if modelo is not None else None
        leer.piezas.append((nom_malla, por_id[mat].props[1].split("\x00")[0] if mat else "", texturas_de.get(mat, {})))
    return mallas


def poses(mallas):
    out = {}
    for _v, _t, infl, _c, _u in mallas:
        for nombre, _i, _w, tl, principal in infl:
            if principal:
                out.setdefault(nombre, tl[3, :3])
    return out


def direccion(pos, k):
    hijos = [x for x in HIJOS.get(k, []) if "Thumb" not in x and x in pos] or [x for x in HIJOS.get(k, []) if x in pos]
    if hijos:
        return pos[hijos[0]] - pos[k]
    p = PADRE.get(k)
    return pos[k] - pos[p] if p and p in pos else np.array([0.0, 1.0, 0.0])


def arco(a, b):
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -0.9999:
        return np.diag([1.0, -1.0, -1.0])
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def coser(orig, nuevo, celda=0.03, desde=0.015, hasta=0.03):
    """Une las piezas que el ajuste separó. En cada cubito de 3 cm mira cuánto difiere el movimiento de
    sus vértices: si varía mucho (dos piezas que se separan), los lleva al movimiento medio de la zona.
    Donde todo se mueve parejo no toca nada. Devuelve (posiciones, cuántos vértices cosió)."""
    d = nuevo - orig
    q = (orig - orig.min(0)) / celda
    dims = np.floor(q).astype(int).max(0) + 2
    def num(c):
        return (c[:, 0] * dims[1] + c[:, 1]) * dims[2] + c[:, 2]
    ci = num(np.floor(q).astype(int))
    total = int(np.prod(dims))
    suma, suma2, cuenta = np.zeros((total, 3)), np.zeros(total), np.zeros(total)
    np.add.at(suma, ci, d)
    np.add.at(suma2, ci, (d * d).sum(1))
    np.add.at(cuenta, ci, 1)
    media = suma / np.maximum(cuenta, 1)[:, None]
    desv = np.sqrt(np.maximum(suma2 / np.maximum(cuenta, 1) - (media * media).sum(1), 0))
    base = np.floor(q - 0.5).astype(int)
    fr = q - 0.5 - base
    acc, accd, peso = np.zeros_like(d), np.zeros(len(d)), np.zeros(len(d))
    for o in np.array(np.meshgrid([0, 1], [0, 1], [0, 1])).T.reshape(-1, 3):
        c = base + o
        ok = np.all((c >= 0) & (c < dims), axis=1)
        k = num(np.clip(c, 0, dims - 1))
        w = np.prod(np.where(o == 1, fr, 1 - fr), axis=1) * ok * (cuenta[k] > 0)
        acc += w[:, None] * media[k]
        accd += w * desv[k]
        peso += w
    peso = np.maximum(peso, 1e-9)
    suave, grieta = acc / peso[:, None], accd / peso
    t = np.clip((grieta - desde) / (hasta - desde), 0.0, 1.0)
    return orig + d + t[:, None] * (suave - d), int((t > 0.5).sum())


def _largo(pos, cadena):
    return sum(float(np.linalg.norm(pos[b] - pos[a])) for a, b in zip(cadena, cadena[1:]))


def _cadenas(lado):
    return {"brazo": [lado + "Arm", lado + "ForeArm", lado + "Hand"],
            "pierna": [lado + "UpLeg", lado + "Leg", lado + "Foot"]}


def diferencia_proporciones(pt, pj):
    """Cuánto se aleja el cuerpo del modelo del del jugador (0 = igual). Compara, a la misma altura de
    hombros, el largo de brazos, piernas y tronco. Sirve para decidir solo si hay que ajustar."""
    try:
        alto_t = pt["LeftArm"][1] - pt["LeftFoot"][1]
        alto_j = pj["LeftArm"][1] - pj["LeftFoot"][1]
        e = alto_j / alto_t
        dif = []
        for lado in ("Left", "Right"):
            for cadena in _cadenas(lado).values():
                if all(k in pt and k in pj for k in cadena):
                    dif.append(abs(_largo(pt, cadena) * e / _largo(pj, cadena) - 1))
        dif.append(abs((pt["LeftArm"][1] - pt["Hips"][1]) * e / (pj["LeftArm"][1] - pj["Hips"][1]) - 1))
        return float(max(dif))
    except (KeyError, ZeroDivisionError):
        return 1.0


def _ajuste_proporciones(traje, jugador, pt, pj, comunes):
    """Pone el modelo sobre el esqueleto del jugador sin deformarlo ni partirlo, sea cual sea su complexión:
      - tamaño general según la altura de los hombros (cascos, sombreros o pelo no encogen el cuerpo);
      - tronco: no se gira (cada programa inclina la columna a su manera) y se escala PAREJO
        (alto, ancho y fondo) hasta que los hombros quedan a la altura de los del jugador;
      - brazos y piernas: cada uno con UN factor parejo para toda la extremidad (mismo grosor de arriba
        abajo) más un pequeño ajuste a lo largo de cada hueso para que las articulaciones coincidan;
      - manos y dedos: rígidos (no se estiran los dedos); pies: planos en el suelo;
      - cada hueso se cuelga de su padre: padre e hijo coinciden en la articulación, sin huecos.
    Todos los factores tienen topes para que un modelo raro no salga deformado."""
    info = {}
    lados = [x for x in ("LeftArm", "RightArm") if x in comunes]
    piernas = [x for x in ("LeftUpLeg", "RightUpLeg") if x in comunes]
    esc = (pj["Head"][1] - pj["LeftFoot"][1]) / (pt["Head"][1] - pt["LeftFoot"][1])
    if lados:
        alto_t = np.mean([pt[x][1] for x in lados]) - pt["LeftFoot"][1]
        if alto_t > 1e-6:
            esc = (np.mean([pj[x][1] for x in lados]) - pj["LeftFoot"][1]) / alto_t
    meta = {k: pt[k] * esc for k in comunes}
    # Un factor parejo por extremidad.
    factor = {}
    for lado in ("Left", "Right"):
        for nombre, cadena in _cadenas(lado).items():
            if all(k in comunes for k in cadena) and _largo(meta, cadena) > 1e-6:
                f = float(np.clip(_largo(pj, cadena) / _largo(meta, cadena), 0.75, 1.35))
                for k in cadena + [lado + "ToeBase"] + [x for x in PADRE if x.startswith(lado + "Hand")]:
                    factor[k] = f
                info["%s_%s" % (nombre, lado)] = round(f, 3)
    # Pies: el tobillo a la misma altura del suelo que el del jugador (teniendo en cuenta el factor).
    suelo_t = min(float(m[0][:, 1].min()) for m in traje) * esc
    suelo_j = min(float(m[0][:, 1].min()) for m in jugador)
    for k in comunes:
        if k.endswith("Foot"):
            meta[k] = np.array([meta[k][0], suelo_t + (pj[k][1] - suelo_j) / factor.get(k, 1.0), meta[k][2]])
    # Tronco: la cadera se sitúa desde los muslos y el bloque se escala parejo hasta los hombros.
    f_tronco = 1.0
    cadera = meta["Hips"]
    for _vuelta in range(3):
        if piernas:
            cadera = np.mean([meta[x] for x in piernas], axis=0) - \
                (np.mean([pj[x] for x in piernas], axis=0) - pj["Hips"]) / f_tronco
        if lados:
            dy_t = np.mean([meta[x][1] for x in lados]) - cadera[1]
            dy_j = np.mean([pj[x][1] for x in lados]) - pj["Hips"][1]
            if dy_t > 1e-6:
                f_tronco = float(np.clip(dy_j / dy_t, 0.75, 1.35))
    info["tronco"] = round(f_tronco, 3)
    info["escala"] = round(float(esc), 5)
    mapa = {}
    for k in PADRE:
        if k not in comunes:
            continue
        p = PADRE[k]
        if k == "Hips":
            origen = cadera
        elif p in mapa:
            origen = mapa[p][0] + np.linalg.solve(mapa[p][1], pj[k] - pj[p])
        else:
            origen = meta[k]
        hijos = [x for x in HIJOS.get(k, []) if "Thumb" not in x and x in comunes] or \
                [x for x in HIJOS.get(k, []) if x in comunes]
        dedo = k.startswith(("LeftHand", "RightHand")) and k not in ("LeftHand", "RightHand")
        if k in ("Neck", "Head"):
            m = np.eye(3)   # cabeza y cuello tal cual: sin estirar ni girar
        elif k in TRONCO:
            m = np.eye(3) * f_tronco
        elif dedo:
            m = mapa[p][1] if p in mapa else np.eye(3)   # dedos rígidos: siguen a la mano
        elif k.endswith("Foot") or k.endswith("ToeBase"):
            dt, dj = direccion(pt, k) * [1, 0, 1], direccion(pj, k) * [1, 0, 1]
            giro_h = arco(dt, dj) if min(np.linalg.norm(dt), np.linalg.norm(dj)) > 1e-6 else np.eye(3)
            m = giro_h * factor.get(k, 1.0)
        elif hijos:
            base_f = factor.get(k, f_tronco)          # hombros (clavícula) usan el del tronco
            dt, dj = meta[hijos[0]] - meta[k], pj[hijos[0]] - pj[k]   # dirección propia del hueso
            if np.linalg.norm(dt) < 1e-6:
                m = np.eye(3) * base_f
            else:
                u = dt / np.linalg.norm(dt)
                extra = 1.0 if k.endswith("Hand") else \
                    float(np.clip(np.linalg.norm(dj) / (np.linalg.norm(dt) * base_f), 0.8, 1.25))
                m = arco(dt, dj) @ (base_f * (np.eye(3) + (extra - 1.0) * np.outer(u, u)))
        else:
            m = mapa[p][1] if p in mapa else np.eye(3)
        mapa[k] = (origen, m)
    return mapa, esc, info


def _empaquetar(crudo, comunes):
    """Normales, 4 huesos por vértice y un vértice por (punto, UV), listo para Godot."""
    V, N, I, B, W, UVS, P = [], [], [], [], [], [], []
    base = 0
    for n_pieza, v, t_esq, cp_esq, uv_esq, t, n, _orig, pos, pesos in crudo:
        # normales suaves (el orden de las caras del FBX es antihorario = hacia fuera)
        fn = np.cross(pos[t[:, 1]] - pos[t[:, 0]], pos[t[:, 2]] - pos[t[:, 0]])
        nor = np.zeros_like(pos)
        for k in range(3):
            np.add.at(nor, t[:, k], fn)
        ln = np.linalg.norm(nor, axis=1, keepdims=True)
        nor = nor / np.where(ln == 0, 1, ln)
        b4 = np.zeros((n, 4), int)
        w4 = np.zeros((n, 4))
        for i, d in enumerate(pesos):
            top = sorted(d.items(), key=lambda kv: -kv[1])[:4]
            tot = sum(x for _, x in top) or 1.0
            for j, (nom, x) in enumerate(top):
                b4[i, j] = comunes.index(nom)
                w4[i, j] = x / tot
            if not top:
                b4[i, 0] = comunes.index("Hips")
                w4[i, 0] = 1.0
        # Un vértice por (punto de control, UV): así las costuras de textura quedan bien.
        clave = np.c_[cp_esq, np.round(uv_esq * 1e5).astype(np.int64)]
        _u, primero, inv = np.unique(clave, axis=0, return_index=True, return_inverse=True)
        inv = inv.ravel()
        cp = cp_esq[primero]
        V.append(pos[cp])
        N.append(nor[cp])
        B.append(b4[cp])
        W.append(w4[cp])
        UVS.append(uv_esq[primero])
        P.append(np.full(len(cp), n_pieza))
        I.append(inv[t_esq][:, [0, 2, 1]] + base)   # Godot: cara frontal en sentido horario
        base += len(cp)
    return V, N, I, B, W, UVS, P


def convertir_fiel(ruta_traje, ruta_jugador, excluir=EXCLUIR):
    """Modo FIEL (recomendado): el modelo NO se deforma. Se escala entero con un solo factor (misma
    altura de cabeza que el jugador), se apoya en el suelo y se centra en la cadera. Lleva sus propias
    articulaciones: en el juego tiene su propio esqueleto, que copia cada frame los giros del jugador
    (retargeting). Así un personaje más alto, más bajo, más ancho o con otros brazos conserva su
    anatomía. Solo se giran los brazos si su pose de reposo es distinta (T o A), sin estirarlos."""
    traje = leer(ruta_traje, excluir)
    piezas = list(leer.piezas)
    if not traje:
        raise SystemExit("Este modelo no tiene esqueleto con skin (rig). Pásalo primero por mixamo.com.")
    jugador = leer(ruta_jugador)
    pt, pj = poses(traje), poses(jugador)
    hay = set(pt) & set(pj)
    if not {"Hips", "Head", "LeftFoot"} <= hay:
        raise SystemExit("Los huesos del modelo no coinciden con los del jugador (faltan Hips/Head/LeftFoot).")
    comunes = [k for k in PADRE if k in hay]      # orden de jerarquía: el padre siempre antes que el hijo
    suelo_t = min(float(m[0][:, 1].min()) for m in traje)
    suelo_j = min(float(m[0][:, 1].min()) for m in jugador)
    esc = (pj["Head"][1] - suelo_j) / (pt["Head"][1] - suelo_t)
    origen_t = np.array([pt["Hips"][0], suelo_t, pt["Hips"][2]])
    origen_j = np.array([pj["Hips"][0], suelo_j, pj["Hips"][2]])

    def colocar(x):
        return (x - origen_t) * esc + origen_j
    art = {k: colocar(pt[k]) for k in comunes}
    # Pose de los brazos: giro rígido (sin estirar) para que apunten igual que los del jugador en reposo.
    mov = {}   # hueso -> (giro, pivote, destino):  x -> giro (x - pivote) + destino
    for lado in ("Left", "Right"):
        a, c, m = lado + "Arm", lado + "ForeArm", lado + "Hand"
        if not all(k in art for k in (a, c, m)):
            continue
        g1 = arco(art[c] - art[a], pj[c] - pj[a])
        mov[a] = (g1, art[a], art[a])
        codo = g1 @ (art[c] - art[a]) + art[a]
        g2 = arco(art[m] - art[c], pj[m] - pj[c]) if np.linalg.norm(pj[m] - pj[c]) > 1e-6 else g1
        mov[c] = (g2, art[c], codo)
        for k in comunes:
            if k.startswith(lado + "Hand"):
                mov[k] = (g2, art[c], codo)   # mano y dedos rígidos con el antebrazo
    nuevas = {}
    for k in comunes:
        if k in mov:
            g, piv, dst = mov[k]
            nuevas[k] = g @ (art[k] - piv) + dst
        else:
            nuevas[k] = art[k]
    crudo = []
    for n_pieza, (v, t_esq, infl, cp_esq, uv_esq) in enumerate(traje):
        t = cp_esq[t_esq]
        n = len(v)
        mundo = colocar(v)
        acc = np.zeros((n, 3))
        suma = np.zeros(n)
        pesos = [dict() for _ in range(n)]
        for nombre, idx, w, _tl, _pr in infl:
            if nombre not in art:
                continue
            q = mundo[idx]
            if nombre in mov:
                g, piv, dst = mov[nombre]
                q = (q - piv) @ g.T + dst
            acc[idx] += q * w[:, None]
            suma[idx] += w
            for i, ww in zip(idx, w):
                if ww > 0:
                    pesos[i][nombre] = pesos[i].get(nombre, 0.0) + ww
        sin = suma < 1e-6
        if sin.any():   # vértices sin peso: van con el hueso más cercano
            ks = list(art)
            ancla = np.array([art[k] for k in ks])
            for i in np.where(sin)[0]:
                k = ks[int(np.argmin(((ancla - mundo[i]) ** 2).sum(1)))]
                pesos[i] = {k: 1.0}
            acc[sin] = mundo[sin]
            suma[sin] = 1.0
        pos = acc / suma[:, None] / 100.0
        crudo.append((n_pieza, v, t_esq, cp_esq, uv_esq, t, n, mundo / 100.0, pos, pesos))
    V, N, I, B, W, UVS, P = _empaquetar(crudo, comunes)
    padres = []
    for k in comunes:
        p = PADRE.get(k)
        while p and p not in comunes:
            p = PADRE.get(p)
        padres.append(comunes.index(p) if p else -1)
    return {"nombres": comunes, "v": np.vstack(V), "n": np.vstack(N), "i": np.vstack(I), "b": np.vstack(B),
            "w": np.vstack(W), "uv": np.vstack(UVS), "mano": pj["LeftHand"] / 100.0, "escala": esc,
            "pieza": np.concatenate(P), "piezas": piezas, "estirado": False, "cosidos": 0,
            "info": {"escala": round(float(esc), 5)}, "fiel": True,
            "articulaciones": np.array([nuevas[k] for k in comunes]) / 100.0, "padres": padres}


def convertir(ruta_traje, ruta_jugador, excluir=EXCLUIR, estirar=None):
    traje = leer(ruta_traje, excluir)
    piezas = list(leer.piezas)
    if not traje:
        raise SystemExit("Este modelo no tiene esqueleto con skin (rig). Pásalo primero por mixamo.com.")
    rigify = leer.hubo_rigify
    jugador = leer(ruta_jugador)
    pt, pj = poses(traje), poses(jugador)
    comunes = sorted(set(pt) & set(pj))
    if "Hips" not in comunes or "Head" not in comunes or "LeftFoot" not in comunes:
        raise SystemExit("Los huesos del traje no coinciden con los del jugador (faltan Hips/Head/LeftFoot).")
    info = {"diferencia": diferencia_proporciones(pt, pj)}
    if estirar is None:
        # Automático: se ajustan las proporciones si el rig es de Blender o si el cuerpo es muy distinto
        # al del jugador (enano, gigante, brazos o piernas de otro largo…). Los rigs tipo Mixamo con un
        # cuerpo parecido se dejan con el método directo, que ya les queda bien.
        estirar = rigify or info["diferencia"] > 0.35
    esc = (pj["Head"][1] - pj["LeftFoot"][1]) / (pt["Head"][1] - pt["LeftFoot"][1])
    giro = {k: arco(direccion(pt, k), direccion(pj, k)) for k in comunes}
    piv = {k: (pt[k] * esc, pj[k]) for k in comunes}
    mapa = {}   # hueso -> (punto de origen en el traje, matriz 3x3); el destino es la articulación del jugador
    if estirar:
        mapa, esc, info = _ajuste_proporciones(traje, jugador, pt, pj, comunes)
    else:
        for k in comunes:
            mapa[k] = (pt[k] * esc, giro[k])
    piv = {k: (mapa[k][0], pj[k]) for k in comunes}

    def mover(q, k):
        return q @ mapa[k][1].T + pj[k]
    V, N, I, B, W, UVS, P = [], [], [], [], [], [], []
    crudo = []
    base = 0
    for n_pieza, (v, t_esq, infl, cp_esq, uv_esq) in enumerate(traje):
        t = cp_esq[t_esq]   # triángulos por punto de control (para pesos y normales)
        n = len(v)
        mundo = v * esc
        acc = np.zeros((n, 3))
        suma = np.zeros(n)
        pesos = [dict() for _ in range(n)]
        for nombre, idx, w, _tl, _pr in infl:
            if nombre not in giro:
                continue
            a, p = piv[nombre]
            acc[idx] += mover(mundo[idx] - a, nombre) * w[:, None]
            suma[idx] += w
            for i, ww in zip(idx, w):
                if ww > 0:
                    pesos[i][nombre] = pesos[i].get(nombre, 0.0) + ww
        malo = suma < 1e-6
        if malo.any() and infl:
            ks = [k for k in comunes if k in piv]
            ancla = np.array([piv[k][0] for k in ks])
            for i in np.where(malo)[0]:
                k = ks[int(np.argmin(((ancla - mundo[i]) ** 2).sum(1)))]
                a, p = piv[k]
                acc[i] = mover((mundo[i] - a)[None], k)[0]
                suma[i] = 1.0
                pesos[i] = {k: 1.0}
            malo = suma < 1e-6
        pos = np.where(malo[:, None], mundo, acc / np.maximum(suma, 1e-6)[:, None]) / 100.0
        crudo.append((n_pieza, v, t_esq, cp_esq, uv_esq, t, n, mundo / 100.0, pos, pesos))
    # Parche anti-huecos: donde piezas vecinas se mueven distinto (se abriría una grieta), se cosen.
    cosidos = 0
    if crudo:
        cortes = np.cumsum([len(c[8]) for c in crudo])[:-1]
        juntos, cosidos = coser(np.vstack([c[7] for c in crudo]), np.vstack([c[8] for c in crudo]))
        if estirar:   # solo al ajustar proporciones; en los demás casos solo se avisa
            crudo = [c[:8] + (q,) + c[9:] for c, q in zip(crudo, np.split(juntos, cortes))]
        else:
            cosidos = -cosidos
    V, N, I, B, W, UVS, P = _empaquetar(crudo, comunes)
    return {"nombres": comunes, "v": np.vstack(V), "n": np.vstack(N), "i": np.vstack(I), "b": np.vstack(B),
            "w": np.vstack(W), "uv": np.vstack(UVS), "mano": pj["LeftHand"] / 100.0, "escala": esc,
            "pieza": np.concatenate(P), "piezas": piezas, "estirado": bool(estirar), "cosidos": cosidos,
            "info": info}


def _lista(a, fmt):
    return ", ".join(fmt % x for x in a.ravel())


def ruta_res(carpeta):
    partes = os.path.abspath(carpeta).replace("\\", "/").split("/")
    if "assets" not in partes:
        raise SystemExit("La salida debe estar dentro de la carpeta assets/ de tu proyecto Godot.")
    return "res://" + "/".join(partes[partes.index("assets"):])


TIPOS = [("normal", r"normal|nrm|(^|[^a-z])nr([^a-z]|$)"), ("metal", r"metal"), ("rough", r"rough"),
         ("emision", r"emiss|emit|glow"), ("alpha", r"alpha|opacity|transparen"), ("altura", r"displace|height"),
         ("ao", r"(^|[^a-z])ao([^a-z]|$)|occlusion|ambient"), ("albedo", r"basecolo|base_colo|albedo|diffuse|diff\b|colou?r")]
# Palabras de tipo que se quitan del nombre del archivo para saber a qué pieza pertenece.
_PALABRAS_TIPO = r"base|colou?r|albedo|diffuse|diff|normal|nrm|nr|opengl|directx|gl|dx|rough(ness)?|metal(lic|ness)?|" \
                 r"emiss(ion|ive)?|emit|glow|alpha|opacity|transparency|displacement|height|ao|occlusion|ambient|" \
                 r"map|tex(ture)?|final|new|\d+"
_SINONIMOS = {"head": ["face", "cara", "cabeza"], "eyes": ["eye", "ojo", "ojos"], "eye": ["eyes", "ojo"],
              "hair": ["pelo", "cabello"], "body": ["skin", "cuerpo"]}


def _clave(nombre):
    """'head.001' -> 'head', 'clothes1.001' -> 'clothes1', 'Bow' -> 'bow'."""
    n = re.sub(r"\.\d+$", "", os.path.splitext(nombre)[0] if "." in nombre[-5:] else nombre)
    return re.sub(r"[^a-z0-9]", "", n.lower())


def _pieza_de_archivo(archivo):
    """'head.001_BaseColor.png' -> 'head'; 'hair nr.png' -> 'hair'; 'legs_Normal.png' -> 'legs'."""
    base = os.path.splitext(os.path.basename(archivo))[0].lower()
    base = re.sub(r"\.\d+", "", base)
    partes = [x for x in re.split(r"[_\-\s.()]+", base) if x and not re.fullmatch("(?:%s)+" % _PALABRAS_TIPO, x)]
    return "".join(partes)


def _plana(ruta):
    """True si la imagen es de un solo color (un relleno sin detalle) o no se puede abrir."""
    try:
        from PIL import Image
        im = Image.open(ruta)
        im.draft("RGB", (64, 64))
        im = im.convert("RGB").resize((32, 32))
        return all(lo == hi for lo, hi in im.getextrema())
    except Exception:
        return os.path.getsize(ruta) == 0


def emparejar_texturas(piezas, carpeta):
    """Para cada pieza (nombre, material, texturas del FBX) busca sus imágenes en la carpeta:
    1) las que el material del FBX nombra; 2) si no hay, por el nombre de la pieza
    (legs -> legs_BaseColor.png, head.001 -> head_..., eyes -> eye...). Devuelve {pieza: {tipo: ruta}}."""
    idx = indice_imagenes([carpeta])
    archivos = [r for rs in idx.values() for r in rs]
    info = []
    for ruta in archivos:
        nombre = os.path.basename(ruta).lower()
        tipo = next((t for t, rx in TIPOS if re.search(rx, os.path.splitext(nombre)[0])), None)
        info.append((ruta, tipo, _pieza_de_archivo(ruta)))
    resultado = {}
    todas = {_clave(nom) for nom, _m, _t in piezas}
    for nom, _mat, tex in piezas:
        propio = {}
        ajenas = todas - {_clave(nom)}   # nombres exactos de OTRAS piezas: nunca se toman
        for tipo, original in tex.items():
            hallada = buscar_imagen(original, idx)
            if hallada:
                propio[tipo] = hallada
        if not propio:
            clave = _clave(nom)
            buscadas = [clave, re.sub(r"\d+$", "", clave)] + _SINONIMOS.get(re.sub(r"\d+$", "", clave), [])
            buscadas = [b for b in dict.fromkeys(buscadas) if len(b) >= 3]
            # De lo más seguro a lo menos: nombre exacto, luego nombre sin número, sinónimos y parecidos.
            # Una imagen de un solo color es un relleno: se prefiere otra del mismo tipo si existe.
            pruebas = [(b, "exacto") for b in buscadas] + [(b, "parecido") for b in buscadas]
            opciones = {}
            for b, nivel in pruebas:
                for ruta, tipo, dueno in info:
                    if tipo == "altura" or not dueno or dueno in ajenas:
                        continue
                    ok = dueno == b if nivel == "exacto" else (b in dueno or (len(dueno) >= 3 and dueno in b))
                    if ok and ruta not in opciones.get(tipo or "albedo", []):
                        opciones.setdefault(tipo or "albedo", []).append(ruta)
            for tipo, rutas in opciones.items():
                buenas = [r for r in rutas if not _plana(r)]
                propio[tipo] = (buenas or rutas)[0]
        resultado[nom] = propio
    return resultado


def hacer_atlas(carpeta, destino, nu, nv, tile):
    """Une los mosaicos UDIM de cada mapa y devuelve {nombre_archivo: tipo}."""
    from PIL import Image
    hallados = {}
    for raiz, _d, archivos in os.walk(carpeta):
        for f in archivos:
            if not f.lower().endswith((".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".webp")):
                continue
            base = f.lower()
            tipo = next((t for t, rx in TIPOS if re.search(rx, base)), None)
            if tipo is None:
                continue
            m = re.search(r"[._-](10\d\d)[._-]", base)
            n = int(m.group(1)) - 1001 if m else 0
            hallados.setdefault(tipo, {})[(n % 10, n // 10)] = os.path.join(raiz, f)
    if "albedo" not in hallados:
        print("AVISO: no encontré el color base (basecolor/albedo/diffuse). El traje saldrá de color liso.")
    os.makedirs(destino, exist_ok=True)
    ancho, alto = nu * tile, nv * tile

    def mosaico(tipo, modo, relleno):
        lienzo = Image.new(modo, (ancho, alto), relleno)
        for (tu, tv), ruta in hallados.get(tipo, {}).items():
            if tu >= nu or tv >= nv:
                continue
            im = Image.open(ruta).convert(modo).resize((tile, tile), Image.LANCZOS)
            lienzo.paste(im, (tu * tile, (nv - 1 - tv) * tile))
        return lienzo
    salida = {}
    if "albedo" in hallados:
        mosaico("albedo", "RGB", (128, 128, 128)).save(os.path.join(destino, "albedo.jpg"), quality=88)
        salida["albedo"] = "albedo.jpg"
    if "normal" in hallados:
        mosaico("normal", "RGB", (128, 128, 255)).save(os.path.join(destino, "normal.png"), optimize=True)
        salida["normal_map"] = "normal.png"
    if any(t in hallados for t in ("metal", "rough", "ao")):
        ao = mosaico("ao", "L", 255)
        ru = mosaico("rough", "L", 255)
        me = mosaico("metal", "L", 0)
        Image.merge("RGB", (ao, ru, me)).save(os.path.join(destino, "orm.png"), optimize=True)
        salida["orm"] = "orm.png"
    if "emision" in hallados:
        im = mosaico("emision", "RGB", (0, 0, 0))
        if im.getextrema() != ((0, 0), (0, 0), (0, 0)):
            im.save(os.path.join(destino, "emision.jpg"), quality=88)
            salida["emission"] = "emision.jpg"
    return salida


def tangentes(d):
    """Tangentes (x, y, z, signo) por vértice, para que funcione el mapa de normales."""
    p, n, t, uv = d["v"], d["n"], d["i"], d["uv"]
    uvo = np.c_[uv[:, 0], 1.0 - uv[:, 1]]   # el mapa de normales usa v hacia arriba
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    e1, e2 = p[b] - p[a], p[c] - p[a]
    d1, d2 = uvo[b] - uvo[a], uvo[c] - uvo[a]
    den = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    r = np.where(np.abs(den) < 1e-12, 0.0, 1.0 / np.where(np.abs(den) < 1e-12, 1.0, den))
    tt = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * r[:, None]
    bb = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * r[:, None]
    ta, ba = np.zeros_like(p), np.zeros_like(p)
    for k in range(3):
        np.add.at(ta, t[:, k], tt)
        np.add.at(ba, t[:, k], bb)
    ta = ta - n * np.sum(ta * n, axis=1, keepdims=True)
    ln = np.linalg.norm(ta, axis=1, keepdims=True)
    ta = np.where(ln < 1e-9, np.array([1.0, 0.0, 0.0]), ta / np.where(ln == 0, 1, ln))
    w = np.where(np.sum(np.cross(n, ta) * ba, axis=1) < 0, -1.0, 1.0)
    return np.c_[ta, w]


def escribir(d, destino, nombre, color, texturas=None):
    import json
    texturas = texturas or {}
    ext = ['[ext_resource type="Script" path="res://scripts/traje_data.gd" id="1"]']
    asignar = []
    for i, (campo, archivo) in enumerate(texturas.items(), start=2):
        ext.append('[ext_resource type="Texture2D" path="%s" id="%d"]' % (archivo, i))
        asignar.append('%s = ExtResource("%d")' % (campo, i))
    cuerpo = [
        '[gd_resource type="Resource" script_class="" format=3]', "",
        *ext, "",
        "[resource]", 'script = ExtResource("1")', *asignar,
        'title = ' + json.dumps(nombre,ensure_ascii=False),
        *(["alpha_cut = true"] if d.get("alfa") else []),
        "color = Color(%s, 1)" % ", ".join("%.3f" % (int(color[i:i + 2], 16) / 255) for i in (0, 2, 4)),
        "ref_hand = Vector3(%.5f, %.5f, %.5f)" % tuple(d["mano"]),
        "bone_names = PackedStringArray(%s)" % ", ".join('"%s"' % x for x in d["nombres"]),
        "vertices = PackedVector3Array(%s)" % _lista(d["v"], "%.4f"),
        "normals = PackedVector3Array(%s)" % _lista(d["n"], "%.3f"),
        "uvs = PackedVector2Array(%s)" % _lista(d["uv"], "%.4f"),
        *(["tangents = PackedFloat32Array(%s)" % _lista(tangentes(d), "%.3f")] if "normal_map" in texturas else []),
        *(["joints = PackedVector3Array(%s)" % _lista(d["articulaciones"], "%.4f"),
           "bone_parents = PackedInt32Array(%s)" % ", ".join(str(x) for x in d["padres"])] if d.get("fiel") else []),
        "bones = PackedInt32Array(%s)" % _lista(d["b"], "%d"),
        "weights = PackedFloat32Array(%s)" % _lista(d["w"], "%.4f"),
        "indices = PackedInt32Array(%s)" % _lista(d["i"], "%d"),
    ]
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    from pathlib import Path
    from hud_install import write
    from storage import snapshot
    target=Path(destino).resolve()
    if target.parent.parts[-3:]==("assets","modelos","ropa"):
        resource=target.parents[3]/"scripts/traje_data.gd"
        if not resource.exists():
            write(resource,(Path(__file__).resolve().parents[1]/"scripts/traje_data.gd").read_bytes())
    snapshot(target)
    write(target,("\n".join(cuerpo)+"\n").encode("utf8"))


EXTS = (".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".webp")


def indice_imagenes(carpetas):
    """{nombre de archivo en minúsculas: [rutas]} de todas las imágenes dentro de las carpetas."""
    idx = {}
    for carpeta in carpetas:
        if not carpeta or not os.path.isdir(carpeta):
            continue
        for raiz, _d, archivos in os.walk(carpeta):
            for f in archivos:
                if f.lower().endswith(EXTS):
                    idx.setdefault(f.lower(), []).append(os.path.join(raiz, f))
    return idx


def buscar_imagen(original, idx):
    """El FBX guarda la ruta del PC del autor: busca el mismo archivo (y su subcarpeta) en las tuyas."""
    partes = original.replace("\\", "/").split("/")
    candidatos = idx.get(partes[-1].lower(), [])
    if len(candidatos) > 1 and len(partes) > 1:
        dentro = [c for c in candidatos if os.path.basename(os.path.dirname(c)).lower() == partes[-2].lower()]
        candidatos = dentro or candidatos
    if not candidatos:   # mismo nombre con otra extensión (por ejemplo .png -> .jpg)
        raiz = os.path.splitext(partes[-1].lower())[0]
        candidatos = [r for k, rs in idx.items() if os.path.splitext(k)[0] == raiz for r in rs]
    return candidatos[0] if candidatos else None


def atlas_por_piezas(d, carpetas, destino, tile):
    """Un material por pieza: reduce sus texturas y las junta en un solo atlas. Devuelve ({campo: archivo}, avisos)."""
    from PIL import Image
    idx = indice_imagenes(carpetas)
    grupos = {}   # material -> {"tex": {tipo: ruta}, "piezas": [...]}
    for n, (nom, mat, tex) in enumerate(d["piezas"]):
        # Piezas con el mismo material (o la misma imagen de color) comparten casilla en el atlas.
        clave = mat or (os.path.basename(tex["albedo"]) if tex.get("albedo") else nom)
        g = grupos.setdefault(clave, {"tex": {}, "piezas": []})
        g["piezas"].append(n)
        for tipo, ruta in tex.items():
            hallada = ruta if os.path.isfile(ruta) else buscar_imagen(ruta, idx)
            if hallada:
                g["tex"].setdefault(tipo, hallada)
    avisos = []
    if not any(g["tex"] for g in grupos.values()):
        return {}, ["No encontré ninguna textura del modelo en esa carpeta."]
    # Tamaño de cada pieza según su superficie: las grandes a 'tile', las pequeñas a la mitad.
    tri_pieza = d["pieza"][d["i"][:, 0]]
    p = d["v"][d["i"]]
    area_tri = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) / 2
    area = {k: float(area_tri[np.isin(tri_pieza, g["piezas"])].sum()) for k, g in grupos.items()}
    mayor = max(area.values()) or 1.0
    grandes = [k for k in grupos if area[k] >= 0.2 * mayor]
    chicas = [k for k in grupos if k not in grandes]
    celdas = len(grandes) + (len(chicas) + 3) // 4
    lado = int(np.ceil(np.sqrt(celdas)))
    ancho, alto = lado * tile, int(np.ceil(celdas / lado)) * tile
    sitio, c = {}, 0
    for k in grandes:
        sitio[k] = ((c % lado) * tile, (c // lado) * tile, tile)
        c += 1
    for j, k in enumerate(chicas):
        base = c + j // 4
        q = j % 4
        sitio[k] = ((base % lado) * tile + (q % 2) * (tile // 2), (base // lado) * tile + (q // 2) * (tile // 2), tile // 2)
    # Reubica las UV de cada pieza dentro de su casilla (con 2 px de margen para que no se mezclen).
    uv = d["uv"].copy()
    nuevo = np.zeros_like(uv)
    for k, g in grupos.items():
        x0, y0, t = sitio[k]
        m = np.isin(d["pieza"], g["piezas"])
        u, v = uv[m, 0], uv[m, 1]
        if u.size and (u.min() < -0.01 or u.max() > 1.01 or v.min() < -0.01 or v.max() > 1.01):
            avisos.append("La pieza '%s' repite su textura (UV fuera de 0-1): puede verse rara." % k)
            u, v = u - np.floor(u.min()), v - np.floor(v.min())
        u, v = np.clip(u, 0, 1), np.clip(v, 0, 1)
        nuevo[m, 0] = (x0 + 2 + u * (t - 4)) / ancho
        nuevo[m, 1] = (y0 + 2 + (1 - v) * (t - 4)) / alto
    d["uv"] = nuevo
    os.makedirs(destino, exist_ok=True)

    def lienzo(tipo, modo, relleno):
        im = Image.new(modo, (ancho, alto), relleno)
        hay = False
        for k, g in grupos.items():
            ruta = g["tex"].get(tipo)
            if not ruta:
                continue
            x0, y0, t = sitio[k]
            try:
                fuente = Image.open(ruta)
                fuente.draft(modo, (t, t))
                fuente = fuente.convert(modo)
            except Exception:
                avisos.append("No pude abrir %s" % ruta)
                continue
            im.paste(fuente.resize((t, t), Image.LANCZOS), (x0, y0))          # borde
            im.paste(fuente.resize((t - 4, t - 4), Image.LANCZOS), (x0 + 2, y0 + 2))
            hay = True
        return im, hay
    salida = {}
    im, hay = lienzo("albedo", "RGB", (150, 150, 150))
    alfa, hay_alfa = lienzo("alpha", "L", 255)
    if hay_alfa and alfa.getextrema()[0] < 128:
        # Recortes (encajes, pelo, telas rotas): el color va en PNG con transparencia.
        im.putalpha(alfa)
        im.save(os.path.join(destino, "albedo.png"), optimize=True)
        salida["albedo"] = "albedo.png"
        d["alfa"] = True
        for viejo in ("albedo.jpg",):
            if os.path.exists(os.path.join(destino, viejo)):
                os.remove(os.path.join(destino, viejo))
    elif hay:
        im.save(os.path.join(destino, "albedo.jpg"), quality=88)
        salida["albedo"] = "albedo.jpg"
    im, hay = lienzo("normal", "RGB", (128, 128, 255))
    if hay:
        im.save(os.path.join(destino, "normal.png"), optimize=True)
        salida["normal_map"] = "normal.png"
    ao, h1 = lienzo("ao", "L", 255)
    ru, h2 = lienzo("rough", "L", 190)
    me, h3 = lienzo("metal", "L", 0)
    if h3:
        # Los modelos para render marcan casi todo como metal. Un metal puro no tiene color propio y en
        # una escena oscura sale negro (refleja solo el fondo). Se baja a un máximo de 45 %, así se ven
        # el gris de las placas y el dorado de los bordes con cualquier luz.
        me = me.point(lambda x: int(x * METAL_MAX))
    if h3 and not h2:
        # Sin mapa de rugosidad: lo metálico algo menos mate que la tela, pero sin brillo de plástico.
        ru = Image.merge("RGB", (me, me, me)).convert("L").point(lambda x: int(190 - x * 0.25))
    if h1 or h2 or h3:
        Image.merge("RGB", (ao, ru, me)).save(os.path.join(destino, "orm.png"), optimize=True)
        salida["orm"] = "orm.png"
    im, hay = lienzo("emision", "RGB", (0, 0, 0))
    if hay and im.getextrema() != ((0, 0), (0, 0), (0, 0)):
        im.save(os.path.join(destino, "emision.jpg"), quality=88)
        salida["emission"] = "emision.jpg"
    sin = [k for k, g in grupos.items() if "albedo" not in g["tex"]]
    if sin:
        avisos.append("Sin color propio (saldrán grises): %s" % ", ".join(sin))
    avisos.insert(0, "Atlas %dx%d con %d materiales" % (ancho, alto, len(grupos)))
    return salida, avisos


def analizar(ruta, jugador=None):
    """Informe rápido de un FBX: tipo de rig, huesos, piezas, materiales y texturas."""
    nodos = L.parse(open(ruta, "rb").read())
    obj = [n for n in nodos if n.name == "Objects"][0]
    n_huesos = sum(1 for n in obj.children if n.name == "Model" and n.props[2] == "LimbNode")
    mallas = leer(ruta)
    crudos = leer.crudos
    piezas = [(nom, mat, tex, len(m[0])) for (nom, mat, tex), m in zip(leer.piezas, mallas)]
    sin_skin = list(leer.sin_skin)
    texto = " ".join(crudos).lower()
    if not n_huesos:
        tipo = "SIN RIG (no tiene esqueleto)"
    elif not mallas:
        tipo = "Tiene huesos, pero la malla no está pegada a ellos (sin skin)"
    elif leer.hubo_rigify or any(c.startswith("DEF-") for c in crudos):
        tipo = "Blender Rigify"
    elif "mixamorig" in texto:
        tipo = "Mixamo"
    elif "character1" in texto:
        tipo = "HumanIK (Maya/Character Creator)"
    else:
        tipo = "Humanoide estándar" if mallas else "Otro esqueleto"
    pos = poses(mallas) if mallas else {}
    claves = ["Hips", "Spine", "Neck", "Head", "LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm",
              "RightHand", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg", "RightLeg", "RightFoot"]
    faltan = [k for k in claves if k not in pos]
    alto = 0.0
    if mallas:
        ys = np.concatenate([m[0][:, 1] for m in mallas])
        alto = float(ys.max() - ys.min())
    dif = 0.0
    if mallas:
        try:
            pj_ref = None
            jug = jugador or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "modelos",
                                          "personajes", "jugador.fbx")
            if os.path.isfile(jug):
                pj_ref = poses(leer(jug))
            if pj_ref:
                dif = diferencia_proporciones(pos, pj_ref)
        except Exception:
            dif = 0.0
    return {"diferencia": dif, "tipo": tipo, "huesos": n_huesos, "piezas": piezas, "sin_skin": sin_skin,
            "faltan": faltan, "sirve": bool(mallas) and not faltan[:4] and "Hips" in pos and "Head" in pos
            and "LeftFoot" in pos, "alto_unidades": alto, "rigify": tipo == "Blender Rigify"}


def generar(traje, jugador, salida, nombre=None, color="8c99ad", texturas_dir=None, tile=512, excluir=EXCLUIR,
            estirar=None, modo="fiel", asignadas=None):
    """Hace todo el trabajo y devuelve un texto con el resultado."""
    nombre = nombre or os.path.splitext(os.path.basename(salida))[0].replace("traje_", "").replace("_", " ").capitalize()
    d = convertir_fiel(traje, jugador, excluir) if modo == "fiel" else convertir(traje, jugador, excluir, estirar)
    texturas = {}
    avisos = ""
    carpeta = os.path.splitext(os.path.abspath(salida))[0] + "_tex"
    if texturas_dir and os.path.isdir(texturas_dir):
        emparejadas = emparejar_texturas(d["piezas"], texturas_dir)
        for nom, tex in (asignadas or {}).items():
            emparejadas.setdefault(nom, {}).update({t: r for t, r in tex.items() if r and os.path.isfile(r)})
        d["piezas"] = [(nom, mat, emparejadas.get(nom, {})) for nom, mat, _t in d["piezas"]]
    con_materiales = any(tex for _n, _m, tex in d["piezas"])
    if texturas_dir and con_materiales:
        # Cada pieza trae su material con su ruta de textura: atlas por piezas.
        hechas, lista = atlas_por_piezas(d, [texturas_dir], carpeta, tile)
        if hechas:
            res = ruta_res(carpeta)
            texturas = {campo: res + "/" + archivo for campo, archivo in hechas.items()}
        else:
            d["uv"] = np.c_[d["uv"][:, 0], 1.0 - d["uv"][:, 1]]
        avisos = "\nTexturas: %s\n%s" % (", ".join(sorted(texturas)) or "ninguna (color liso)", "\n".join(lista))
    elif texturas_dir:
        # Sin materiales en el FBX: se asume UDIM (u,v pasan de 1) -> se reparten en un atlas.
        nu, nv = max(1, int(np.ceil(d["uv"][:, 0].max() - 1e-6))), max(1, int(np.ceil(d["uv"][:, 1].max() - 1e-6)))
        d["uv"] = np.c_[d["uv"][:, 0] / nu, 1.0 - d["uv"][:, 1] / nv]
        res = ruta_res(carpeta)
        for campo, archivo in hacer_atlas(texturas_dir, carpeta, nu, nv, tile).items():
            texturas[campo] = res + "/" + archivo
        avisos = "\nTexturas: %s" % (", ".join(sorted(texturas)) or "ninguna encontrada (color liso)")
    else:
        d["uv"] = np.c_[d["uv"][:, 0], 1.0 - d["uv"][:, 1]]
    escribir(d, salida, nombre, color, texturas)
    alto = d["v"][:, 1].max() - d["v"][:, 1].min()
    info = d.get("info", {})
    if d.get("fiel"):
        avisos = "\nModo fiel: anatomía original intacta (escala ×%.3f), con esqueleto propio que copia al " \
                 "jugador." % info.get("escala", 1) + avisos
    if d.get("estirado"):
        partes = ["tronco ×%.2f" % info.get("tronco", 1)]
        for clave, texto in (("brazo_Left", "brazos"), ("pierna_Left", "piernas")):
            if clave in info:
                partes.append("%s ×%.2f" % (texto, info[clave]))
        avisos = "\nProporciones ajustadas al jugador: " + ", ".join(partes) + avisos
        topes = [k for k, v in info.items() if k != "escala" and isinstance(v, float) and (v <= 0.75 or v >= 1.35)]
        if topes:
            avisos += "\nAviso: el cuerpo es muy distinto al del jugador (%s); se limitó el ajuste para no " \
                      "deformarlo." % ", ".join(topes)
    if d.get("cosidos", 0) > 0:
        avisos = "\nHuecos cosidos: %d puntos" % d["cosidos"] + avisos
    return "Listo: %s  (%d vértices, %d triángulos, alto %.2f m)%s" % (salida, len(d["v"]), len(d["i"]), alto, avisos)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("traje")
    ap.add_argument("jugador")
    ap.add_argument("salida")
    ap.add_argument("--nombre", default=None)
    ap.add_argument("--color", default="8c99ad", help="color liso en hexadecimal (sin #)")
    ap.add_argument("--texturas", default=None, help="carpeta con las texturas (se buscan solas, también en subcarpetas)")
    ap.add_argument("--adaptar", action="store_true",
                    help="método antiguo: deforma el modelo para que encaje en el esqueleto del jugador")
    ap.add_argument("--tile", type=int, default=512, help="tamaño de cada mosaico UDIM al reducir (512 = ligero, 1024 = más detalle)")
    a = ap.parse_args()
    print(generar(a.traje, a.jugador, a.salida, a.nombre, a.color, a.texturas, a.tile,
                  modo="adaptar" if a.adaptar else "fiel"))


if __name__ == "__main__":
    main()
