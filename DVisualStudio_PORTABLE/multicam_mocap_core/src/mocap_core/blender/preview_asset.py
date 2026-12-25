"""Extracción única de buffers de malla para Animation. No renderiza ni modifica el archivo."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import common
import numpy as np

MAX_VERTICES = 160000
MAX_TRIANGLES = 280000
MAX_INFLUENCES = 1600000


def color_of(material):
    if material is None:
        return np.array([.63, .68, .74], np.float32)
    color = material.diffuse_color[:3]
    if material.use_nodes and material.node_tree:
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                color = node.inputs["Base Color"].default_value[:3]
                break
    return np.clip(np.power(np.clip(color, 0, 1), 1/2.2), .08, .95).astype(np.float32)


def main(job):
    role = job["role"]
    path = job["asset"]
    if role == "prop" and path.lower().endswith(".obj"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.wm.obj_import(filepath=path)
    else:
        common.load_scene(path)
    armature = common.find_armature(job.get("armature")) if role == "rig" else None
    names = [b.name for b in armature.data.bones] if armature else []
    bones = {b.name: i for i,b in enumerate(armature.data.bones)} if armature else {}
    rest = np.asarray([common.rows(armature.matrix_world @ b.matrix_local) for b in armature.data.bones],
                      dtype=np.float64).reshape(-1,4,4) if armature else np.empty((0,4,4))
    if armature:
        armature.data.pose_position = "REST"
        objects = common.meshes_of(armature)
    else:
        objects = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    bpy.context.view_layer.update()
    objects=sorted(objects,key=lambda x:x.name)
    warnings=[]
    vertices=[]; normals=[]; colors=[]; triangles=[]; vertex_ids=[]; bone_ids=[]; weights=[]
    count=0; tri_count=0; obj_names=[]
    for obj in objects:
        mesh=obj.data; n=len(mesh.vertices)
        if n==0: continue
        # El límite es de vista, no de export; nada se decima ni altera en el origen.
        mesh.calc_loop_triangles()
        nt=len(mesh.loop_triangles)
        if count+n>MAX_VERTICES or tri_count+nt>MAX_TRIANGLES:
            raise common.RigError("El modelo supera el presupuesto del visor (160k vértices/280k triángulos)")
        if role=="rig":
            active=[m for m in obj.modifiers if m.show_viewport]
            if any(m.type!="ARMATURE" for m in active):
                warnings.append(f"{obj.name}: vista de malla base, modificadores adicionales no evaluados")
            arm_mod=[m for m in active if m.type=="ARMATURE" and m.object==armature]
            if any(m.use_deform_preserve_volume for m in arm_mod):
                warnings.append(f"{obj.name}: vista con skin lineal; volume preserve de Blender puede diferir")
            if len(arm_mod)>1:
                raise common.RigError("Múltiples modificadores de armature no admitidos en la vista")
        if mesh.shape_keys and len(mesh.shape_keys.key_blocks)>1:
            warnings.append(f"{obj.name}: vista de malla base; sin morphs animados")
        local=np.empty(n*3,np.float32); mesh.vertices.foreach_get("co",local); local=local.reshape(-1,3)
        normal=np.empty(n*3,np.float32); mesh.vertices.foreach_get("normal",normal); normal=normal.reshape(-1,3)
        world=np.asarray(common.rows(obj.matrix_world))
        xyz=local @ world[:3,:3].T+world[:3,3]
        normal=normal @ np.linalg.inv(world[:3,:3])
        normal/=np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1e-10)
        if role=="prop":
            # De Blender Z-arriba a espacio local Y-arriba de la pista del objeto.
            xyz=xyz[:,[0,2,1]]*np.array([1,1,-1])
            normal=normal[:,[0,2,1]]*np.array([1,1,-1])
        tris=np.empty(nt*3,np.int32); mesh.loop_triangles.foreach_get("vertices",tris); tris=tris.reshape(-1,3)
        if np.linalg.det(world[:3,:3])<0: tris=tris[:,[0,2,1]]
        palette=np.array([color_of(m) for m in mesh.materials] or [color_of(None)])
        slots=np.empty(nt,np.int32); mesh.loop_triangles.foreach_get("material_index",slots)
        tint=palette[np.clip(slots,0,len(palette)-1)]
        # Color base por vértice, promedio de materiales adyacentes. No simula texturas.
        col=np.zeros((n,3),np.float32); hits=np.zeros(n,np.float32)
        for corner in range(3):
            np.add.at(col,tris[:,corner],tint)
            np.add.at(hits,tris[:,corner],1)
        col=np.where(hits[:,None]>0,col/np.maximum(hits[:,None],1),palette[0])
        if armature:
            valid={g.index:bones[g.name] for g in obj.vertex_groups if g.name in bones and
                   armature.data.bones[g.name].use_deform} if arm_mod else {}
            rigid=bones.get(obj.parent_bone) if obj.parent==armature and obj.parent_type=="BONE" else None
            if arm_mod and not arm_mod[0].use_vertex_groups:
                raise common.RigError("Skin sin grupos de vértice no admitido en la vista")
            for v in mesh.vertices:
                links=[(valid[g.group],float(g.weight)) for g in v.groups if g.group in valid and g.weight>1e-8]
                if not links and rigid is not None: links=[(rigid,1.)]
                total=sum(w for _,w in links)
                if total:
                    for b,w in links:
                        vertex_ids.append(count+v.index); bone_ids.append(b); weights.append(w/total)
            if len(weights)>MAX_INFLUENCES:raise common.RigError("Demasiadas influencias para la vista")
        vertices.append(xyz);normals.append(normal);colors.append(col);triangles.append(tris+count)
        count+=n;tri_count+=nt;obj_names.append(obj.name)
    if not count or not tri_count: raise common.RigError("El archivo no contiene mallas triangulables para el visor")
    if armature and not weights: warnings.append("Malla sin pesos vinculados al armature; no deformará con la pose")
    result={"vertices":np.concatenate(vertices).astype(np.float32),"normals":np.concatenate(normals).astype(np.float32),
            "colors":np.concatenate(colors).astype(np.float32),"triangles":np.concatenate(triangles).astype(np.uint32),
            "vertex_ids":np.asarray(vertex_ids,np.int32),"bone_ids":np.asarray(bone_ids,np.int32),
            "weights":np.asarray(weights,np.float32),"bones":np.asarray(names,dtype=str),"rest_world":rest}
    if any(not np.isfinite(v).all() for v in result.values() if v.dtype.kind=="f"):
        raise common.RigError("Malla no finita")
    np.savez_compressed(job["output"],**result)
    return {"role":role,"vertices":count,"triangles":tri_count,"influences":len(weights),
            "objects":obj_names,"warnings":list(dict.fromkeys(warnings))}


common.run(main)
