"""Attach an Animation armature clip to an identical Character rig, without retargeting guesses.
Sample the selected local bone transforms once, bake a NEW local blend, keep both sources untouched.
"""
import sys, json, math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bpy
import numpy as np
from mathutils import Matrix
from facial_worker import load,inspect,choose,set_frame,check,owners

def run(job):
    scene=load(job["body"]);info=inspect(scene)
    clip,start,end=choose(scene,info,job["clip"])
    arms=[o for o in scene.objects if o.type=="ARMATURE"]
    check(len(arms)==1,"Clip externo requiere exactamente un esqueleto")
    arm=arms[0];selected=info["clips"].get(clip,[])
    check(any(r["owner"]=="object:"+arm.name for r in selected),"Seleccione clip de armature, no una pista de morph")
    check(all(r["owner"]=="object:"+arm.name for r in selected),"Clip externo contiene otros objetos; importe su GLB completo para preservarlos")
    bone_names=[b.name for b in arm.data.bones]
    parent={b.name:b.parent.name if b.parent else None for b in arm.data.bones}
    rest={b.name:np.array(b.matrix_local,np.float64) for b in arm.data.bones}
    rate=float(info["fps"]);duration=(end-start)/rate;fps=30
    count=int(round(duration*fps))+1
    check(count>=2 and count*len(bone_names)<=500000,"Clip externo demasiado grande o vacío")
    basis=np.empty((count,len(bone_names),4,4),np.float32);world=np.empty((count,4,4),np.float32)
    for i in range(count):
        set_frame(scene,min(end,start+i/fps*rate));ev=arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        world[i]=np.array(ev.matrix_world)
        # Use evaluated parent pose matrices (also handles constrained source rigs).
        for j,n in enumerate(bone_names):
            pb=ev.pose.bones[n]
            basis[i,j]=np.array(pb.bone.convert_local_to_pose(pb.matrix,pb.bone.matrix_local,
                parent_matrix=pb.parent.matrix,parent_matrix_local=pb.parent.bone.matrix_local,invert=True) if pb.parent else
                pb.bone.convert_local_to_pose(pb.matrix,pb.bone.matrix_local,invert=True))
    scene=load(job["character"]);target=inspect(scene);arms=[o for o in scene.objects if o.type=="ARMATURE"]
    check(len(arms)==1,"Character requiere exactamente un esqueleto para clip separado")
    arm=arms[0];check(set(bone_names)=={b.name for b in arm.data.bones},"Nombres de huesos incompatibles; exporte Animation con el Character original")
    for b in arm.data.bones:
        check(parent[b.name]==(b.parent.name if b.parent else None) and np.max(abs(rest[b.name]-np.array(b.matrix_local)))<=1e-4,
              "Rest pose/jerarquía incompatible: "+b.name)
    # Root object coordinate agreement. No hidden scale/axis conversion.
    check(np.max(abs(np.array(arm.matrix_world)-world[0]))<=1e-4,
          "Transformación de armature inicial incompatible; importe el GLB completo de Animation")
    check(all(not pb.constraints for pb in arm.pose.bones) and not arm.constraints,"Rig destino con constraints: use exportación horneada de Animation")
    check(not arm.parent or np.max(abs(world-world[0]))<=1e-4,"Armature parentado con movimiento de objeto: use GLB completo")
    if arm.animation_data:arm.animation_data_clear()
    scene.render.fps=fps;scene.render.fps_base=1.;scene.frame_start=0;scene.frame_end=count-1
    for pb in arm.pose.bones:pb.rotation_mode="QUATERNION"
    arm.rotation_mode="QUATERNION"
    previous={}
    for i in range(count):
        set_frame(scene,i)
        if not arm.parent:
            arm.matrix_world=Matrix(world[i].tolist())
            for prop in ("location","rotation_quaternion","scale"):arm.keyframe_insert(data_path=prop,frame=i)
        for j,n in enumerate(bone_names):
            pb=arm.pose.bones[n];pb.matrix_basis=Matrix(basis[i,j].tolist())
            q=pb.rotation_quaternion.copy()
            if n in previous and q.dot(previous[n])<0:q.negate();pb.rotation_quaternion=q
            previous[n]=q
            for prop in ("location","rotation_quaternion","scale"):pb.keyframe_insert(data_path=prop,frame=i)
    arm.animation_data.action.name="DVisual_External_Body"
    # Verify actual baked matrices against sampled source in identical bone coordinate system.
    error=0.
    for i in sorted({0,count//2,count-1}):
        set_frame(scene,i);ev=arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
        for j,n in enumerate(bone_names):error=max(error,float(np.max(abs(np.array(ev.pose.bones[n].matrix_basis)-basis[i,j]))))
    check(error<=1e-4,"No se conserva el clip en el rig destino")
    set_frame(scene,0);bpy.ops.wm.save_as_mainfile(filepath=job["output"],compress=True)
    return {"clip":arm.animation_data.action.name,"rig":inspect(scene),"max_basis_error":error,"frames":count,"source_clip":clip}

def main():
    job=json.loads(Path(sys.argv[sys.argv.index("--")+1]).read_text(encoding="utf8"))
    try:result={"ok":True,**run(job)}
    except Exception as exc:result={"ok":False,"code":"FACIAL_ATTACH","error":str(exc)}
    Path(job["result"]).write_text(json.dumps(result,ensure_ascii=False,allow_nan=False),encoding="utf8")
if __name__=="__main__":main()
