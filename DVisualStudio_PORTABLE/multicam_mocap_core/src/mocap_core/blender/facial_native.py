"""Verified native MPFB neutral mesh + genuine expression target deltas.
No import or execution of third-party Python, no LOD/index guessing.
"""
import gzip
import hashlib
import json
import sys
from pathlib import Path
import bpy
import numpy as np

def check(ok,msg):
    if not ok: raise ValueError(msg)

def coords(key):
    p=np.empty(len(key.data)*3,np.float32);key.data.foreach_get("co",p);return p.reshape(-1,3)

def topology(base,body):
    vertices=[];polys=[]
    for line in Path(base).read_text(encoding="utf-8").splitlines():
        if line.startswith("v "): vertices.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):polys.append(tuple(sorted(int(x.split("/")[0])-1 for x in line.split()[1:])))
    xyz=np.asarray(vertices,np.float32)[:,[0,2,1]];xyz[:,1]*=-1
    scale=float(body.get("MPFB_GEN_scale_factor",0));check(abs(scale-.1)<1e-6,"Escala nativa desconocida")
    basis=coords(body.data.shape_keys.reference_key)
    check(basis.shape==xyz.shape,"Topología modificada (LOD/proxy)")
    xyz*=scale; translation=np.median(basis-xyz,axis=0)
    err=float(np.linalg.norm(basis-xyz-translation,axis=1).max())
    check(err<2e-5,"Índices/basis no coinciden con base.obj")
    actual=[tuple(sorted(p.vertices)) for p in body.data.polygons]
    check(sorted(actual)==sorted(polys),"Caras de topología no coinciden")
    return basis,scale,err

def target(path,expected,basis,scale):
    p=Path(path);data=p.read_bytes();check(hashlib.sha256(data).hexdigest()==expected,"Target alterado")
    check(len(data)<1024*1024,"Target demasiado grande")
    with gzip.open(p,"rt",encoding="utf-8") as f: text=f.read(4*1024**2+1)
    check(len(text)<=4*1024**2,"Target expandido demasiado grande")
    delta=np.zeros_like(basis);seen=set()
    for row in text.splitlines():
        row=row.strip()
        if not row or row.startswith(("#",'"')):continue
        v=row.split();check(len(v)==4,"Target malformado")
        i=int(v[0]);check(0<=i<len(basis) and i not in seen,"Índice target inválido")
        seen.add(i);x,y,z=map(float,v[1:]);delta[i]=[x*scale,-z*scale,y*scale]
    check(np.isfinite(delta).all(),"Delta no finito")
    return delta

def convert(job):
    bpy.ops.wm.open_mainfile(filepath=job["source"],use_scripts=False,load_ui=False)
    scene=bpy.context.scene
    candidates=[o for o in scene.objects if o.type=="MESH" and o.get("character_core")=="body"]
    check(len(candidates)==1,"No hay cuerpo nativo único")
    body=candidates[0];check(body.data.shape_keys and body.data.shape_keys.use_relative,"Falta Basis nativa")
    for origin,share in job["race"].items():
        check(abs(float(body.get("MPFB_HUM_"+origin,-1))-share)<1e-5,"Mezcla de forma base no coincide")
    basis,scale,err=topology(job["base"],body)
    # Bake only existing modelling controls into neutral. No active expression is allowed.
    neutral=basis.copy()
    for k in body.data.shape_keys.key_blocks:
        if k==body.data.shape_keys.reference_key:continue
        check(not k.name.startswith("expr_") or abs(k.value)<1e-7,"Revise expresión neutral")
        neutral+=(coords(k)-coords(k.relative_key))*k.value
    masks=[m for m in body.modifiers if m.type=="MASK"]
    helper=[m for m in masks if m.name=="Hide helpers"]
    check(len(helper)==1 and helper[0].vertex_group=="body" and not helper[0].invert_vertex_group,"Máscara nativa de auxiliares no verificable")
    group=body.vertex_groups["body"]
    visible=np.array([any(g.group==group.index and g.weight>helper[0].threshold for g in v.groups) for v in body.data.vertices])
    check(0<visible.sum()<len(visible),"Máscara de cuerpo inválida")
    head=body.vertex_groups.get("head");check(head is not None,"Región cabeza ausente")
    region=np.array([any(g.group==head.index and g.weight>0 for g in v.groups) for v in body.data.vertices])
    check(region.any(),"Región cabeza vacía")
    lo=basis[region].min(axis=0)-.025;hi=basis[region].max(axis=0)+.025
    within=((basis>=lo)&(basis<=hi)).all(axis=1)
    deltas={};stats={}
    for channel,rows in job["channels"].items():
        delta=np.zeros_like(basis)
        for row in rows:delta+=target(row["path"],row["sha256"],basis,scale)*row["weight"]
        lengths=np.linalg.norm(delta,axis=1);affected=lengths>1e-7
        check(not (affected&visible&~within).any(),"Target modifica geometría visible fuera de cabeza: "+channel)
        check(lengths[visible].max()>1e-6,"Target sin deformación visible: "+channel)
        stats[channel]={"visible_vertices":int((affected&visible).sum()),"max_delta_m":float(lengths[visible].max())}
        deltas[channel]=delta
    check(not np.allclose(deltas["eyeBlinkLeft"],deltas["eyeBlinkRight"]),"Blink izquierdo/derecho no independientes")
    # Preserve full topology in editable native copy; leave original controls intact.
    for channel,delta in deltas.items():
        check(body.data.shape_keys.key_blocks.get(channel) is None,"Canal ya existe")
        k=body.shape_key_add(name=channel,from_mix=False);k.data.foreach_set("co",(basis+delta).ravel());k.value=0
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=job["blend"],copy=True,compress=True,relative_remap=False)
    # Separate export copy: bake neutral then keep only intended facial keys, physically remove helper mask.
    body.shape_key_clear()
    body.data.vertices.foreach_set("co",neutral.ravel());body.shape_key_add(name="Basis",from_mix=False)
    for name,delta in deltas.items():
        k=body.shape_key_add(name=name,from_mix=False);k.data.foreach_set("co",(neutral+delta).ravel());k.value=0
    for m in masks: body.modifiers.remove(m)
    bpy.ops.object.select_all(action="DESELECT");body.hide_set(False);body.select_set(True);bpy.context.view_layer.objects.active=body
    mesh=body.data;body.active_shape_key_index=0
    mesh.polygons.foreach_set("select",np.zeros(len(mesh.polygons),bool));mesh.edges.foreach_set("select",np.zeros(len(mesh.edges),bool))
    mesh.vertices.foreach_set("select",~visible)
    bpy.ops.object.mode_set(mode="EDIT");bpy.context.tool_settings.mesh_select_mode=(True,False,False)
    bpy.ops.mesh.delete(type="VERT");bpy.ops.mesh.select_all(action="SELECT");bpy.ops.mesh.delete_loose()
    bpy.ops.object.mode_set(mode="OBJECT")
    check(len(body.data.polygons)>0,"Malla visible vacía")
    body.name="body";body.data.name="body_mesh"
    check(all(np.linalg.norm(coords(body.data.shape_keys.key_blocks[c])-coords(body.data.shape_keys.reference_key),axis=1).max()>1e-6
              for c in deltas),"Morph perdido al eliminar auxiliares")
    bpy.ops.export_scene.gltf(filepath=job["glb"],export_format="GLB",export_animations=False,export_morph=True,export_skins=True)
    # Reimport and verify each actual facial target and left/right distinctness.
    bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=job["glb"])
    bodies=[o for o in bpy.context.scene.objects if o.type=="MESH" and o.data.shape_keys and
            all(o.data.shape_keys.key_blocks.get(c) for c in deltas)]
    check(len(bodies)==1,"Morphs nativos perdidos en GLB")
    body=bodies[0];base=coords(body.data.shape_keys.reference_key)
    for channel in deltas:
        delta=coords(body.data.shape_keys.key_blocks[channel])-base
        maximum=float(np.linalg.norm(delta,axis=1).max())
        check(maximum>1e-6 and abs(maximum-stats[channel]["max_delta_m"])<=1e-4,"Delta alterado en roundtrip: "+channel)
        stats[channel]["roundtrip_delta_m"]=maximum
    check(not np.allclose(coords(body.data.shape_keys.key_blocks["eyeBlinkLeft"]),coords(body.data.shape_keys.key_blocks["eyeBlinkRight"])),"Blink se fusionó")
    return {"channels":stats,"base_alignment_error_m":err,"original_vertices":len(basis),
            "visible_vertices_before_export":int(visible.sum()),"reimport_vertices":len(base),
            "combined":["smile","frown","browInnerUp"],"visemes":"not available"}

def main():
    job=json.loads(Path(sys.argv[sys.argv.index("--")+1]).read_text(encoding="utf-8"))
    try: reply={"ok":True,**convert(job)}
    except Exception as e:
        import traceback;traceback.print_exc();reply={"ok":False,"code":"FACIAL_NATIVE","error":str(e)}
    Path(job["result"]).write_text(json.dumps(reply,ensure_ascii=False,allow_nan=False),encoding="utf-8")
if __name__=="__main__":main()
