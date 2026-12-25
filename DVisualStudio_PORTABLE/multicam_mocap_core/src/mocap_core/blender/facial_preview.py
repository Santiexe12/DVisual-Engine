"""One isolated extraction of facial morph deltas and sampled skeletal transforms.
Never edits the source, never renders frames. Reuses F1 scene/clip selection.
"""
import os,sys,json,math
from pathlib import Path
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np
from facial_worker import load,inspect,choose,set_frame,owners,check
from preview_asset import color_of

MAX_V=160000
MAX_T=280000
MAX_SAMPLES=4096
MAX_BYTES=180*1024**2

def xyz(coll):
    a=np.empty(len(coll)*3,np.float32);coll.foreach_get("co",a);return a.reshape(-1,3)
def arr(m):return np.asarray(m,np.float32)

def extract(job):
    scene=load(job["source"]); info=inspect(scene); clip=job.get("clip")
    if clip is None:
        # Explicit source rest preview: no ambiguous implicit clip.
        for o in owners(scene).values():
            if o.animation_data:
                o.animation_data.action=None
                for tr in o.animation_data.nla_tracks:tr.mute=True
        start=end=0.
    else:
        _,start,end=choose(scene,info,clip)
    original_fps=info["fps"]; duration=max(0.,(end-start)/original_fps)
    count=min(MAX_SAMPLES,max(1,math.ceil(duration*30)+1))
    times=np.linspace(0,duration,count,dtype=np.float64)
    set_frame(scene,start)
    objects=[o for o in sorted(scene.objects,key=lambda x:x.name) if o.type=="MESH" and len(o.data.vertices) and not o.hide_render]
    check(objects,"No hay mallas visibles")
    arms=[o for o in sorted(scene.objects,key=lambda x:x.name) if o.type=="ARMATURE"]
    # Parent-first order for optional verified facial bone corrections.
    bones=[]; arm_records=[]
    for arm in arms:
        ordered=sorted(arm.data.bones,key=lambda b:len(b.parent_recursive))
        first=len(bones);lookup={b.name:first+i for i,b in enumerate(ordered)}
        for b in ordered:
            bones.append((arm,b,lookup.get(b.parent.name,-1) if b.parent else -1))
        arm_records.append({"name":arm.name,"bones":[b.name for b in ordered]})
    arm_lookup={a.name:i for i,a in enumerate(arms)}
    bone_lookup={(a.name,b.name):i for i,(a,b,p) in enumerate(bones)}
    check(len(bones)<=1024 and len(objects)<=128,"Rig fuera del presupuesto del visor")
    sample_bytes=64*(len(arms)+len(bones)+len(objects))
    count=min(count,max(1,100*1024**2//max(1,sample_bytes)))
    times=np.linspace(0,duration,count,dtype=np.float64)
    data={"times":times,"rest":np.asarray([arr(b.matrix_local) for _,b,_ in bones],np.float32).reshape(-1,4,4),
          "bone_parent":np.array([p for _,_,p in bones],np.int32),
          "bone_arm":np.array([arm_lookup[a.name] for a,_,_ in bones],np.int32)}
    data["arm_world"]=np.empty((count,len(arms),4,4),np.float32)
    data["pose"]=np.empty((count,len(bones),4,4),np.float32)
    data["object_world"]=np.empty((count,len(objects),4,4),np.float32)
    meta=[];vertex_count=tri_count=delta_count=influence_count=0; warnings=[]
    for oi,o in enumerate(objects):
        p=f"m{oi}_"; mesh=o.data;n=len(mesh.vertices);mesh.calc_loop_triangles();nt=len(mesh.loop_triangles)
        vertex_count+=n;tri_count+=nt
        check(vertex_count<=MAX_V and tri_count<=MAX_T,f"Vista excede {MAX_V} vértices/{MAX_T} triángulos")
        check(nt>0,"Malla sin superficies")
        mods=[m for m in o.modifiers if m.show_viewport]
        arm_mod=[m for m in mods if m.type=="ARMATURE" and m.object and m.object.name in arm_lookup]
        check(len(arm_mod)<=1,"Varios armatures sobre una malla no soportados")
        if any(m.type!="ARMATURE" for m in mods):warnings.append(o.name+": vista base; modificadores adicionales no evaluados")
        if arm_mod:
            m=arm_mod[0]; check(m.use_vertex_groups and not m.use_bone_envelopes and not m.vertex_group,"Skin no compatible con vista lineal")
            if m.use_deform_preserve_volume:warnings.append(o.name+": skin lineal aproximado (preserve volume)")
        keys=mesh.shape_keys
        check(keys is None or keys.use_relative,"Shape keys absolutas no soportadas")
        base=xyz(keys.reference_key.data if keys else mesh.vertices)
        data[p+"base"]=base
        tris=np.empty(nt*3,np.int32);mesh.loop_triangles.foreach_get("vertices",tris);tris=tris.reshape(-1,3)
        data[p+"triangles"]=tris
        palette=np.array([color_of(m) for m in mesh.materials] or [color_of(None)],np.float32)
        si=np.empty(nt,np.int32);mesh.loop_triangles.foreach_get("material_index",si)
        tint=palette[np.clip(si,0,len(palette)-1)]
        col=np.zeros((n,3),np.float32);hits=np.zeros(n,np.float32)
        for corner in range(3):
            np.add.at(col,tris[:,corner],tint);np.add.at(hits,tris[:,corner],1)
        data[p+"colors"]=np.where(hits[:,None]>0,col/np.maximum(hits[:,None],1),palette[0]).astype(np.float32)
        shapes=[];offsets=[0]; ids=[]; deltas=[]
        vgroups={g.name:g.index for g in o.vertex_groups}
        for k in (list(keys.key_blocks) if keys else []):
            if k==keys.reference_key:continue
            d=xyz(k.data)-xyz((k.relative_key or keys.reference_key).data)
            if k.vertex_group:
                gi=vgroups.get(k.vertex_group,-1)
                mask=np.array([next((g.weight for g in v.groups if g.group==gi),0.) for v in mesh.vertices],np.float32)
                d*=mask[:,None]
            ii=np.flatnonzero(np.any(abs(d)>1e-9,axis=1)).astype(np.int32)
            delta_count+=len(ii);check(delta_count<=5_000_000,"Demasiados deltas para vista")
            ids.append(ii);deltas.append(d[ii]);offsets.append(offsets[-1]+len(ii)); shapes.append(k.name)
        data[p+"morph_offsets"]=np.array(offsets,np.int32)
        data[p+"morph_ids"]=np.concatenate(ids) if ids else np.empty(0,np.int32)
        data[p+"deltas"]=np.concatenate(deltas) if deltas else np.empty((0,3),np.float32)
        data[p+"shape_values"]=np.empty((count,len(shapes)),np.float32)
        vi=[];bi=[];weights=[]
        if arm_mod:
            a=arm_mod[0].object
            valid={g.index:bone_lookup[(a.name,g.name)] for g in o.vertex_groups if (a.name,g.name) in bone_lookup and a.data.bones[g.name].use_deform}
            for v in mesh.vertices:
                group=[(valid[g.group],float(g.weight)) for g in v.groups if g.group in valid and g.weight>0]
                total=sum(w for b,w in group)
                if total:
                    for b,w in group:vi.append(v.index);bi.append(b);weights.append(w/total)
        influence_count+=len(vi);check(influence_count<=1_600_000,"Demasiadas influencias")
        data[p+"vi"]=np.asarray(vi,np.int32);data[p+"bi"]=np.asarray(bi,np.int32);data[p+"weights"]=np.asarray(weights,np.float32)
        parent=bone_lookup.get((o.parent.name,o.parent_bone),-1) if o.parent and o.parent_type=="BONE" else -1
        meta.append({"name":o.name,"vertices":n,"triangles":nt,"shapes":shapes,"parent_bone":parent})
        check(sum(a.nbytes for a in data.values())<=MAX_BYTES,"Presupuesto de memoria de vista excedido")
    # One scene evaluation per pose sample. Not per viewport frame.
    for j,t in enumerate(times):
        set_frame(scene,start+float(t)*original_fps); deps=bpy.context.evaluated_depsgraph_get()
        for ai,a in enumerate(arms):data["arm_world"][j,ai]=arr(a.evaluated_get(deps).matrix_world)
        for i,(a,b,_) in enumerate(bones):
            data["pose"][j,i]=arr(a.evaluated_get(deps).pose.bones[b.name].matrix)
        for oi,o in enumerate(objects):
            data["object_world"][j,oi]=arr(o.evaluated_get(deps).matrix_world)
            if meta[oi]["shapes"]:
                data[f"m{oi}_shape_values"][j]=[o.data.shape_keys.key_blocks[k].value for k in meta[oi]["shapes"]]
    if count<math.ceil(duration*30)+1:warnings.append("Clip largo: transformaciones corporales muestreadas a frecuencia reducida para vista")
    check(all(np.isfinite(a).all() for a in data.values()),"Buffers no finitos")
    np.savez_compressed(job["output"],**data)
    return {"meshes":meta,"bones":[[a.name,b.name] for a,b,_ in bones],"arms":arm_records,
            "duration":duration,"samples":count,"warnings":warnings,"bytes":sum(a.nbytes for a in data.values())}

def main():
    job=json.loads(Path(sys.argv[sys.argv.index("--")+1]).read_text(encoding="utf8"))
    try: result={"ok":True,"preview":extract(job)}
    except Exception as exc:result={"ok":False,"code":"FACIAL_PREVIEW","error":str(exc)}
    Path(job["result"]).write_text(json.dumps(result,ensure_ascii=False,allow_nan=False),encoding="utf8")

if __name__=="__main__":main()
