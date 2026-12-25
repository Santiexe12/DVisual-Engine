# SPDX-License-Identifier: GPL-3.0-or-later
"""Piezas del personaje: regiones, componentes conectados, evidencia para clasificar y asignación de materiales."""
import hashlib
from pathlib import Path

from common import Failure, coordinates, only_modifiers
from naming import REGIONS, bone_region
import shading

MIN_COMPONENT, MAX_COMPONENTS = 0.03, 12


_SHAPES = {}  # vértices por objeto; la forma no cambia mientras se analizan las piezas


class Part:
    def __init__(self, part_id, kind, obj, faces, **data):
        self.id, self.kind, self.obj, self.faces, self.data = part_id, kind, obj, faces, data


def topology(mesh):
    import numpy as np
    loops = np.empty(len(mesh.loops), np.int32)
    mesh.loops.foreach_get("vertex_index", loops)
    totals = np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("loop_total", totals)
    return hashlib.sha256(totals.tobytes() + b"|" + loops.tobytes()).hexdigest()


def mesh_arrays(obj):
    """Malla sin modificadores, en metros y mundo: vértices, vértice y polígono por esquina, y material."""
    import numpy as np
    mesh = obj.data
    if obj.name not in _SHAPES:
        with only_modifiers(obj, lambda m: False):
            _SHAPES[obj.name] = coordinates(obj)[0]
    co = _SHAPES[obj.name]
    loops = np.empty(len(mesh.loops), np.int64)
    mesh.loops.foreach_get("vertex_index", loops)
    totals = np.empty(len(mesh.polygons), np.int64)
    mesh.polygons.foreach_get("loop_total", totals)
    slots = np.empty(len(mesh.polygons), np.int64)
    mesh.polygons.foreach_get("material_index", slots)
    return co, loops, np.repeat(np.arange(len(totals)), totals), slots


def components(co, loops, face_of_loop):
    """Componente de cada cara, uniendo vértices coincidentes (los formatos de juego los duplican en costuras)."""
    import numpy as np
    size = max(float(np.ptp(co, axis=0).max()), 1e-9)
    weld = np.unique(np.round(co / (size * 1e-5)).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1)
    faces = int(face_of_loop[-1]) + 1
    label = np.arange(faces)
    vertex = weld[loops]
    while True:  # propaga la etiqueta mínima por vértices compartidos, con atajos
        lowest = np.full(int(weld.max()) + 1, faces)
        np.minimum.at(lowest, vertex, label[face_of_loop])
        new = label.copy()
        np.minimum.at(new, face_of_loop, lowest[vertex])
        new = new[new]
        if (new == label).all():
            return label
        label = new


def uv_report(obj, faces, co, loops, face_of_loop):
    """Estado de las UV y metros por unidad UV de estas caras."""
    import numpy as np
    layer = next((u for u in obj.data.uv_layers if u.active_render), None) or obj.data.uv_layers.active
    if layer is None:
        return {"present": False, "layer": None, "usable": False}
    uv = np.empty(len(layer.data) * 2, np.float32)
    layer.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    if not np.isfinite(uv).all():
        return {"present": True, "layer": layer.name, "usable": False, "reason": "valores no finitos"}
    starts = np.unique(face_of_loop, return_index=True)[1]
    first = starts[face_of_loop]
    follow = np.arange(len(loops)) + 1
    follow[np.append(starts[1:], len(loops)) - 1] = starts
    chosen = np.zeros(len(starts), bool)
    chosen[faces] = True
    use = chosen[face_of_loop]
    a, b, c = first[use], np.arange(len(loops))[use], follow[use]
    surface = float(np.linalg.norm(np.cross(co[loops[b]] - co[loops[a]], co[loops[c]] - co[loops[a]]), axis=1).sum() / 2)
    d1, d2 = uv[b] - uv[a], uv[c] - uv[a]
    areas = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / 2
    total = float(areas.sum())
    usable = total > 1e-6
    return {"present": True, "layer": layer.name, "usable": usable, "surface_m2": round(surface, 5),
            "meters_per_uv": round((surface / total) ** 0.5, 5) if usable else None,
            "range": [round(float(v), 3) for v in (*uv.min(axis=0), *uv.max(axis=0))],
            **({} if usable else {"reason": "todas las UV están colapsadas"})}


def generate_uv(obj):
    """Desplegado automático en la copia de trabajo; nunca sobre la malla maestra paramétrica."""
    import math
    import bpy
    if obj.get("character_core") == "body":
        raise Failure("UV_INCOMPATIBLE", "No se regeneran las UV del cuerpo paramétrico")
    if obj.data.uv_layers:
        return None
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.01)
    bpy.ops.object.mode_set(mode="OBJECT")
    return {"method": "smart_project 66°, margen 0.01", "overlaps": "islas separadas por el método",
            "risk": "costuras visibles y orientación del dibujo arbitraria"}


def region_shares(obj, faces, loops, face_of_loop):
    """Reparto de pesos por región del esqueleto en los vértices de estas caras, o None."""
    import numpy as np
    column = {g.index: REGIONS.index(r) for g in obj.vertex_groups if (r := bone_region(g.name))}
    rig = next((m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object), None)
    if rig is None or not column:
        return None
    column = {i: c for i, c in column.items() if obj.vertex_groups[i].name in rig.data.bones}
    chosen = np.zeros(int(face_of_loop[-1]) + 1, bool)
    chosen[faces] = True
    totals = np.zeros(len(REGIONS))
    for index in np.unique(loops[chosen[face_of_loop]]):
        for element in obj.data.vertices[int(index)].groups:
            if element.group in column:
                totals[column[element.group]] += element.weight
    if totals.sum() <= 0:
        return None
    return {r: round(float(v), 4) for r, v in zip(REGIONS, totals / totals.sum()) if v > 0}


def ranges(faces):
    """[0,1,2,7] -> [[0,3],[7,1]] (inicio, cantidad)."""
    import numpy as np
    faces = np.unique(faces)
    if not len(faces):
        return []
    breaks = np.flatnonzero(np.diff(faces) > 1) + 1
    return [[int(g[0]), len(g)] for g in np.split(faces, breaks)]


def expand(items, count):
    import numpy as np
    result = np.concatenate([np.arange(s, s + n) for s, n in items]) if items else np.empty(0, np.int64)
    if not len(result) or result.min() < 0 or result.max() >= count:
        raise Failure("INVALID_INPUT", "La región no contiene caras válidas de esa pieza")
    return result


def split_components(parent, minimum=MIN_COMPONENT):
    """Subpiezas de una malla fusionada cuando son distinguibles; no toca la topología."""
    import numpy as np
    co, loops, face_of_loop, _ = mesh_arrays(parent.obj)
    label = components(co, loops, face_of_loop)
    inside = np.zeros(len(label), bool)
    inside[parent.faces] = True
    found, counts = np.unique(label[inside], return_counts=True)
    kept = [f for f, c in zip(found, counts) if c >= minimum * inside.sum()]
    parent.data["components_total"] = len(found)
    if not 2 <= len(kept) <= MAX_COMPONENTS:
        return []
    return [Part(f"{parent.id}-c{n}", "component", parent.obj, np.flatnonzero((label == f) & inside),
                 parent=parent.id, component=n, source_name=parent.data["source_name"], name_is_shared=True)
            for n, f in enumerate(kept)]


def regions_of(parts, requested):
    """Regiones manuales del usuario: caras explícitas o una caja en metros, siempre dentro de una pieza."""
    import numpy as np
    by_id, created, resolved = {p.id: p for p in parts}, [], {}
    for region in requested:
        parent = by_id.get(region["parent"])
        if parent is None:
            continue  # la pieza ya no existe: la API lo informa como región obsoleta
        stamp = topology(parent.obj.data)
        if region.get("topology_sha256") not in (None, stamp):
            continue
        if region.get("faces"):
            faces = expand(region["faces"], len(parent.obj.data.polygons))
        else:
            co, loops, face_of_loop, _ = mesh_arrays(parent.obj)
            counts = np.bincount(face_of_loop)
            center = np.stack([np.bincount(face_of_loop, co[loops, axis]) for axis in range(3)], 1) / counts[:, None]
            low, high = np.array(region["box"][:3]), np.array(region["box"][3:])
            faces = np.flatnonzero(((center >= low) & (center <= high)).all(axis=1))
        faces = np.intersect1d(faces, parent.faces)
        if not len(faces):
            raise Failure("INVALID_INPUT", "La región no contiene ninguna cara de esa pieza")
        resolved[region["region_id"]] = {"faces": ranges(faces), "topology_sha256": stamp}
        created.append(Part(f"p-{region['region_id']}", "region", parent.obj, faces, parent=parent.id,
                            source_name=parent.data["source_name"], name_is_shared=True))
    return created, resolved


def describe(part, frame):
    """Evidencia serializable de una pieza. frame: función de coordenadas -> altura normalizada, o None."""
    import numpy as np
    obj = part.obj
    co, loops, face_of_loop, slots = mesh_arrays(obj)
    chosen = np.zeros(len(slots), bool)
    chosen[part.faces] = True
    used = np.unique(loops[chosen[face_of_loop]])
    names = [obj.data.materials[int(s)].name for s in np.unique(slots[part.faces])
             if s < len(obj.data.materials) and obj.data.materials[int(s)]]
    box = co[used]
    data = {"part_id": part.id, "kind": part.kind, "parent_id": part.data.get("parent"),
            "object_id": obj.get("character_core_object") or obj.name, "source_name": part.data["source_name"],
            "component": part.data.get("component"), "material_slot": part.data.get("slot"),
            "components_total": part.data.get("components_total"), "topology_sha256": topology(obj.data),
            "faces": len(part.faces), "vertices": len(used),
            "bounds_m": [[round(float(v), 4) for v in box.min(axis=0)], [round(float(v), 4) for v in box.max(axis=0)]],
            "uv": uv_report(obj, part.faces, co, loops, face_of_loop),
            "evidence": {"object_name": part.data["source_name"], "name_is_shared": part.data.get("name_is_shared", False),
                         "material_names": names if part.kind == "slot" or not part.data.get("name_is_shared") else [],
                         "regions": region_shares(obj, part.faces, loops, face_of_loop), "position": None}}
    if frame:
        heights = frame["project"](box)
        data["evidence"]["position"] = {"low": float(heights.min()), "high": float(heights.max()),
                                        "frame": frame["source"]}
        side = frame["side"](box)
        width = max(float(np.abs(side).max()), 1e-6)
        data["laterality"] = "left" if side.min() > -0.02 * width else "right" if side.max() < 0.02 * width else "center"
    return data


def body_regions(body, regions):
    """Piel, cabeza y manos del cuerpo paramétrico, por índices ligados a la topología de la malla base."""
    import numpy as np
    polygons = len(body.data.polygons)
    if len(body.data.vertices) != regions["vertices"] or polygons != regions["polygons"]:
        raise Failure("BACKEND_INCOMPATIBLE", "Las regiones del cuerpo no corresponden a esta malla base")
    parts = [Part("p-body", "body", body, np.arange(polygons), source_name="body", role="body_skin")]
    for name, role in (("head", "head_skin"), ("hands", "hands")):
        parts.append(Part(f"p-{name}", "body_region", body, expand(regions[name], polygons), parent="p-body",
                          source_name=name, role=role))
    return parts


NEUTRAL = {"color": None, "color_mode": "tint", "roughness_target": None, "metallic": None, "normal_strength": 1.0,
           "opacity": 1.0, "alpha_mode": None, "tile_size_m": None}
ORDER = {"body": 0, "instance": 0, "object": 0, "body_region": 1, "slot": 1, "component": 2, "region": 3}


def apply_materials(parts, assignments, defaults):
    """Asigna materiales de lo general a lo particular. defaults: {part_id: spec} de las piezas raíz."""
    import numpy as np
    reports = {}
    jobs = sorted([p for p in parts if p.id in assignments or p.id in defaults], key=lambda p: ORDER[p.kind])
    slots = {}
    for part in jobs:
        obj = part.obj
        if obj.data.users > 1:  # malla compartida: el cambio es solo de esta pieza
            obj.data = obj.data.copy()
        chosen = assignments.get(part.id)
        report = {}
        if chosen and chosen["generate_uv"]:
            report["generated_uv"] = generate_uv(obj)
        co, loops, face_of_loop, current = mesh_arrays(obj)
        uv = uv_report(obj, part.faces, co, loops, face_of_loop)
        if chosen and chosen["material_id"] != "original":
            spec, wanted = chosen["spec"], chosen["wanted"]
        else:
            spec = inherited(part, parts, defaults, current)
            wanted = chosen["wanted"] if chosen else NEUTRAL
        spec = {**spec, "maps": {k: {**m, "image": m.get("image") or shading.load_image(m["path"])}
                                 for k, m in spec["maps"].items()}}
        if spec["maps"] and not uv["usable"]:
            raise Failure("UV_INCOMPATIBLE", f"La pieza {part.id} no tiene UV utilizables; pida generarlas "
                                             "(generate_uv) o use un material paramétrico")
        repeat = 1.0
        if spec["uv_mode"] == "tileable":
            repeat = uv["meters_per_uv"] / wanted["tile_size_m"]
        material, details = shading.build(part.id, spec, wanted, repeat, uv["layer"])
        material["character_core_part"] = part.id
        report.update(material_id=chosen["material_id"] if chosen else "original", controls=chosen["controls"] if chosen
                      else {}, spec_category=spec["category"], **details)
        layers = slots.setdefault(obj.name, (obj, []))[1]
        layers.append((material, part.faces))
        reports[part.id] = report
    for obj, layers in slots.values():
        old = list(obj.data.materials)
        *_, index = mesh_arrays(obj)
        table = old + [m for m, _ in layers]
        for number, (_, faces) in enumerate(layers):
            index[faces] = len(old) + number
        used = np.unique(index)
        obj.data.materials.clear()
        for number in used:
            obj.data.materials.append(table[int(number)] if number < len(table) else None)
        obj.data.polygons.foreach_set("material_index", np.searchsorted(used, index).astype(np.int32))
        obj.data.update()
    return reports


def inherited(part, parts, defaults, current):
    """Material de partida de una subpieza: el de su raíz, o el importado que ya usan sus caras."""
    import numpy as np
    by_id, parent = {p.id: p for p in parts}, part
    while parent is not None:
        if parent.id in defaults:
            return defaults[parent.id]
        parent = by_id.get(parent.data.get("parent"))
    used = np.unique(current[part.faces])
    if len(used) != 1:
        raise Failure("MATERIAL_UNSUPPORTED", f"{part.id} mezcla {len(used)} materiales; elija una de sus subpiezas")
    slots = part.obj.data.materials
    material = slots[int(used[0])] if used[0] < len(slots) else None
    return shading.spec_from(material)


def face_counts(objects):
    """Caras por material asignado, leídas de la malla (sirve para verificar una instantánea)."""
    import numpy as np
    result = {}
    for obj in objects:
        *_, index = mesh_arrays(obj)
        for slot, count in zip(*np.unique(index, return_counts=True)):
            material = obj.data.materials[int(slot)] if slot < len(obj.data.materials) else None
            if material and material.get("character_core_part"):
                result[material["character_core_part"]] = {"faces": int(count), **shading.read(material)}
    return result


def native_parts(body, objects, items, regions):
    """Piezas del personaje propio. Su papel viene de los datos del sistema, no de un clasificador."""
    import numpy as np
    parts = body_regions(body, regions)
    for item in items:
        obj, instance = objects[item["instance_id"]], item["instance_id"]
        root = Part(f"p-{instance[2:]}", "instance", obj, np.arange(len(obj.data.polygons)),
                    source_name=item["asset_id"], slot_name=item["slot"], instance_id=instance)
        parts.append(root)
        if item["slot"] in ("upper", "outerwear", "lower", "full_body"):
            parts += split_components(root)
    return parts


def purge():
    import bpy
    for block in (bpy.data.materials, bpy.data.images):
        for item in [i for i in block if i.users == 0]:
            block.remove(item)
