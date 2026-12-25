"""Aplica rotaciones horneadas a una copia del rig y exporta. No calcula nada del retarget."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402


def curve_container(armature, action):
    """Acciones por capas (4.4+) o clásicas (4.2/4.3)."""
    animation = armature.animation_data or armature.animation_data_create()
    if hasattr(action, "layers"):
        slot = action.slots.new("OBJECT", armature.name)
        strip = action.layers.new("Base").strips.new(type="KEYFRAME")
        animation.action = action
        animation.action_slot = slot
        return strip.channelbag(slot, ensure=True).fcurves
    animation.action = action
    return action.fcurves


def write_curve(curves, path, index, frames, values):
    curve = curves.new(path, index=index)
    curve.keyframe_points.add(len(frames))
    curve.keyframe_points.foreach_set("co", np.column_stack([frames, values]).astype(np.float32).ravel())
    linear = bpy.types.Keyframe.bl_rna.properties["interpolation"].enum_items["LINEAR"].value
    curve.keyframe_points.foreach_set("interpolation", [linear] * len(frames))
    curve.update()


def with_rest_frame(scene, action, export):
    """Sin malla, FBX no guarda matrices de enlace: el lector toma como reposo la pose del cuadro actual.
    Se exporta situado en un cuadro -1 en reposo, fuera del rango horneado, y después se elimina."""
    curves = common.fcurves_of(action)
    for curve in curves:
        rest = 1.0 if curve.data_path.endswith("rotation_quaternion") and curve.array_index == 0 else 0.0
        curve.keyframe_points.insert(-1, rest)
    scene.frame_set(-1)
    bpy.context.view_layer.update()
    export()
    for curve in curves:
        curve.keyframe_points.remove(curve.keyframe_points[0])
        curve.update()
    scene.frame_set(0)


def main(job):
    common.load_scene(job["rig"])
    armature = common.find_armature(job.get("armature"))
    scene = bpy.context.scene
    keep = {armature, *(common.meshes_of(armature) if job["include_mesh"] else [])}
    for o in list(bpy.data.objects):  # cámaras, luces y demás objetos no forman parte de la animación
        if o.animation_data:
            o.animation_data_clear()
        if o not in keep and o != armature.parent:
            bpy.data.objects.remove(o, do_unlink=True)
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)
    with np.load(job["motion"], allow_pickle=False) as archive:
        names, rotation, location = archive["bones"].tolist(), archive["basis_wxyz"], archive["root_location"]
        root = str(archive["root_bone"])
    frames = np.arange(len(rotation), dtype=np.float32)
    numerator, base = job["fps"]
    scene.render.fps, scene.render.fps_base = numerator, base
    scene.frame_start, scene.frame_end = 0, len(frames) - 1
    for bone in armature.pose.bones:
        for constraint in list(bone.constraints):  # la animación ya está resuelta: nada auxiliar interviene
            bone.constraints.remove(constraint)
        bone.rotation_mode = "QUATERNION"
        bone.matrix_basis.identity()
        bone.location, bone.scale = (0, 0, 0), (1, 1, 1)
        bone.rotation_quaternion = (1, 0, 0, 0)
    action = bpy.data.actions.new(job["clip"])
    action.use_fake_user = True
    curves = curve_container(armature, action)
    for b, name in enumerate(names):
        path = 'pose.bones["%s"].rotation_quaternion' % bpy.utils.escape_identifier(name)
        for k in range(4):
            write_curve(curves, path, k, frames, rotation[:, b, k])
    path = 'pose.bones["%s"].location' % bpy.utils.escape_identifier(root)
    for k in range(3):
        write_curve(curves, path, k, frames, location[:, k])
    for marker in job["markers"]:
        scene.timeline_markers.new(marker["name"][:60], frame=marker["frame"])
    scene.frame_set(0)
    for o in scene.objects:
        o.select_set(o in keep)
    bpy.context.view_layer.objects.active = armature
    types = {"ARMATURE", "MESH"} if job["include_mesh"] else {"ARMATURE"}
    done = []
    for output in job["outputs"]:
        kind = output["format"]
        if kind == "fbx":
            with_rest_frame(scene, action, lambda path=output["path"]: bpy.ops.export_scene.fbx(
                filepath=path, use_selection=True, object_types=types, add_leaf_bones=False,
                primary_bone_axis="Y", secondary_bone_axis="X", axis_forward="-Z", axis_up="Y",
                use_armature_deform_only=False, bake_space_transform=False, path_mode="STRIP", embed_textures=False,
                bake_anim=True, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
                bake_anim_use_all_actions=False, bake_anim_force_startend_keying=True, bake_anim_step=1.0,
                bake_anim_simplify_factor=0.0))
        elif kind == "glb":
            bpy.ops.export_scene.gltf(filepath=output["path"], export_format="GLB", use_selection=True, export_yup=True,
                                      export_animations=True, export_animation_mode="ACTIVE_ACTIONS", export_force_sampling=True,
                                      export_frame_range=True, export_optimize_animation_size=False, export_def_bones=False)
        elif kind == "blend":
            bpy.ops.wm.save_as_mainfile(filepath=output["path"], copy=True)
        done.append(kind)
    return {"exported": done, "frames": len(frames)}


common.run(main)
