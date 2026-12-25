"""Extrae una acción de rig FBX/GLB a matrices muestreadas, sin ejecutar scripts."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import common
import numpy as np


def main(job):
    common.load_scene(job["rig"])
    armature=common.find_armature(job.get("armature"))
    animation=armature.animation_data
    if job.get("action"):
        action=bpy.data.actions.get(job["action"])
        if action is None: raise common.RigError("Acción inexistente")
        animation=armature.animation_data_create();animation.action=action
    else:
        action=animation.action if animation else None
        if action is None: raise common.RigError("No hay acción activa; indique action")
    if animation and any(not track.mute for track in animation.nla_tracks):
        raise common.RigError("NLA activo no admitido; hornee una acción individual")
    scene=bpy.context.scene
    fps=scene.render.fps/scene.render.fps_base
    start,end=map(float,action.frame_range)
    count=int(round(end-start))+1
    if not 2<=count<=job["max_frames"]:raise common.RigError("Cantidad de cuadros no admitida")
    names=[b.name for b in armature.data.bones]
    if any(len(b.constraints) for b in armature.pose.bones):raise common.RigError("Hornee restricciones antes de importar")
    world=np.array(common.rows(armature.matrix_world))
    scale=np.linalg.norm(world[:3,0])
    heads=np.empty((count,len(names),3));rots=np.empty((count,len(names),3,3))
    rest=common.rest_of(armature)
    for i in range(count):
        f=start+i; scene.frame_set(int(np.floor(f)),subframe=f-np.floor(f))
        bpy.context.view_layer.update()
        if not np.allclose(common.rows(armature.matrix_world),world,atol=1e-5):raise common.RigError("Transformación animada de objeto no admitida")
        for j,name in enumerate(names):
            bone=armature.pose.bones[name]
            m=np.array(common.rows(armature.matrix_world @ bone.matrix))
            r=m[:3,:3]/scale
            if not np.allclose(r.T@r,np.eye(3),atol=2e-4) or np.linalg.det(r)<.999:
                raise common.RigError("Escala animada o cizalla en "+name)
            heads[i,j]=m[:3,3];rots[i,j]=r
    np.savez(job["output"],heads=heads,rotations=rots,names=np.asarray(names),times_s=np.arange(count)/fps)
    return {"action":action.name,"fps":fps,"frames":count,"armature":armature.name}


common.run(main)
