"""Rig de prueba generado (no es un activo de terceros): huesos y mallas simples con pesos."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import common  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402


def main(job):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    data = bpy.data.armatures.new("Armature")
    armature = bpy.data.objects.new("Armature", data)
    bpy.context.scene.collection.objects.link(armature)
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="EDIT")
    for item in job["bones"]:
        bone = data.edit_bones.new(item["name"])
        bone.head, bone.tail, bone.roll = item["head"], item["tail"], item["roll"]
        if item["parent"]:
            bone.parent = data.edit_bones[item["parent"]]
    bpy.ops.object.mode_set(mode="OBJECT")
    armature.matrix_world = Matrix(job["matrix_world"])
    verts, faces, owners = [], [], []
    for item in job["bones"]:
        a, b = Vector(item["head"]), Vector(item["tail"])
        axis = b - a
        side = axis.orthogonal().normalized() * axis.length * 0.14
        other = axis.cross(side).normalized() * side.length
        start = len(verts)
        for center in (a + axis * 0.05, b - axis * 0.05):
            for u, v in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
                verts.append(center + side * u + other * v)
                owners.append(item["name"])
        faces += [[start + i for i in f] for f in ((0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0))]
    mesh = bpy.data.meshes.new("Body")
    mesh.from_pydata(verts, [], faces)
    body = bpy.data.objects.new("Body", mesh)
    bpy.context.scene.collection.objects.link(body)
    body.parent = armature
    for name in dict.fromkeys(owners):
        body.vertex_groups.new(name=name).add([i for i, o in enumerate(owners) if o == name], 1.0, "REPLACE")
    body.modifiers.new("Armature", "ARMATURE").object = armature
    bpy.context.view_layer.update()
    if job["output"].lower().endswith(".blend"):
        bpy.ops.wm.save_as_mainfile(filepath=job["output"])
    else:
        bpy.ops.export_scene.fbx(filepath=job["output"], object_types={"ARMATURE", "MESH"}, add_leaf_bones=False, bake_anim=False)
    return {"bones": len(job["bones"])}


common.run(main)
