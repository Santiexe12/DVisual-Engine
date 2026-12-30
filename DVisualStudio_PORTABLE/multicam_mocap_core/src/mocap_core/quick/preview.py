# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded CPU skinning preview for compatible glTF 2.0 meshes.
Flat material colors, no texture sampling; the exporter retains original resources.
"""
from pathlib import Path
import struct,json
import numpy as np

from .formats import read_gltf, gltf_rig, retarget, mesh_weights, glb, norm
from ..reconstruction.orientation import to_matrix
from ..reconstruction.skeleton import INDEX
from ..paths import atomic_open

MAX_VERTICES = 100_000
MAX_TRIANGLES = 12_000
MAX_NODES = 1024
MAX_MORPH_VALUES = 4_000_000


def node_transforms(doc):
    nodes = doc["nodes"]
    if not 0 < len(nodes) <= MAX_NODES:
        raise ValueError("Unsupported node count")
    parents = {}
    local = []
    for i, node in enumerate(nodes):
        for j in node.get("children", []):
            if not isinstance(j, int) or not 0 <= j < len(nodes) or j in parents:
                raise ValueError("Invalid node hierarchy")
            parents[j] = i
        if "matrix" in node:
            m = np.asarray(node["matrix"], float).reshape(4,4).T
        else:
            m = np.eye(4)
            m[:3,:3] = to_matrix(node.get("rotation", [0,0,0,1])) * np.asarray(node.get("scale", [1,1,1]))
            m[:3,3] = node.get("translation", [0,0,0])
        if not np.isfinite(m).all() or not np.allclose(m[3], [0,0,0,1]) or np.max(np.abs(m)) > 1e6:
            raise ValueError("Invalid node transform")
        local.append(m)
    world = globals_for(local, parents)
    rotations, scales = {}, {}
    for i,m in enumerate(local):
        s = np.linalg.norm(m[:3,:3],axis=0)
        if np.any(s < 1e-8):
            raise ValueError("Degenerate transform")
        r = m[:3,:3] / s
        if not np.allclose(r.T @ r,np.eye(3),atol=.001) or np.linalg.det(r)<0:
            raise ValueError("Shear or reflected scale unsupported")
        rotations[i], scales[i] = r, s
    return local, parents, world, rotations, scales


def globals_for(local, parents):
    world, visiting = {}, set()
    def visit(i):
        if i in visiting or len(visiting)>200:
            raise ValueError("Cyclic or excessive hierarchy")
        if i not in world:
            visiting.add(i)
            world[i] = visit(parents[i]) @ local[i] if i in parents else local[i]
            visiting.remove(i)
        return world[i]
    for i in range(len(local)):
        visit(i)
    return world


def root_track(data, links, local, world, parents):
    """Translate the mapped hips relative to the destination rest position.
    Convert canonical metres into the rig parent coordinate system.
    """
    i=links.get("hips")
    if i is None:return None
    parent=parents.get(i)
    transform=world[parent][:3,:3] if parent is not None else np.eye(3)
    delta=data["root_position_m"]-data["root_position_m"][0]
    return i,local[i][:3,3]+delta @ np.linalg.inv(transform).T


def accessor(doc, raw, i):
    a = doc["accessors"][i]
    if "sparse" in a or "bufferView" not in a:
        raise ValueError("Sparse or compressed accessor unsupported")
    v = doc["bufferViews"][a["bufferView"]]
    dt = np.dtype({5120:"i1",5121:"u1",5122:"<i2",5123:"<u2",5125:"<u4",5126:"<f4"}[a["componentType"]])
    n = {"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}[a["type"]]
    count = a["count"]
    stride = v.get("byteStride", dt.itemsize*n)
    start = v.get("byteOffset",0)+a.get("byteOffset",0)
    end = start+(count-1)*stride+dt.itemsize*n
    if not 0<count<=MAX_VERTICES*4 or stride<dt.itemsize*n or start<0 or v.get("buffer",0)!=0 or end>len(raw) or end>v.get("byteOffset",0)+v["byteLength"]:
        raise ValueError("Accessor exceeds bounds")
    result = np.ndarray((count,n),dtype=dt,buffer=raw,offset=start,strides=(stride,dt.itemsize)).copy()
    if a.get("normalized") and dt.kind in "ui":
        result = np.maximum(result.astype(np.float32)/np.iinfo(dt).max,-1)
    if not np.isfinite(result).all():
        raise ValueError("Non-finite mesh values")
    return result


class Mesh:
    def __init__(self,path):
        if Path(path).stat().st_size>128*1024**2:
            raise ValueError("Avatar exceeds 128 MB")
        doc, raw = read_gltf(Path(path))
        self.doc=doc
        self.local,self.parents,self.rest,self.rot,self.scale = node_transforms(doc)
        self.links = gltf_rig(doc)
        self.parts = []
        self.warnings = []
        self.names = set()
        nv=nt=nm=0
        for i,node in enumerate(doc["nodes"]):
            if "mesh" not in node:
                continue
            mesh=doc["meshes"][node["mesh"]]
            names=mesh.get("extras",{}).get("targetNames",[])
            for prim in mesh["primitives"]:
                if prim.get("mode",4)!=4:
                    continue
                attrs=prim["attributes"]
                p=accessor(doc,raw,attrs["POSITION"]).astype(np.float32)
                tri=(accessor(doc,raw,prim["indices"]).ravel() if "indices" in prim else np.arange(len(p)))
                if p.shape[1]!=3 or tri.dtype.kind not in "ui" or len(tri)%3 or tri.min()<0 or tri.max()>=len(p):
                    raise ValueError("Invalid triangle topology")
                tri=tri.reshape(-1,3)
                nv+=len(p);nt+=len(tri)
                if nv>MAX_VERTICES or nt>MAX_TRIANGLES:
                    raise ValueError("Mesh exceeds lightweight preview budget")
                mat=doc.get("materials",[])
                color=mat[prim["material"]].get("pbrMetallicRoughness",{}).get("baseColorFactor",[.65,.72,.8,1]) if "material" in prim else [.65,.72,.8,1]
                if len(color)!=4 or not np.isfinite(color).all():
                    raise ValueError("Invalid material")
                skin=None
                if "skin" in node:
                    s=doc["skins"][node["skin"]]
                    j=accessor(doc,raw,attrs["JOINTS_0"])
                    w=accessor(doc,raw,attrs["WEIGHTS_0"]).astype(np.float32)
                    ids=np.asarray(s["joints"],int)
                    if j.shape!=(len(p),4) or j.dtype.kind not in "ui" or j.max()>=len(ids) or j.min()<0 or w.shape!=j.shape or w.min()<0 or np.any(ids<0) or np.any(ids>=len(self.local)):
                        raise ValueError("Invalid skin")
                    w/=np.maximum(w.sum(axis=1,keepdims=True),1e-9)
                    if np.any(w.sum(axis=1)<.99):
                        raise ValueError("Unweighted mesh vertex")
                    ib=accessor(doc,raw,s["inverseBindMatrices"]).reshape(-1,4,4).transpose(0,2,1) if "inverseBindMatrices" in s else np.tile(np.eye(4),(len(ids),1,1))
                    if ib.shape!=(len(ids),4,4):
                        raise ValueError("Invalid inverse bind matrices")
                    skin=(j,w,ids,ib)
                targets=prim.get("targets",[])
                nm+=len(targets)*p.size
                if nm>MAX_MORPH_VALUES:
                    raise ValueError("Morph targets exceed preview budget")
                morph=np.stack([accessor(doc,raw,t["POSITION"]) if "POSITION" in t else np.zeros_like(p) for t in targets]) if targets else None
                if morph is not None and morph.shape[1:]!=p.shape:
                    self.warnings.append("Unnamed or unsupported morph targets")
                    morph=None
                base=node.get("weights",mesh.get("weights",[0.]*len(targets)))
                if morph is not None and len(base)!=len(targets):
                    raise ValueError("Invalid morph weights")
                if morph is not None:self.names.update(names)
                self.parts.append((i,p,tri,np.clip(color[:3],0,1),skin,morph,names,base))
        if not self.parts or not any(p[4] is not None for p in self.parts):
            raise ValueError("No supported skinned mesh")
        self.triangles=nt
        vertices=self.deform(None)[0]
        self.center=(vertices.max(axis=0)+vertices.min(axis=0))/2
        self.radius=max(.001,float(np.max(np.ptp(vertices,axis=0))))

    def deform(self,data,frame=0):
        local=[m.copy() for m in self.local]
        face=None
        if data is not None:
            one={"global_quat_xyzw":data["global_quat_xyzw"][frame:frame+1]}
            for i,r in retarget(one,self.links,self.parents,self.rot):
                local[i][:3,:3]=r[0]*self.scale[i]
            motion=root_track(data,self.links,self.local,self.rest,self.parents)
            if motion is not None:
                i,translation=motion
                local[i][:3,3]=translation[frame]
            face={k:v[frame:frame+1] for k,v in data.get("face",{}).items()}
        world=globals_for(local,self.parents)
        verts=[]; tris=[]; colors=[]; start=0
        for i,p,tri,color,skin,morph,names,base in self.parts:
            pos=p.copy()
            if morph is not None:
                weights=mesh_weights(self.doc,i,face,len(morph),1)
                if weights is None:weights=np.asarray(base)
                pos+=np.einsum("k,kvc->vc",weights,morph)
            if skin is None:
                pos=pos @ world[i][:3,:3].T+world[i][:3,3]
            else:
                j,w,ids,ib=skin
                matrices=np.stack([world[k] for k in ids]) @ ib
                hom=np.column_stack([pos,np.ones(len(pos),np.float32)])
                v=np.zeros_like(pos)
                for col in range(4):
                    m=matrices[j[:,col]]
                    v+=np.einsum("vij,vj->vi",m[:,:3,:],hom)*w[:,col,None]
                pos=v
            if not np.isfinite(pos).all():
                raise ValueError("Invalid skinned vertices")
            verts.append(pos);tris.append(tri+start);colors.append(np.tile(color,(len(tri),1)))
            start+=len(pos)
        return np.concatenate(verts),np.concatenate(tris),np.concatenate(colors)


def mannequin(data, root):
    """Use the existing skinned GLB writer, with its facial morph geometry enabled."""
    root=Path(root)
    path=root/"mannequin-v2.glb"
    d=dict(data)
    d["face"]={name:np.zeros(len(data["times_s"])) for name in
               ("eyeBlinkLeft","eyeBlinkRight","jawOpen","mouthSmileLeft","mouthSmileRight","browInnerUp")}
    def regenerate():
        raw=glb(d)
        size=struct.unpack_from("<I",raw,12)[0]
        doc=json.loads(raw[20:20+size])
        doc.pop("animations",None)
        js=json.dumps(doc,separators=(",",":"),allow_nan=False).encode()
        js+=b" "*(-len(js)%4)
        tail=raw[20+size:]
        with atomic_open(path,"wb") as f:
            f.write(struct.pack("<4sIIII",b"glTF",2,20+len(js)+len(tail),len(js),0x4e4f534a)+js+tail)
    if not path.is_file():
        regenerate()
    try:
        return path, Mesh(path)
    except Exception:
        # A corrupted cache is regenerable, not a missing user artifact.
        regenerate()
        return path, Mesh(path)
