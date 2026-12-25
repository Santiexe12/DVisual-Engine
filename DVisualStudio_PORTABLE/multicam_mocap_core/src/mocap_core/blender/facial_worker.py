"""Blender subprocess for F1: no imported add-ons, no autoexec, one job per asset."""
import json
import math
import sys
from pathlib import Path
import bpy
import numpy as np

def check(ok,msg):
    if not ok: raise ValueError(msg)

def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext=Path(path).suffix.lower()
    if ext==".glb": bpy.ops.import_scene.gltf(filepath=path)
    elif ext==".fbx": bpy.ops.import_scene.fbx(filepath=path)
    elif ext==".blend": bpy.ops.wm.open_mainfile(filepath=path,load_ui=False,use_scripts=False)
    else: raise ValueError("Destino requiere .glb, .fbx o .blend")
    check(not any(x.library for x in bpy.data.objects),"Rig con bibliotecas vinculadas: guarde copia local")
    return bpy.context.scene

def shape_delta(key,basis):
    n=len(basis.data)
    check(n<=2_000_000,"Malla demasiado grande")
    a=np.empty(n*3,np.float32);b=np.empty_like(a)
    basis.data.foreach_get("co",a);key.data.foreach_get("co",b)
    return float(np.linalg.norm((b-a).reshape(-1,3),axis=1).max(initial=0))

def evaluated_delta(scene,o,key,low,high):
    if abs(high-low)<1e-7: return 0.
    original=key.value
    def vertices(value):
        key.value=value;bpy.context.view_layer.update()
        deps=bpy.context.evaluated_depsgraph_get();e=o.evaluated_get(deps);m=e.to_mesh()
        try:
            check(len(m.vertices)<=2_000_000,"Malla evaluada demasiado grande")
            a=np.empty(len(m.vertices)*3,np.float32);m.vertices.foreach_get("co",a);return a.reshape(-1,3)
        finally: e.to_mesh_clear()
    try:
        a=vertices(low);b=vertices(high)
        check(a.shape==b.shape,"Cambio de topología durante morph")
        return float(np.linalg.norm(a-b,axis=1).max(initial=0))
    finally: key.value=original;bpy.context.view_layer.update()

def matrix(m): return [[round(float(v),7) for v in row] for row in m]
def owners(scene):
    result={}
    for o in scene.objects:
        result["object:"+o.name]=o
        if o.type=="MESH" and o.data.shape_keys:
            result["shape:"+o.name]=o.data.shape_keys
    return result

def inspect(scene):
    meshes=[];arms=[];clips={}
    for o in sorted(scene.objects,key=lambda x:x.name):
        if o.type=="MESH":
            sk=o.data.shape_keys; shapes=[]
            if sk:
                check(sk.use_relative,"Solo shape keys relativas")
                for k in sk.key_blocks:
                    if k==sk.reference_key: continue
                    shapes.append({"name":k.name,"min":float(k.slider_min),"max":float(k.slider_max),
                                   "max_delta":shape_delta(k,k.relative_key or sk.reference_key)})
            meshes.append({"name":o.name,"data_name":o.data.name,"vertices":len(o.data.vertices),"shapes":shapes,
                           "materials":[m.name if m else None for m in o.data.materials],
                           "rest":matrix(o.matrix_local)})
        if o.type=="ARMATURE":
            arms.append({"name":o.name,"rest":matrix(o.matrix_local),
                         "bones":[{"name":b.name,"parent":b.parent.name if b.parent else None,
                                   "rest":matrix(b.matrix_local)} for b in o.data.bones]})
    for name,o in owners(scene).items():
        ad=o.animation_data
        if not ad: continue
        if ad.action and not any(strip.action==ad.action for track in ad.nla_tracks for strip in track.strips):
            action=ad.action
            clips.setdefault(action.name,[]).append({"owner":name,"source":"active","action":action.name,
                                                     "start":float(action.frame_range[0]),"end":float(action.frame_range[1])})
        for track in ad.nla_tracks:
            if not track.strips: continue
            clips.setdefault(track.name,[]).append({"owner":name,"source":"nla","track":track.name,
                       "start":float(min(s.frame_start for s in track.strips)),"end":float(max(s.frame_end for s in track.strips)),
                       "actions":[s.action.name if s.action else None for s in track.strips]})
    return {"meshes":meshes,"armatures":arms,"clips":clips,"fps":scene.render.fps/scene.render.fps_base,
            "actions":[{"name":a.name,"range":list(a.frame_range)} for a in bpy.data.actions]}

def choose(scene,rig,clip):
    clips=rig["clips"]
    if clip is None:
        check(len(clips)<=1,"Hay varios clips: seleccione explícitamente uno")
        clip=next(iter(clips),None)
    check(clip is None or clip in clips,"Clip no encontrado")
    selected=clips.get(clip,[])
    for name,o in owners(scene).items():
        ad=o.animation_data
        if not ad: continue
        options=[c for c in selected if c["owner"]==name]
        active=next((c for c in options if c["source"]=="active"),None)
        if not active: ad.action=None
        for track in ad.nla_tracks:
            track.mute=not any(c.get("track")==track.name for c in options)
    if not selected: return clip,0.,0.
    return clip,min(c["start"] for c in selected),max(c["end"] for c in selected)

def set_frame(scene,value):
    whole=math.floor(value);scene.frame_set(whole,subframe=float(value-whole))

_source_mesh_data={}

def resolve_mesh(scene,name):
    marked=[o for o in scene.objects if o.type=="MESH" and o.get("dvisual_facial_source_mesh")==name]
    if len(marked)==1: return marked[0]
    o=scene.objects.get(name)
    if o is not None and o.type=="MESH": return o
    candidates=[o for o in scene.objects if o.type=="MESH" and o.data.name==_source_mesh_data.get(name,name)]
    check(len(candidates)==1,"Malla ausente o ambigua: "+name)
    return candidates[0]

def sample(scene,shapes,body_bones,objects):
    deps=bpy.context.evaluated_depsgraph_get()
    out={"weights":{},"body":{},"objects":{}}
    for k,(mesh,shape) in shapes.items():
        o=resolve_mesh(scene,mesh);check(o.data.shape_keys is not None,"Morph mesh perdida")
        block=o.data.shape_keys.key_blocks.get(shape);check(block is not None,"Morph perdido")
        out["weights"][k]=float(block.value)
    for arm,bone in body_bones:
        o=scene.objects.get(arm);check(o is not None and o.pose.bones.get(bone) is not None,"Hueso perdido")
        e=o.evaluated_get(deps);out["body"][arm+"\0"+bone]=np.array(e.matrix_world@e.pose.bones[bone].matrix).tolist()
    for name in objects:
        o=scene.objects.get(name);check(o is not None,"Objeto animado perdido")
        out["objects"][name]=np.array(o.evaluated_get(deps).matrix_world).tolist()
    return out

def action_curves(action):
    if hasattr(action,"fcurves"):
        try:
            for fc in action.fcurves: yield fc
        except RuntimeError: pass
    for layer in getattr(action,"layers",[]):
        for strip in layer.strips:
            for bag in getattr(strip,"channelbags",[]):
                for fc in bag.fcurves: yield fc

def clear_owner(o):
    # Copy output only. Existing actions remain in bpy.data; source never saved.
    o.animation_data_clear()


def merge_glb_animation(path):
    """Blender SCENE mode emits one animation per object. Combine aligned sampler
    channels losslessly in the GLB JSON, preserving binary buffers and node indices."""
    import struct
    p=Path(path)
    with open(p,"rb") as f:
        magic,version,total=struct.unpack("<4sII",f.read(12))
        check(magic==b"glTF" and version==2 and total==p.stat().st_size,"GLB inválido")
        length,kind=struct.unpack("<I4s",f.read(8))
        check(kind==b"JSON" and 0<length<=32*1024**2,"GLB sin JSON o demasiado grande")
        doc=json.loads(f.read(length))
    old_total=total;rest_start=20+length
    anims=doc.get("animations",[])
    check(anims,"GLB sin curvas")
    merged={"name":"DVisual_Facial_Body","samplers":[],"channels":[]}
    seen=set()
    for anim in anims:
        base=len(merged["samplers"]); merged["samplers"].extend(anim["samplers"])
        for c in anim["channels"]:
            key=(c["target"].get("node"),c["target"].get("path"))
            check(key not in seen,"GLB tiene dos curvas para el mismo nodo/propiedad")
            seen.add(key);merged["channels"].append({**c,"sampler":c["sampler"]+base})
    doc["animations"]=[merged]
    encoded=json.dumps(doc,ensure_ascii=False,separators=(",",":")).encode("utf-8")
    encoded+=b" "*((-len(encoded))%4)
    total=20+len(encoded)+old_total-rest_start
    import shutil,os
    temporary=p.with_suffix(".merged.tmp")
    with open(p,"rb") as src,open(temporary,"wb") as f:
        src.seek(rest_start)
        f.write(struct.pack("<4sII",b"glTF",2,total));f.write(struct.pack("<I4s",len(encoded),b"JSON"))
        f.write(encoded);shutil.copyfileobj(src,f,1024*1024)
    os.replace(temporary,p)

def export(job,scene,rig):
    _source_mesh_data.clear();_source_mesh_data.update({m["name"]:m["data_name"] for m in rig["meshes"]})
    clip,start,end=choose(scene,rig,job.get("clip"))
    fps=job["fps_num"]/job["fps_den"]; orig_fps=rig["fps"]
    face_n=job["frames"]; face_duration=(face_n-1)/fps
    body_duration=max(0.,(end-start)/orig_fps) if clip else 0.
    mode=job["duration"]
    check(mode in ("match","trim","extend"),"Modo de duración desconocido")
    if clip:
        if mode=="match": check(abs(face_duration-body_duration)<=1/fps+1e-6,"Duraciones distintas: escoja trim/extend")
        duration=min(face_duration,body_duration) if mode=="trim" else max(face_duration,body_duration)
    else: duration=face_duration
    count=int(round(duration*fps))+1
    check(2<=count<=120000,"Duración de exportación inválida")
    curves=job["targets"];check(count*len(curves)<=2_000_000,"Demasiadas claves para un trabajo")
    edited_shapes={(c["entry"]["mesh"],c["entry"]["shape"]) for c in curves if c["entry"]["kind"]=="shape"}
    edited_bones={(c["entry"]["armature"],c["entry"]["bone"]) for c in curves if c["entry"]["kind"]=="bone"}
    # Snapshot ALL animated object/bone/morph values at each output time, then bake one scene clip.
    # Include untouched shape values; source skinning/materials/rest are not modified.
    obj_names=[n[7:] for n,o in owners(scene).items() if n.startswith("object:") and
               o.animation_data and (o.animation_data.action or any(not t.mute for t in o.animation_data.nla_tracks))]
    arm_names=[a["name"] for a in rig["armatures"]]
    bone_keys=[(a["name"],b["name"]) for a in rig["armatures"] for b in a["bones"]]
    # For static armatures, still validate unchanged bone transforms.
    shape_keys=[(m["name"],s["name"]) for m in rig["meshes"] for s in m["shapes"]]
    check(count*(len(bone_keys)+len(shape_keys)+len(obj_names))<=2_000_000,"Clip demasiado grande para el bake de verificación")
    transform_names=sorted(set(obj_names)|set(arm_names))
    _base={}
    for name in transform_names:
        o=scene.objects[name];_base[name]=o.rotation_mode
    # Store numeric arrays, not mesh snapshots.
    obj_samples={name:[] for name in transform_names}
    bone_samples={key:[] for key in bone_keys}
    morph_samples={key:[] for key in shape_keys}
    sample_indices=sorted(set([0,count-1,count//2,count//4,3*count//4] +
                               [min(count-1,int(np.argmax(c["values"]))) for c in curves if c["values"]]))
    sample_indices=sample_indices[:512]
    unedited_bones=[key for key in bone_keys if key not in edited_bones]
    all_shapes={str(i):key for i,key in enumerate(shape_keys)}
    expected={}; expected_edited={}
    for i in range(count):
        sourceframe=min(end,start+i/fps*orig_fps) if clip else scene.frame_current
        set_frame(scene,sourceframe)
        for name in transform_names:
            o=scene.objects[name];obj_samples[name].append((tuple(o.location),tuple(o.rotation_quaternion if o.rotation_mode=="QUATERNION" else o.matrix_basis.to_quaternion() if o.rotation_mode=="AXIS_ANGLE" else o.rotation_euler.to_quaternion()),tuple(o.scale)))
        for key in bone_keys:
            p=scene.objects[key[0]].pose.bones[key[1]]
            q=p.rotation_quaternion.copy() if p.rotation_mode=="QUATERNION" else (
                p.rotation_euler.to_quaternion() if p.rotation_mode!="AXIS_ANGLE" else p.matrix_basis.to_quaternion())
            bone_samples[key].append((tuple(p.location),tuple(q),tuple(p.scale)))
        for key in shape_keys: morph_samples[key].append(float(scene.objects[key[0]].data.shape_keys.key_blocks[key[1]].value))
        if i in sample_indices: expected[i]=sample(scene,all_shapes,unedited_bones,transform_names)
    for name in transform_names: clear_owner(scene.objects[name])
    for name in {k[0] for k in shape_keys}: clear_owner(scene.objects[name].data.shape_keys)
    # Change time base after sampling. Blender supports rational fps_base.
    scene.render.fps=job["fps_num"] if job["fps_num"]<=32767 else round(fps)
    scene.render.fps_base=scene.render.fps/fps
    scene.frame_start=0;scene.frame_end=count-1
    targets_by_shape={(v["entry"]["mesh"],v["entry"]["shape"]):v for v in curves if v["entry"]["kind"]=="shape"}
    targets_by_bone={}
    for v in curves:
        if v["entry"]["kind"]=="bone":
            e=v["entry"];targets_by_bone.setdefault((e["armature"],e["bone"]),[]).append(v)
    from mathutils import Quaternion,Vector
    def val(c,i): return float(c["values"][i]) if i<len(c["values"]) else float(c["entry"]["offset"])
    def apply_transform(o,value,frame):
        loc,q,scale=value; o.rotation_mode="QUATERNION";o.location=loc;o.rotation_quaternion=q;o.scale=scale
        for prop in ("location","rotation_quaternion","scale"): o.keyframe_insert(data_path=prop,frame=frame,group="DVisual Facial + Body")
    for i in range(count):
        for name in transform_names: apply_transform(scene.objects[name],obj_samples[name][i],i)
        for key in bone_keys:
            p=scene.objects[key[0]].pose.bones[key[1]]
            loc,q,scale=bone_samples[key][i]
            if key in targets_by_bone:
                q=Quaternion(q)
                for c in targets_by_bone[key]:
                    axis=Vector(tuple(1. if c["entry"]["axis"]==a else 0. for a in ("X","Y","Z")))
                    q=q@Quaternion(axis,val(c,i))
            apply_transform(p,(loc,q,scale),i)
        for key in shape_keys:
            k=scene.objects[key[0]].data.shape_keys.key_blocks[key[1]]
            c=targets_by_shape.get(key)
            k.value=val(c,i) if c else morph_samples[key][i]
            k.keyframe_insert(data_path="value",frame=i)
    for o in owners(scene).values():
        if o.animation_data and o.animation_data.action:
            for fc in action_curves(o.animation_data.action):
                for point in fc.keyframe_points: point.interpolation="LINEAR"
    # Before export, compare untargeted transforms against the input bake. Constraints/drivers
    # which cannot be preserved fail validation instead of silently changing the performance.
    def error(a,b): return float(np.max(np.abs(np.asarray(a)-np.asarray(b))))
    body_error=0.; weight_error=0.; deform={}
    for i in sample_indices:
        set_frame(scene,i); actual=sample(scene,all_shapes,unedited_bones,transform_names)
        for cat in ("body","objects"):
            for k,v in expected[i][cat].items(): body_error=max(body_error,error(v,actual[cat][k]))
        if edited_bones:
            expected_edited[i]=sample(scene,{},list(edited_bones),[])["body"]
        for k,key in all_shapes.items():
            curve=targets_by_shape.get(key)
            wanted=val(curve,i) if curve else expected[i]["weights"][k]
            weight_error=max(weight_error,abs(actual["weights"][k]-wanted))
            expected[i]["weights"][k]=wanted
    check(body_error<=.01 and weight_error<=.01,f"Bake no conserva fuente: cuerpo {body_error}, morph {weight_error}")
    # Geometry displacement under individual real morph; evaluated vertex positions.
    for key,c in targets_by_shape.items():
        o=scene.objects[key[0]];k=o.data.shape_keys.key_blocks[key[1]]
        set_frame(scene,0)
        # The original relative key deltas are actual vertex data (not naming inference).
        delta=shape_delta(k,k.relative_key)
        amplitude=max(c["values"])-min(c["values"])
        lo=min(c["values"]);hi=max(c["values"])
        measured=evaluated_delta(scene,o,k,lo,hi)
        check(amplitude<=1e-7 or measured>1e-8,"Morph no deforma la malla evaluada")
        deform[key[0]+"/"+key[1]]={"max_vertex_delta":delta,"curve_amplitude":amplitude,
                                    "max_weighted_delta":delta*amplitude,"evaluated_vertex_delta":measured}
    set_frame(scene,0)
    for name in {k[0] for k in shape_keys}:
        scene.objects[name]["dvisual_facial_source_mesh"]=name
    dst=job["output"];ext=Path(dst).suffix.lower()
    check(ext in (".glb",".fbx"),"Formato de exportación inválido")
    if ext==".glb":
        bpy.ops.export_scene.gltf(filepath=dst,export_format="GLB",export_animations=True,
            export_animation_mode="SCENE",export_frame_range=True,export_force_sampling=True,
            export_morph=True,export_skins=True,export_extras=True)
        merge_glb_animation(dst)
    else:
        bpy.ops.export_scene.fbx(filepath=dst,bake_anim=True,bake_anim_use_all_actions=False,
                                 bake_anim_use_nla_strips=False,add_leaf_bones=False,use_custom_props=True)
    scene=load(dst); result=inspect(scene)
    # Imported GLB/Fbx can use a different fps basis; compare at seconds.
    newclip,newstart,newend=choose(scene,result,"DVisual_Facial_Body" if ext==".glb" and "DVisual_Facial_Body" in result["clips"] else None)
    check(newclip is not None,"El formato perdió la animación")
    newfps=result["fps"]; actual_duration=(newend-newstart)/newfps
    duration_error=abs(actual_duration-(count-1)/fps)
    check(duration_error<=1/fps+1e-5,f"Duración roundtrip cambió {duration_error}s")
    for i in sample_indices:
        set_frame(scene,newstart+i/fps*newfps)
        actual=sample(scene,all_shapes,unedited_bones,transform_names)
        for cat in ("body","objects"):
            for k,v in expected[i][cat].items(): body_error=max(body_error,error(v,actual[cat][k]))
        for k,v in expected[i]["weights"].items(): weight_error=max(weight_error,abs(actual["weights"][k]-v))
        if edited_bones:
            actual_ed=sample(scene,{},list(edited_bones),[])["body"]
            for k,v in expected_edited[i].items():body_error=max(body_error,error(v,actual_ed[k]))
    check(weight_error<=.01 and body_error<=.01,f"Roundtrip no conserva curvas/cuerpo: {weight_error}, {body_error}")
    # Morph deltas must survive roundtrip, not just their animation paths.
    for key,c in targets_by_shape.items():
        o=resolve_mesh(scene,key[0]);k=o.data.shape_keys.key_blocks[key[1]]
        actual=shape_delta(k,k.relative_key)
        check(actual>1e-8,"Morph roundtrip inerte")
        deform[key[0]+"/"+key[1]]["roundtrip_max_vertex_delta"]=actual
        set_frame(scene,newstart)
        measured=evaluated_delta(scene,o,k,min(c["values"]),max(c["values"]))
        prior=deform[key[0]+"/"+key[1]]["evaluated_vertex_delta"]
        check(abs(measured-prior)<=max(1e-4,prior*.01),"Deformación evaluada cambió en roundtrip")
        deform[key[0]+"/"+key[1]]["roundtrip_evaluated_vertex_delta"]=measured
    aliases={}
    for mesh in rig["meshes"]:
        if not mesh["shapes"]: continue
        actual=resolve_mesh(scene,mesh["name"])
        aliases[mesh["name"]]=actual.name
        check(sorted(m.name for m in actual.data.materials if m)==sorted(m for m in mesh["materials"] if m),"Materiales de malla facial cambiaron")
    return {"mesh_roundtrip_names":aliases,"clip":clip,"roundtrip_clip":newclip,"frames":count,"duration_s":(count-1)/fps,
            "duration_error_s":duration_error,"max_weight_error":weight_error,"max_body_matrix_error":body_error,
            "sample_count":len(sample_indices),"deformation":deform,"format":ext,"body_duration_s":body_duration}

def main():
    job=json.loads(Path(sys.argv[sys.argv.index("--")+1]).read_text(encoding="utf-8"))
    try:
        scene=load(job["source"]);rig=inspect(scene)
        if job["operation"]=="inspect": result={"rig":rig}
        else: result=export(job,scene,rig)
        reply={"ok":True,**result}
    except Exception as e:
        import traceback;traceback.print_exc()
        reply={"ok":False,"code":"FACIAL_BLENDER","error":str(e)}
    Path(job["result"]).write_text(json.dumps(reply,ensure_ascii=False,allow_nan=False),encoding="utf-8")
if __name__=="__main__": main()
