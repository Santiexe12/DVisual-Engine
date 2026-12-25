# SPDX-License-Identifier: GPL-3.0-or-later
"""Auditor genérico en Blender. Importa helpers de Character exclusivamente en el worker."""
from __future__ import annotations
import bpy, numpy as np, hashlib, math, re, json, struct
from pathlib import Path
from mathutils import Matrix
import audit as cc_audit
import shading as cc_shading

MAX_VERTICES=1_500_000
MAX_TRIANGLES=3_000_000
class Failure(Exception):
    def __init__(self,code,message,**context):
        super().__init__(message);self.code=code;self.context=context

def guard(ok,code,message,**context):
    if not ok:raise Failure(code,message,**context)

def ident(kind,name):return kind+"_"+hashlib.sha256((kind+"\0"+name).encode()).hexdigest()[:20]
def rows(m):return [[float(v) for v in r] for r in m]
def floats(a):return np.asarray(a,dtype=float).tolist()
def objid(o):return str(o.get("_dvisual_opt_id") or ident("object",o.name))
def name_map():
    return {objid(o):o for o in bpy.context.scene.objects}
def mat_id(m):return ident("material",m.name)
def image_id(i):return ident("image",i.name)
def read_asset(path,root):
    path=Path(path);root=Path(root).resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.use_scripts_auto_execute=False
    ext=path.suffix.lower()
    if ext in (".glb",".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path),disable_bone_shape=True)
        normalize_gltf_skin_nodes(path)
    elif ext==".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path),use_image_search=False,automatic_bone_orientation=False,use_anim=True)
    elif ext==".obj":
        bpy.ops.wm.obj_import(filepath=str(path),forward_axis="NEGATIVE_Z",up_axis="Y")
    elif ext==".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    else:raise Failure("UNSUPPORTED_FORMAT","Formato no soportado")
    guard(not bpy.data.libraries,"LINKED_LIBRARY","Bibliotecas .blend enlazadas no permitidas; haz una copia local de los datos.")
    # Reject image files not explicitly staged. Imported packed images are self-contained.
    warnings=[]
    for image in bpy.data.images:
        if image.type in ("RENDER_RESULT","COMPOSITING"):continue
        if image.source in ("MOVIE","SEQUENCE","TILED"):
            warnings.append(f"{image.name}: {image.source}; conservar únicamente en BLEND si está autocontenido")
        if image.source in ("FILE","MOVIE","SEQUENCE","TILED") and not image.packed_file and image.filepath:
            p=Path(bpy.path.abspath(image.filepath)).resolve()
            guard(p.is_relative_to(root),"EXTERNAL_REFERENCE","Imagen fuera de las dependencias autorizadas",image=image.name)
            if not p.is_file():warnings.append(f"{image.name}: archivo externo faltante")
        if image.source=="FILE" and not all(image.size):warnings.append(f"{image.name}: imagen sin datos")
    guard(any(o.type=="MESH" for o in bpy.context.scene.objects),"NO_MESH","No hay mallas en la escena")
    bpy.context.view_layer.update()
    return warnings

def normalize_gltf_skin_nodes(path):
    # Blender's glTF importer can represent a skinned node by an empty plus
    # an actual mesh named after the mesh datablock. Only collapse a proven
    # importer-generated empty with identical transform, parent and no animation.
    if path.suffix.lower()==".glb":
        with path.open("rb") as f:
            f.read(12);n,kind=struct.unpack("<I4s",f.read(8));doc=json.loads(f.read(n))
    else:doc=json.loads(path.read_text("utf-8-sig"))
    nodes=doc.get("nodes",[]);meshes=doc.get("meshes",[])
    mapped=set()
    for row in nodes:
        if "skin" not in row or "mesh" not in row or not row.get("name"):continue
        name=row["name"];placeholder=bpy.data.objects.get(name)
        if placeholder is None or placeholder.type!="EMPTY" or placeholder.children or placeholder.animation_data:continue
        raw_name=meshes[row["mesh"]].get("name","")
        candidates=[o for o in bpy.context.scene.objects if o.type=="MESH" and skin_rig(o) and o not in mapped and
                    o.parent==placeholder.parent and np.max(np.abs(np.array(o.matrix_world)-np.array(placeholder.matrix_world)))<1e-5]
        exact=[o for o in candidates if o.data.name==raw_name or o.data.name.startswith(raw_name+".")]
        if len(exact)==1:candidates=exact
        if len(candidates)!=1:continue
        obj=candidates[0];mapped.add(obj)
        for key,value in placeholder.items():obj[key]=value
        bpy.data.objects.remove(placeholder,do_unlink=True);obj.name=name

def scene_objects():return sorted(bpy.context.scene.objects,key=lambda o:o.name)
def mesh_objects():return [o for o in scene_objects() if o.type=="MESH"]
def mesh_counts(mesh):
    mesh.calc_loop_triangles()
    return len(mesh.vertices),len(mesh.loop_triangles)
def limits():
    meshes={o.data for o in mesh_objects()}
    n=sum(len(m.vertices) for m in meshes);t=sum(cc_audit.triangles_of(m) for m in meshes)
    guard(n<=MAX_VERTICES and t<=MAX_TRIANGLES,"RESOURCE_LIMIT","Geometría demasiado grande para el límite O1",vertices=n,triangles=t)
    guard(len(meshes)<=2048 and len(scene_objects())<=8192,"RESOURCE_LIMIT","Demasiados objetos")
    return n,t
def mesh_arrays(mesh,matrix=None):
    mesh.calc_loop_triangles()
    co=np.empty(len(mesh.vertices)*3,np.float32);mesh.vertices.foreach_get("co",co);co=co.reshape(-1,3).astype(np.float64)
    tris=np.empty(len(mesh.loop_triangles)*3,np.int32);mesh.loop_triangles.foreach_get("vertices",tris);tris=tris.reshape(-1,3)
    if matrix is not None:
        m=np.asarray(matrix);co=co@m[:3,:3].T+m[:3,3]
    return co,tris
def evaluated_surface(obj):
    dg=bpy.context.evaluated_depsgraph_get();ev=obj.evaluated_get(dg);me=ev.to_mesh()
    try:return mesh_arrays(me,ev.matrix_world)
    finally:ev.to_mesh_clear()
def used_indices(mesh):
    return sorted({p.material_index for p in mesh.polygons})
def skin_rig(obj):return cc_audit.armature_of(obj)
def morph_contract(obj):
    key=obj.data.shape_keys
    if not key:return []
    ret=[]
    for k in key.key_blocks:
        ret.append(dict(name=k.name,relative=k.relative_key.name if k.relative_key else None,
                        value=float(k.value),slider_min=float(k.slider_min),slider_max=float(k.slider_max),
                        vertex_group=k.vertex_group))
    return ret
def weight_stats(obj,rig=None):
    rig=rig or skin_rig(obj)
    if not rig:return None
    v,g,w=cc_audit.weights_of(obj,rig);n=len(obj.data.vertices)
    cnt=np.bincount(v,minlength=n) if len(v) else np.zeros(n,dtype=int)
    tot=np.bincount(v,weights=w,minlength=n) if len(v) else np.zeros(n)
    return dict(rig=objid(rig),bone_count=len(rig.data.bones),unweighted=int((cnt==0).sum()),max_influences=int(cnt.max(initial=0)),
         mean_influences=float(cnt.mean()) if n else 0.,max_sum_error=float(np.max(np.abs(tot[cnt>0]-1),initial=0)),nonfinite=int((~np.isfinite(w)).sum()))
def topology(mesh):
    # Counts edges per face; boundaries are legitimate, >2 or loose edges are a risk.
    n=len(mesh.vertices);parent=list(range(n));rank=[0]*n
    def find(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    def union(a,b):
        a,b=find(a),find(b)
        if a==b:return
        if rank[a]<rank[b]:a,b=b,a
        parent[b]=a
        if rank[a]==rank[b]:rank[a]+=1
    edges={}
    seen_faces=set();duplicates=0
    for p in mesh.polygons:
        face=tuple(sorted(p.vertices));duplicates+=face in seen_faces;seen_faces.add(face)
        for e in p.edge_keys:edges[e]=edges.get(e,0)+1
    boundary=0;nonmanifold=0;seams=0;sharp=0
    for e in mesh.edges:
        a,b=e.vertices;union(a,b);k=tuple(sorted((a,b)));c=edges.get(k,0)
        boundary+=c==1;nonmanifold+=c==0 or c>2;seams+=e.use_seam;sharp+=e.use_edge_sharp
    return dict(components=len({find(i) for i in range(n)}),boundary_edges=boundary,non_manifold_edges=nonmanifold,seam_edges=seams,sharp_edges=sharp,duplicate_faces=duplicates)
def bounds(co):
    if not len(co):return None
    return [floats(co.min(0)),floats(co.max(0))]
def mesh_record(o):
    me=o.data;v,t=mesh_counts(me);co,tris=mesh_arrays(me,o.matrix_world)
    guard(np.isfinite(co).all(),"INVALID_GEOMETRY","Vértices no finitos",object=o.name)
    area=np.linalg.norm(np.cross(co[tris[:,1]]-co[tris[:,0]],co[tris[:,2]]-co[tris[:,0]]),axis=1)/2 if t else np.empty(0)
    box=bounds(co);diag=float(np.linalg.norm(np.asarray(box[1])-box[0])) if box else 0.
    topology_info=topology(me)
    slot=used_indices(me);mats=[o.material_slots[i].material for i in slot if i<len(o.material_slots)]
    evaluated=evaluated_surface(o)
    uv=[{"name":l.name,"active_render":l.active_render} for l in me.uv_layers]
    n=cc_audit.export_vertices(me)
    color=[dict(name=c.name,domain=c.domain,data_type=c.data_type) for c in me.color_attributes]
    # Character's estimator includes normals, UVs, material; color is separate. Refine only when needed.
    if color and len(me.loops):
        ix=np.empty(len(me.loops),np.int32);me.loops.foreach_get("vertex_index",ix)
        normal=np.empty(len(me.loops)*3,np.float32);me.corner_normals.foreach_get("vector",normal)
        cols=[ix[:,None],np.round(normal.reshape(-1,3)*1e4).astype(np.int64)]
        for l in me.uv_layers:
            buf=np.empty(len(me.loops)*2,np.float32);l.data.foreach_get("uv",buf);cols.append(np.round(buf.reshape(-1,2)*1e6).astype(np.int64))
        for c in me.color_attributes:
            arr=np.empty(len(c.data)*4,np.float32);c.data.foreach_get("color",arr);arr=arr.reshape(-1,4)
            if c.domain=="POINT":arr=arr[ix]
            if len(arr)==len(ix):cols.append(np.round(arr*65535).astype(np.int64))
        cols.append(np.repeat([p.material_index for p in me.polygons],[p.loop_total for p in me.polygons])[:,None])
        n=len(np.unique(np.concatenate(cols,1),axis=0))
    triangulated_degen=int((area<=max(diag**2*1e-12,1e-18)).sum())
    keys=morph_contract(o)
    warnings=[]
    unsupported=[m.type for m in o.modifiers if m.show_viewport and m.type!="ARMATURE"]
    if len([m for m in o.modifiers if m.type=="ARMATURE" and m.show_viewport])>1:unsupported.append("MULTIPLE_ARMATURES")
    if any(m.type=="ARMATURE" and m.use_deform_preserve_volume for m in o.modifiers):warnings.append("Skinning dual-quaternion de Blender no equivale a skin lineal glTF.")
    if not uv:warnings.append("Sin UV")
    if triangulated_degen:warnings.append("Triángulos degenerados")
    if topology_info["non_manifold_edges"]:warnings.append("Aristas no manifold o sueltas")
    if topology_info["duplicate_faces"]:warnings.append("Caras duplicadas por índices; no se sueldan automáticamente")
    if keys and not o.data.shape_keys.use_relative:warnings.append("Shape keys absolutas: GLB/FBX no garantizan contrato")
    return dict(id=objid(o),name=o.name,geometry_id=ident("geometry",me.name),shared_mesh_users=sum(x.data==me for x in mesh_objects()),
         parent=objid(o.parent) if o.parent else None,vertices=v,triangles=t,evaluated_triangles=len(evaluated[1]),export_vertices_estimate=n,
         primitives=len(slot),used_materials=[mat_id(m) for m in mats if m],material_slots=[m.material.name if m.material else None for m in o.material_slots],
         used_slots=slot,bounds_world=box,diagonal_world=diag,area_world=float(area.sum()),matrix_world=rows(o.matrix_world),matrix_local=rows(o.matrix_local),
         skin=weight_stats(o),morphs=keys[1:] if keys else [],morph_basis=keys[0]["name"] if keys else None,
         morph_relative=bool(me.shape_keys.use_relative) if me.shape_keys else None,uv_layers=uv,vertex_colors=color,
         normals="corner normals",custom_normals=bool(me.has_custom_normals),tangents="generables desde UV0" if uv else "sin UV",
         degenerate_faces=triangulated_degen,unsupported_modifiers=unsupported,warnings=warnings,**topology_info)

def armatures():
    out=[]
    for o in scene_objects():
        if o.type!="ARMATURE":continue
        out.append(dict(id=objid(o),name=o.name,object_matrix=rows(o.matrix_world),pose_position=o.data.pose_position,
           bones=[dict(name=b.name,parent=b.parent.name if b.parent else None,rest_global=rows(b.matrix_local),
                       rest_local=rows(b.parent.matrix_local.inverted()@b.matrix_local if b.parent else b.matrix_local),
                       head=floats(b.head_local),tail=floats(b.tail_local),deform=b.use_deform)
                  for b in o.data.bones]))
    return out
def datablocks():
    for o in scene_objects():
        yield (o.name,o)
        if o.type=="MESH" and o.data.shape_keys:yield (o.name+"::morph",o.data.shape_keys)
def action_curves(action,slot=None):
    # Blender 4.4/5 layered actions; legacy action.fcurves on 4.2/4.3.
    if hasattr(action,"layers") and len(action.layers):
        result=[]
        for layer in action.layers:
            for strip in layer.strips:
                if hasattr(strip,"channelbags"):
                    for bag in strip.channelbags:
                        if slot is None or getattr(bag,"slot_handle",None)==getattr(slot,"handle",None):result.extend(bag.fcurves)
        if result:return result
    return list(getattr(action,"fcurves",[]))
def action_info(action,slot=None):
    curves=action_curves(action,slot)
    return dict(name=action.name,range=floats(action.frame_range),curves=len(curves),
      channels=sorted({str(c.data_path)+"["+str(c.array_index)+"]" for c in curves}),
      keys=sum(len(c.keyframe_points) for c in curves))
def clips():
    scene=bpy.context.scene;fps=scene.render.fps/scene.render.fps_base;groups={}
    for owner,block in datablocks():
        ad=block.animation_data
        if not ad:continue
        for track in ad.nla_tracks:
            for strip in track.strips:
                if not strip.action:continue
                name=track.name
                g=groups.setdefault(name,dict(name=name,start=float(strip.frame_start),end=float(strip.frame_end),tracks=[]))
                g["start"]=min(g["start"],float(strip.frame_start));g["end"]=max(g["end"],float(strip.frame_end))
                g["tracks"].append(dict(owner=owner,action=action_info(strip.action,getattr(strip,"action_slot",None)),
                           range=[float(strip.frame_start),float(strip.frame_end)],mute=bool(track.mute),scale=float(strip.scale),repeat=float(strip.repeat)))
        if ad.action:
            a=ad.action
            # Active action also represented by an NLA track? Do not invent a duplicate clip.
            if not any(s.action==a for t in ad.nla_tracks for s in t.strips):
                g=groups.setdefault(a.name,dict(name=a.name,start=float(a.frame_range[0]),end=float(a.frame_range[1]),tracks=[]))
                g["start"]=min(g["start"],float(a.frame_range[0]));g["end"]=max(g["end"],float(a.frame_range[1]))
                g["tracks"].append(dict(owner=owner,action=action_info(a,getattr(ad,"action_slot",None)),range=floats(a.frame_range),mute=False,scale=1.,repeat=1.))
    for g in groups.values():g["duration_s"]=(g["end"]-g["start"])/fps
    return sorted(groups.values(),key=lambda x:x["name"])
def image_role(node,material):
    roles=set()
    # Traverse simple scalar split, transforms do not change semantic role.
    for output in node.outputs:
        queue=[(l.to_node,l.to_socket.name) for l in output.links];seen=set()
        while queue:
            target,socket=queue.pop()
            key=(target.name,socket)
            if key in seen:continue
            seen.add(key)
            if target.type=="BSDF_PRINCIPLED":
                roles.add({"Base Color":"base_color","Emission Color":"emission","Alpha":"alpha","Roughness":"roughness",
                            "Metallic":"metallic","Normal":"normal","Transmission Weight":"transmission","Coat Normal":"normal"}.get(socket,"other"))
            elif target.type=="NORMAL_MAP":roles.add("normal")
            elif target.type=="BUMP":roles.add("height")
            elif target.type=="GROUP" and socket=="Occlusion":roles.add("ao")
            else:
                for out in target.outputs:queue.extend((l.to_node,l.to_socket.name) for l in out.links)
    return sorted(roles or {"unclassified"})
def material_compatibility(m):
    if not m.use_nodes or not m.node_tree:return []
    allowed={"BSDF_PRINCIPLED","OUTPUT_MATERIAL","TEX_IMAGE","NORMAL_MAP","TEX_COORD","UVMAP","MAPPING","SEPRGB","SEPARATE_COLOR",
             "COMBRGB","COMBINE_COLOR","RGB","VALUE","FRAME"}
    warnings=[]
    for n in m.node_tree.nodes:
        if n.type in allowed:continue
        # glTF settings AO group and importer alpha clip math recognized.
        if n.type=="GROUP" and n.node_tree and (n.node_tree.name.startswith("glTF Material Output") or n.node_tree.name.startswith("glTF Settings")):continue
        if n.type=="MATH" and n.operation in ("GREATER_THAN","LESS_THAN","MULTIPLY","SUBTRACT"):
            # glTF importer builds 1 - (alpha < cutoff); only accept a math chain to Alpha.
            queue=[(l.to_node,l.to_socket.name) for o in n.outputs for l in o.links];visited=set();valid=False
            while queue:
                target,socket=queue.pop()
                if (target.name,socket) in visited:continue
                visited.add((target.name,socket))
                if target.type=="BSDF_PRINCIPLED" and socket=="Alpha":valid=True;continue
                if target.type=="MATH" and target.operation in ("GREATER_THAN","LESS_THAN","MULTIPLY","SUBTRACT"):
                    queue.extend((l.to_node,l.to_socket.name) for o in target.outputs for l in o.links)
                else:valid=False;break
            if valid:continue
        warnings.append(n.type+":"+n.name)
    # Unlinked decorative nodes are still preserved in BLEND; only block if connected.
    return warnings
def image_record(i,uses,root):
    width,height=map(int,i.size);packed=i.packed_file
    measured=int(packed.size) if packed else 0
    content_hash=hashlib.sha256(bytes(packed.data)).hexdigest() if packed else None
    if not packed and i.source=="FILE" and i.filepath:
        path=Path(bpy.path.abspath(i.filepath)).resolve()
        if path.is_relative_to(root) and path.is_file():
            measured=path.stat().st_size
            digest=hashlib.sha256()
            with path.open("rb") as f:
                for chunk in iter(lambda:f.read(1024*1024),b""):digest.update(chunk)
            content_hash=digest.hexdigest()
    return dict(id=image_id(i),name=i.name,width=width,height=height,channels=int(i.channels),color_space=i.colorspace_settings.name,
        alpha_mode=i.alpha_mode,source=i.source,bytes=measured,content_sha256=content_hash,packed=bool(packed),missing=not (width and height),
        estimated_gpu_rgba8_mips_bytes=math.ceil(width*height*4*4/3),uses=uses)
def materials(root):
    used={slot.material for o in mesh_objects() for i,slot in enumerate(o.material_slots) if i in used_indices(o.data) and slot.material}
    image_uses={};mats=[]
    for m in sorted(used,key=lambda x:x.name):
        shader=cc_shading.principled(m);n=shader.inputs if shader else None
        properties={}
        if n:
            for k in ("Base Color","Metallic","Roughness","Alpha","Emission Color","Emission Strength","Transmission Weight","IOR","Subsurface Weight"):
                if k in n:
                    v=n[k].default_value
                    properties[k]={"value":float(v) if isinstance(v,(int,float)) else floats(v),"linked":bool(n[k].is_linked)}
        links=[]
        if m.use_nodes and m.node_tree:
            for node in m.node_tree.nodes:
                if node.type!="TEX_IMAGE" or not node.image:continue
                i=node.image;roles=image_role(node,m)
                info=dict(material_id=mat_id(m),material=m.name,node=node.name,roles=roles,sampler=dict(interpolation=node.interpolation,extension=node.extension,projection=node.projection),
                          uv_link=[l.from_node.name+":"+l.from_socket.name for l in node.inputs["Vector"].links])
                image_uses.setdefault(i,[]).append(info)
                links.append({"image":image_id(i),**info})
        alpha=bool(cc_audit.uses_alpha(m));cutoff=None
        if alpha and m.use_nodes:
            for n in m.node_tree.nodes:
                if n.type=="MATH" and n.operation in ("LESS_THAN","GREATER_THAN") and any(l.from_node.type=="TEX_IMAGE" for l in n.inputs[0].links):
                    cutoff=float(n.inputs[1].default_value)
        mats.append(dict(id=mat_id(m),name=m.name,principled=bool(shader),properties=properties,alpha=alpha,
                         surface_method=getattr(m,"surface_render_method",getattr(m,"blend_method","UNKNOWN")),alpha_kind="MASK" if cutoff is not None else "BLEND" if alpha else "OPAQUE",alpha_cutoff=cutoff,
                         backface_culling=bool(m.use_backface_culling),images=links,
                         incompatible_nodes=material_compatibility(m)))
    return mats,[image_record(i,uses,Path(root).resolve()) for i,uses in sorted(image_uses.items(),key=lambda pair:pair[0].name)]

def audit_scene(root,warnings=()):
    start_vertices,start_triangles=limits();objects=scene_objects()
    details=[mesh_record(o) for o in objects if o.type=="MESH"]
    mats,imgs=materials(root);rigs=armatures();clip_list=clips()
    boxes=[m["bounds_world"] for m in details if m["bounds_world"]]
    box=[floats(np.min([b[0] for b in boxes],axis=0)),floats(np.max([b[1] for b in boxes],axis=0))] if boxes else None
    nodes=[dict(id=objid(o),name=o.name,type=o.type,parent=objid(o.parent) if o.parent else None,
       matrix_world=rows(o.matrix_world),matrix_local=rows(o.matrix_local),instance_type=o.instance_type,
       existing_lod=bool(re.search(r"_LOD[0-9]+$",o.name,re.I)),possible_collision=bool(re.search(r"(^|[_ .-])(collision|collider|ucx)([_ .-]|$)",o.name,re.I)),
       visible=not o.hide_render) for o in objects]
    instances=[]
    for inst in bpy.context.evaluated_depsgraph_get().object_instances:
        if inst.is_instance and inst.object.type=="MESH":
            n,t=mesh_counts(inst.object.data);instances.append(dict(name=inst.object.name,parent=inst.parent.name if inst.parent else None,triangles=t,matrix_world=rows(inst.matrix_world)))
    # One entry per distinct mesh, scene count includes all objects and evaluated instances.
    unique={m["geometry_id"]:m for m in details}
    scene_tris=sum(m["triangles"] for m in details)+sum(i["triangles"] for i in instances)
    bone_names=" ".join(b["name"].lower() for r in rigs for b in r["bones"])
    humanoid=bool(re.search(r"hips|pelvis|spine|chest",bone_names) and re.search(r"arm|hand|leg|foot|thigh",bone_names))
    category="character" if humanoid else ("prop" if len(details)<=3 and not instances else "scene")
    image_contents={(i["content_sha256"] or i["id"],i["color_space"],i["alpha_mode"]):i for i in imgs}
    ram=sum(m["vertices"]*96+m["triangles"]*160+len(m["morphs"])*m["vertices"]*12 for m in unique.values())+sum(i["width"]*i["height"]*32 for i in imgs)
    risk=list(warnings)
    risk.extend(f"{m['name']}: {w}" for m in details for w in m["warnings"])
    risk.extend(f"{m['name']}: grafo no garantizado por GLB/FBX ({', '.join(m['incompatible_nodes'])})" for m in mats if m["incompatible_nodes"])
    risk.extend(f"{i['name']}: dimensión cero o referencia ausente" for i in imgs if i["missing"])
    if instances:risk.append("Instancias de colección/evaluadas: se conservarán en BLEND; exportación de juego bloqueada si no es demostrable.")
    scene=bpy.context.scene
    return dict(unit=dict(system=scene.unit_settings.system,scale_length=float(scene.unit_settings.scale_length),
                  known=scene.unit_settings.system!="NONE",working_axes="Blender Z arriba; GLB Y arriba"),
         bounds_world=box,nodes=nodes,meshes=details,instances=instances,rigs=rigs,clips=clip_list,materials=mats,images=imgs,
         totals=dict(objects=len(objects),meshes=len(details),unique_meshes=len(unique),vertices=sum(m["vertices"] for m in details),
             unique_vertices=sum(m["vertices"] for m in unique.values()),triangles=scene_tris,mesh_object_triangles=sum(m["triangles"] for m in details),
             unique_triangles=sum(m["triangles"] for m in unique.values()),evaluated_mesh_triangles=sum(m["evaluated_triangles"] for m in details),
             export_vertices_estimate=sum(m["export_vertices_estimate"] for m in details),primitives_approx=sum(m["primitives"] for m in details),
             material_count=len(mats),image_count=len(imgs),image_content_count=len(image_contents),texture_disk_bytes=sum(i["bytes"] for i in imgs),
             unique_texture_payload_bytes=sum(i["bytes"] for i in image_contents.values()),skinned_meshes=sum(bool(m["skin"]) for m in details),
             morph_count=sum(len(m["morphs"]) for m in details)),
         memory=dict(estimated_gpu_rgba8_mips_bytes=sum(i["estimated_gpu_rgba8_mips_bytes"] for i in imgs),
                     estimated_processing_bytes=int(ram*2),assumptions="RGBA8 4 bytes/pixel ×4/3 mips; estimación, no VRAM/RSS real"),
         classification=dict(suggested=category,evidence="Nombres óseos sugieren humanoide; confirmar categoría" if humanoid else "Número de mallas e instancias; armature no implica personaje; confirmar categoría manualmente"),
         risks=risk,source_scene=dict(fps=scene.render.fps/scene.render.fps_base,frame=float(scene.frame_current)+float(scene.frame_subframe)),
         format_limits=["Vértices export estimados por esquina/normal/UV/material/color; el archivo final se mide aparte.",
                        "Primitives aproximan draw calls, no FPS.", "Tangentes se generan en export si existe UV.", "No se eliminan helpers por nombre."])
