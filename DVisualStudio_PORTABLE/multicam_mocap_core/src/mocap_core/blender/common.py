"""Utilidades compartidas; se ejecutan en el Python interno de Blender (solo bpy, mathutils y numpy)."""
import json
import os
import sys
import traceback

import bpy


def job():
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as fh:
        return json.load(fh)


def run(main):
    """Escribe siempre un resultado; el proceso padre no depende de interpretar la salida de texto."""
    data = job()
    try:
        result = {"ok": True, "blender": bpy.app.version_string, **main(data)}
    except Exception as exc:
        traceback.print_exc()
        result = {"ok": False, "blender": bpy.app.version_string, "code": getattr(exc, "code", "EXPORT_FAILED"),
                  "error": "%s: %s" % (type(exc).__name__, exc)}
    temporary = data["result"] + ".tmp"
    with open(temporary, "w", encoding="utf-8") as fh:
        json.dump(result, fh, allow_nan=False)
    os.replace(temporary, data["result"])
    sys.stdout.flush()


class RigError(RuntimeError):
    code = "RIG_INVALID"


def load_scene(path):
    """Carga en una escena vacía. En .blend no se ejecutan scripts incluidos en el archivo."""
    extension = os.path.splitext(path)[1].lower()
    if extension == ".blend":
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if extension == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=False, ignore_leaf_bones=False, use_anim=True)
    elif extension in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    else:
        raise RigError("Formato de rig no admitido: %s" % extension)


def find_armature(name=None):
    found = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    if name:
        found = [o for o in found if o.name == name]
    if len(found) != 1:
        raise RigError("Se esperaba un esqueleto y hay %d (%s); indique armature en el perfil"
                       % (len(found), ", ".join(o.name for o in found)))
    return found[0]


def meshes_of(armature):
    return [o for o in bpy.context.scene.objects if o.type == "MESH" and
            (any(m.type == "ARMATURE" and m.object == armature for m in o.modifiers) or o.parent == armature)]


def rows(matrix):
    return [list(r) for r in matrix]


def rest_of(armature):
    return [{"name": b.name, "parent": b.parent.name if b.parent else None, "matrix_local": rows(b.matrix_local),
             "head": list(b.head_local), "tail": list(b.tail_local), "length": b.length, "use_connect": b.use_connect,
             "use_deform": b.use_deform, "inherit_scale": b.inherit_scale, "use_local_location": b.use_local_location,
             "use_inherit_rotation": b.use_inherit_rotation}
            for b in armature.data.bones]


def fcurves_of(action):
    if hasattr(action, "layers") and len(action.layers):
        return [c for layer in action.layers for strip in layer.strips for bag in strip.channelbags for c in bag.fcurves]
    return list(getattr(action, "fcurves", []))
