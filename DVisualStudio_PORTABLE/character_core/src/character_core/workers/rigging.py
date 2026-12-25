# SPDX-License-Identifier: GPL-3.0-or-later
"""Esqueleto de MPFB2: creación, pesos normalizados, descripción rig.json y poses."""
import math

from common import Failure, service


def add_rig(body, profile):
    rig = service("services.humanservice", "HumanService").add_builtin_rig(body, profile)
    if rig is None:
        raise Failure("RIG_INCOMPLETE", f"MPFB no creó el esqueleto {profile}")
    normalize(body, rig)
    return rig


def normalize(mesh_object, rig):
    """Los pesos de huesos deformadores suman 1 en cada vértice que tenga alguno."""
    deform = {b.name for b in rig.data.bones if b.use_deform}
    groups = {g.index: g for g in mesh_object.vertex_groups if g.name in deform}
    for vertex in mesh_object.data.vertices:
        items = [(e.group, e.weight) for e in vertex.groups if e.group in groups]
        total = sum(w for _, w in items)
        if total > 0:
            for index, weight in items:
                groups[index].add([vertex.index], weight / total, "REPLACE")


def weight_report(mesh_object, rig, indices=None):
    deform = {b.name for b in rig.data.bones if b.use_deform}
    wanted = {g.index for g in mesh_object.vertex_groups if g.name in deform}
    vertices = mesh_object.data.vertices
    unweighted, negative, error = 0, 0, 0.0
    for index in range(len(vertices)) if indices is None else indices:
        weights = [e.weight for e in vertices[index].groups if e.group in wanted]
        negative += sum(w < 0 for w in weights)
        total = sum(weights)
        if total <= 0:
            unweighted += 1
        else:
            error = max(error, abs(total - 1.0))
    return {"unweighted": unweighted, "negative": negative, "max_sum_error": round(error, 6)}


def describe(rig, profile, semantic, body, visible):
    names = {bone: key for key, bone in reversed(list(semantic.items()))}
    bones = []
    for bone in rig.data.bones:
        local = bone.parent.matrix_local.inverted() @ bone.matrix_local if bone.parent else bone.matrix_local
        bones.append({"name": bone.name, "semantic_id": names.get(bone.name),
                      "parent": bone.parent.name if bone.parent else None,
                      "rest_local": [list(r) for r in local], "rest_global": [list(r) for r in bone.matrix_local],
                      "length": bone.length, "deform": bone.use_deform, "control": not bone.use_deform})
    present = {b.name for b in rig.data.bones}
    return {"schema_version": "1.0", "profile": profile, "unit": "m", "space": "objeto del esqueleto, +Z arriba",
            "rotation_convention": "matrices 4x4 por filas; eje Y local a lo largo del hueso",
            "reference_pose": "rest", "external_mapping": {}, "bones": bones,
            "missing": sorted(k for k, v in semantic.items() if v not in present),
            "weights": weight_report(body, rig, visible) if visible else None}


def _rotate_world(rig, bone, rotation):
    """Gira un hueso alrededor de su origen usando una rotación expresada en ejes del mundo."""
    import bpy
    from mathutils import Matrix
    bpy.context.view_layer.update()
    head = bone.matrix.translation.copy()
    world = rig.matrix_world.to_3x3()
    local = (world.inverted() @ rotation @ world).to_4x4()
    bone.matrix = Matrix.Translation(head) @ local @ Matrix.Translation(-head) @ bone.matrix


def apply_pose(rig, semantic, pose):
    from mathutils import Matrix
    for key, degrees in pose["rotations"].items():
        rotation = Matrix.Identity(3)
        for angle, axis in zip(degrees, "XYZ"):
            rotation = Matrix.Rotation(math.radians(angle), 3, axis) @ rotation
        _rotate_world(rig, rig.pose.bones[semantic[key]], rotation)
    if not pose.get("curl"):
        return
    world = rig.matrix_world
    for side in "LR":
        def head_of(key):
            return world @ rig.pose.bones[semantic[f"{key}.{side}"]].head

        across = (head_of("pinky.1") - head_of("index.1")).normalized()
        along = (head_of("middle.1") - head_of("hand")).normalized()
        # normal de la palma, orientada hacia el lado del pulgar
        normal = along.cross(across).normalized()
        if normal.dot(head_of("thumb.3") - head_of("middle.1")) < 0:
            normal.negate()
        # girar "along" alrededor de "across" en sentido positivo lo lleva hacia across x along
        sign = 1.0 if across.cross(along).dot(normal) > 0 else -1.0
        for finger in ("index", "middle", "ring", "pinky"):
            for joint in (1, 2, 3):
                bone = rig.pose.bones.get(semantic[f"{finger}.{joint}.{side}"])
                if bone:
                    _rotate_world(rig, bone, Matrix.Rotation(math.radians(pose["curl"]) * sign, 3, across))
