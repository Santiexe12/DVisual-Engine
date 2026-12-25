# SPDX-License-Identifier: GPL-3.0-or-later
"""Genera los tres modelos de prueba desde una revisión con ropa del paquete CC0 de MakeHuman.

Uso: <python con bpy> make.py <character.blend> <carpeta workers> <salida>
"""
import os
import sys

import bpy
import numpy as np

blend, workers, out = sys.argv[-3:]
sys.path.append(workers)
import parts  # noqa: E402


def keep(obj, faces, name):
    copy = obj.copy()
    copy.data = obj.data.copy()
    bpy.context.scene.collection.objects.link(copy)
    drop = np.ones(len(copy.data.polygons), bool)
    drop[faces] = False
    copy.data.polygons.foreach_set("select", drop)
    bpy.context.view_layer.objects.active = copy
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="FACE")
    bpy.ops.object.mode_set(mode="OBJECT")
    copy.data.polygons.foreach_set("select", drop)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.delete(type="FACE")
    bpy.ops.object.mode_set(mode="OBJECT")
    copy.name = copy.data.name = name
    return copy


bpy.ops.wm.open_mainfile(filepath=blend)
body = next(o for o in bpy.data.objects if o.get("character_core") == "body")
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
garments = [o for o in bpy.data.objects if o.get("character_core_instance")]
suit = next(o for o in garments if len(parts.components(*parts.mesh_arrays(o)[:3])) and len(o.data.polygons) == 2998)
shoes = next(o for o in garments if len(o.data.polygons) == 1660)
label = parts.components(*parts.mesh_arrays(suit)[:3])
ids = np.unique(label)
bpy.context.view_layer.objects.active = body
bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
visible = {v.index for v in body.data.vertices if any(body.vertex_groups[g.group].name == "body" for g in v.groups)}
skin = keep(body, [p.index for p in body.data.polygons if set(p.vertices) <= visible], "Body")
pieces = [skin, keep(suit, np.flatnonzero(label == ids[1]), "Chaqueta_Verde"),
          keep(suit, np.flatnonzero(label == ids[3]), "DenimPants.001"),
          keep(shoes, np.arange(1660), "Zapatos_Low")]
for o in [o for o in bpy.data.objects if o.type == "MESH" and o not in pieces]:
    bpy.data.objects.remove(o)
cloth, plain = bpy.data.materials.new("Shared_01"), bpy.data.materials.new("Mat_02")
for material, color in ((cloth, (0.3, 0.3, 0.35, 1)), (plain, (0.6, 0.4, 0.3, 1))):
    material.use_nodes = True
    material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = color
for o in pieces:
    for m in [m for m in o.modifiers if m.type != "ARMATURE"]:
        o.modifiers.remove(m)
    bpy.context.view_layer.objects.active = o
    reduce = o.modifiers.new("reduce", "DECIMATE")
    reduce.ratio = 0.12 if o is skin else 0.5
    bpy.ops.object.modifier_move_to_index(modifier="reduce", index=0)
    bpy.ops.object.modifier_apply(modifier="reduce")
    o.data.materials.clear()
    o.data.materials.append(cloth if o in pieces[1:3] else plain)
options = dict(export_format="GLB", export_yup=True, export_animations=False, export_image_format="NONE",
               export_morph=False)
bpy.ops.export_scene.gltf(filepath=f"{out}/named.glb", **options)
for n, o in enumerate(pieces):
    o.modifiers.clear()
    o.vertex_groups.clear()
    matrix = o.matrix_world.copy()
    o.parent = None
    o.matrix_world = matrix
    o.name = o.data.name = f"Object_{n:02d}"
bpy.data.objects.remove(rig)
bpy.ops.export_scene.gltf(filepath=f"{out}/ambiguous.glb", **options)
bpy.ops.object.select_all(action="SELECT")
bpy.context.view_layer.objects.active = skin
bpy.ops.object.join()
skin.name = skin.data.name = "Mesh"
skin.data.materials.clear()
skin.data.materials.append(plain)
bpy.ops.export_scene.gltf(filepath=f"{out}/fused.glb", **options)
os._exit(0)
