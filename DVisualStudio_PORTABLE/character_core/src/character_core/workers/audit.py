# SPDX-License-Identifier: GPL-3.0-or-later
"""Métricas y defectos de un conjunto de mallas. No modifica nada ni estima fotogramas por segundo."""
import bpy
import numpy as np

import shading


def material_images(material):
    """[(nodo, imagen, función)] con función color, normal o data."""
    found = []
    if not material or not material.use_nodes:
        return found
    for node in material.node_tree.nodes:
        if node.type != "TEX_IMAGE" or not node.image:
            continue
        targets = [link.to_node.type for output in node.outputs for link in output.links]
        role = "normal" if "NORMAL_MAP" in targets else \
            "color" if node.image.colorspace_settings.name == "sRGB" else "data"
        found.append((node, node.image, role))
    return found


def uses_alpha(material):
    shader = shading.principled(material)
    return bool(shader and (shader.inputs["Alpha"].is_linked or shader.inputs["Alpha"].default_value < 1))


def weights_of(obj, rig):
    """Matriz dispersa en tres vectores: vértice, hueso y peso, solo de huesos deformadores."""
    deform = {b.name for b in rig.data.bones if b.use_deform} if rig else set()
    valid = {g.index for g in obj.vertex_groups if g.name in deform}
    rows = [(v.index, e.group, e.weight) for v in obj.data.vertices for e in v.groups if e.group in valid and e.weight > 0]
    if not rows:
        return np.empty(0, int), np.empty(0, int), np.empty(0)
    a, b, c = zip(*rows)
    return np.array(a), np.array(b), np.array(c)


def armature_of(obj):
    return next((m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object), None)


def triangles_of(mesh):
    totals = np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("loop_total", totals)
    return int((totals - 2).sum())


def export_vertices(mesh):
    """Vértices tras partir por normal, UV y material, como hacen los formatos de juego."""
    count = len(mesh.loops)
    if not count:
        return 0
    vertex = np.empty(count, np.int32)
    mesh.loops.foreach_get("vertex_index", vertex)
    normals = np.empty(count * 3, np.float32)
    mesh.corner_normals.foreach_get("vector", normals)
    columns = [vertex[:, None], np.round(normals.reshape(-1, 3) * 1e3).astype(np.int64)]
    for layer in mesh.uv_layers:
        uv = np.empty(count * 2, np.float32)
        layer.data.foreach_get("uv", uv)
        columns.append(np.round(np.nan_to_num(uv.reshape(-1, 2)) * 1e5).astype(np.int64))
    slots, totals = np.empty(len(mesh.polygons), np.int32), np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("material_index", slots)
    mesh.polygons.foreach_get("loop_total", totals)
    columns.append(np.repeat(slots, totals)[:, None])
    return len(np.unique(np.concatenate(columns, 1), axis=0))


def audit(objects):
    """Evalúa cada malla con sus modificadores visibles, tal como se vería."""
    graph = bpy.context.evaluated_depsgraph_get()
    total = {"objects": len(objects), "vertices": 0, "triangles": 0, "primitives": 0, "export_vertices_estimate": 0}
    skin = {"unweighted_vertices": 0, "max_influences": 0, "mean_influences": 0.0}
    problems, details, materials, low, high = [], [], {}, [], []
    influence_sum = influence_count = morphs = parametric = 0
    rigs = {}
    for obj in objects:
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
        co = np.empty(len(mesh.vertices) * 3, np.float64)
        mesh.vertices.foreach_get("co", co)
        matrix = np.array(evaluated.matrix_world)
        co = co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        slots = np.empty(len(mesh.polygons), np.int32)
        mesh.polygons.foreach_get("material_index", slots)
        area = np.empty(len(mesh.polygons), np.float32)
        mesh.polygons.foreach_get("area", area)
        used = np.unique(slots)
        triangles, corners = triangles_of(mesh), export_vertices(mesh)
        keys = obj.data.shape_keys
        names = [k.name for k in keys.key_blocks[1:]] if keys else []
        if obj.get("character_core") == "body" and "cc_level" not in obj and any(n.startswith("$md") for n in names):
            parametric, names = len([n for n in names if not n.startswith("expr_")]), []
        degenerate = int((area <= 1e-12).sum())
        for value, text in ((not np.isfinite(co).all(), "coordenadas no finitas"),
                            (degenerate, f"{degenerate} caras degeneradas"),
                            (not mesh.uv_layers, "sin UV"),
                            (any(abs(s - 1) > 1e-4 for s in obj.matrix_world.to_scale()), "escala de objeto sin aplicar")):
            if value:
                problems.append({"object": obj.name, "problem": text})
        rig = armature_of(obj)
        if rig:
            rigs[rig.name] = rig
            vertex, _, _ = weights_of(obj, rig)
            counts = np.bincount(vertex, minlength=len(obj.data.vertices))
            hidden = len(obj.data.vertices) - len(mesh.vertices)  # las auxiliares ocultas no cuentan como defecto
            skin["unweighted_vertices"] += max(0, int((counts == 0).sum()) - hidden)
            skin["max_influences"] = max(skin["max_influences"], int(counts.max(initial=0)))
            influence_sum, influence_count = influence_sum + int(counts.sum()), influence_count + int((counts > 0).sum())
        for slot in used:
            material = obj.data.materials[int(slot)] if slot < len(obj.data.materials) else None
            if material:
                materials[material.name] = material
            else:
                problems.append({"object": obj.name, "problem": "caras sin material"})
        if len(co):
            low.append(co.min(axis=0))
            high.append(co.max(axis=0))
        morphs += len(names)
        details.append({"object": obj.name, "vertices": len(mesh.vertices), "triangles": triangles,
                        "export_vertices_estimate": corners, "primitives": len(used), "morphs": names,
                        "uv_layers": len(mesh.uv_layers)})
        total["vertices"] += len(mesh.vertices)
        total["triangles"] += triangles
        total["primitives"] += len(used)
        total["export_vertices_estimate"] += corners
        evaluated.to_mesh_clear()
    skin["mean_influences"] = round(influence_sum / influence_count, 3) if influence_count else 0.0
    textures = {}
    for material in materials.values():
        for node, image, role in material_images(material):
            if not image.has_data and not image.packed_file and not image.size[0]:
                problems.append({"object": material.name, "problem": f"textura ausente: {image.name}"})
                continue
            stored = image.packed_file.size if image.packed_file else 0
            width, height = image.size
            textures[image.name] = {"name": image.name, "role": role, "size": [width, height],
                                    "format": image.file_format, "channels": image.channels, "stored_bytes": stored,
                                    "gpu_bytes_estimate": int(width * height * 4 * 4 / 3)}
    deform = sum(sum(b.use_deform for b in r.data.bones) for r in rigs.values())
    bones = sum(len(r.data.bones) for r in rigs.values())
    size = (np.max(high, axis=0) - np.min(low, axis=0)) if low else np.zeros(3)
    return {**total, "materials": len(materials), "transparent_materials": sorted(
        n for n, m in materials.items() if uses_alpha(m)), "textures": sorted(textures.values(), key=lambda t: t["name"]),
        "texture_stored_bytes": sum(t["stored_bytes"] for t in textures.values()),
        "texture_gpu_bytes_estimate": sum(t["gpu_bytes_estimate"] for t in textures.values()),
        "bones": {"total": bones, "deform": deform, "control": bones - deform}, "skin": skin, "morph_targets": morphs,
        "parametric_shape_keys": parametric,
        "dimensions_m": [round(float(v), 5) for v in size], "problems": problems, "by_object": details,
        "notes": ["memoria de GPU: RGBA8 sin comprimir con mipmaps", "las submallas indican posibles llamadas de "
                  "dibujo; no son una medición en un motor"]}
