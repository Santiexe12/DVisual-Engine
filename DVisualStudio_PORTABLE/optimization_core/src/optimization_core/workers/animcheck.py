# SPDX-License-Identifier: GPL-3.0-or-later
"""Muestreo de animación y comparación de contrato; no fabrica clips."""
import bpy, numpy as np, math
from contextlib import contextmanager
from . import scene as S, quality as Q

@contextmanager
def animation_state(clip=None,fraction=0.):
    sc=bpy.context.scene;frame=sc.frame_current;sub=sc.frame_subframe
    saved=[]
    try:
        if clip:
            for owner,block in S.datablocks():
                ad=block.animation_data
                if not ad:continue
                action=ad.action;slot=getattr(ad,"action_slot",None);tracks=[(t,t.mute,t.is_solo) for t in ad.nla_tracks]
                saved.append((ad,action,slot,tracks))
                if action and action.name!=clip["name"]:ad.action=None
                for t in ad.nla_tracks:t.is_solo=False;t.mute=t.name!=clip["name"]
            t=clip["start"]+(clip["end"]-clip["start"])*fraction;sc.frame_set(math.floor(t),subframe=t-math.floor(t))
        bpy.context.view_layer.update();yield
    finally:
        for ad,a,slot,tracks in saved:
            ad.action=a
            if a and slot is not None and hasattr(ad,"action_slot"):
                try:ad.action_slot=slot
                except (TypeError,RuntimeError):pass
            for t,m,solo in tracks:t.mute=m;t.is_solo=solo
        sc.frame_set(frame,subframe=sub);bpy.context.view_layer.update()

def clip_samples(report,limit=24):
    entries=[]
    for clip in report["clips"]:
        for f in (0.,.5,1.):
            if len(entries)>=limit:return entries
            entries.append((clip["name"],f))
    return entries

def capture_obj(obj,report,*,morph=True):
    clips={x["name"]:x for x in report["clips"]};result={}
    # For a skinned object, compare evaluated pose in current state and original clip keys.
    # Current state is not forced to a rest pose (neutral geometry is checked separately).
    result["current"]=Q.surfaces(obj,evaluated=True,attributes=False)
    if S.skin_rig(obj) or obj.animation_data or obj.data.shape_keys:
        for name,f in clip_samples(report):
            with animation_state(clips[name],f):
                result[f"clip:{name}:{f}"]=Q.surfaces(obj,evaluated=True,attributes=False)
    # Explicit isolated relative shapes, including expressions with no animation track.
    key=obj.data.shape_keys
    if morph and key and key.use_relative:
        ad=key.animation_data;action=ad.action if ad else None;slot=getattr(ad,"action_slot",None) if ad else None
        tracks=[(t,t.mute) for t in ad.nla_tracks] if ad else []
        values=[(k,k.value) for k in key.key_blocks[1:]]
        try:
            if ad:ad.action=None
            for t,_ in tracks:t.mute=True
            for k,_ in values:k.value=0
            for k,_ in values[:8]:
                k.value=min(1.,k.slider_max);bpy.context.view_layer.update()
                result["morph:"+k.name]=Q.surfaces(obj,evaluated=True,attributes=False);k.value=0
        finally:
            if ad:
                ad.action=action
                if action and slot is not None and hasattr(ad,"action_slot"):
                    try:ad.action_slot=slot
                    except (TypeError,RuntimeError):pass
            for t,m in tracks:t.mute=m
            for k,v in values:k.value=v
            bpy.context.view_layer.update()
    return result

def compare_poses(a,b,settings,allow_drop=False):
    problems=[];metrics={}
    for state,source in a.items():
        if state not in b:
            if allow_drop and state.startswith("morph:"):continue
            problems.append("estado faltante "+state);continue
        target=b[state]
        q=Q.compare(source,target,settings,attrs=False)
        metrics[state]={k:v for k,v in q.items() if k!="zones"}
        if not q["valid"]:problems.append(state)
    return dict(valid=not problems,states=metrics,problems=problems)

def capture_contract(report):
    # All clip names and durations recorded; up to 24 frame samples / 8 morphs per mesh.
    # Store surfaces one mesh at a time in caller when possible; this dict is for
    # roundtrip of bounded models.
    clips={c["name"]:c for c in report["clips"]}
    poses={};bone_heads={}
    # Capture animation transforms across every owner (not only skin).
    for name,f in clip_samples(report):
        with animation_state(clips[name],f):
            poses[f"{name}:{f}"]={S.objid(o):S.rows(o.matrix_world) for o in S.scene_objects()}
            bone_heads[f"{name}:{f}"]={S.objid(o):{b.name:S.floats(o.matrix_world@b.head) for b in o.pose.bones}
                                            for o in S.scene_objects() if o.type=="ARMATURE"}
    return dict(transforms=poses,bones=bone_heads)

def compare_contract(a,b,settings,*,format="glb",drop=False):
    probs=[];notes=[];am={x["id"]:x for x in a["meshes"]};bm={x["id"]:x for x in b["meshes"]}
    # Exporters may rename node IDs; fall back to exact original object name, never fuzzy matching.
    byname={x["name"]:x for x in b["meshes"]}
    diag=max(float(np.linalg.norm(np.subtract(a["bounds_world"][1],a["bounds_world"][0]))) if a["bounds_world"] else 0.,1e-8)
    tol=max(diag*.0002,1e-5);matrix_tol=.0005
    mapping={}
    for key,m in am.items():
        target=bm.get(key) or byname.get(m["name"])
        if not target:
            probs.append("malla faltante "+m["name"]);continue
        mapping[m["name"]]=target["name"]
        dropped=key in drop if isinstance(drop,set) else bool(drop)
        if not dropped and [k["name"] for k in m["morphs"]]!=[k["name"] for k in target["morphs"]]:probs.append("morphs distintos "+m["name"])
        if not dropped and m["morphs"] and [(k["name"],k["relative"]) for k in m["morphs"]]!=[(k["name"],k["relative"]) for k in target["morphs"]]:
            # GLTF defines each target relative to basis; importer may rename Basis only.
            if any(k["relative"]!=m["morph_basis"] for k in m["morphs"]):probs.append("base relativa distinta "+m["name"])
        if bool(m["skin"])!=bool(target["skin"]):probs.append("skin faltante "+m["name"])
        if target["skin"]:
            sk=target["skin"]
            if sk["unweighted"] or sk["nonfinite"] or sk["max_sum_error"]>.011:probs.append("pesos inválidos "+m["name"])
            if format!="blend" and m["skin"] and sk["max_influences"]!=m["skin"]["max_influences"]:probs.append("cantidad máxima de influencias cambió "+m["name"])
        if len(target["uv_layers"])<len(m["uv_layers"]):probs.append("UV perdida "+m["name"])
        if len(target["vertex_colors"])<len(m["vertex_colors"]):probs.append("color de vértice perdido "+m["name"])
        if format!="obj" and np.linalg.norm(np.array(m["matrix_world"])[:3,3]-np.array(target["matrix_world"])[:3,3])>tol:
            probs.append("pivote desplazado "+m["name"])
    ar={x["name"]:x for x in a["rigs"]};br={x["name"]:x for x in b["rigs"]}
    for name,r in ar.items():
        other=br.get(name) or (b["rigs"][0] if len(ar)==len(br)==1 else None)
        if not other:probs.append("rig faltante "+name);continue
        left={x["name"]:x for x in r["bones"]};right={x["name"]:x for x in other["bones"]}
        if set(left)!=set(right):probs.append("huesos distintos "+name);continue
        maxhead=0.;maxmatrix=0.
        for n,v in left.items():
            w=right[n]
            if v["parent"]!=w["parent"]:probs.append("jerarquía ósea distinta "+n)
            l=np.array(r["object_matrix"])@np.array(v["rest_global"]);rr=np.array(other["object_matrix"])@np.array(w["rest_global"])
            maxhead=max(maxhead,float(np.linalg.norm(l[:3,3]-rr[:3,3])))
            maxmatrix=max(maxmatrix,float(np.max(np.abs(l-rr))))
        if maxhead>tol:probs.append(f"cabezas bind difieren {name}: {maxhead:g}")
        if format=="blend" and maxmatrix>matrix_tol:probs.append(f"matrices bind difieren {name}")
        notes.append(dict(rig=name,max_bind_head_world=maxhead,max_matrix_component_difference=maxmatrix,
                  note="orientación local de huesos puede cambiar por convención GLB/FBX; se verifica deformación"))
    ac={x["name"]:x for x in a["clips"]};bc={x["name"]:x for x in b["clips"]}
    # FBX reimport may prefix stack with object names; only accept unique exact or suffix match.
    clip_mapping={}
    for n,c in ac.items():
        d=bc.get(n)
        if d is None:
            matches=[v for k,v in bc.items() if k.endswith("|"+n) or k.endswith("::"+n)]
            if len(matches)==1:d=matches[0]
        if d is None:probs.append("clip faltante "+n);continue
        clip_mapping[n]=d["name"]
        tolerance=max(1/a["source_scene"]["fps"],.001)
        if abs(c["duration_s"]-d["duration_s"])>tolerance+.0001:probs.append("duración distinta "+n)
    if len(ac)!=len(bc):probs.append("cantidad de clips distinta")
    if format!="obj":
        # Parenting/reparenting special case for glTF armature objects (Blender can introduce
        # a helper), but ordinary hierarchy and transforms must agree.
        an={x["name"]:x for x in a["nodes"]};bn={x["name"]:x for x in b["nodes"]}
        a_ids={x["id"]:x["name"] for x in a["nodes"]};b_ids={x["id"]:x["name"] for x in b["nodes"]}
        for n,x in an.items():
            if n not in bn:
                if x["type"] not in ("ARMATURE",):probs.append("nodo faltante "+n)
                continue
            y=bn[n];p=a_ids.get(x["parent"]);q=b_ids.get(y["parent"])
            if p!=q and x["type"] not in ("ARMATURE",) and not (p in ar or q in br):probs.append("parent distinto "+n)
            if x["type"] not in ("ARMATURE",) and not (x["type"]=="MESH" and am.get(x["id"],{}).get("skin")):
                if np.max(np.abs(np.array(x["matrix_world"])-np.array(y["matrix_world"])))>max(tol,matrix_tol):probs.append("transformación distinta "+n)
    return dict(valid=not probs,problems=probs,notes=notes,mapping_names=mapping,mapping_clips=clip_mapping,pivot_tolerance_world=tol,bind_matrix_tolerance=matrix_tol)

def remap_pose_states(states,mapping):
    reverse={v:k for k,v in mapping.items()};out={}
    for key,value in states.items():
        if key.startswith("clip:"):
            name,f=key[5:].rsplit(":",1);key="clip:"+reverse.get(name,name)+":"+f
        out[key]=value
    return out

def remap_motion_states(contract,mapping):
    reverse={v:k for k,v in mapping.items()}
    out={}
    for category,states in contract.items():
        out[category]={reverse.get(key.rsplit(":",1)[0],key.rsplit(":",1)[0])+":"+key.rsplit(":",1)[1]:v for key,v in states.items()}
    return out

def compare_motion(a,b,contract_a,contract_b,settings):
    problems=[];max_head=0.;max_transform=0.
    diag=max(float(np.linalg.norm(np.subtract(a["bounds_world"][1],a["bounds_world"][0]))) if a["bounds_world"] else 0.,1e-8)
    tol=max(diag*.002,1e-4)
    for state,mats in contract_a["transforms"].items():
        other=contract_b["transforms"].get(state)
        if other is None:problems.append("muestra animada ausente "+state);continue
        for key,m in mats.items():
            if key in other:
                d=float(np.linalg.norm(np.array(m)[:3,3]-np.array(other[key])[:3,3]));max_transform=max(max_transform,d)
    for state,rigs in contract_a["bones"].items():
        for key,bones in rigs.items():
            other=contract_b["bones"].get(state,{}).get(key)
            if other is None:
                all_rigs=list(contract_b["bones"].get(state,{}).values())
                other=all_rigs[0] if len(all_rigs)==1 else None
            if other is None:problems.append("muestra ósea ausente "+state);continue
            for n,head in bones.items():
                if n not in other:problems.append("hueso animado ausente "+n);continue
                max_head=max(max_head,float(np.linalg.norm(np.subtract(head,other[n]))))
    if max_head>tol:problems.append("error de cabezas animadas")
    if max_transform>tol:problems.append("root motion/traslación distinta")
    return dict(valid=not problems,problems=problems,max_bone_head_error_world=max_head,max_object_translation_error_world=max_transform,tolerance_world=tol,
                sampled_clip_states=len(contract_a["transforms"]))
