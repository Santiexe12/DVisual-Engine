"""Reimporta un archivo exportado y mide lo que contiene, cuadro a cuadro."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402


def main(job):
    common.load_scene(job["file"])
    armature = common.find_armature(None)
    scene = bpy.context.scene
    animation = armature.animation_data
    action = animation.action if animation else None
    if action is None:
        raise RuntimeError("El archivo no contiene animación")
    first, last = (float(v) for v in action.frame_range)
    fps = scene.render.fps / scene.render.fps_base
    names = [b.name for b in armature.pose.bones]
    # el importador puede cambiar la tasa de la escena: se evalúa por tiempo, no por número de cuadro
    count = job["frames"]
    heads = np.empty((count, len(names), 3))
    turns = np.empty((count, len(names), 3, 3))
    for k in range(count):
        frame = first + k / job["fps"] * fps
        scene.frame_set(int(np.floor(frame + 1e-6)), subframe=max(0.0, float(frame + 1e-6 - np.floor(frame + 1e-6))))
        world = armature.matrix_world
        for i, bone in enumerate(armature.pose.bones):
            matrix = world @ bone.matrix
            heads[k, i] = matrix.translation
            turns[k, i] = np.array(matrix.to_3x3().normalized())
    np.savez(job["output"], names=np.array(names), heads=heads, rotations=turns)
    return {"bones": common.rest_of(armature), "matrix_world": common.rows(armature.matrix_world),
            "duration_s": (last - first) / fps, "fps": fps, "actions": len(bpy.data.actions),
            "objects": [o.type for o in scene.objects], "curves": len(common.fcurves_of(action))}


common.run(main)
