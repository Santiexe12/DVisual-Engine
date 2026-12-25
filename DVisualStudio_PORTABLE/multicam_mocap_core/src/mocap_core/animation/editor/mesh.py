"""Buffers y skinning lineal en RAM. Solo el extractor inicial usa Blender."""
from __future__ import annotations

import tempfile
from pathlib import Path
from dataclasses import dataclass

import numpy as np

from ...export import blender_runner
from ...paths import sha256_file, sha256_json, write_json, read_json, safe_join, atomic_open
from ..data import checked_asset, load_npz, fail
from ..correction import checkpoint
from .. import timeline
from ...reconstruction.skeleton import NAMES, INDEX, PARENTS

PREVIEW_VERSION="preview-1"
MAX_VERTICES=160000
MAX_TRIANGLES=280000


@dataclass
class DrawMesh:
    vertices: np.ndarray
    normals: np.ndarray
    colors: np.ndarray
    triangles: np.ndarray


def f32(a):
    return np.ascontiguousarray(a,dtype=np.float32)


class Mesh:
    """Todos los vértices originales, grupos de peso normalizados, sin top-K artificial."""
    def __init__(self, arrays, info):
        self.info=info
        self.vertices=f32(arrays["vertices"]); self.normals=f32(arrays["normals"]);self.colors=f32(arrays["colors"])
        self.triangles=np.ascontiguousarray(arrays["triangles"],dtype=np.uint32)
        n=len(self.vertices); nt=len(self.triangles)
        if not 0<n<=MAX_VERTICES or not 0<nt<=MAX_TRIANGLES or self.triangles.shape!=(nt,3):
            fail("Presupuesto o geometría del visor inválida")
        if any(a.shape!=(n,3) or not np.isfinite(a).all() for a in (self.vertices,self.normals,self.colors)):
            fail("Buffers del visor inválidos")
        if self.triangles.max()>=n: fail("Índice de malla fuera de rango")
        self.bones=arrays["bones"].tolist()
        self.rest=np.asarray(arrays["rest_world"],dtype=float)
        if self.rest.shape!=(len(self.bones),4,4) or not np.isfinite(self.rest).all() or len(set(self.bones))!=len(self.bones):
            fail("Reposo del visor inválido")
        vi=np.asarray(arrays["vertex_ids"]); bi=np.asarray(arrays["bone_ids"]); w=f32(arrays["weights"])
        if vi.shape!=bi.shape or vi.shape!=w.shape or vi.ndim!=1 or len(w)>1600000:
            fail("Influencias del visor inválidas")
        if len(w) and (vi.min()<0 or vi.max()>=n or bi.min()<0 or bi.max()>=len(self.bones) or not np.isfinite(w).all() or w.min()<0):
            fail("Pesos del visor inválidos")
        sums=np.bincount(vi.astype(np.int64),weights=w,minlength=n) if len(w) else np.zeros(n)
        if np.any((sums>1e-7)&(abs(sums-1)>1e-4)):fail("Pesos del visor no normalizados")
        self.static=sums<1e-7
        self.groups=[]
        # Una lista por hueso permite usar operaciones vectorizadas sin matriz N x B.
        for j,m in enumerate(self.rest):
            rows=np.flatnonzero(bi==j)
            if not len(rows): continue
            idx=vi[rows].astype(np.intp)
            if len(np.unique(idx))!=len(idx):fail("Influencia repetida para el mismo hueso")
            weight=w[rows,None]
            scale=np.linalg.norm(m[:3,0]); r=m[:3,:3]/scale
            if not np.allclose(r.T@r,np.eye(3),atol=1e-4) or np.linalg.det(r)<0:fail("Matriz de skin no soportada")
            # Coordenadas ponderadas, en reposo local del hueso, en metros de mundo.
            local=f32(((self.vertices[idx]-m[:3,3])@r)*weight)
            normal=f32((self.normals[idx]@r)*weight)
            self.groups.append((j,idx,weight,local,normal))

    def match_rig(self, rig):
        expected=[b["name"] for b in rig["bones"]]
        if expected!=self.bones:fail("Orden de huesos del visor no coincide con inspección")
        world=np.asarray(rig["matrix_world"])
        rest=np.array([world@np.asarray(b["matrix_local"]) for b in rig["bones"]])
        if not np.allclose(rest,self.rest,atol=1e-5,rtol=1e-5):
            fail("Matrices de reposo del visor no coinciden con inspección")

    def bind(self):
        return DrawMesh(self.vertices,self.normals,self.colors,self.triangles)

    def skin(self, heads, rotations):
        """Misma transformación mundial de cada hueso que alimenta el exportador."""
        h=f32(heads); r=f32(rotations)
        if h.shape!=(len(self.bones),3) or r.shape!=(len(self.bones),3,3):
            fail("Pose y malla tienen huesos distintos")
        pos=np.zeros_like(self.vertices); normal=np.zeros_like(self.normals)
        pos[self.static]=self.vertices[self.static]; normal[self.static]=self.normals[self.static]
        for j,idx,w,local,nlocal in self.groups:
            pos[idx]+=local@r[j].T+w*h[j]
            normal[idx]+=nlocal@r[j].T
        normal/=np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1e-9)
        return DrawMesh(pos,normal,self.colors,self.triangles)


class AssetCache:
    """Cache derivada por hash; una carga/inspección por asset, incluso si cambia el clip."""
    def __init__(self):
        self.live={}
        self.root=None
        self.integrity={}
        self.extractions=0

    def clear(self):
        self.live.clear();self.integrity.clear()

    def load(self,root,ref,role,armature="",*,blender="",cancelled=lambda:False):
        root=Path(root).resolve()
        if root!=self.root:self.clear();self.root=root
        path=checked_asset(root,ref)
        key=sha256_json({"version":PREVIEW_VERSION,"asset":ref["sha256"],"role":role,"armature":armature})
        if key in self.live:return self.live[key]
        folder=safe_join(root,"cache/preview/"+key)
        data_path=folder/"mesh.npz"; meta_path=folder/"mesh.json"
        try:
            meta=read_json(meta_path)
            if meta["key"]==key and sha256_file(data_path)==meta["sha256"]:
                mesh=Mesh(load_npz(data_path),meta["info"])
                self._keep(key,mesh);return mesh
        except Exception: pass
        exe,ver=blender_runner.require(blender)
        checkpoint(cancelled)
        folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="preview_",dir=folder) as tmp:
            out=Path(tmp)/"geometry.npz"
            info=blender_runner.run("preview_asset.py",{"asset":str(path),"role":role,"armature":armature or None,"output":str(out)},
                                     exe,root/"logs"/"animation_preview.log",cancelled,timeout_s=180)
            checkpoint(cancelled)
            mesh=Mesh(load_npz(out),info)
            from ...paths import replace
            replace(out,data_path)
            write_json(meta_path,{"key":key,"sha256":sha256_file(data_path),"info":info,"blender":ver})
            self.extractions+=1
        self._keep(key,mesh)
        return mesh

    def _keep(self,key,mesh):
        # Limitar memoria retenida incluso al recorrer biblioteca. Escenas vigentes poseen su referencia.
        if len(self.live)>=8:self.live.pop(next(iter(self.live)))
        self.live[key]=mesh


class Scene:
    """Pose evaluada y mallas. Nunca llama a Blender en draw/frame."""
    def __init__(self,pose=None,report=None,clip=None,rig_mesh=None,prop_meshes=None,warnings=None,rest=None):
        self.pose=pose; self.report=report or {};self.clip=clip or {}
        self.rig_mesh=rig_mesh;self.prop_meshes=prop_meshes or {};self.warnings=warnings or []
        self.rest=rest
        self.axes=np.asarray(self.report.get("rig_axes_canonical_to_blender",[[1,0,0],[0,0,-1],[0,1,0]]),float)
        self.origin=np.asarray(self.report.get("rig_origin_world_m",[0,0,0]),float)
        self.mapping=self.report.get("rig_mapping",{})
        self.times=pose["times_s"] if pose is not None else np.array([0.])
        self.last_frame=-1;self.last_geometry=None
        self.mode="malla skinned" if rig_mesh is not None and rig_mesh.groups else ("malla estática" if rig_mesh is not None else "esqueleto")
        if rest is not None:self.mode+=" · reposo"

    def world_display(self, v):
        return f32((v-self.origin)@self.axes)

    def joint_positions(self,i):
        if self.pose is not None:
            # Los huesos realmente evaluados tienen prioridad, incluso si el rig tiene offsets auxiliares.
            out=f32(self.pose["positions_m"][i]).copy()
            if "rig_heads_world_m" in self.pose:
                names=self.pose["rig_bones"].tolist()
                for j,n in self.mapping.items():
                    if n in names:out[INDEX[j]]=self.world_display(self.pose["rig_heads_world_m"][i,names.index(n)])
            return out
        return self.rest if self.rest is not None else np.empty((0,3),np.float32)

    def geometry(self,i):
        i=int(np.clip(i,0,len(self.times)-1))
        if self.last_frame==i and self.last_geometry is not None: return self.last_geometry
        items=[]
        if self.rig_mesh:
            if self.pose is not None and "rig_heads_world_m" in self.pose:
                dm=self.rig_mesh.skin(self.pose["rig_heads_world_m"][i], self.pose["rig_rotations_world"][i])
            else:dm=self.rig_mesh.bind()
            items.append(("rig",DrawMesh(self.world_display(dm.vertices),f32(dm.normals@self.axes),dm.colors,dm.triangles)))
        if self.pose is not None:
            for name,mesh in self.prop_meshes.items():
                track=self.pose.get("prop_"+name+"_matrix")
                if track is None:continue
                m=track[i]; scale=float(self.clip["props"][name]["scale"])
                v=f32(mesh.vertices*scale@m[:3,:3].T+m[:3,3]); n=f32(mesh.normals@m[:3,:3].T)
                items.append((name,DrawMesh(v,n,mesh.colors,mesh.triangles)))
        self.last_frame=i;self.last_geometry=items
        return items

    def prop_markers(self,i):
        if self.pose is None:return {}
        return {name:self.pose["prop_"+name+"_matrix"][i,:3,3] for name in self.clip.get("props",{}) if "prop_"+name+"_matrix" in self.pose}

    def anchors(self,i):
        if self.pose is None:return []
        t=float(self.times[i]); out=[]
        for op in self.clip.get("operations",[]):
            if op["kind"]=="contact" and op["start_s"]<=t<=op["end_s"]:
                prop=op["object_id"]; m=self.pose["prop_"+prop+"_matrix"][i]
                point=m[:3,:3]@(np.asarray(op["anchor_m"])*op.get("anchor_scale",self.clip["props"][prop]["scale"]))+m[:3,3]
                out.append((op["effector"],point))
        for record in self.report.get("contacts",[]):
            if "anchor_m" in record and record["start_s"]<=t<=record["end_s"]:
                out.append((record["effector"],np.asarray(record["anchor_m"])))
        return out

    def bounds(self,i,region="body"):
        p=self.joint_positions(i)
        if region!="body" and len(p)==len(NAMES):
            if region=="face": idx=[INDEX[j] for j in ("head","neck")]
            else:
                side="left" if region=="left_hand" else "right"
                idx=[k for k,j in enumerate(NAMES) if j.startswith(side+"_") and ("hand" in j or any(x in j for x in ("thumb","index","middle","ring","pinky")))]
            subset=p[idx];return (subset.min(0)-.07,subset.max(0)+.07)
        chunks=[x.vertices for name,x in self.geometry(i) if name=="rig"]
        if len(p):chunks.append(p)
        if not chunks:return np.array([-.5,-.5,-.5]),np.array([.5,.5,.5])
        return np.min([x.min(0) for x in chunks],axis=0),np.max([x.max(0) for x in chunks],axis=0)


def build_scene(project,snapshot,clip_id,cache,*,blender="",cancelled=lambda:False,progress=lambda *a:None):
    target=snapshot["target"]; clip=snapshot["clips"].get(clip_id)
    warnings=[]; pose=None; report={}; mesh=None
    if clip is not None:
        valid=bool(target and not target["proposal"]["blocked"])
        if target and not valid:warnings.append("Rig bloqueado: vista canónica, transferencia/exportación no habilitada.")
        pose,report=project.evaluate(clip_id,use_target=valid,progress=progress,cancelled=cancelled)
    if target and (clip is None or "rig_heads_world_m" in (pose or {})):
        try:
            progress("mesh",.5)
            mesh=cache.load(project.root,target["asset"],"rig",target["rig"]["armature"],blender=blender,cancelled=cancelled)
            mesh.match_rig(target["rig"])
            if pose is not None and mesh.bones!=pose["rig_bones"].tolist():fail("Pose no coincide con malla")
            warnings+=mesh.info.get("warnings",[])
        except Exception as exc:
            checkpoint(cancelled);warnings.append("Malla del rig no disponible: "+str(exc));mesh=None
    rest=None
    if clip is None and target:
        rig=target["rig"]; mapping=target["proposal"]["mapping"]
        world=np.asarray(rig["matrix_world"])
        positions={b["name"]:(world@np.r_[b["head"],1])[:3] for b in rig["bones"]}
        if mapping and not target["proposal"]["blocked"]:
            from ...export.rig import Target
            resolved=Target(rig,mapping);axes=resolved.axes;origin=resolved.point["hips"]
        else:axes=np.array([[1,0,0],[0,0,-1],[0,1,0]]);origin=np.mean(list(positions.values()),0)
        report={"rig_axes_canonical_to_blender":axes.tolist(),"rig_origin_world_m":origin.tolist(),"rig_mapping":mapping}
        if mapping and not target["proposal"]["blocked"]:
            rest=np.zeros((len(NAMES),3),np.float32)
            for j,name in enumerate(NAMES):
                rest[j]=(positions[mapping[name]]-origin)@axes if name in mapping else (rest[PARENTS[j]] if PARENTS[j]>=0 else 0)
    props={}; budget=len(mesh.vertices) if mesh else 0
    if clip:
        for name,prop in clip["props"].items():
            checkpoint(cancelled)
            if "mesh" not in prop:continue
            try:
                p=cache.load(project.root,prop["mesh"],"prop",blender=blender,cancelled=cancelled)
                if budget+len(p.vertices)>MAX_VERTICES:raise ValueError("Presupuesto combinado de vértices excedido")
                props[name]=p;budget+=len(p.vertices)
                warnings+=p.info.get("warnings",[])
            except Exception as exc:
                checkpoint(cancelled);warnings.append(f"{name}: marcador sin malla ({exc})")
    progress("preview",1)
    return Scene(pose,report,clip,mesh,props,warnings,rest)
