# SPDX-License-Identifier: GPL-3.0-or-later
"""Proceso residente. Toda manipulación de bpy ocurre en el hilo principal."""
import copy
import hashlib
import os
from pathlib import Path
import sys
import time
import traceback

sys.path.append(str(Path(__file__).parent))
sys.path.append(str(Path(__file__).parents[1] / "live"))
import protocol as p
import blender_entry as engine
import shading
import numpy as np
import bpy
from common import service, enable_mpfb, body_shape

MAX_TEX = 512

def reset_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.orphans_purge(do_recursive=True)

def material_data(mat, limit, texture=True):
    rgba = np.array(mat.diffuse_color if mat else (0.7, 0.7, 0.7, 1), np.float32)
    shine, mode, repeat = 12., 0, (1.,1.)
    uv_layer = None
    image = None
    bsdf = shading.principled(mat)
    if bsdf:
        base, alpha, rough = (bsdf.inputs[k] for k in ("Base Color","Alpha","Roughness"))
        rgba = np.array(base.default_value, np.float32)
        rgba[3] = alpha.default_value
        roughness = rough.default_value
        if found := shading._image_behind(base):
            node, _, factor = found
            image = node.image
            rgba[:3] = factor if isinstance(factor,(list,tuple)) else (factor,)*3
            if node.inputs["Vector"].is_linked:
                uv_node = node.inputs["Vector"].links[0].from_node
                if uv_node.type == "MAPPING":
                    repeat = tuple(uv_node.inputs["Scale"].default_value[:2])
                    uv_node = uv_node.inputs["Vector"].links[0].from_node if uv_node.inputs["Vector"].is_linked else None
                if uv_node and uv_node.type == "UVMAP":
                    uv_layer = uv_node.uv_map
        if alpha.is_linked:
            mode = 2 if getattr(mat,"surface_render_method","")=="BLENDED" else 1
            if found := shading._image_behind(alpha):
                if isinstance(found[2],(int,float)) and mode==2:
                    rgba[3] = found[2]
        elif rgba[3] < .99:
            mode = 2
        if texture and (found := shading._image_behind(rough)):
            node, channel, factor = found
            if node.image.size[0]:
                tex = reduced_pixels(node.image,64)
                roughness = float(tex[...,channel].mean()/255) * (factor if isinstance(factor,(int,float)) else 1)
        shine = (1 - np.clip(roughness,0,1)) ** 2 * 96 + 2
    rgba[:3] = np.clip(rgba[:3], 0, 1) ** (1 / 2.2)
    pixels = reduced_pixels(image,limit) if texture and image and image.size[0] and image.size[1] else None
    if pixels is not None and mode==0:
        pixels[...,3]=255
    return np.clip(rgba,0,1), shine, mode, repeat, uv_layer, pixels

def reduced_pixels(image, limit):
    # Reduce SOLO una copia de vista; la escena autoritativa no se toca.
    if max(image.size) <= limit:
        return image_pixels(image)
    temp = image.copy()
    try:
        fac = limit / max(temp.size)
        temp.scale(max(1, int(temp.size[0]*fac)), max(1, int(temp.size[1]*fac)))
        return image_pixels(temp)
    finally:
        bpy.data.images.remove(temp)

def image_pixels(image):
    w, h = image.size[:]
    buf = np.empty(w*h*4, np.float32)
    image.pixels.foreach_get(buf)
    return np.ascontiguousarray(np.clip(buf.reshape(h,w,4),0,1)*255, dtype=np.uint8)

class Scene:
    def __init__(self):
        self.previous = None
        self.body = None
        self.root = None
        self.keys = {}
        self.topology = ""
        self.generation = 0
        self.material_generation = -1
        self.material_cache = []
        self.cached_topology = None
        self.fast_generation = -1
        self.fast = False
        self.needs_ground=False

    def snapshot(self, path):
        # La ruta viene del núcleo, con hash de revisión comprobado, nunca de la UI.
        if not Path(path).is_file() or Path(path).suffix != ".blend":
            raise ValueError("Instantánea inválida")
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        self.previous = self.body = None
        self.fast=False
        self.needs_ground=False
        self.keys.clear()
        self.generation += 1

    @staticmethod
    def fast_eligible(r):
        return not (r["pose"] or r["assets"] or r["height_target_m"] or
                    r["expression"] or r["regions"] or r["materials"])

    def target_weights(self, obj, root, items):
        # El nombre explícito usa el mismo contrato load_target que las expresiones del núcleo.
        want = dict(items)
        target_service = service("services.targetservice", "TargetService")
        for relative, weight in want.items():
            if relative not in self.keys:
                path = (root / relative).resolve()
                if root not in path.parents or not path.is_file():
                    raise ValueError("Target de MPFB ausente: " + relative)
                name = "cc_live_" + hashlib.sha256(relative.encode()).hexdigest()[:24]
                target_service.load_target(obj, str(path), weight=weight, name=name)
                if name not in obj.data.shape_keys.key_blocks:
                    raise RuntimeError("MPFB no devolvió la shape key esperada")
                self.keys[relative] = name
        for relative, name in self.keys.items():
            obj.data.shape_keys.key_blocks[name].value = want.get(relative, 0.0)

    def update(self, payload):
        r = copy.deepcopy(payload["recipe"])
        if r["kind"] != "native":
            raise ValueError("Solo los humanos nativos admiten morphs")
        if self.root is None:
            enable_mpfb()
            self.root = Path(service("services.locationservice", "LocationService").get_mpfb_data("targets")).resolve()
        eligible = self.fast_eligible(r)
        self.fast=eligible
        if eligible and self.previous and self.body and self.fast_eligible(self.previous):
            # APIs comprobadas contra MPFB2 v2.0.18: create_human establece estas
            # propiedades y llama a reapply_macro_details. Mantiene la base estable.
            if r["macro"] != self.previous["macro"]:
                properties=service("entities.objectproperties","HumanObjectProperties")
                for key,value in r["macro"].items():
                    if key=="race":
                        for name,weight in value.items():
                            properties.set_value(name,weight,entity_reference=self.body)
                    else:
                        properties.set_value(key,value,entity_reference=self.body)
                targets=service("services.targetservice","TargetService")
                targets.reapply_macro_details(self.body,remove_zero_weight_targets=False)
                keys=self.body.data.shape_keys.key_blocks
                # Límite de cache macro: elimina únicamente claves macro de peso cero.
                if len(keys)>128:
                    for key in list(keys):
                        if key.name.startswith("$md") and key.value==0:
                            self.body.shape_key_remove(key)
            if r["targets"] != self.previous["targets"]:
                self.target_weights(self.body, self.root, r["targets"])
            if r["skin"]!=self.previous["skin"]:
                color=(*engine.skin_color(r["skin"]),1.)
                for mat in self.body.data.materials:
                    if mat and mat.get("character_core_part")=="p-body":
                        mat.diffuse_color=color
                        shading.principled(mat).inputs["Base Color"].default_value=color
                self.generation+=1  # actualiza parámetros del material; no cambia índices
            self.needs_ground=True  # se mide una sola vez sobre los buffers evaluados
        else:
            reset_scene()
            self.needs_ground=False
            self.keys.clear()
            self.body = None
            self.previous = None
            # Misma creación, altura, fitting MHClO, rig y acabado que la transacción.
            geometry_recipe = copy.deepcopy(r)
            if eligible:
                # Sin prendas ni pose: el armature en reposo no cambia la superficie.
                # El commit autoritativo siempre reconstruye su rig y sus pesos reales.
                geometry_recipe["rig_profile"] = None
                geometry_recipe["semantic"] = {}
            obj, rig, objects, body, data = engine.build_geometry(
                geometry_recipe, self.root, target_loader=self.target_weights if eligible else engine.load_targets)
            engine.finish_scene(obj, objects, body, data, r, self.root, payload["body_regions"])
            if rig and r["pose"]:
                engine.rigging.apply_pose(rig, r["semantic"], r["pose"])
            self.body = obj
            self.generation += 1
        self.previous = r

    def buffers(self, folder, limit):
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        positions, normals, uv, triangles, groups, mats = [], [], [], [], [], []
        offset = at = 0
        rebuild_materials = self.generation != self.material_generation
        material_cache = []
        reuse_topology=self.fast and self.fast_generation==self.generation and self.cached_topology is not None
        for obj in sorted(bpy.context.scene.objects, key=lambda o:o.name):
            if obj.type != "MESH" or obj.hide_render or obj.hide_get():
                continue
            ev = obj.evaluated_get(graph)
            mesh = ev.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
            try:
                if not len(mesh.polygons):
                    continue
                n = len(mesh.loops)
                if offset + n > p.MAX_VERTICES:
                    raise ValueError("La escena supera el límite de vista")
                co = np.empty(len(mesh.vertices)*3,np.float32)
                mesh.vertices.foreach_get("co",co)
                vi = np.empty(n,np.int32)
                mesh.loops.foreach_get("vertex_index",vi)
                matrix = np.array(ev.matrix_world,np.float32)
                positions.append(co.reshape(-1,3)[vi] @ matrix[:3,:3].T + matrix[:3,3])
                no = np.empty(n*3,np.float32)
                if hasattr(mesh, "corner_normals"):
                    mesh.corner_normals.foreach_get("vector",no)
                else:
                    mesh.calc_normals_split()
                    mesh.loops.foreach_get("normal",no)
                no = no.reshape(-1,3) @ np.linalg.pinv(matrix[:3,:3])
                no /= np.maximum(np.linalg.norm(no,axis=1,keepdims=True),1e-8)
                normals.append(no)
                if reuse_topology:
                    offset += n
                    continue
                mesh.calc_loop_triangles()
                coords = np.zeros(n*2,np.float32)
                if mesh.uv_layers.active:
                    mesh.uv_layers.active.data.foreach_get("uv",coords)
                coords=coords.reshape(-1,2)
                uv.append(coords)
                ids = np.empty(len(mesh.loop_triangles)*3,np.int32)
                mesh.loop_triangles.foreach_get("loops",ids)
                mi = np.empty(len(mesh.loop_triangles),np.int32)
                mesh.loop_triangles.foreach_get("material_index",mi)
                for slot in np.unique(mi):
                    if len(mats) >= p.MAX_MATERIALS:
                        raise ValueError("Demasiados materiales en el visor")
                    ix = ids.reshape(-1,3)[mi==slot].flatten().astype(np.uint32)+offset
                    if np.linalg.det(matrix[:3,:3]) < 0:
                        ix = ix.reshape(-1,3)[:, ::-1].flatten()
                    triangles.append(ix)
                    groups.append((at,len(ix)))
                    at += len(ix)
                    mat=mesh.materials[slot] if 0 <= slot < len(mesh.materials) else None
                    i=len(mats)
                    mats.append(mat)
                    if rebuild_materials or i>=len(self.material_cache):
                        props=material_data(mat,limit)
                    else:
                        props=self.material_cache[i]
                    material_cache.append(props)
                    _,_,_,repeat,uv_layer,_=props
                    loops=np.unique(ix-offset)
                    if uv_layer and uv_layer in mesh.uv_layers:
                        alternate=np.empty(n*2,np.float32)
                        mesh.uv_layers[uv_layer].data.foreach_get("uv",alternate)
                        coords[loops]=alternate.reshape(-1,2)[loops]
                    coords[loops]*=repeat
                offset += n
            finally:
                ev.to_mesh_clear()
        if not positions:
            raise ValueError("No hay mallas visibles")
        if reuse_topology:
            topo=self.cached_topology
            if len(topo["uv"])!=offset:
                raise ValueError("Cambió topología de un target lineal")
            material_cache=self.material_cache
            key=self.topology
        else:
            topo = {"uv":np.concatenate(uv), "indices":np.concatenate(triangles),
                    "groups":np.array(groups,np.uint32)}
            digest = hashlib.sha256()
            for i,(_,_,_,_,_,tex) in enumerate(material_cache):
                if tex is not None:topo["tex"+str(i)] = tex
            for k,a in topo.items():
                digest.update(k.encode());digest.update(str(a.shape).encode());digest.update(a.tobytes())
            key=digest.hexdigest()
            self.cached_topology=topo
            self.fast_generation=self.generation if self.fast else -1
        colors,shine,modes=[],[],[]
        for c,s,mode,_,_,_ in material_cache:
            colors.append(c);shine.append(s);modes.append(mode)
        changed=key!=self.topology
        self.material_cache=material_cache
        self.material_generation=self.generation
        points=np.concatenate(positions)
        if self.needs_ground:
            floor=float(points[:,2].min())
            points[:,2]-=floor
            matrix=self.body.matrix_world.copy()
            matrix.translation.z-=floor
            self.body.matrix_world=matrix
            self.needs_ground=False
        frame = {"positions":points, "normals":np.concatenate(normals),
                 "colors":np.array(colors,np.float32), "shine":np.array(shine,np.float32),"modes":np.array(modes,np.uint32)}
        if changed:
            p.atomic_arrays(folder,"topology.npz",topo)
        p.atomic_arrays(folder,"frame.npz",frame)
        self.topology = key
        return key, changed

def main():
    import json
    folder = Path(sys.argv[sys.argv.index("--")+1]).resolve()
    options = json.loads((folder/"session.json").read_text("utf-8"))
    sid, limit = options["session_id"], options["texture_limit"]
    project=Path(options["project"]).resolve()
    scene = Scene()
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    last = -1
    # Blender's logging is mixed with stdout; protocol lines have an independent marker.
    while True:
        raw = sys.stdin.buffer.readline(p.MAX_MESSAGE+2)
        if not raw:
            break
        try:
            req = p.decode(raw)
            if req["session_id"] != sid or req["seq"] <= last or req.get("op") not in p.OPS:
                raise ValueError("Petición fuera de sesión/orden")
        except Exception:
            break  # Transporte inválido: no es seguro continuar.
        last = req["seq"]
        response = {k:req[k] for k in ("protocol","session_id","request_id","base_revision","seq")}
        response.update(status="ok",topology_id="",result={})
        try:
            start = time.perf_counter()
            op = req["op"]
            if op == "shutdown":
                break
            if op in ("init","snapshot"):
                expected=(project/"revisions"/str(req["base_revision"])/"character.blend").resolve()
                requested=Path(req["payload"]["blend"]).resolve()
                if project not in expected.parents or requested!=expected:
                    raise ValueError("Ruta de instantánea fuera de revisión")
                scene.snapshot(str(expected))
            else:
                for item in req["payload"]["recipe"]["assets"]+req["payload"]["recipe"]["materials"]:
                    if item.get("folder") and (project/"assets").resolve() not in Path(item["folder"]).resolve().parents:
                        raise ValueError("Recurso fuera del proyecto")
                scene.update(req["payload"])
            key, changed = scene.buffers(folder,limit)
            response.update(topology_id=key,result={"topology_changed":changed,"seconds":time.perf_counter()-start})
        except Exception as exc:
            scene.previous = scene.body = None
            scene.keys.clear()
            scene.topology = ""
            scene.fast_generation = -1
            scene.cached_topology = None
            response.update(status="error",error=f"{type(exc).__name__}: {exc}"[:2000])
            traceback.print_exc()
        sys.stdout.buffer.write(p.MARK+p.encode(response))
        sys.stdout.buffer.flush()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)

if __name__ == "__main__":
    main()
