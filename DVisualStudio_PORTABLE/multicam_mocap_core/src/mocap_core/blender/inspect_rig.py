"""Describe el esqueleto de un FBX/GLB/BLEND sin modificarlo."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import common  # noqa: E402


def main(job):
    common.load_scene(job["rig"])
    armature = common.find_armature(job.get("armature"))
    bpy.context.view_layer.update()
    posed = [p.name for p in armature.pose.bones
             if (p.matrix_basis.to_quaternion().angle > 1e-3 or p.matrix_basis.to_translation().length > 1e-4)]
    names = {b.name for b in armature.data.bones}
    return {
        "armature": armature.name, "matrix_world": common.rows(armature.matrix_world),
        "parent_object": armature.parent.name if armature.parent else None,
        "scene_unit_scale": bpy.context.scene.unit_settings.scale_length,
        "bones": common.rest_of(armature),
        "constrained_bones": [p.name for p in armature.pose.bones if len(p.constraints)],
        "initial_pose_differs_from_rest": posed,
        "meshes": [{"name": o.name, "vertices": len(o.data.vertices), "vertex_groups": len(o.vertex_groups),
                    "groups_without_bone": [g.name for g in o.vertex_groups if g.name not in names]}
                   for o in common.meshes_of(armature)],
        "actions": [{"name": a.name, "range": list(a.frame_range), "curves": len(common.fcurves_of(a))}
                    for a in bpy.data.actions],
        "objects": [{"name": o.name, "type": o.type} for o in bpy.context.scene.objects],
    }


common.run(main)
