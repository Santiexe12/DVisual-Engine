# SPDX-License-Identifier: GPL-3.0-or-later
"""Copia optimizada de una revisión: morphs, piel oculta, texturas, materiales, LOD y pesos. La fuente no se toca."""
import hashlib
from pathlib import Path

import bpy
import numpy as np

import audit
import parts
import rigging
import shading
from common import Failure, progress
from humanoid import map_bones

# fracción mínima de triángulos que se conserva en LOD0; lo que no aparece usa "default"
FLOOR = {"body": 0.3, "hair": 0.5, "eyes": 0.3, "teeth": 0.15, "tongue": 0.2, "eyebrows": 1.0, "default": 0.35}
SMALL = 300
PROTECT = {"head": 0.9, "hands": 0.45}
PROTECT_FACTOR = 0.001  # calibrado: más alto vacía brazos y piernas para salvar la cara
MARGIN = 4  # píxeles de separación en el atlas
SAMPLES = 3000


# --- mallas -------------------------------------------------------------------
def local_shape(obj):
    """Forma sin modificadores, en coordenadas propias del objeto."""
    world = parts.mesh_arrays(obj)[0]
    inverse = np.array(obj.matrix_world.inverted())
    parts._SHAPES.pop(obj.name, None)
    return world @ inverse[:3, :3].T + inverse[:3, 3]


def set_keys(obj, base, deltas):
    """Sustituye las shape keys por una base horneada y un morph por entrada."""
    if obj.data.shape_keys:
        obj.shape_key_clear()
    obj.data.vertices.foreach_set("co", base.astype(np.float32).ravel())
    if deltas:
        obj.shape_key_add(name="Basis", from_mix=False)
    for name, delta in deltas.items():
        key = obj.shape_key_add(name=name, from_mix=False)
        key.data.foreach_set("co", (base + delta).astype(np.float32).ravel())
        key.value = 0.0
    obj.data.update()


def read_keys(obj):
    keys = obj.data.shape_keys
    if not keys:
        return None, {}
    count = len(obj.data.vertices)

    def points(key):
        co = np.empty(count * 3, np.float32)
        key.data.foreach_get("co", co)
        return co.reshape(-1, 3).astype(np.float64)
    base = points(keys.reference_key)
    return base, {k.name: points(k) - base for k in keys.key_blocks if k != keys.reference_key}


def bake_body(body, expressions, load_targets):
    """Hornea la forma paramétrica y crea un morph por expresión completa."""
    for key in body.data.shape_keys.key_blocks if body.data.shape_keys else []:
        if key.name.startswith("expr_"):
            key.value = 0.0
    base, deltas = local_shape(body), {}
    for name, items in expressions.items():
        before = {k.name for k in body.data.shape_keys.key_blocks}
        load_targets(body, items)
        delta = local_shape(body) - base
        for key in [k for k in body.data.shape_keys.key_blocks if k.name not in before]:
            body.shape_key_remove(key)
        delta[np.linalg.norm(delta, axis=1) < 1e-6] = 0
        deltas[name] = delta
    set_keys(body, base, deltas)
    return {k: round(float(np.linalg.norm(d, axis=1).max()), 5) for k, d in deltas.items()}


def edit(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def delete_vertices(obj, doomed):
    """Borra con la herramienta de edición de Blender, que conserva shape keys, pesos y UV."""
    if not doomed.any():
        return
    edit(obj)
    obj.active_shape_key_index = 0
    mesh = obj.data
    mesh.polygons.foreach_set("select", np.zeros(len(mesh.polygons), bool))
    mesh.edges.foreach_set("select", np.zeros(len(mesh.edges), bool))
    mesh.vertices.foreach_set("select", doomed)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.context.tool_settings.mesh_select_mode = (True, False, False)
    bpy.ops.mesh.delete(type="VERT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.delete_loose()
    bpy.ops.object.mode_set(mode="OBJECT")
    if not len(mesh.polygons):
        raise Failure("GENERATION_FAILED", f"{obj.name} se quedaría sin caras")


def remove_hidden(body, mode):
    """Elimina auxiliares siempre; la piel tapada por la ropa, solo si el perfil lo pide."""
    count, helpers, covered = len(body.data.vertices), None, np.zeros(len(body.data.vertices), bool)
    for modifier in [m for m in body.modifiers if m.type == "MASK"]:
        group = body.vertex_groups.get(modifier.vertex_group)
        if group and modifier.show_viewport:
            member = np.zeros(count, bool)
            for vertex in body.data.vertices:
                member[vertex.index] = any(e.group == group.index and e.weight > modifier.threshold for e in vertex.groups)
            hidden = member if modifier.invert_vertex_group else ~member
            if modifier.name == "Hide helpers":
                helpers = hidden
            else:
                covered |= hidden
        body.modifiers.remove(modifier)
    helpers = np.zeros(count, bool) if helpers is None else helpers
    covered &= ~helpers
    doomed = helpers | covered if mode == "remove_in_export" else helpers
    delete_vertices(body, doomed)
    return {"mode": mode, "covered_skin_vertices": int(covered.sum()),
            "removed": int(covered.sum()) if mode == "remove_in_export" else 0,
            "note": "la revisión de origen conserva el cuerpo completo; se asume que la ropa sigue puesta"}


def protect(obj, native_regions, rig):
    """Grupo que reparte la reducción a favor de la cara y, en menor medida, de las manos."""
    weight = np.zeros(len(obj.data.vertices))
    if native_regions:
        for name, value in PROTECT.items():
            for polygon in parts.expand(native_regions[name], len(obj.data.polygons)):
                weight[list(obj.data.polygons[int(polygon)].vertices)] = value
    elif rig:
        from naming import bone_region
        index = {g.index: bone_region(g.name) for g in obj.vertex_groups}
        for vertex in obj.data.vertices:
            for element in vertex.groups:
                if element.weight > 0.5 and index.get(element.group) in PROTECT:
                    weight[vertex.index] = PROTECT[index[element.group]]
    if weight.any():
        group = obj.vertex_groups.new(name="cc_protect")
        for value in np.unique(weight[weight > 0]):
            group.add(np.flatnonzero(weight == value).tolist(), float(value), "REPLACE")


def triangulate(obj):
    """Fija las diagonales: si no, cada programa parte los cuadriláteros a su manera al deformarlos."""
    if audit.triangles_of(obj.data) == len(obj.data.polygons):
        return
    edit(obj)
    obj.active_shape_key_index = 0
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.quads_convert_to_tris(quad_method="BEAUTY", ngon_method="BEAUTY")
    bpy.ops.object.mode_set(mode="OBJECT")


def world_surface(obj):
    """Vértices en el mundo y triángulos de la malla evaluada."""
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    co = np.empty(len(mesh.vertices) * 3, np.float64)
    mesh.vertices.foreach_get("co", co)
    matrix = np.array(evaluated.matrix_world)
    mesh.calc_loop_triangles()
    tris = np.empty(len(mesh.loop_triangles) * 3, np.int32)
    mesh.loop_triangles.foreach_get("vertices", tris)
    evaluated.to_mesh_clear()
    return co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3], tris.reshape(-1, 3)


def tree_of(surface):
    from mathutils.bvhtree import BVHTree
    return BVHTree.FromPolygons(surface[0].tolist(), surface[1].tolist())


def sample(surface, count, seed=0):
    co, tris = surface
    a, b, c = (co[tris[:, i]] for i in range(3))
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    random = np.random.default_rng(seed)
    chosen = random.choice(len(tris), count, p=area / area.sum())
    u, v = random.random(count), random.random(count)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    return a[chosen] + (b - a)[chosen] * u[:, None] + (c - a)[chosen] * v[:, None]


def distances(points, tree):
    return np.array([tree.find_nearest(p)[3] or 0.0 for p in points.tolist()])


def deviation(reference, other):
    """Distancia entre superficies en ambos sentidos, en metros."""
    values = np.concatenate([distances(sample(other, SAMPLES), tree_of(reference)),
                             distances(sample(reference, SAMPLES), tree_of(other))])
    return {"median_m": round(float(np.median(values)), 6), "p95_m": round(float(np.percentile(values, 95)), 6),
            "max_m": round(float(values.max()), 6)}


def decimate(obj, target):
    """Colapso de aristas de Blender. Los morphs se retiran, se reduce la base y se transfieren por la superficie."""
    from mathutils import Vector
    from mathutils.interpolate import poly_3d_calc
    base, deltas = read_keys(obj)
    source = None
    if deltas:
        obj.shape_key_clear()
        obj.data.vertices.foreach_set("co", base.astype(np.float32).ravel())
        obj.data.update()
        obj.data.calc_loop_triangles()
        tris = np.empty(len(obj.data.loop_triangles) * 3, np.int32)
        obj.data.loop_triangles.foreach_get("vertices", tris)
        source = (base, tris.reshape(-1, 3))
    before = audit.triangles_of(obj.data)
    modifier = obj.modifiers.new("cc_decimate", "DECIMATE")
    modifier.ratio = min(1.0, target / before)
    if group := obj.vertex_groups.get("cc_protect"):
        modifier.vertex_group, modifier.invert_vertex_group, modifier.vertex_group_factor = \
            group.name, True, PROTECT_FACTOR
    edit(obj)
    bpy.ops.object.modifier_move_to_index(modifier=modifier.name, index=0)
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    if not deltas:
        return
    tree = tree_of(source)
    count = len(obj.data.vertices)
    co = np.empty(count * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float64)
    moved = {name: np.zeros((count, 3)) for name in deltas}
    for index, point in enumerate(co.tolist()):
        location, _, face, _ = tree.find_nearest(point)
        corners = source[1][face]
        shares = np.array(poly_3d_calc([Vector(base[c]) for c in corners], location))
        for name, delta in deltas.items():
            moved[name][index] = shares @ delta[corners]
    set_keys(obj, co, moved)


def limit_weights(obj, rig, limit):
    """Descarta las influencias menores y renormaliza. Devuelve cuánto peso se perdió."""
    vertex, group, weight = audit.weights_of(obj, rig)
    if not len(vertex):
        return {"affected_vertices": 0, "discarded_weight": 0.0, "max_discarded": 0.0}
    order = np.lexsort((-weight, vertex))
    vertex, group, weight = vertex[order], group[order], weight[order]
    start = np.searchsorted(vertex, vertex)
    extra = np.arange(len(vertex)) - start >= limit if limit else np.zeros(len(vertex), bool)
    for v, g in zip(vertex[extra].tolist(), group[extra].tolist()):
        obj.vertex_groups[g].remove([v])
    lost = np.bincount(vertex[extra], weight[extra]) if extra.any() else np.zeros(1)
    rigging.normalize(obj, rig)
    return {"affected_vertices": int((lost > 0).sum()), "discarded_weight": round(float(lost.sum()), 4),
            "max_discarded": round(float(lost.max()), 4)}


# --- UV, texturas y materiales --------------------------------------------------
def meshes_of(objects):
    return {o.data.name: o.data for o in objects}.values()


def uv_layer_of(mesh, name):
    return mesh.uv_layers.get(name) if name else next((u for u in mesh.uv_layers if u.active_render), None)


def loops_with(mesh, material):
    slots, totals = np.empty(len(mesh.polygons), np.int32), np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("material_index", slots)
    mesh.polygons.foreach_get("loop_total", totals)
    wanted = [i for i, m in enumerate(mesh.materials) if m == material]
    return np.repeat(np.isin(slots, wanted), totals)


def edit_uv(mesh, layer, chosen, function):
    uv = np.empty(len(layer.data) * 2, np.float32)
    layer.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    uv[chosen] = function(uv[chosen])
    layer.data.foreach_set("uv", uv.ravel())


def bake_tiling(objects):
    """Pasa la repetición de la textura a las UV de la copia: así no depende de extensiones del formato."""
    done = []
    for material in {m for o in objects for m in o.data.materials if m and m.use_nodes}:
        tree = material.node_tree
        images = [n for n in tree.nodes if n.type == "TEX_IMAGE"]
        mappings = [n.inputs["Vector"].links[0].from_node if n.inputs["Vector"].is_linked else None for n in images]
        if not mappings or not all(m and m.type == "MAPPING" and m.vector_type == "POINT" for m in mappings):
            continue
        values = {tuple(tuple(m.inputs[k].default_value) for k in ("Location", "Rotation", "Scale")) for m in mappings}
        source = mappings[0].inputs["Vector"].links[0].from_node if mappings[0].inputs["Vector"].is_linked else None
        if len(values) != 1 or source is None or source.type != "UVMAP":
            continue
        location, rotation, scale = values.pop()
        if any(abs(r) > 1e-6 for r in rotation):
            continue
        name = source.uv_map
        if any(uv_layer_of(mesh, name) is None for mesh in meshes_of(objects) if material.name in mesh.materials):
            continue
        if tuple(scale[:2]) != (1.0, 1.0) or any(location[:2]):
            for mesh in meshes_of(objects):
                if material.name in mesh.materials:
                    edit_uv(mesh, uv_layer_of(mesh, name), loops_with(mesh, material),
                            lambda uv: uv * np.array(scale[:2]) + np.array(location[:2]))
            done.append(material.name)
        for node, mapping in zip(images, mappings):
            tree.links.new(mapping.inputs["Vector"].links[0].from_socket, node.inputs["Vector"])
        for mapping in set(mappings):
            tree.nodes.remove(mapping)
    return sorted(done)


def area_resample(data, width, height):
    """Media exacta por área; correcta también cuando la reducción no es entera."""
    def along(values, count):
        size = values.shape[0]
        total = np.concatenate([np.zeros((1, *values.shape[1:])), np.cumsum(values, axis=0, dtype=np.float64)])
        edges = np.linspace(0, size, count + 1)
        whole = np.minimum(edges.astype(int), size - 1)
        at = total[whole] + (edges - whole)[:, None, None] * values[whole]
        return (np.diff(at, axis=0) * count / size).astype(np.float32)
    return along(along(data, height).swapaxes(0, 1), width).swapaxes(0, 1)


def resized(data, width, height, role, alpha):
    if data.shape[:2] == (height, width):
        return data
    if role == "color":
        linear = shading.to_linear(data[..., :3])
        if alpha:  # promedio premultiplicado: los bordes recortados no toman el color del fondo
            weight = data[..., 3:4]
            mixed = area_resample(np.concatenate([linear * weight, weight], 2), width, height)
            plain = area_resample(linear, width, height)
            solid = mixed[..., 3:4]
            color = np.where(solid > 1e-3, mixed[..., :3] / np.maximum(solid, 1e-3), plain)
            return np.concatenate([shading.to_srgb(color), solid], 2).astype(np.float32)
        color = shading.to_srgb(area_resample(linear, width, height))
        return np.concatenate([color, np.ones((height, width, 1))], 2).astype(np.float32)
    result = area_resample(data, width, height)
    if role == "normal":
        vector = result[..., :3] * 2 - 1
        vector /= np.maximum(np.linalg.norm(vector, axis=2, keepdims=True), 1e-6)
        result[..., :3] = (vector + 1) / 2
    return result


def write_image(data, path, quality=None):
    """Guarda PNG, o JPEG si se indica calidad, y devuelve la imagen cargada desde ese archivo."""
    height, width = data.shape[:2]
    image = bpy.data.images.new(path.stem, width, height, alpha=quality is None)
    image.pixels.foreach_set(np.clip(data, 0, 1).astype(np.float32).ravel())
    image.file_format = "PNG" if quality is None else "JPEG"
    path = path.with_suffix(".png" if quality is None else ".jpg")
    image.save(filepath=str(path), quality=quality or 90)
    bpy.data.images.remove(image)
    return bpy.data.images.load(str(path), check_existing=False), path


def safe_name(text):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in text)[:60]


def textures(materials, limit, quality, folder):
    """Una sola versión por imagen y uso, nunca ampliada, con el formato adecuado a su contenido."""
    folder.mkdir(parents=True, exist_ok=True)
    done, by_content, report = {}, {}, []
    for material in materials:
        alpha = audit.uses_alpha(material)
        for node, image, role in audit.material_images(material):
            key = (image.name, role, alpha and role == "color")
            if key not in done:
                width, height = image.size
                if not width or not height:
                    raise Failure("MATERIAL_MAP_MISSING", f"La textura {image.name} no tiene datos")
                factor = min(1.0, (limit or max(width, height)) / max(width, height))
                size = max(1, round(width * factor)), max(1, round(height * factor))
                data = shading.pixels(image)
                opaque = not key[2]
                small = resized(data, *size, role, key[2])
                space, path = image.colorspace_settings.name, folder / f"{safe_name(material.name)}_{role}"
                if role != "color":
                    small = small.copy()
                    small[..., 3] = 1.0
                new, note = None, None
                if role == "color" and opaque and quality:
                    new, file = write_image(small, path, quality)
                    error = float(np.mean((shading.pixels(new)[..., :3] - np.clip(small[..., :3], 0, 1)) ** 2))
                    ratio = 99.0 if error <= 0 else -10 * float(np.log10(error))
                    note = f"JPEG {quality}, PSNR {ratio:.1f} dB"
                    if ratio < 32:
                        bpy.data.images.remove(new)
                        file.unlink()
                        new, note = None, f"PNG: JPEG daba solo {ratio:.1f} dB"
                if new is None:
                    new, file = write_image(small, path)
                digest = hashlib.sha256(file.read_bytes() + space.encode()).hexdigest()
                if digest in by_content:
                    bpy.data.images.remove(new)
                    file.unlink()
                    new = by_content[digest]
                else:
                    new.colorspace_settings.name = space
                    new.name = file.stem
                    by_content[digest] = new
                    report.append({"image": new.name, "role": role, "from": [width, height], "to": list(size),
                                   "bytes": file.stat().st_size, "encoding": note or "PNG sin pérdida"})
                done[key] = new
            node.image = done[key]
    return report


def signature(material):
    if not shading.principled(material) or any(n.type == "GROUP" and "Occlusion" not in n.inputs
                                               for n in material.node_tree.nodes):
        return None
    values = shading.read(material)["nodes"]
    if any("unrecognized" in v for v in values.values()):
        return None
    images = sorted((role, image.name) for _, image, role in audit.material_images(material))
    return repr((values, images, material.use_backface_culling, getattr(material, "surface_render_method", None)))


def replace_materials(objects, mapping):
    for mesh in meshes_of(objects):
        if not any(m in mapping for m in mesh.materials):
            continue
        final = [mapping.get(m, m) for m in mesh.materials]
        unique = list(dict.fromkeys(final))
        slots = np.empty(len(mesh.polygons), np.int32)
        mesh.polygons.foreach_get("material_index", slots)
        table = np.array([unique.index(m) for m in final], np.int32)
        mesh.materials.clear()
        for material in unique:
            mesh.materials.append(material)
        mesh.polygons.foreach_set("material_index", table[slots])
        mesh.update()


def used_materials(objects):
    found = {}
    for mesh in meshes_of(objects):
        slots = np.empty(len(mesh.polygons), np.int32)
        mesh.polygons.foreach_get("material_index", slots)
        for slot in np.unique(slots):
            if slot < len(mesh.materials) and mesh.materials[int(slot)]:
                found[mesh.materials[int(slot)].name] = mesh.materials[int(slot)]
    return [found[k] for k in sorted(found)]


def consolidate(objects):
    """Une materiales idénticos en parámetros y texturas."""
    groups, mapping = {}, {}
    for material in used_materials(objects):
        if key := signature(material):
            groups.setdefault(key, []).append(material)
    for same in groups.values():
        for other in same[1:]:
            mapping[other] = same[0]
            same[0]["cc_parts"] = same[0].get("cc_parts", same[0].name) + "," + other.get("cc_parts", other.name)
    if mapping:
        replace_materials(objects, mapping)
    return {o.name: k.name for o, k in mapping.items()}


def atlas(objects, limit, roles):
    """Atlas de materiales compatibles: mismo modo alfa, UV dentro de 0..1 y sin piel, ojos ni texturas repetidas."""
    groups, skipped = {}, {}
    for material in used_materials(objects):
        role = roles.get(material.get("character_core_part", ""), "unknown")
        reason, spec = None, None
        if role in ("body_skin", "head_skin", "hands", "eyes"):
            reason = "piel y ojos conservan su propia textura"
        else:
            try:
                spec = shading.spec_from(material)
            except Failure as exc:
                reason = str(exc)
        if spec and "base_color" not in spec["maps"]:
            reason = "sin textura de color"
        if spec and not reason:
            for mesh in meshes_of(objects):
                if material.name in mesh.materials and (chosen := loops_with(mesh, material)).any():
                    layer = uv_layer_of(mesh, None)
                    uv = np.empty(len(layer.data) * 2, np.float32)
                    layer.data.foreach_get("uv", uv)
                    uv = uv.reshape(-1, 2)[chosen]
                    if uv.min() < -0.002 or uv.max() > 1.002:
                        reason = "las UV salen de 0..1 (textura repetida)"
        if reason:
            skipped[material.name] = reason
        else:
            groups.setdefault(spec["alpha_mode"], []).append((material, spec))
    built = []
    for mode, members in sorted(groups.items()):
        if len(members) < 2:
            skipped.update({m.name: f"único con modo alfa {mode}" for m, _ in members})
            continue
        columns = int(np.ceil(np.sqrt(len(members))))
        rows = int(np.ceil(len(members) / columns))
        cell = (limit or 4096) // columns
        inner = cell - 2 * MARGIN
        kinds = {k for _, s in members for k in s["maps"]}
        shape = (cell * rows, cell * columns, 4)
        sheets = {"base_color": np.zeros(shape, np.float32), "orm": np.ones(shape, np.float32)}
        if "normal" in kinds:
            sheets["normal"] = np.tile(np.array([0.5, 0.5, 1, 1], np.float32), (*shape[:2], 1))
        for number, (material, spec) in enumerate(members):
            row, column = divmod(number, columns)
            place = np.s_[row * cell:(row + 1) * cell, column * cell:(column + 1) * cell]
            maps = spec["maps"]

            def tile(kind, role, alpha=False):
                data = resized(shading.pixels(maps[kind]["image"]), inner, inner, role, alpha)
                return np.pad(data, ((MARGIN, MARGIN), (MARGIN, MARGIN), (0, 0)), mode="edge").copy()
            color = tile("base_color", "color", mode != "OPAQUE")
            factor = np.array(spec.get("base_color_factor", [1, 1, 1]))
            color[..., :3] = shading.to_srgb(shading.to_linear(color[..., :3]) * factor)
            sheets["base_color"][place] = color
            for channel, kind in ((0, "ao"), (1, "roughness"), (2, "metallic")):
                if kind in maps:
                    value = tile(kind, "data")[..., maps[kind]["channel"]] * spec.get(f"{kind}_factor", 1.0)
                else:
                    value = 1.0 if kind == "ao" else spec[kind]
                sheets["orm"][place + (channel,)] = value
            if "normal" in maps:
                vector = tile("normal", "normal")[..., :3] * 2 - 1
                vector[..., :2] *= spec.get("normal_factor", 1.0)
                vector /= np.linalg.norm(vector, axis=2, keepdims=True)
                sheets["normal"][place + (np.s_[:3],)] = (vector + 1) / 2
            for mesh in meshes_of(objects):
                if material.name in mesh.materials:
                    layer = uv_layer_of(mesh, None)
                    layer.name = "UVMap"
                    offset = np.array([column * cell + MARGIN, row * cell + MARGIN])
                    edit_uv(mesh, layer, loops_with(mesh, material), lambda uv: (np.clip(uv, 0, 1) * inner + offset)
                            / np.array([shape[1], shape[0]]))
        name = f"atlas_{mode.lower()}"
        images = {k: shading.new_image(f"{name}_{k}", v, "sRGB" if k == "base_color" else "Non-Color")
                  for k, v in sheets.items()}
        orm = images["orm"]
        spec = {"category": "other", "base_color": [1, 1, 1], "roughness": 1, "metallic": 0, "alpha_mode": mode,
                "maps": {"base_color": {"image": images["base_color"]}, "roughness": {"image": orm, "channel": 1},
                         "metallic": {"image": orm, "channel": 2}}}
        if "ao" in kinds:
            spec["maps"]["ao"] = {"image": orm, "channel": 0}
        if "normal" in kinds:
            spec["maps"]["normal"] = {"image": images["normal"]}
        material, _ = shading.build(name, spec, parts.NEUTRAL, 1.0, "UVMap")
        material["cc_parts"] = ",".join(m.get("cc_parts", m.get("character_core_part", m.name)) for m, _ in members)
        replace_materials(objects, {m: material for m, _ in members})
        built.append({"material": name, "merged": [m.name for m, _ in members], "size": [shape[1], shape[0]],
                      "cell_px": cell, "margin_px": MARGIN,
                      "loss": "cada material pasa a una celda de menor resolución y deja de editarse por separado"})
    bake_tiling(objects)
    return {"built": built, "skipped": skipped}


# --- proceso completo -----------------------------------------------------------
def slot_kind(role):
    return {"body_skin": "body", "head_skin": "body", "hair": "hair", "eyes": "eyes", "teeth": "teeth",
            "tongue": "tongue", "eyebrows": "eyebrows"}.get(role, "default")


def allocate(objects, kinds, target, scale=1.0):
    """Triángulos por malla: misma proporción para todas, sin bajar del mínimo de cada tipo."""
    count = {o.name: audit.triangles_of(o.data) for o in objects}
    floor = {n: c if c < SMALL else c * FLOOR[kinds[n]] * (scale if kinds[n] != "eyebrows" else 1.0)
             for n, c in count.items()}
    if target is None or sum(count.values()) <= target:
        return {n: c for n, c in count.items()}, True
    low, high = 0.0, 1.0
    for _ in range(40):
        ratio = (low + high) / 2
        if sum(max(floor[n], c * ratio) for n, c in count.items()) > target:
            high = ratio
        else:
            low = ratio
    return {n: int(max(floor[n], c * low)) for n, c in count.items()}, sum(floor.values()) <= target


def duplicate(obj, suffix):
    copy = obj.copy()
    copy.data = obj.data.copy()
    if copy.data.shape_keys:
        copy.data.shape_keys.animation_data_clear()
    bpy.context.scene.collection.objects.link(copy)
    copy.name = copy.data.name = obj.name + suffix
    return copy


def rest(rig):
    from mathutils import Matrix
    if rig:
        rig.animation_data_clear()
        for bone in rig.pose.bones:
            bone.matrix_basis = Matrix.Identity(4)
        bpy.context.view_layer.update()


def run(request, load_targets):
    """request: blend, kind, profile, roles, names, semantic, poses, expressions, body_regions, out_dir."""
    profile, out = request["profile"], Path(request["out_dir"])
    objects = sorted((o for o in bpy.data.objects if o.type == "MESH" and len(o.data.polygons)), key=lambda o: o.name)
    rigs = [r for r in {audit.armature_of(o) for o in objects} if r]
    if len(rigs) > 1:
        raise Failure("UNSUPPORTED_TOPOLOGY", "El modelo tiene varios esqueletos; no se puede optimizar en conjunto")
    rig, warnings, result = rigs[0] if rigs else None, [], {}
    rest(rig)
    if request["semantic"] is None:
        request["semantic"] = map_bones([b.name for b in rig.data.bones]) if rig else {}
    parts._SHAPES.clear()
    before = audit.audit(objects)
    result["before"] = before
    if request["only_audit"]:
        return result
    parts_of = {}
    for obj in objects:
        key = obj.get("character_core_instance") or obj.get("character_core_object") or "body"
        info = request["names"][key]
        obj.name = obj.data.name = info["name"]
        parts_of[obj.name] = info
        if obj.data.users > 1:
            obj.data = obj.data.copy()
    kinds = {o.name: slot_kind(parts_of[o.name]["role"]) for o in objects}
    body = next((o for o in objects if o.get("character_core") == "body"), None)
    progress(0.25, "job.preparing_copy", "Preparando la copia")
    if body:
        protect(body, request["body_regions"] if profile["protect_face"] else None, None)
        result["morphs"] = bake_body(body, request["expressions"] if profile["morphs"] else {}, load_targets)
        result["hidden_body"] = remove_hidden(body, profile["hidden_body"])
    else:
        for obj in objects:
            if profile["protect_face"]:
                protect(obj, None, rig)
            if not profile["morphs"] and obj.data.shape_keys:
                base, _ = read_keys(obj)
                set_keys(obj, base, {})
                warnings.append(f"{obj.name}: morphs retirados por elección del perfil")
    result["baked_tiling"] = bake_tiling(objects)
    progress(0.35, "job.optimizing_materials", "Texturas y materiales")
    roles = {info["part_id"]: info["role"] for info in request["names"].values()} | request["roles"]
    result["atlas"] = atlas(objects, profile["max_texture"], roles) if profile["atlas"] else None
    parts.purge()
    result["textures"] = textures(used_materials(objects), profile["max_texture"], profile["jpeg_quality"], out / "textures")
    result["merged_materials"] = consolidate(objects)
    parts.purge()

    progress(0.55, "job.building_lods", "Niveles de detalle")
    ceiling = profile["triangles"][1] if profile["triangles"] else None
    source = {o.name: duplicate(o, "__source") for o in objects}
    levels = {0: list(objects)}
    wanted, reachable = allocate(objects, kinds, ceiling)
    if not reachable:
        warnings.append("no se alcanza la meta de triángulos sin bajar del mínimo que protege cada malla")

    def reduce(items, plan):
        for obj in items:
            name = obj.name.rsplit("_LOD", 1)[0]
            current = audit.triangles_of(obj.data)
            if plan[name] < current * 0.98:
                decimate(obj, plan[name])
    reduce(objects, wanted)
    first = sum(audit.triangles_of(o.data) for o in objects)
    for number, ratio in enumerate(profile["lods"], 1):  # siempre desde la copia sin reducir, nunca encadenado
        copies = [duplicate(source[o.name], f"_LOD{number}") for o in objects]
        for copy, obj in zip(copies, objects):
            copy.name = copy.data.name = f"{obj.name}_LOD{number}"
        if number == len(profile["lods"]) and not profile["morphs_last_lod"]:
            for copy in copies:
                if copy.data.shape_keys:
                    base, _ = read_keys(copy)
                    set_keys(copy, base, {})
                    warnings.append(f"{copy.name}: sin morphs en el último nivel (declarado en el perfil)")
        plan, enough = allocate([source[o.name] for o in objects], {f"{k}__source": v for k, v in kinds.items()},
                                first * ratio, ratio)
        if not enough:
            warnings.append(f"LOD{number}: no llega al {ratio:.0%} de LOD0 sin bajar del mínimo de cada malla")
        reduce(copies, {k.removesuffix("__source"): v for k, v in plan.items()})
        levels[number] = copies
    everything = [o for items in levels.values() for o in items]
    result["weights"] = {}
    for obj in everything:
        if group := obj.vertex_groups.get("cc_protect"):
            obj.vertex_groups.remove(group)
        triangulate(obj)
        obj.data.validate()
        if rig and audit.armature_of(obj):
            result["weights"][obj.name] = limit_weights(obj, rig, profile["max_influences"])
            if missing := rigging.weight_report(obj, rig)["unweighted"]:
                warnings.append(f"{obj.name}: {missing} vértices sin peso; no se asignan a ningún hueso")
    for copy in source.values():
        if group := copy.vertex_groups.get("cc_protect"):
            copy.vertex_groups.remove(group)

    progress(0.75, "job.measuring", "Midiendo la diferencia con el original")
    expected, metrics = {}, {n: {} for n in levels}
    for pose in ["rest", *(request["poses"] if rig else {})]:
        rest(rig)
        if pose != "rest":
            try:
                rigging.apply_pose(rig, request["semantic"], request["poses"][pose])
            except KeyError as exc:
                warnings.append(f"pose {pose} no evaluada: falta {exc}")
                continue
            bpy.context.view_layer.update()
        reference = {n: world_surface(o) for n, o in source.items()}
        for number, items in levels.items():
            surfaces = {o.name.rsplit("_LOD", 1)[0]: world_surface(o) for o in items}
            metrics[number][pose] = {n: deviation(reference[n], s) for n, s in surfaces.items()}
            offset, co, tris = 0, [], []
            for points, faces in surfaces.values():
                co.append(points)
                tris.append(faces + offset)
                offset += len(points)
            whole = (np.concatenate(co), np.concatenate(tris))
            expected[f"{number}_{pose}"] = sample(whole, SAMPLES)
            expected[f"{number}_{pose}_box"] = np.stack([whole[0].min(axis=0), whole[0].max(axis=0)])
    rest(rig)
    for copy in source.values():
        bpy.data.objects.remove(copy)
    bpy.ops.file.pack_all()
    result["levels"] = [{"level": n, "audit": audit.audit(items), "deviation": metrics[n],
                         "objects": [o.name for o in items]} for n, items in levels.items()]
    result["deviation_method"] = f"{SAMPLES} puntos por sentido y malla, semilla 0, contra la copia sin reducir"
    np.savez_compressed(out / "expected.npz", **{k: v.astype(np.float32) for k, v in expected.items()})
    if rig:
        described = rigging.describe(rig, request["rig_profile"], request["semantic"], objects[0], None)
        result["rig"] = {"profile": request["rig_profile"], "semantic": request["semantic"],
                         "bones": described["bones"], "weights": result["weights"]}
    for obj in everything:
        obj["cc_level"] = int(obj.name.rsplit("_LOD", 1)[1]) if "_LOD" in obj.name else 0
        info = parts_of[obj.name.rsplit("_LOD", 1)[0]]
        obj["cc_part"], obj["cc_role"] = info["part_id"], info["role"]
    result["warnings"] = warnings
    parts.purge()
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "optimized.blend"), compress=True)
    return result
