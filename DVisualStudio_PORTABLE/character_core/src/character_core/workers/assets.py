# SPDX-License-Identifier: GPL-3.0-or-later
"""Prendas y accesorios dentro de Blender: ajuste .mhclo de MPFB2, mallas externas y diagnóstico."""
import math
from pathlib import Path

from common import Failure, body_shape, coordinates, master_shape, only_modifiers, service, drop_outside_images
import rigging

CLOTHING = {"upper", "outerwear", "lower", "full_body", "footwear", "headwear", "accessory"}
TYPES = {"eyes": "Eyes", "eyebrows": "Eyebrows", "eyelashes": "Eyelashes", "teeth": "Teeth", "tongue": "Tongue",
         "hair": "Hair"}
UNITS = {"m": 1.0, "dm": 0.1, "cm": 0.01, "mm": 0.001}
MAX_VERTICES = 200_000


def import_mesh(path, unit=None, up="Y"):
    """OBJ, GLB o FBX a un solo objeto de malla, sin ejecutar scripts ni conservar sus materiales OBJ."""
    import bpy
    before = set(bpy.data.objects)
    suffix = Path(path).suffix.lower()
    try:
        if suffix == ".obj":
            bpy.ops.wm.obj_import(filepath=str(path), up_axis=up, forward_axis="NEGATIVE_Z" if up == "Y" else "Y")
        elif suffix == ".glb":
            bpy.ops.import_scene.gltf(filepath=str(path))
        elif suffix == ".fbx":
            bpy.ops.import_scene.fbx(filepath=str(path), use_anim=False)
        else:
            raise Failure("ASSET_CORRUPT", f"Formato no admitido: {suffix}")
    except RuntimeError as exc:
        raise Failure("ASSET_CORRUPT", f"Blender no pudo importar la malla: {exc}") from exc
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH" and len(o.data.polygons)]
    if not meshes or sum(len(o.data.vertices) for o in meshes) > MAX_VERTICES:
        raise Failure("ASSET_CORRUPT", "Sin polígonos o con demasiados vértices (máximo 200.000)")
    bpy.context.view_layer.update()
    for obj in meshes:  # hornear transformaciones y soltar armaduras importadas
        matrix = obj.matrix_world.copy()
        obj.parent = None
        obj.modifiers.clear()
        obj.data.transform(matrix)
        obj.matrix_world.identity()
    for obj in new:
        if obj not in meshes:
            bpy.data.objects.remove(obj)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    result = bpy.context.view_layer.objects.active
    if suffix == ".obj":
        scale = UNITS[unit or "m"]
        from mathutils import Matrix
        result.data.transform(Matrix.Scale(scale, 4))
    drop_outside_images(Path(path).parent)
    return result


def flat_material(obj, color, name):
    import bpy
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    shader = material.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = 0.6
    material.diffuse_color = (*color, 1.0)
    obj.data.materials.clear()
    obj.data.materials.append(material)


def attach_mhclo(body, item):
    human = service("services.humanservice", "HumanService")
    folder = Path(item["folder"])
    obj = human.add_mhclo_asset(str(folder / item["mhclo"]), body, asset_type=TYPES.get(item["slot"], "Clothes"),
                                subdiv_levels=0, material_type="NONE")  # el material lo construye shading.py
    obj.data.materials.clear()
    return obj


def check_delete_mask(body, obj, modifiers):
    """Desactiva la máscara del recurso si oculta piel lejos de la prenda (datos defectuosos)."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    garment, faces, _ = coordinates(obj)
    tree = BVHTree.FromPolygons([Vector(v) for v in garment], faces)
    skin = master_shape(body)
    hidden, stray = 0, 0
    # solo cuenta la piel: las máscaras también listan vértices auxiliares, que nunca se ven
    visible = set(visible_indices(body))
    for modifier in modifiers:
        group = body.vertex_groups[modifier.vertex_group].index
        for vertex in body.data.vertices:
            if vertex.index in visible and any(e.group == group and e.weight > 0 for e in vertex.groups):
                hidden += 1
                stray += tree.find_nearest(Vector(skin[vertex.index]), 0.06)[0] is None
    applied = stray <= 0.05 * hidden
    if not applied:
        for modifier in modifiers:
            modifier.show_viewport = modifier.show_render = False
    return {"vertices": hidden, "far_from_garment": stray, "applied": applied}


def transfer_weights(body, obj, rig):
    """Cada vértice toma los pesos del vértice corporal visible más cercano."""
    from mathutils.kdtree import KDTree
    coords = body_shape(body)[0]
    visible = visible_indices(body)
    tree = KDTree(len(coords))
    for position, co in enumerate(coords):
        tree.insert(co, position)
    tree.balance()
    names = {g.index: g.name for g in body.vertex_groups if g.name in rig.data.bones}
    matrix = obj.matrix_world
    for vertex in obj.data.vertices:
        source = body.data.vertices[visible[tree.find(matrix @ vertex.co)[1]]]
        for element in source.groups:
            if element.group in names and element.weight > 0:
                group = obj.vertex_groups.get(names[element.group]) or obj.vertex_groups.new(name=names[element.group])
                group.add([vertex.index], element.weight, "REPLACE")
    modifier = obj.modifiers.new("Armature", "ARMATURE")
    modifier.object = rig
    rigging.normalize(obj, rig)


def visible_indices(body):
    """Índices maestros de los vértices del cuerpo (sin auxiliares), en el orden de la malla evaluada."""
    group = body.vertex_groups["body"].index
    return [v.index for v in body.data.vertices if any(e.group == group and e.weight > 0 for e in v.groups)]


def attach_mesh(body, rig, semantic, item):
    from mathutils import Euler, Matrix, Vector
    obj = import_mesh(Path(item["folder"]) / item["mesh"], item["unit"], item["up"])
    transform = item["transform"]
    obj.data.transform(Matrix.LocRotScale(Vector(transform["offset"]),
                                          Euler([math.radians(a) for a in transform["rotation_deg"]]),
                                          Vector([transform["scale"]] * 3)))
    if not obj.data.materials:
        flat_material(obj, (0.5, 0.5, 0.5), obj.name)
    # las coordenadas importadas son las del mundo con los pies en z=0
    bind = item["bind"]
    root = rig or body
    obj.parent = root
    obj.data.transform(Matrix.Translation(-root.location))
    if bind == "weights":
        if not rig:
            raise Failure("RIG_INCOMPLETE", "Transferir pesos requiere un esqueleto")
        transfer_weights(body, obj, rig)
    elif bind.startswith("bone:"):
        if not rig or semantic.get(bind[5:]) not in rig.data.bones:
            raise Failure("RIG_INCOMPLETE", f"No existe el hueso {bind[5:]}")
        group = obj.vertex_groups.new(name=semantic[bind[5:]])
        group.add(range(len(obj.data.vertices)), 1.0, "REPLACE")
        modifier = obj.modifiers.new("Armature", "ARMATURE")
        modifier.object = rig
    return obj


def hide_under(body, obj, instance):
    """Oculta (máscara reversible) la piel que queda justo debajo de la prenda."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    garment, faces, _ = coordinates(obj)
    tree = BVHTree.FromPolygons([Vector(v) for v in garment], faces)
    skin, body_faces, _ = body_shape(body)
    normals = vertex_normals(skin, body_faces)
    visible = visible_indices(body)
    covered = [visible[i] for i, (co, normal) in enumerate(zip(skin, normals))
               if tree.ray_cast(Vector(co) - Vector(normal) * 0.004, Vector(normal), 0.04)[0] is not None]
    name = f"cc_hide_{instance}"
    body.vertex_groups.new(name=name).add(covered, 1.0, "REPLACE")
    modifier = body.modifiers.new(name, "MASK")
    modifier.vertex_group, modifier.invert_vertex_group = name, True
    return len(covered)


def vertex_normals(coords, faces):
    import numpy as np
    normals = np.zeros_like(coords)
    for face in faces:
        a, b, c = coords[list(face[:3])]
        normals[list(face)] += np.cross(b - a, c - a)
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    return normals / np.where(length == 0, 1, length)


def intersections(body, obj):
    """Muestrea los vértices de la prenda que quedan más de 3 mm dentro de la piel visible. Aproximado."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    # la distancia se mide al cuerpo entero: una prenda puede ocultar toda la piel que cubre
    skin, faces, _ = body_shape(body)
    with only_modifiers(body, lambda m: m.type == "MASK"):
        shown, _, _ = coordinates(body)
    visible = {tuple(v) for v in shown.round(6).tolist()}
    keys = [tuple(v) in visible for v in skin.round(6).tolist()]
    seen = [all(keys[i] for i in face) for face in faces]
    tree = BVHTree.FromPolygons([Vector(v) for v in skin], faces)
    garment = coordinates(obj)[0]
    low, high = skin[:, 2].min(), skin[:, 2].max()
    inside, far, regions = 0, 0, {}
    for co in garment:
        point, normal, face, distance = tree.find_nearest(Vector(co), 0.12)
        if point is None:
            far += 1
        elif distance > 0.003 and seen[face] and (Vector(co) - point).dot(normal) < 0:
            inside += 1
            level = (co[2] - low) / (high - low)
            region = "pies" if level < 0.08 else "piernas" if level < 0.5 else "torso" if level < 0.82 else "cabeza"
            regions[region] = regions.get(region, 0) + 1
    share, detached = inside / max(len(garment), 1), far / max(len(garment), 1)
    status = "intersection_warning" if share > 0.05 else "detached_warning" if detached > 0.5 \
        else "no_major_intersection_detected"
    return {"method": "vértices de la prenda >3 mm bajo la piel visible, en reposo; aproximado",
            "samples": len(garment), "inside": inside, "inside_share": round(share, 4), "regions": regions,
            "far_share": round(detached, 4), "status": status}


def attach_all(body, rig, semantic, items):
    """Añade las instancias en orden. Devuelve {instance_id: objeto} y sus informes."""
    objects, reports = {}, {}
    for item in items:
        previous = {m.name for m in body.modifiers}
        obj = attach_mhclo(body, item) if item["kind"] == "mhclo" else attach_mesh(body, rig, semantic, item)
        masks = [m for m in body.modifiers if m.type == "MASK" and m.name not in previous]
        instance = item["instance_id"]
        obj["character_core_instance"] = instance
        obj.name = f"cc_{instance}"
        report = {"asset_id": item["asset_id"], "slot": item["slot"], "vertices": len(obj.data.vertices),
                  "binding": "mhclo" if item["kind"] == "mhclo" else item["bind"],
                  "weights": rigging.weight_report(obj, rig) if rig and obj.vertex_groups else None,
                  "hidden_skin_vertices": 0, "fit": None}
        report["delete_mask"] = check_delete_mask(body, obj, masks) if masks else None
        if item["slot"] in CLOTHING:
            report["fit"] = intersections(body, obj)
        if item["hide_body"]:
            report["hidden_skin_vertices"] = hide_under(body, obj, instance)
        objects[instance], reports[instance] = obj, report
    return objects, reports
