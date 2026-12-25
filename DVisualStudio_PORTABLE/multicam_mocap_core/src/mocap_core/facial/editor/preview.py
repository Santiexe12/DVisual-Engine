"""Resident mesh buffers, sparse genuine morph deltas and linear skinning.
The renderer consumes Animation's existing DrawMesh/Renderer contract.
"""
from __future__ import annotations
import tempfile, zipfile, math
from pathlib import Path
import numpy as np
from ...animation.editor.mesh import DrawMesh, f32
from ...export import blender_runner
from ..contracts import require
from ..rig import evaluate_targets

MAX_BYTES=180*1024**2
AXES=np.array([[1,0,0],[0,0,-1],[0,1,0]],np.float32)

def nearest(times,t):
    k=int(np.searchsorted(times,t))
    if k==0:return 0
    if k==len(times):return k-1
    return k if times[k]-t<t-times[k-1] else k-1

def rotation(axis,theta):
    c,s=math.cos(theta),math.sin(theta)
    m=np.eye(4,dtype=np.float32)
    i,j={"X":(1,2),"Y":(2,0),"Z":(0,1)}[axis]
    m[i,i]=m[j,j]=c;m[j,i]=s;m[i,j]=-s
    return m

def transform(x,m):return x@m[:3,:3].T+m[:3,3]

def normals(v,tri):
    cross=np.cross(v[tri[:,1]]-v[tri[:,0]],v[tri[:,2]]-v[tri[:,0]])
    out=np.zeros_like(v)
    for j in range(3):
        for c in range(3):out[:,c]+=np.bincount(tri[:,j],weights=cross[:,c],minlength=len(v)).astype(np.float32)
    out/=np.maximum(np.linalg.norm(out,axis=1,keepdims=True),1e-12)
    return out

def read_buffers(path):
    # Worker-only derived file, still bound zip expansion; safe dtype/shape validation follows.
    with zipfile.ZipFile(path) as z:
        require(len(z.infolist())<=1500 and sum(i.file_size for i in z.infolist())<=MAX_BYTES+1024**2,
                "Buffers de vista exceden presupuesto")
    with np.load(path,allow_pickle=False) as z:
        result={}
        for k in z.files:
            a=z[k];require(a.dtype in (np.float32,np.float64,np.int32) and np.isfinite(a).all(),"Buffer inválido")
            result[k]=a
        return result

class Mesh:
    def __init__(self,d,meta,i,frames,bones):
        self.info=meta;self.name=meta["name"];p=f"m{i}_"
        self.base=f32(d[p+"base"]);n=len(self.base)
        self.tri=np.ascontiguousarray(d[p+"triangles"],np.int32);self.colors=f32(d[p+"colors"])
        require(0<n<=160000 and self.base.shape==(n,3) and self.colors.shape==(n,3) and
                self.tri.ndim==2 and self.tri.shape[1]==3 and 0<len(self.tri)<=280000 and self.tri.min()>=0 and self.tri.max()<n,"Geometría inválida")
        self.names=meta["shapes"];self.offset=d[p+"morph_offsets"];self.ids=d[p+"morph_ids"];self.deltas=f32(d[p+"deltas"])
        require(self.offset.shape==(len(self.names)+1,) and self.offset[0]==0 and self.offset[-1]==len(self.ids) and
                np.all(np.diff(self.offset)>=0) and self.deltas.shape==(len(self.ids),3) and
                (not len(self.ids) or self.ids.min()>=0 and self.ids.max()<n),"Deltas inválidos")
        self.values=d[p+"shape_values"];require(self.values.shape==(frames,len(self.names)),"Pesos de morph inválidos")
        vi,bi,w=d[p+"vi"],d[p+"bi"],d[p+"weights"]
        require(vi.ndim==bi.ndim==w.ndim==1 and vi.shape==bi.shape==w.shape and
                (not len(w) or vi.min()>=0 and vi.max()<n and bi.min()>=0 and bi.max()<bones and w.min()>=0),"Skin inválido")
        sums=np.bincount(vi,weights=w,minlength=n)
        require(np.all(np.isclose(sums,0,atol=1e-6)|np.isclose(sums,1,atol=1e-5)),"Skin no normalizado")
        self.static=sums<1e-6;self.groups=[]
        for b in np.unique(bi):
            idx=bi==b;self.groups.append((int(b),vi[idx],w[idx,None]))
        self.parent=meta["parent_bone"];self.cached=None;self.cache_arrays=None;self.tri_u=self.tri.astype(np.uint32)
    def vertices(self,weights,world,skin,correction):
        v=self.base.copy()
        for j,w in enumerate(weights):
            if abs(w)<1e-8:continue
            a,b=self.offset[j:j+2]
            v[self.ids[a:b]]+=self.deltas[a:b]*w
        worldv=transform(v,world)
        if not self.groups:
            if self.parent>=0:worldv=transform(worldv,correction[self.parent])
            return f32(worldv@AXES)
        pos=np.zeros_like(v);pos[self.static]=worldv[self.static]
        for bone,idx,w in self.groups:pos[idx]+=transform(worldv[idx],skin[bone])*w
        return f32(pos@AXES)

    def draw(self,weights,world,skin,correction):
        used=[b for b,_,_ in self.groups]
        signature=(weights,world,skin[used],correction[self.parent] if self.parent>=0 and not self.groups else np.empty(0))
        if self.cache_arrays is not None and all(np.array_equal(a,b) for a,b in zip(signature,self.cache_arrays)):
            return self.cached
        v=self.vertices(weights,world,skin,correction)
        self.cached=DrawMesh(v,normals(v,self.tri),self.colors,self.tri_u)
        self.cache_arrays=tuple(x.copy() for x in signature)
        return self.cached

class BufferScene:
    """Body sample matrices plus independent face curves. No Blender calls at draw."""
    def __init__(self,d,info):
        self.info=info;self.body_times=d["times"];f=len(self.body_times)
        require(f>=1 and f<=4096 and np.all(np.diff(self.body_times)>0),"Reloj corporal inválido")
        self.bones=[tuple(b) for b in info["bones"]];self.parents=d["bone_parent"];self.bone_arm=d["bone_arm"]
        b=len(self.bones);a=len(info["arms"]);m=len(info["meshes"])
        require(d["rest"].shape==(b,4,4) and d["pose"].shape==(f,b,4,4) and d["arm_world"].shape==(f,a,4,4) and
                d["object_world"].shape==(f,m,4,4) and self.parents.shape==self.bone_arm.shape==(b,),"Matrices incompatibles")
        require(all(-1<=int(p)<i for i,p in enumerate(self.parents)) and
                (not b or self.bone_arm.min()>=0 and self.bone_arm.max()<a),"Jerarquía inválida")
        self.rest_inv=np.linalg.inv(d["rest"]);self.pose=d["pose"];self.arm_world=d["arm_world"];self.world=d["object_world"]
        self.meshes=[Mesh(d,x,i,f,b) for i,x in enumerate(info["meshes"])]
        require(sum(len(m.base) for m in self.meshes)<=160000,"Vista demasiado grande")
        self.rig_mesh=True;self.track=None;self.targets={};self.bone_curves={};self.original=False;self.last=None;self.last_geometry=None
        self.times=self.body_times;self.warnings=list(info["warnings"])
        self.mode="Malla real · morphs y skin lineal"
    def configure(self,track=None,rig=None,mapping=None,original=False,prepared=None):
        self.track=track;self.times=track.times_ns.astype(np.float64)/1e9 if track is not None else self.body_times
        self.original=original;self.targets={};self.bone_curves={}
        if track is not None and rig and mapping and mapping.get("confirmed"):
            for row in (evaluate_targets(track,rig,mapping,as_arrays=True) if prepared is None else prepared):
                e=row["entry"];v=np.asarray(row["values"],np.float32)
                if e["kind"]=="shape":self.targets[(e["mesh"],e["shape"])]=(v,e["offset"])
                else:self.bone_curves.setdefault((e["armature"],e["bone"]),[]).append((e["axis"],v,e["offset"]))
        self.last=None;self.last_geometry=None
    def set_original(self,state):
        self.original=bool(state);self.last=None
    def _sample(self,i):
        t=float(self.times[np.clip(i,0,len(self.times)-1)])
        j=nearest(self.body_times,t);f=min(i,len(self.times)-1)
        base=self.arm_world[j,self.bone_arm]@self.pose[j]
        corrected=base.copy()
        # Propagate explicitly mapped local rotations to child bones.
        for k,parent in enumerate(self.parents) if self.bone_curves and not self.original else ():
            if parent>=0:corrected[k]=corrected[parent]@np.linalg.inv(base[parent])@base[k]
            for axis,curve,offset in (() if self.original else self.bone_curves.get(self.bones[k],())):
                corrected[k]=corrected[k]@rotation(axis,float(curve[f]) if f<len(curve) else offset)
        if len(base):
            skin=corrected@self.rest_inv@np.linalg.inv(self.arm_world[j,self.bone_arm])
            correction=corrected@np.linalg.inv(base)
        else:skin=correction=np.empty((0,4,4),np.float32)
        return j,f,skin,correction
    def geometry(self,i):
        key=(int(i),self.original)
        if key==self.last:return self.last_geometry
        j,f,skin,correction=self._sample(i);result=[]
        for k,m in enumerate(self.meshes):
            w=m.values[j].copy()
            if not self.original:
                for s,name in enumerate(m.names):
                    cv=self.targets.get((m.name,name))
                    if cv is not None:w[s]=cv[0][f] if f<len(cv[0]) else cv[1]
            result.append((m.name,m.draw(w,self.world[j,k],skin,correction)))
        self.last=key;self.last_geometry=result;return result
    def joint_positions(self,i):return np.empty((0,3),np.float32)
    def prop_markers(self,i):return {}
    def anchors(self,i):return []
    def bounds(self,i,region="body"):
        geo=self.geometry(i);lo=np.min([m.vertices.min(0) for _,m in geo],axis=0);hi=np.max([m.vertices.max(0) for _,m in geo],axis=0)
        if region=="face":
            # Prefer real morph-affected region, otherwise named head bone, otherwise top part.
            changed=[]
            for mesh,(_,draw) in zip(self.meshes,geo):
                ids=mesh.ids
                if len(ids):changed.append(draw.vertices[np.unique(ids)])
            if changed:
                low=np.min([v.min(0) for v in changed],0);high=np.max([v.max(0) for v in changed],0)
                if np.max(high-low)>1e-5:return low-.03,high+.03
            j=nearest(self.body_times,float(self.times[i]))
            heads=[k for k,(_,b) in enumerate(self.bones) if "head" in b.lower()]
            if heads:
                k=heads[0];c=(self.arm_world[j,self.bone_arm[k]]@self.pose[j,k])[:3,3]@AXES
                size=max(.10,float((hi-lo).max())*.13);return c-size,c+size
            span=hi-lo;lo=lo+span*np.array([.20,.73,.20]);hi=hi-span*np.array([.20,0,.20])
        return lo,hi

class PreviewCache:
    def __init__(self):self.key=None;self.scene=None;self.extractions=0
    def load(self,project,state,clip,job,blender=""):
        ref=state["assets"]["target"]
        key=(str(project.root),ref["sha256"],clip)
        if key==self.key:return self.scene
        source=project.asset(ref);exe,version=blender_runner.require(blender)
        job.update("preview",0,1)
        with tempfile.TemporaryDirectory(prefix="facial_preview_") as d:
            out=Path(d)/"mesh.npz"
            reply=blender_runner.run("facial_preview.py",{"source":str(source),"clip":clip,"output":str(out)},exe,
                          project.root/"logs"/"facial_preview.log",job.cancelled,timeout_s=240)
            job.check();scene=BufferScene(read_buffers(out),reply["preview"])
        self.key=key;self.scene=scene;self.extractions+=1;job.update("preview",1,1)
        return scene
    def clear(self):self.key=self.scene=None
