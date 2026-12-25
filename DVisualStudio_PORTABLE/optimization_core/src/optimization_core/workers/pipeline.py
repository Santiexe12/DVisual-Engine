# SPDX-License-Identifier: GPL-3.0-or-later
"""Exportación real, verificación en escenas limpias y LOD independiente."""
from __future__ import annotations
import bpy,numpy as np, json, hashlib, shutil, time, importlib.util, math, re
from pathlib import Path
from . import scene as S, quality as Q, animcheck as A, textures as T

def emit(phase,value):
    print("@@OPT@@"+json.dumps(dict(phase=phase,value=value)),flush=True)
def write_json(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
def no_backup_save(path):
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(path),compress=True)
def read_blend(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
def pack_images():
    # No external reference in final blend; keep packed payload with portable names.
    for im in bpy.data.images:
        if im.source not in ("FILE","GENERATED"):continue
        if im.users and all(im.size):
            if not im.packed_file:im.pack()
            if im.packed_file:
                suffix=Path(im.filepath).suffix.lower() or ".png"
                im.filepath="//textures/"+S.image_id(im)+suffix
    # Embedded scripts not part of game asset, and never run.
    for text in list(bpy.data.texts):bpy.data.texts.remove(text)
def prepare_source(req):
    source=Path(req["source"]);root=Path(req["source_root"])
    warnings=S.read_asset(source,root)
    report=S.audit_scene(root,warnings)
    if source.suffix.lower() in (".glb",".gltf"):report["unit"].update(known=True,scale_length=1.0,system="glTF metros")
    return source,root,report
def guard_formats(report,settings):
    formats=settings["formats"]
    for im in report["images"]:
        S.guard(not im["missing"],"MISSING_TEXTURE","No se puede publicar con una textura faltante",image=im["name"])
        S.guard(im["source"] not in ("MOVIE","SEQUENCE","TILED"),"UNSUPPORTED_IMAGE","Secuencia/UDIM no autocontenida por O1",image=im["name"])
    if set(formats)-{"blend"}:
        S.guard(not report["instances"],"UNSUPPORTED_INSTANCES","Instancias evaluadas requieren BLEND; convierte a objetos reales explícitamente antes de GLB/FBX")
        unsupported=[m["name"] for m in report["materials"] if m["incompatible_nodes"]]
        S.guard(not unsupported,"UNSUPPORTED_MATERIAL","Grafo no representable fielmente; elige BLEND para conservarlo",materials=unsupported)
        bad=[m["name"] for m in report["meshes"] if m["unsupported_modifiers"]]
        S.guard(not bad,"UNSUPPORTED_MODIFIERS","Modificadores adicionales: conserva BLEND o aplica manualmente antes de exportar",objects=bad)
        S.guard(not any(m["morphs"] and not m["morph_relative"] for m in report["meshes"]),"UNSUPPORTED_MORPH","Shape keys absolutas necesitan formato BLEND")
        for m in report["meshes"]:
            if m["morphs"] and any(k["relative"]!=m["morph_basis"] or k["vertex_group"] for k in m["morphs"]):
                raise S.Failure("UNSUPPORTED_MORPH","Base relativa encadenada o máscara de morph no garantizada en GLB/FBX, conserva BLEND",object=m["name"])
            if m["skin"]:
                S.guard(not m["skin"]["unweighted"] and not m["skin"]["nonfinite"],"INVALID_SKIN","Malla con vértices sin peso o peso inválido",object=m["name"])
        unsupported_nodes=[n["name"] for n in report["nodes"] if n["type"] not in ("MESH","ARMATURE","EMPTY","LIGHT","CAMERA")]
        S.guard(not unsupported_nodes,"UNSUPPORTED_OBJECT","Objetos no exportables sin alterar datos; usa BLEND",objects=unsupported_nodes)
    if "obj" in formats:
        S.guard(not report["rigs"] and not report["clips"] and not any(m["morphs"] for m in report["meshes"]),"OBJ_STATIC_ONLY","OBJ no exporta rigs, acciones ni morphs")
        S.guard(not any(n["type"]!="MESH" or n["parent"] for n in report["nodes"]),"OBJ_HIERARCHY","OBJ no conserva jerarquías/empties; usa GLB o BLEND")
    if "fbx" in formats:
        pbr=any(m["alpha"] or any(any(r in ("roughness","metallic","ao","normal","transmission") for r in u["roles"]) for u in m["images"]) for m in report["materials"])
        S.guard(not pbr or settings["allow_fbx_material_loss"],"FBX_MATERIAL_LIMIT","FBX no garantiza equivalencia PBR/alpha. Activa pérdida material explícita o usa GLB.",suggestion="allow_fbx_material_loss=true")
    for o in S.scene_objects():
        # Driver evaluation may be unsupported and can contain executable expressions.
        # Refuse conversion of external driven assets; keep explicit BLEND with disabled autoexec.
        for block in (o,o.data.shape_keys if o.type=="MESH" else None):
            if block and block.animation_data and block.animation_data.drivers and set(formats)-{"blend"}:
                raise S.Failure("UNSUPPORTED_DRIVER","Drivers personalizados requieren BLEND",object=o.name)
def object_candidate(obj,row,settings,report,lod,previous):
    original=obj.data;before=S.mesh_counts(original)[1];target=min(before,row["targets"][lod])
    reasons=list(row["reasons"]);warnings=[]
    m=next(x for x in report["meshes"] if x["id"]==row["id"])
    # Maintain shared datablocks / instances unless user explicitly builds separate objects.
    if m["shared_mesh_users"]>1:reasons.append("datos de malla compartidos; se conserva instancing")
    if m["vertex_colors"]:reasons.append("atributos de color protegidos")
    # Skin with morphs keeps topology/keys and animation. Optional distant morph drop
    # is only allowed if morphs not animated; otherwise preserve and report.
    drop_requested=lod in settings["drop_morphs_lod"] and bool(m["morphs"])
    drop=False
    if drop_requested:
        key=original.shape_keys
        if key and key.animation_data and (key.animation_data.action or len(key.animation_data.nla_tracks) or len(key.animation_data.drivers)):
            warnings.append("Opt-in morph omitido: hay animación de pesos; se preserva el clip.")
        elif key and not m["skin"] and m["shared_mesh_users"]==1 and not any(r!="morphs protegidos; no reproyección insegura" for r in reasons):
            drop=True;reasons=[];target=min(before,max(12,round(before*settings["lods"][lod-1])))
        else:warnings.append("Opt-in morph omitido por otra protección de pieza.")
    reduction=not reasons and target<before and settings["geometry"]
    skin=m["skin"]
    explicit_lock=row["id"] in settings["protected"]
    if explicit_lock:skin=None
    clean_eligible=bool(settings["clean_degenerate"] and m["degenerate_faces"] and not explicit_lock and not m["skin"] and not m["morphs"] and m["shared_mesh_users"]==1)
    source=Q.surfaces(obj) if reduction or clean_eligible or (skin and settings["max_influences"]) else None
    edge_ids,edge_ref=Q.edge_points(obj) if reduction and settings["protect_edges"] else (set(),np.empty((0,3)))
    protected=Q.protected_groups(obj,settings,edge_ids) if reduction else set()
    if reduction and len(protected)>=len(original.vertices)*.98:
        reasons.append("contorno/región cubre casi toda la pieza");reduction=False
    orig_pose=A.capture_obj(obj,report,morph=not drop) if source is not None and (skin or m["morphs"]) else None
    attempts=[]
    candidate_targets=[target]
    if reduction:
        # At most three independent variants; each starts from the original.
        candidate_targets.extend([round((target+before)/2),round((target+3*before)/4)])
        if previous is not None:candidate_targets.append(previous["chosen_target"])
    candidate_targets=sorted(set(min(before,max(1,x)) for x in candidate_targets if x<before))
    if not reduction:candidate_targets=[]
    candidate_targets.append(before)
    accepted=None
    # Even a protected morph mesh may have over-limit influences; retain the mesh if
    # truncating would exceed the tolerance or invalidate evaluated states.
    for candidate in candidate_targets:
        use_original=(candidate==before and not (settings["clean_degenerate"] and m["degenerate_faces"] and not explicit_lock and not m["skin"] and not m["morphs"] and m["shared_mesh_users"]==1) and (not skin or not settings["max_influences"] or skin["max_influences"]<=settings["max_influences"] and skin["max_sum_error"]<=1e-6) and not drop)
        obj.data=original
        temp=None;cleaned=0;loss={"valid":True,"affected_vertices":0,"max_discarded":0.,"discarded_weight":0.}
        try:
            if not use_original:
                temp=original.copy();obj.data=temp
                if drop:obj.shape_key_clear()
                if settings["clean_degenerate"] and not explicit_lock and not m["skin"] and not obj.data.shape_keys and m["shared_mesh_users"]==1:
                    cleaned=Q.clean(obj,True)
                if candidate<before:Q.reduce(obj,candidate,settings,protected)
                if skin:
                    loss=Q.limit_weights(obj,settings["max_influences"],settings["weight_loss"])
                    if not loss["valid"]:raise S.Failure("SKIN_QUALITY",loss.get("reason","peso perdido"))
                bpy.context.view_layer.update()
            count=S.mesh_counts(obj.data)[1]
            if previous is not None and count>previous["after"] and candidate!=before:
                raise S.Failure("LOD_MONOTONIC","No mejora el nivel anterior")
            if source is not None and (candidate<before or loss["affected_vertices"] or drop or cleaned):
                after=Q.surfaces(obj);quality=Q.compare(source,after,settings)
                if not quality["valid"]:raise S.Failure("SURFACE_QUALITY","Muestreo de calidad fuera de tolerancia",metrics=quality)
                if settings["protect_edges"] and reduction:
                    _,ep=Q.edge_points(obj);edges=Q.edge_check(edge_ref,ep,quality["diagonal_world"],settings)
                    quality["protected_edges"]=edges
                    if not edges["valid"]:raise S.Failure("EDGE_QUALITY","Contorno/UV seam fuera de tolerancia",metrics=edges)
                topo=S.topology(obj.data)
                if topo["components"]!=m["components"] or topo["non_manifold_edges"]>m["non_manifold_edges"]:
                    raise S.Failure("TOPOLOGY_QUALITY","La reducción cambió componentes o non-manifold")
                if orig_pose:
                    pose=A.compare_poses(orig_pose,A.capture_obj(obj,report,morph=not drop),settings,drop)
                    quality["deformation"]=pose
                    if not pose["valid"]:raise S.Failure("DEFORMATION_QUALITY","Deformación fuera de tolerancia",metrics=pose)
            else:quality=dict(valid=True,p50_relative=0.,p95_relative=0.,p99_relative=0.,max_relative=0.,note="geometría original e influencias sin cambio")
            # If original protected by fallback, allow weight budget miss, never falsify it.
            accepted=dict(id=row["id"],name=obj.name,before=before,after=count,requested=target,chosen_target=candidate,
                          quality=quality,weight_loss=loss,cleaned_faces=cleaned,protected_reasons=reasons,warnings=warnings,
                          dropped_morphs=[k["name"] for k in m["morphs"]] if drop else [],
                          budget_met=count<=target,attempts=attempts)
            break
        except (S.Failure,RuntimeError,ValueError) as e:
            attempts.append(dict(target=candidate,reason=str(e),code=getattr(e,"code","DECIMATE_FAILED"),context=getattr(e,"context",{})))
            failed=obj.data;obj.data=original
            if failed!=original and failed.users==0:bpy.data.meshes.remove(failed)
            if candidate==before:
                # Original, untouched: prefer quality to requested budgets. Already inspected.
                accepted=dict(id=row["id"],name=obj.name,before=before,after=before,requested=target,chosen_target=before,
                     quality=dict(valid=True,p50_relative=0.,p95_relative=0.,p99_relative=0.,max_relative=0.,note="fallback a fuente sin modificación"),
                     weight_loss=dict(valid=True,affected_vertices=0,max_discarded=0.,discarded_weight=0.),cleaned_faces=0,
                     protected_reasons=reasons+["fallo de variante: se conserva original"],warnings=warnings,
                     dropped_morphs=[],budget_met=before<=target,attempts=attempts)
                break
    if accepted is None:raise S.Failure("OPTIMIZATION_FAILED","No hay variante segura",object=obj.name)
    if previous is not None and accepted["after"]>previous["after"]:
        accepted["warnings"].append("LOD no monotónico: variante anterior no reprodujo tolerancia; conservada fuente por calidad.")
    if accepted["after"]>target:accepted["warnings"].append("Meta de triángulos no alcanzada; se prioriza calidad.")
    return accepted

def gltf_module(suite):
    p=Path(suite)/"character_core"/"src"/"character_core"/"export"/"gltf_check.py"
    spec=importlib.util.spec_from_file_location("_dvisual_gltf_check",p);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def compatible_kwargs(op,kwargs):
    avail={p.identifier for p in op.get_rna_type().properties}
    return {k:v for k,v in kwargs.items() if k in avail}
def export_file(fmt,path,report,settings):
    path.parent.mkdir(parents=True,exist_ok=True);sc=bpy.context.scene
    if fmt=="blend":no_backup_save(path);return
    if fmt=="glb":
        many=max([m["skin"]["max_influences"] for m in report["meshes"] if m["skin"]]+[4])
        has_nla=any(t for _,b in S.datablocks() if b.animation_data for t in b.animation_data.nla_tracks if len(t.strips))
        # Preserve clips from the imported source, not synthetic Character pose clips.
        kw=dict(filepath=str(path),export_format="GLB",use_selection=False,use_visible=False,use_renderable=False,
             export_yup=True,export_apply=False,export_extras=True,export_skins=True,export_def_bones=False,
             export_rest_position_armature=True,export_morph=True,export_morph_normal=True,export_morph_tangent=False,
             export_texcoords=True,export_normals=True,export_tangents=True,export_animations=bool(report["clips"]),
             export_animation_mode="NLA_TRACKS" if has_nla else "ACTIONS",export_frame_range=False,export_force_sampling=True,
             export_cameras=True,export_lights=True,export_influence_nb=max(4,many),export_all_influences=many>4,
             export_image_format="AUTO",export_keep_originals=False)
        bpy.ops.export_scene.gltf(**compatible_kwargs(bpy.ops.export_scene.gltf,kw))
    elif fmt=="fbx":
        # FBX's per-NLA-strip mode creates a take per *owner*, splitting
        # simultaneous skin/morph animation. For one imported clip, bake the
        # actual scene evaluation once under the original clip name.
        def write_fbx(nla,all_actions):
            bpy.ops.export_scene.fbx(filepath=str(path),use_selection=False,object_types={"EMPTY","ARMATURE","MESH","LIGHT","CAMERA"},
               axis_forward="-Z",axis_up="Y",apply_unit_scale=True,apply_scale_options="FBX_SCALE_UNITS",
               use_mesh_modifiers=False,mesh_smooth_type="FACE",add_leaf_bones=False,use_armature_deform_only=False,
               bake_anim=bool(report["clips"]),bake_anim_use_all_actions=all_actions,bake_anim_use_nla_strips=nla,
               bake_anim_simplify_factor=0.,path_mode="COPY",embed_textures=True,use_custom_props=True)
        if len(report["clips"])==1 and len(report["clips"][0]["tracks"])>1:
            clip=report["clips"][0];old_name=sc.name;old_start,old_end=sc.frame_start,sc.frame_end
            try:
                with A.animation_state(clip,0.):
                    sc.name=clip["name"];sc.frame_start=math.floor(clip["start"]);sc.frame_end=math.ceil(clip["end"])
                    write_fbx(False,False)
            finally:sc.name=old_name;sc.frame_start=old_start;sc.frame_end=old_end
        else:
            tracks=[(t,t.mute) for _,b in S.datablocks() if b.animation_data for t in b.animation_data.nla_tracks]
            try:
                for t,_ in tracks:t.mute=False
                write_fbx(bool(tracks),not bool(tracks))
            finally:
                for t,m in tracks:t.mute=m
    elif fmt=="obj":
        bpy.ops.wm.obj_export(filepath=str(path),export_selected_objects=False,export_materials=True,path_mode="COPY",
                   up_axis="Y",forward_axis="NEGATIVE_Z",export_triangulated_mesh=True,apply_modifiers=False)
    S.guard(path.is_file() and path.stat().st_size>0,"EXPORT_EMPTY","Exportador no generó archivo",format=fmt)
def material_check(a,b,fmt,settings):
    if fmt=="fbx" and settings["allow_fbx_material_loss"]:return dict(valid=True,notes=["Pérdida PBR/alpha FBX aceptada explícitamente; mapas complementarios."],problems=[])
    if fmt=="obj":return dict(valid=True,notes=["MTL limitado; propiedades PBR no certificadas."],problems=[])
    source=a["materials"];by={m["name"]:m for m in b["materials"]};problems=[]
    ai={x["id"]:x for x in a["images"]};bi={x["id"]:x for x in b["images"]}
    for m in source:
        other=by.get(m["name"])
        if not other:problems.append("material faltante "+m["name"]);continue
        if m["alpha"]!=other["alpha"] or m["alpha_kind"]!=other["alpha_kind"]:problems.append("alpha distinto "+m["name"])
        if m["alpha_cutoff"] is not None and other["alpha_cutoff"] is not None and abs(m["alpha_cutoff"]-other["alpha_cutoff"])>.01:problems.append("umbral alpha distinto "+m["name"])
        if m["backface_culling"]!=other["backface_culling"] and fmt!="fbx":problems.append("doble cara distinta "+m["name"])
        if fmt=="blend":
            if m["incompatible_nodes"]!=other["incompatible_nodes"]:problems.append("grafo distinto "+m["name"])
        roles={r for u in m["images"] for r in u["roles"] if r not in ("unclassified","other")}
        after={r for u in other["images"] for r in u["roles"] if r not in ("unclassified","other")}
        if not roles<=after:problems.append("mapas faltantes "+m["name"]+": "+",".join(sorted(roles-after)))
        if fmt in ("glb","blend"):
            for use in m["images"]:
                original=ai[use["image"]]
                for role in use["roles"]:
                    if role in ("other","unclassified"):continue
                    options=[(bi[v["image"]],v) for v in other["images"] if role in v["roles"]]
                    if options and not any((x["width"],x["height"])==(original["width"],original["height"]) and
                             v["sampler"]["extension"]==use["sampler"]["extension"] for x,v in options):
                        problems.append("dimensión/sampler distinto "+m["name"]+"/"+role)
        for key,v in m["properties"].items():
            if key in ("Base Color","Metallic","Roughness","Alpha","Emission Color","Emission Strength") and not v["linked"] and key in other["properties"]:
                w=other["properties"][key]
                if not w["linked"] and np.max(np.abs(np.subtract(v["value"],w["value"])))>.025:
                    problems.append("factor de material distinto "+m["name"]+"/"+key)
    return dict(valid=not problems,problems=problems,notes=[])
def export_maps(path,report):
    # Complementary portable maps for FBX/OBJ; names stable, no repeated lossy conversion.
    folder=path.parent/"textures";folder.mkdir(exist_ok=True);mapping=[]
    for rec in report["images"]:
        im=bpy.data.images.get(rec["name"])
        if not im or not all(im.size):continue
        if im.packed_file:
            raw=bytes(im.packed_file.data)
            ext=".png" if raw[:4]==b"\x89PNG" else ".jpg" if raw[:2]==b"\xff\xd8" else None
            if ext:
                p=folder/(rec["id"]+ext)
                if not p.exists():p.write_bytes(raw)
            else:
                p=folder/(rec["id"]+".png");T._write(T.cc_shading.pixels(im),p,im.colorspace_settings.name,im.alpha_mode)
        else:
            p=folder/(rec["id"]+".png");T._write(T.cc_shading.pixels(im),p,im.colorspace_settings.name,im.alpha_mode)
        mapping.append(dict(image=rec["name"],path="textures/"+p.name,roles=sorted({r for u in rec["uses"] for r in u["roles"]})))
    write_json(path.parent/"texture_manifest.json",mapping)

def raw_gltf_info(mod,path):
    d,b=mod.load(path);stats=mod.check(path)
    S.guard(stats["valid"],"GLTF_INVALID","Accesores/refs GLB inválidos",problems=stats["problems"])
    # Validate animation sampler lengths/times and channels.
    animations=[]
    for a in d.get("animations",[]):
        times=[];channels=[]
        for s in a.get("samplers",[]):
            t=mod.accessor(d,b,s["input"]).ravel();v=mod.accessor(d,b,s["output"])
            S.guard(len(t)>0 and np.isfinite(t).all() and np.all(np.diff(t)>0) and np.isfinite(v).all(),"GLTF_INVALID","Animación con muestras inválidas")
            times.extend([float(t[0]),float(t[-1])])
        for c in a.get("channels",[]):
            S.guard(0<=c["sampler"]<len(a["samplers"]) and 0<=c["target"]["node"]<len(d["nodes"]),"GLTF_INVALID","Canal inválido")
            channels.append(dict(node=d["nodes"][c["target"]["node"]].get("name"),path=c["target"]["path"]))
        animations.append(dict(name=a.get("name"),duration_s=max(times)-min(times) if times else 0.,channels=channels))
    stats["animation_contract"]=animations
    stats["materials_full"]=[dict(name=m.get("name"),alpha_mode=m.get("alphaMode","OPAQUE"),alpha_cutoff=m.get("alphaCutoff"),double_sided=m.get("doubleSided",False),
        pbr=m.get("pbrMetallicRoughness",{}),occlusion=m.get("occlusionTexture"),normal=m.get("normalTexture")) for m in d.get("materials",[])]
    return stats

def verify_roundtrip(fmt,path,before,settings,source_file,source_pose,source_surface,source_motion,suite):
    raw=raw_gltf_info(gltf_module(suite),path) if fmt=="glb" else None
    warnings=S.read_asset(path,path.parent)
    after=S.audit_scene(path.parent,warnings)
    contract=A.compare_contract(before,after,settings,format=fmt)
    mat=material_check(before,after,fmt,settings)
    # Comparison on same named nodes, with actual evaluated geometry (not just counts).
    byid={S.objid(o):o for o in S.mesh_objects()};byname={o.name:o for o in S.mesh_objects()}
    checks=[];problems=list(contract["problems"])+list(mat["problems"])
    for m in before["meshes"]:
        obj=byid.get(m["id"]) or byname.get(m["name"])
        if obj is None:continue
        # GLB splits at material/UV; neutral geometry may contain duplicates.
        a=source_surface[m["id"]];b=Q.surfaces(obj,attributes=fmt!="obj")
        q=Q.compare(a,b,settings,attrs=fmt!="obj",group=fmt!="fbx")
        if not q["valid"]:problems.append("superficie reimportada "+m["name"])
        pose=A.compare_poses(source_pose[m["id"]],A.remap_pose_states(A.capture_obj(obj,after),contract["mapping_clips"]),settings)
        if not pose["valid"]:problems.append("pose reimportada "+m["name"])
        checks.append(dict(id=m["id"],name=m["name"],surface=q,deformation=pose))
    motion=A.compare_motion(before,after,source_motion,A.remap_motion_states(A.capture_contract(after),contract["mapping_clips"]),settings)
    if not motion["valid"]:problems.extend(motion["problems"])
    # Actual export triangle count should match mesh display, except explicitly retained evaluated BLEND.
    if fmt in ("glb","fbx","obj") and before["totals"]["mesh_object_triangles"]!=after["totals"]["mesh_object_triangles"]:
        problems.append("conteo de triángulos distinto tras reimportación")
    if raw and raw["stats"]["triangles"]!=after["totals"]["mesh_object_triangles"]:problems.append("conteo GLB difiere de reimportación")
    S.guard(not problems,"ROUNDTRIP_FAILED","El archivo exportado no conserva el contrato",format=fmt,problems=problems,checks=checks,contract=contract,motion=motion,materials=mat)
    return dict(valid=True,format=fmt,contract=contract,materials=mat,motion=motion,objects=checks,counts=after["totals"],gltf=raw,
                compatibility_notes=["Validación Blender headless y accesores propios; motor de juego no ejecutado."])

def make_rig_contract(report):
    # Generic contract: no invent semantic IDs or old metrics from Character.
    return dict(schema_version="1.0",kind="OptimizationRigContract",unit=report["unit"],rigs=report["rigs"],
        morphs={m["name"]:m["morphs"] for m in report["meshes"] if m["morphs"]},clips=report["clips"],
        weights={m["name"]:m["skin"] for m in report["meshes"] if m["skin"]},note="Contrato genérico medido por LOD; rig_source.json conserva semántica original si existe.")

def source_gltf(source,suite):
    if source.suffix.lower() not in (".glb",".gltf"):return None
    if source.suffix.lower()==".glb":
        mod=gltf_module(suite);doc,_=mod.load(source)
    else:doc=json.loads(source.read_text("utf-8-sig"))
    return dict(extensions_required=doc.get("extensionsRequired",[]),extensions_used=doc.get("extensionsUsed",[]),
        clips=[dict(name=a.get("name"),channels=len(a.get("channels",[]))) for a in doc.get("animations",[])],
        materials=[dict(name=m.get("name"),alpha_mode=m.get("alphaMode","OPAQUE"),alpha_cutoff=m.get("alphaCutoff",.5),
                        double_sided=m.get("doubleSided",False)) for m in doc.get("materials",[])],
        meshes=[dict(name=m.get("name"),morph_names=m.get("extras",{}).get("targetNames",[])) for m in doc.get("meshes",[])])
def inspect(req):
    emit("import",.05);source,root,report=prepare_source(req);emit("audit",.9)
    raw=source_gltf(source,req["suite"])
    if raw:report["gltf_source_contract"]=raw
    emit("inspect",1.);return report
def process(req):
    start=time.monotonic();source,root,original=prepare_source(req);plan=req["plan"];settings=plan["settings"];out=Path(req["output"])
    supplied=req["report"];guard_formats(original,settings)
    source_raw=source_gltf(source,req["suite"])
    if source_raw:
        known={"KHR_materials_unlit","KHR_texture_transform","KHR_materials_clearcoat","KHR_materials_transmission",
               "KHR_materials_ior","KHR_materials_specular","KHR_materials_emissive_strength","KHR_materials_volume","KHR_materials_sheen",
               "KHR_materials_anisotropy","KHR_materials_iridescence","KHR_mesh_quantization","KHR_materials_pbrSpecularGlossiness"}
        unknown=set(source_raw["extensions_required"])-known
        S.guard(not unknown,"GLTF_EXTENSION","Extensión requerida no verificada",extensions=sorted(unknown))
        # Input contract checks against actual imported objects; no silent dropping.
        if source_raw["clips"]:
            imported_names={c["name"] for c in original["clips"]}
            S.guard(all(c["name"] is None or c["name"] in imported_names for c in source_raw["clips"]),"IMPORT_CLIP_LOSS","La importación no conservó todos los nombres de clips",source=source_raw["clips"],imported=sorted(imported_names))
    settings=dict(settings)
    settings["protected_material_ids"]={mid for m in original["meshes"] if m["id"] in settings["protected"] for mid in m["used_materials"]}
    S.guard({(m["id"],m["triangles"]) for m in supplied["meshes"]}=={(m["id"],m["triangles"]) for m in original["meshes"]},"SOURCE_MISMATCH","Fuente importada difiere de inspección")
    # Limit estimated simultaneous samples conservatively; fail before allocating giant pose buffers.
    pose_count=1+min(24,len(original["clips"])*3)+8
    skin_vertices=sum(m["vertices"] for m in original["meshes"] if m["skin"] or m["morphs"])
    S.guard(original["memory"]["estimated_processing_bytes"]+skin_vertices*48*pose_count<=2*1024**3,
            "RESOURCE_LIMIT","Estimación de RAM supera 2 GiB; divide el modelo o simplifica mediante proyecto aparte")
    for o in S.scene_objects():o["_dvisual_opt_id"]=S.objid(o)
    # Baseline packed snapshot used for each LOD. All files under temporary staging.
    work=out.parent;baseline=work/"baseline.blend";pack_images();no_backup_save(baseline)
    levels=[];prior={};warnings=list(plan["warnings"]);maps_manifest=[]
    for lod in range(plan["levels"]):
        base_progress=lod/plan["levels"];step=1/plan["levels"]
        emit(f"LOD{lod}:geometria",base_progress+.04*step);read_blend(baseline)
        objects=S.name_map();rows=[]
        for i,row in enumerate(plan["objects"]):
            obj=objects.get(row["id"]);S.guard(obj is not None,"SOURCE_MISMATCH","Objeto no encontrado",id=row["id"])
            rows.append(object_candidate(obj,row,settings,original,lod,prior.get(row["id"])))
            emit(f"LOD{lod}:geometria",base_progress+(.05+.38*(i+1)/max(1,len(plan["objects"])))*step)
        prior={r["id"]:r for r in rows}
        # Material operations happen once per level, always from baseline. LODs share
        # identical images within GLB if interpretation compatible; disk reported per file.
        tempmaps=work/f"maps{lod}";texture_records,texture_warnings,image_mapping=T.resize_materials(work,tempmaps,settings)
        orm,orm_warnings=T.pack_orm(work,tempmaps,settings);mapping=T.dedupe_materials(work,settings)
        pack_images()
        optimized=S.audit_scene(work,texture_warnings+orm_warnings)
        optimized["unit"]=original["unit"]
        if original["unit"]["known"]:
            for row in rows:
                for key in ("p50","p95","p99","max"):
                    if key+"_world" in row["quality"]:row["quality"][key+"_m"]=row["quality"][key+"_world"]*original["unit"]["scale_length"]
        contract=A.compare_contract(original,optimized,settings,format="blend",drop={r["id"] for r in rows if r["dropped_morphs"]})
        S.guard(contract["valid"],"CONTRACT_LOSS","La edición alteró el contrato protegido",problems=contract["problems"])
        # In-project editable snapshot to export each format without repeatedly degrading a level.
        level_path=work/f"level{lod}.blend";no_backup_save(level_path)
        source_surface={};source_pose={}
        for o in S.mesh_objects():
            source_surface[S.objid(o)]=Q.surfaces(o)
            source_pose[S.objid(o)]=A.capture_obj(o,optimized)
        motion=A.capture_contract(optimized)
        exported=[]
        for fi,fmt in enumerate(settings["formats"]):
            emit(f"LOD{lod}:export_{fmt}",base_progress+(.48+.42*fi/len(settings["formats"]))*step)
            read_blend(level_path)
            folder=out/fmt
            # OBJ/FBX own subfolder for every level avoids collisions in MTL or embedded images.
            if fmt in ("obj","fbx"):folder=folder/f"LOD{lod}"
            path=folder/f"asset_LOD{lod}.{fmt}"
            export_file(fmt,path,optimized,settings)
            if fmt in ("fbx","obj"):export_maps(path,optimized)
            # Native FBX exporter can emit absolute paths; replace staging prefix length-preserving,
            # then reimport to prove payload remains valid (adapted from Character exporting.hide_paths).
            if fmt=="fbx":
                blob=path.read_bytes()
                for parent in (work,path.parent):
                    for text in {str(parent),parent.as_posix(),str(parent).replace("/","\\")}:
                        for sep in ("/","\\"):
                            old=(text+sep).encode("utf-8");blob=blob.replace(old,(b"./"*len(old))[:len(old)-1]+b"/" if len(old)%2 else b"./"*(len(old)//2))
                path.write_bytes(blob)
            res=verify_roundtrip(fmt,path,optimized,settings,source,source_pose,source_surface,motion,req["suite"])
            res["path"]=path.relative_to(out).as_posix();res["bytes"]=path.stat().st_size
            if fmt=="glb" and source_raw:
                # Alpha MASK/BLEND/OPAQUE and sidedness must survive. Renamed equivalent materials
                # matched via explicit dedupe mapping, not a display-name heuristic.
                final={m["name"]:m for m in res["gltf"]["materials_full"]}
                for m in source_raw["materials"]:
                    if m["name"] is None:continue
                    after=final.get(mapping.get(m["name"],m["name"]))
                    if after is None:continue  # material used? scene material check covers actual slots
                    S.guard(after["alpha_mode"]==m["alpha_mode"] and after["double_sided"]==m["double_sided"],
                       "ALPHA_LOSS","Modo alpha/doble cara cambió",material=m["name"],before=m,after=after)
                    if m["alpha_mode"]=="MASK":
                        S.guard(abs(float(after["alpha_cutoff"] if after["alpha_cutoff"] is not None else .5)-m["alpha_cutoff"])<=.01,
                               "ALPHA_LOSS","Umbral alpha cambió",material=m["name"])
            exported.append(res)
        del source_surface,source_pose,motion
        write_json(out/f"rig_LOD{lod}.json",make_rig_contract(optimized))
        orig_total=original["totals"]["mesh_object_triangles"];after_total=optimized["totals"]["mesh_object_triangles"]
        target_total=sum(r["requested"] for r in rows)
        desired_total=plan["requested_triangles"] if lod==0 else round(levels[0]["after"]["mesh_object_triangles"]*settings["lods"][lod-1])
        level=dict(lod=lod,before=original["totals"],after=optimized["totals"],objects=rows,target_triangles=desired_total,allocated_triangles=target_total,
           budget=dict(triangles_met=after_total<=desired_total,
               materials_met=settings["materials"] is None or optimized["totals"]["material_count"]<=settings["materials"],
               textures_met=settings["max_texture"] is None or all(max(x["width"],x["height"])<=settings["max_texture"] for x in optimized["images"]),
               influences_met=settings["max_influences"] is None or all(m["skin"]["max_influences"]<=settings["max_influences"] for m in optimized["meshes"] if m["skin"])),
           reduction_pct=100*(1-after_total/max(orig_total,1)),memory=optimized["memory"],texture_operations=texture_records,orm=orm,
           material_mapping=mapping,image_mapping=image_mapping,materials=optimized["materials"],images=optimized["images"],
           mesh_metrics=optimized["meshes"],warnings=optimized["risks"],exports=exported,
           rig_contract=f"rig_LOD{lod}.json",quality_valid=all(x["quality"]["valid"] for x in rows))
        levels.append(level)
        emit(f"LOD{lod}:validado",base_progress+step*.98)
    lod_manifest=dict(schema_version="1.0",layout="files",simultaneous=False,levels=[
        dict(lod=l["lod"],threshold_screen_fraction=[1.,.35,.17,.075][l["lod"]],triangles=l["after"]["triangles"],
             files=[e["path"] for e in l["exports"]],morphs_removed=[m for x in l["objects"] for m in x["dropped_morphs"]]) for l in levels],
        note="Fracciones sugeridas, ajustar a FOV/tamaño/viewport; no activan LOD automático.")
    write_json(out/"lod_manifest.json",lod_manifest)
    validation=dict(valid=True,quality_valid=all(l["quality_valid"] for l in levels),
        budget_met=all(all(l["budget"].values()) for l in levels),levels=len(levels),roundtrips=sum(len(l["exports"]) for l in levels),
        compatibility_not_tested=["Godot/Unity/Unreal", "Windows/Blender 5", "hardware destino"],warnings=warnings,
        sampled_quality="BVH bidireccional por superficie/material, muestras deterministas; no Hausdorff exacto",
        animation_sample_limit="Hasta 24 estados de clip (inicio/medio/fin), hasta 8 morphs aislados por malla; todos los nombres y duración comprobados.")
    emit("complete",1.)
    return dict(levels=levels,validation=validation,source_contract=dict(unit=original["unit"],rigs=original["rigs"],clips=original["clips"],
         morphs={m["name"]:m["morphs"] for m in original["meshes"] if m["morphs"]},names={m["id"]:m["name"] for m in original["meshes"]}),
         warnings=warnings,worker_elapsed_s=round(time.monotonic()-start,3))
