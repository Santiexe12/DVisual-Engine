# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded visual inspection from actual evaluated Blender data."""
import bpy,numpy as np, json, math
from pathlib import Path
import struct
from . import scene as S, animcheck as A
import shading as cc_shading

MAX_TRI=45000
def vecs(seq,prop,n):
    a=np.empty(len(seq)*n,np.float32);seq.foreach_get(prop,a);return a.reshape(-1,n)
def intvec(seq,prop,n=1):
    a=np.empty(len(seq)*n,np.int32);seq.foreach_get(prop,a);return a.reshape(-1,n)
def axes(a):return np.ascontiguousarray(a[:,[0,2,1]]*np.array([1,1,-1],np.float32))
def preview(req):
    S.read_asset(req["source"],req["source_root"])
    clips={c["name"]:c for c in S.clips()};clip_name=req.get("clip");morph=req.get("morph")
    if clip_name and clip_name not in clips:raise S.Failure("PREVIEW_CLIP","No existe el clip en este archivo",clip=clip_name)
    clip=clips.get(clip_name)
    alpha_modes={}
    path=Path(req["source"])
    try:
        if path.suffix.lower()==".gltf":gltf=json.loads(path.read_text(encoding="utf-8"))
        elif path.suffix.lower()==".glb":
            with path.open("rb") as f:
                f.seek(12);n,kind=struct.unpack("<II",f.read(8));gltf=json.loads(f.read(n)) if kind==0x4e4f534a and n<32*1024**2 else {}
        else:gltf={}
        alpha_modes={m.get("name",""):(m.get("alphaMode","OPAQUE"),m.get("alphaCutoff",.5)) for m in gltf.get("materials",[])}
    except Exception:pass
    meshes=S.mesh_objects();warn=set(); arrays={}; materials={}; frames=[]; named=req.get("name_map",{})
    if morph:
        found=False
        for o in meshes:
            keys=o.data.shape_keys
            if keys:
                if not keys.use_relative:raise S.Failure("PREVIEW_MORPH","Morph absoluto no compatible con control 0/100 %")
                if keys.animation_data:keys.animation_data_clear()
                for b in list(keys.key_blocks)[1:]:b.value=0.
                found|=morph in keys.key_blocks and keys.key_blocks[morph]!=keys.key_blocks[0]
        if not found:raise S.Failure("PREVIEW_MORPH","Morph ausente en este LOD",morph=morph)
    fractions=[0.,1.] if morph else list(np.linspace(0,1,9)) if clip else [0.]
    def material(m):
        k=m.name if m else ""
        if k in materials:return materials[k]
        col=[.58,.66,.75,1.];tex=None;alpha="OPAQUE";cutoff=.5
        if m:
            shader=cc_shading.principled(m)
            if shader:
                node=shader.inputs["Base Color"];col=list(node.default_value);col[3]=float(shader.inputs["Alpha"].default_value)
                if node.is_linked:
                    t=node.links[0].from_node
                    if t.type=="TEX_IMAGE" and t.image and t.projection=="FLAT" and not t.inputs["Vector"].is_linked:
                        if len([x for x in materials.values() if x["texture"] is not None])<24:
                            try:
                                im=t.image.copy();w,h=im.size
                                if not w or not h:raise ValueError("empty texture")
                                f=min(1,256/max(w,h));im.scale(max(1,round(w*f)),max(1,round(h*f)))
                                w,h=im.size;px=np.empty(w*h*4,np.float32);im.pixels.foreach_get(px)
                                px=px.reshape(h,w,4)
                                # Blender image pixels are scene-linear for float buffers, byte images use normalized display values.
                                if im.is_float and im.colorspace_settings.name not in ("Non-Color","Raw"):
                                    px[:,:,:3]=np.where(px[:,:,:3]<=.0031308,12.92*px[:,:,:3],1.055*np.maximum(px[:,:,:3],0)**(1/2.4)-.055)
                                tex="tex_"+str(len(materials));arrays[tex]=np.asarray(np.clip(px*255,0,255),np.uint8);col[:3]=[1.,1.,1.]
                            except Exception:warn.add("Una textura no pudo visualizarse.")
                            finally:
                                if "im" in locals():bpy.data.images.remove(im)
                        else:warn.add("Límite de 24 texturas de vista previa.")
                    else:warn.add("Grafo de color/UV complejo: se muestra un color aproximado.")
                a=shader.inputs["Alpha"]
                if a.is_linked:
                    n=a.links[0].from_node
                    if n.type=="MATH" and n.operation=="GREATER_THAN":alpha="MASK";cutoff=float(n.inputs[1].default_value)
                    else:alpha="BLEND"
                elif col[3]<.999:alpha="BLEND"
            else:warn.add("Material sin Principled: color aproximado.")
        if k in alpha_modes:alpha,cutoff=alpha_modes[k]
        meta=dict(color=col,texture=tex,alpha=alpha,cutoff=cutoff,name=k);materials[k]=meta;return meta
    for frame,f in enumerate(fractions):
        print("@@OPT@@"+json.dumps(dict(phase="preview",value=frame/len(fractions))),flush=True)
        if morph:
            for o in meshes:
                keys=o.data.shape_keys
                if keys and morph in keys.key_blocks:
                    keys.key_blocks[morph].value=float(f)
        with A.animation_state(clip,float(f)):
            deps=bpy.context.evaluated_depsgraph_get()
            items=[(o,o.evaluated_get(deps),o.evaluated_get(deps).matrix_world.copy(),o.name) for o in meshes]
            for inst in deps.object_instances:
                if inst.is_instance and inst.object.type=="MESH":
                    items.append((inst.object.original,inst.object,inst.matrix_world.copy(),inst.object.name))
            groups=[];budget=MAX_TRI
            for index,(src,o,mat,part) in enumerate(items):
                if budget<=0:warn.add("Vista parcial: límite de triángulos.");break
                mesh=o.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
                try:
                    mesh.calc_loop_triangles()
                    n=len(mesh.loop_triangles)
                    if not n:continue
                    take=min(n,max(1,budget//max(1,len(items)-index)))
                    if take<n:warn.add("Vista parcial: muestreo de triángulos para limitar memoria.")
                    selected=np.linspace(0,n-1,take,dtype=np.int64) if take<n else slice(None)
                    vi=intvec(mesh.loop_triangles,"vertices",3)[selected];li=intvec(mesh.loop_triangles,"loops",3)[selected]
                    mi=intvec(mesh.loop_triangles,"material_index")[selected,0]
                    # fixed Blender Z-up -> shared viewport Y-up
                    matrix=np.asarray(mat,np.float32);vertices=vecs(mesh.vertices,"co",3)@matrix[:3,:3].T+matrix[:3,3]
                    try:normals=vecs(mesh.corner_normals,"vector",3)@np.linalg.pinv(matrix[:3,:3])
                    except Exception:normals=vecs(mesh.vertices,"normal",3)@np.linalg.pinv(matrix[:3,:3]);normals=normals[intvec(mesh.loops,"vertex_index")[:,0]]
                    normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-12)
                    uv=vecs(mesh.uv_layers.active.data,"uv",2) if mesh.uv_layers.active else None
                    for mi_val in np.unique(mi):
                        mask=mi==mi_val;loop=li[mask].reshape(-1);vert=vi[mask].reshape(-1)
                        name=f"f{frame}_g{len(groups)}"
                        arrays[name+"_v"]=axes(vertices[vert]);arrays[name+"_n"]=axes(normals[loop])
                        if uv is not None:arrays[name+"_uv"]=np.ascontiguousarray(uv[loop])
                        m=mesh.materials[mi_val] if 0<=mi_val<len(mesh.materials) else None
                        groups.append(dict(key=name,part=named.get(part,part),material=material(m),vertices=len(vert),uv=uv is not None))
                    budget-=take
                finally:o.to_mesh_clear()
            frames.append(groups)
    if not any(frames):raise S.Failure("PREVIEW_EMPTY","No hay superficies evaluadas")
    meta=dict(frames=frames,fractions=[float(f) for f in fractions],duration_s=clip["duration_s"] if clip else 0.,clip=clip_name,morph=morph,warnings=sorted(warn),limit_triangles=MAX_TRI)
    np.savez_compressed(req["npz"],**arrays)
    print("@@OPT@@"+json.dumps(dict(phase="preview",value=1.)),flush=True)
    return meta
