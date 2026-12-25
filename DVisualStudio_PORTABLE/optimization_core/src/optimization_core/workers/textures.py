# SPDX-License-Identifier: GPL-3.0-or-later
"""Texturas: derivación PNG por interpretación, no compresión destructiva ni atlas inseguro."""
import bpy,numpy as np,hashlib,math,json,re
from pathlib import Path
import shading as cc_shading
import optimize as cc_opt
from . import scene as S
MAX_PIXELS=16_777_216  # 4096²; larger sources preserved, not expanded in RAM

def _write(data,path,space,alpha_mode="STRAIGHT"):
    h,w=data.shape[:2]
    # BYTE image pixel API uses encoded values as in Character's verified helper.
    im=bpy.data.images.new(path.stem,width=w,height=h,alpha=True,float_buffer=False)
    im.colorspace_settings.name=space
    im.alpha_mode=alpha_mode if alpha_mode in ("STRAIGHT","PREMUL","CHANNEL_PACKED","NONE") else "STRAIGHT"
    im.pixels.foreach_set(np.clip(data,0,1).astype(np.float32).ravel());im.update()
    im.file_format="PNG";im.filepath_raw=str(path);im.save()
    bpy.data.images.remove(im)
    im=bpy.data.images.load(str(path),check_existing=False);im.colorspace_settings.name=space;im.alpha_mode=alpha_mode;im.pack()
    return im

def _digest_pixels(im):
    if not all(im.size) or im.size[0]*im.size[1]>MAX_PIXELS or im.source not in ("FILE","GENERATED"):return None
    data=cc_shading.pixels(im)
    if not np.isfinite(data).all():return None
    return hashlib.sha256(data.tobytes()+str(tuple(im.size)).encode()+im.colorspace_settings.name.encode()+im.alpha_mode.encode()).hexdigest()

def _signature_vector(node):
    s=node.inputs["Vector"]
    if not s.is_linked:return ("default_uv",)
    l=s.links[0];n=l.from_node
    if n.type=="UVMAP":return ("uv",n.uv_map)
    if n.type=="TEX_COORD":return ("coord",l.from_socket.name)
    if n.type=="MAPPING":
        if any(n.inputs[x].is_linked for x in ("Location","Rotation","Scale")):return None
        link=n.inputs["Vector"].links
        if not link:return None
        v=link[0];base=v.from_node
        if base.type not in ("UVMAP","TEX_COORD"):return None
        return ("mapping",base.type,base.uv_map if base.type=="UVMAP" else v.from_socket.name,
                *[tuple(n.inputs[x].default_value) for x in ("Location","Rotation","Scale")])
    return None
def _sampler(node):
    sig=_signature_vector(node)
    return (node.interpolation,node.extension,node.projection,sig) if sig is not None else None

def resize_materials(root,folder,settings):
    folder.mkdir(parents=True,exist_ok=True)
    mats,imgs=S.materials(root);byid={S.image_id(i):i for i in bpy.data.images}
    used={m["id"]:bpy.data.materials.get(m["name"]) for m in mats}
    records=[];warnings=[];dedup={};remap={}
    for rec in imgs:
        im=byid[rec["id"]];roles={r for use in rec["uses"] for r in use["roles"]}
        w,h=rec["width"],rec["height"];space=rec["color_space"]
        if not (w and h):raise S.Failure("MISSING_TEXTURE","Mapa sin datos",image=im.name)
        protected=any(u["material_id"] in settings.get("protected_material_ids",set()) for u in rec["uses"])
        incompatible=protected or any(next(m for m in mats if m["id"]==u["material_id"])["incompatible_nodes"] for u in rec["uses"])
        data_roles={"roughness","metallic","ao","alpha","height","other","unclassified","transmission"}
        color=bool(roles&{"base_color","emission"});norm="normal" in roles
        conflict=(color and bool(roles&(data_roles-{"alpha"}))) or (norm and len(roles-{"normal"})>0)
        # Nonstandard space and shader uses cannot be faithfully resampled.
        supported=(im.source in ("FILE","GENERATED") and not incompatible and not conflict and roles!={"unclassified"} and space in ("sRGB","Non-Color","Linear Rec.709","Linear") and not (color and space!="sRGB") and not (norm and space=="sRGB"))
        limit=settings["max_texture"] if settings["textures"] else None
        factor=min(1.,limit/max(w,h)) if limit else 1.
        size=(max(1,round(w*factor)),max(1,round(h*factor)))
        note="original"
        current=im
        if size!=(w,h):
            if not supported or w*h>MAX_PIXELS:
                note="preservada: uso ambiguo, shader/espacio no compatible o presupuesto RAM";warnings.append(im.name+": "+note)
            else:
                raw=cc_shading.pixels(im)
                if not np.isfinite(raw).all() or np.min(raw)<-1e-5 or np.max(raw)>1.00001:
                    note="preservada: rango HDR/no finito";warnings.append(im.name+": "+note)
                else:
                    role="color" if color else "normal" if norm else "data"
                    alpha="alpha" in roles
                    if role=="color" and not alpha and np.min(raw[...,3])<.999:
                        # Keep source alpha even if unconnected, rather than erase it.
                        alpha=True
                    if role=="color" and alpha and im.alpha_mode=="PREMUL":
                        note="preservada: alfa premultiplicado de origen no reinterpretado";warnings.append(im.name+": "+note)
                    else:
                        small=cc_opt.resized(raw,*size,role,alpha)
                        if role=="normal":
                            vec=small[...,:3]*2-1;length=np.linalg.norm(vec,axis=2,keepdims=True)
                            vec=np.where(length>1e-6,vec/np.maximum(length,1e-6),np.array([0,0,1],np.float32))
                            small[...,:3]=(vec+1)/2
                        # Detect alpha-cutoff via imported Math node, or alpha texture with a
                        # near-binary distribution (foliage). Coverage measured before/after.
                        coverage=None
                        if "alpha" in roles:
                            cutoff=.5
                            for use in rec["uses"]:
                                mat=used[use["material_id"]]
                                for node in mat.node_tree.nodes:
                                    if node.type=="MATH" and node.operation in ("GREATER_THAN","LESS_THAN") and any(l.from_node.type=="TEX_IMAGE" for l in node.inputs[0].links):
                                        cutoff=float(node.inputs[1].default_value)
                            before=float((raw[...,3]>=cutoff).mean());after=float((small[...,3]>=cutoff).mean())
                            binary=float(((raw[...,3]<.02)|(raw[...,3]>.98)).mean())>.95
                            if binary and abs(after-before)>.03 and 0<before<1:
                                pivot=float(np.quantile(small[...,3],1-before))
                                small[...,3]=np.clip(small[...,3]+cutoff-pivot,0,1)
                                after=float((small[...,3]>=cutoff).mean())
                            coverage=dict(cutoff=cutoff,source=before,result=after)
                            if binary and abs(after-before)>.07:
                                note="preservada: cobertura alpha no cumple";warnings.append(im.name+": "+note)
                                records.append(dict(id=rec["id"],name=im.name,from_size=[w,h],to_size=[w,h],roles=sorted(roles),note=note,coverage=coverage))
                                continue
                        filename=folder/(rec["id"]+".png")
                        current=_write(small,filename,space,im.alpha_mode)
                        # Verify saved PNG against intended samples (quantization only).
                        decoded=cc_shading.pixels(current)
                        error=float(np.max(np.abs(decoded-small)))
                        if error>2.5/255:
                            bpy.data.images.remove(current);filename.unlink(missing_ok=True);current=im
                            note=f"preservada: PNG no coincide ({error:.4g})";warnings.append(im.name+": "+note)
                        else:
                            current.name=im.name+"_opt";note="PNG por área, "+role
                        records.append(dict(id=rec["id"],name=im.name,from_size=[w,h],to_size=list(current.size),roles=sorted(roles),
                            note=note,coverage=coverage,png_max_channel_error=error))
        if current==im and not any(r["id"]==rec["id"] for r in records):
            records.append(dict(id=rec["id"],name=im.name,from_size=[w,h],to_size=[w,h],roles=sorted(roles),note=note))
        # Same pixels and interpretation and exact usage sampler. Do not merge
        # differing color-space, alpha, role, transformation or interpolation.
        samplers=[]
        for u in rec["uses"]:
            n=used[u["material_id"]].node_tree.nodes.get(u["node"]);samplers.append(_sampler(n))
        key=None
        if settings["dedupe"] and supported and None not in samplers:
            digest=_digest_pixels(current)
            if digest:key=(digest,tuple(sorted(roles)),tuple(sorted(set(map(repr,samplers)))))
        if key in dedup:current=dedup[key]
        elif key is not None:dedup[key]=current
        for u in rec["uses"]:
            node=used[u["material_id"]].node_tree.nodes[u["node"]]
            if node.image!=current:node.image=current
        remap[rec["name"]]=current.name
    return records,warnings,remap

def _socket_map(socket):
    if not socket.is_linked:return None
    link=socket.links[0];n=link.from_node
    if n.type in ("SEPRGB","SEPARATE_COLOR"):
        inp=n.inputs[0]
        if not inp.is_linked:return None
        source=inp.links[0].from_node
        if source.type=="TEX_IMAGE" and source.image and link.from_socket.name in ("R","G","B","Red","Green","Blue"):
            channel={"R":0,"Red":0,"G":1,"Green":1,"B":2,"Blue":2}[link.from_socket.name]
            return source,channel
    if n.type=="TEX_IMAGE" and n.image:
        if link.from_socket.name=="Alpha":return n,3
        if n.image.size[0]*n.image.size[1]>MAX_PIXELS:return None
        raw=cc_shading.pixels(n.image)
        if np.max(np.abs(raw[...,:3]-raw[...,0:1]))<=1/255:return n,0
    return None

def pack_orm(root,folder,settings):
    reports=[];warnings=[]
    if not settings["pack_orm"] or not settings["textures"]:return reports,warnings
    mats,_=S.materials(root)
    for info in mats:
        m=bpy.data.materials[info["name"]]
        if info["id"] in settings.get("protected_material_ids",set()) or info["incompatible_nodes"] or not info["principled"]:continue
        tree=m.node_tree;bs=cc_shading.principled(m)
        ao=next((n.inputs["Occlusion"] for n in tree.nodes if n.type=="GROUP" and "Occlusion" in n.inputs and n.node_tree and ("glTF" in n.node_tree.name)),None)
        sockets=[ao,bs.inputs["Roughness"],bs.inputs["Metallic"]]
        maps=[_socket_map(s) if s is not None else None for s in sockets]
        linked=[i for i,s in enumerate(sockets) if s is not None and s.is_linked]
        if len(linked)<2:continue
        if any(maps[i] is None for i in linked):
            warnings.append(m.name+": ORM no combinado (grafo/factor no trivial; exportador mantiene enlaces)");continue
        nodes=[maps[i][0] for i in linked]
        if len(set(n.image for n in nodes))==1 and all(maps[i][1]==i for i in linked):
            reports.append(dict(material=m.name,status="ya compartido",channels="R AO / G roughness / B metallic (si conectados)"));continue
        signature=_sampler(nodes[0]);size=tuple(nodes[0].image.size)
        if signature is None or any(_sampler(n)!=signature or tuple(n.image.size)!=size or n.image.colorspace_settings.name!="Non-Color" for n in nodes) or size[0]*size[1]>MAX_PIXELS:
            warnings.append(m.name+": ORM no combinado (UV/sampler/tamaño/espacio incompatibles)");continue
        w,h=size;data=np.ones((h,w,4),np.float32)
        for i in linked:
            node,ch=maps[i];data[...,i]=cc_shading.pixels(node.image)[...,ch]
        if not np.isfinite(data).all() or data.min()<0 or data.max()>1:continue
        path=folder/(S.mat_id(m)+"_ORM.png");img=_write(data,path,"Non-Color","CHANNEL_PACKED")
        if np.max(np.abs(cc_shading.pixels(img)-data))>2.5/255:
            bpy.data.images.remove(img);path.unlink(missing_ok=True);warnings.append(m.name+": ORM no combinado, PNG no coincide");continue
        node=tree.nodes.new("ShaderNodeTexImage");node.name="Optimization ORM";node.image=img
        node.interpolation=nodes[0].interpolation;node.extension=nodes[0].extension;node.projection=nodes[0].projection
        if nodes[0].inputs["Vector"].is_linked:tree.links.new(nodes[0].inputs["Vector"].links[0].from_socket,node.inputs["Vector"])
        splitter=tree.nodes.new("ShaderNodeSeparateColor");splitter.mode="RGB";tree.links.new(node.outputs["Color"],splitter.inputs[0])
        for i in linked:
            for link in list(sockets[i].links):tree.links.remove(link)
            tree.links.new(splitter.outputs[i],sockets[i])
        # Unconnected channels remain 1 in map, original constant material factor untouched.
        reports.append(dict(material=m.name,status="combinado",channels={"R":"AO" if 0 in linked else "1 (sin mapa AO)",
             "G":"roughness" if 1 in linked else "1 (factor material conservado)","B":"metallic" if 2 in linked else "1 (factor material conservado)"},size=list(size)))
    return reports,warnings

def material_signature(m):
    if not m.use_nodes or not m.node_tree or S.material_compatibility(m):return None
    # Conservative equality: identical graph node names, all unlinked socket values,
    # exact linking, images, uv transforms, sampler, alpha/backface settings.
    try:
        nodes=[]
        allowed={"BSDF_PRINCIPLED","OUTPUT_MATERIAL","TEX_IMAGE","NORMAL_MAP","TEX_COORD","UVMAP","MAPPING","SEPARATE_COLOR","SEPRGB","COMBRGB","COMBINE_COLOR","RGB","VALUE"}
        for n in sorted(m.node_tree.nodes,key=lambda x:x.name):
            if n.type not in allowed:return None
            values=[]
            for sock in n.inputs:
                if sock.is_linked or not hasattr(sock,"default_value"):continue
                v=sock.default_value
                if isinstance(v,(str,bool,int,float)):val=v
                else:
                    try:val=tuple(v)
                    except TypeError:return None
                values.append((sock.identifier,val))
            props={key:getattr(n,key) for key in ("interpolation","extension","projection","uv_map","space","vector_type","mode","distribution","subsurface_method","target","is_active_output") if hasattr(n,key)}
            if n.type=="TEX_IMAGE":
                if not n.image:return None
                props["image"]=(n.image.name,n.image.colorspace_settings.name,n.image.alpha_mode)
            nodes.append((n.name,n.type,values,props))
        links=sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier) for l in m.node_tree.links)
        return json.dumps([nodes,links,m.use_backface_culling,getattr(m,"surface_render_method",None),getattr(m,"blend_method",None),list(m.diffuse_color)],sort_keys=True)
    except (TypeError,ValueError):return None

def dedupe_materials(root,settings):
    if not settings["dedupe"]:return {}
    mats,_=S.materials(root);groups={};mapping={}
    for rec in mats:
        m=bpy.data.materials[rec["name"]]
        if rec["id"] in settings.get("protected_material_ids",set()):continue
        sig=material_signature(m)
        if sig is None:continue
        if sig in groups:mapping[m.name]=groups[sig].name
        else:groups[sig]=m
    # Replace slot pointers without touching UVs, material indices or splitting.
    for obj in S.mesh_objects():
        for slot in obj.material_slots:
            if slot.material and slot.material.name in mapping:slot.material=bpy.data.materials[mapping[slot.material.name]]
    return mapping
