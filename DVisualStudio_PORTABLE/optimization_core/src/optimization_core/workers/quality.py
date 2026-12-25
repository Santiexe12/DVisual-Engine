# SPDX-License-Identifier: GPL-3.0-or-later
"""Distancias muestreadas, atributos por triángulo y corrección conservadora."""
from __future__ import annotations
import numpy as np, bpy, math
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from . import scene as S
import optimize as cc_opt

def surfaces(obj,*,evaluated=False,attributes=True):
    if evaluated:
        dg=bpy.context.evaluated_depsgraph_get();ev=obj.evaluated_get(dg);me=ev.to_mesh(preserve_all_data_layers=True,depsgraph=dg);matrix=ev.matrix_world
    else:me=obj.data;matrix=obj.matrix_world
    try:
        co,tri=S.mesh_arrays(me,matrix)
        out=dict(co=co,tri=tri)
        if attributes:
            loops=np.empty(len(tri)*3,np.int32);me.loop_triangles.foreach_get("loops",loops);loops=loops.reshape(-1,3)
            inds=np.empty(len(tri),np.int32);me.loop_triangles.foreach_get("material_index",inds)
            # material names identify boundaries (not slots after remapping)
            out["materials"]=np.array([obj.material_slots[i].material.name if i<len(obj.material_slots) and obj.material_slots[i].material else "" for i in inds],dtype=object)
            uv=[]
            for layer in me.uv_layers:
                arr=np.empty(len(me.loops)*2,np.float32);layer.data.foreach_get("uv",arr);uv.append(arr.reshape(-1,2)[loops])
            out["uv"]=uv
            norms=np.empty(len(me.loops)*3,np.float32);me.corner_normals.foreach_get("vector",norms)
            normal=norms.reshape(-1,3)[loops]@np.linalg.pinv(np.asarray(matrix)[:3,:3])
            normal/=np.maximum(np.linalg.norm(normal,axis=-1,keepdims=True),1e-12);out["normal"]=normal
            color=[]
            for c in me.color_attributes:
                data=np.empty(len(c.data)*4,np.float32);c.data.foreach_get("color",data);data=data.reshape(-1,4)
                if c.domain=="POINT":color.append(data[tri])
                elif c.domain=="CORNER":color.append(data[loops])
            out["color"]=color
        return out
    finally:
        if evaluated:ev.to_mesh_clear()
def _stats(v):
    if not len(v):return dict(p50=0.,p95=0.,p99=0.,max=0.)
    return {**{f"p{p}":float(np.percentile(v,p)) for p in (50,95,99)},"max":float(np.max(v))}
def _samples(surface,inds,count,seed):
    co=surface["co"];tri=surface["tri"][inds];a,b,c=(co[tri[:,i]] for i in range(3))
    area=np.linalg.norm(np.cross(b-a,c-a),axis=1);valid=area>1e-18
    if not valid.any():return np.empty((0,3)),np.empty(0,int),np.empty((0,3))
    rng=np.random.default_rng(seed);choice=rng.choice(len(tri),size=count,p=area/area.sum())
    u,v=rng.random(count),rng.random(count);mask=u+v>1;u[mask]=1-u[mask];v[mask]=1-v[mask]
    weights=np.stack([1-u-v,u,v],axis=1)
    xyz=np.einsum("ni,nij->nj",weights,co[tri[choice]])
    return xyz,inds[choice],weights
def bary(p,tri):
    a,b,c=np.asarray(tri);u=b-a;v=c-a;o=np.asarray(p)-a
    uu=np.dot(u,u);vv=np.dot(v,v);uv=np.dot(u,v);det=uu*vv-uv*uv
    if abs(det)<1e-25:return np.array([1.,0.,0.])
    r=(vv*np.dot(o,u)-uv*np.dot(o,v))/det;s=(uu*np.dot(o,v)-uv*np.dot(o,u))/det
    return np.array([1-r-s,r,s])
def _direct(a,b,count,seed,attrs,group=True):
    dist=[];normal=[];uv=[];color=[];zones={}
    if not len(a["tri"]) or not len(b["tri"]):return None
    ma=a.get("materials");mb=b.get("materials")
    keys=sorted(set(ma)) if attrs and group and ma is not None else [None]
    for k in keys:
        ai=np.flatnonzero(ma==k) if k is not None else np.arange(len(a["tri"]))
        bi=np.flatnonzero(mb==k) if k is not None else np.arange(len(b["tri"]))
        if not len(bi):return None
        # Area-based deterministic sampling with minimum samples per material zone.
        n=max(40,round(count*len(ai)/len(a["tri"])))
        points,tri_indices,weights=_samples(a,ai,n,seed)
        if not len(points):continue
        tree=BVHTree.FromPolygons(b["co"].tolist(),b["tri"][bi].tolist(),all_triangles=True)
        zonal=[]
        for p,idx,w in zip(points,tri_indices,weights):
            hit,_,t,d=tree.find_nearest(Vector(p))
            if hit is None:return None
            target=bi[t];value=float(d);dist.append(value);zonal.append(value)
            if not attrs:continue
            q=bary(hit,b["co"][b["tri"][target]])
            an=w@a["normal"][idx];bn=q@b["normal"][target]
            dot=np.dot(an,bn)/max(np.linalg.norm(an)*np.linalg.norm(bn),1e-12)
            normal.append(math.degrees(math.acos(float(np.clip(dot,-1,1)))))
            for x,y in zip(a["uv"],b["uv"]):uv.append(float(np.linalg.norm(w@x[idx]-q@y[target])))
            for x,y in zip(a["color"],b["color"]):color.append(float(np.linalg.norm(w@x[idx]-q@y[target])))
        zones[str(k)]=_stats(zonal)
    return dist,normal,uv,color,zones

def compare(a,b,settings,*,attrs=True,group=True):
    diag=max(float(np.linalg.norm(np.ptp(a["co"],axis=0))) if len(a["co"]) else 0.,1e-12)
    if not len(a["tri"]) or not len(b["tri"]):return dict(valid=False,reason="superficie vacía")
    if attrs and (len(a["uv"])!=len(b["uv"]) or len(a["color"])!=len(b["color"])):return dict(valid=False,reason="UV/color no coincide")
    count=settings["samples"];seed=settings["seed"]
    x=_direct(a,b,count,seed,attrs,group);y=_direct(b,a,count,seed+1,attrs,group)
    if not x or not y:return dict(valid=False,reason="zona/material sin correspondencia")
    d=np.array(x[0]+y[0]);q=_stats(d);relative={k:v/diag for k,v in q.items()}
    bound=float(np.max(np.abs(np.array([a["co"].min(0),a["co"].max(0)])-np.array([b["co"].min(0),b["co"].max(0)]))))/diag
    normal=_stats(x[1]+y[1]);uv=_stats(x[2]+y[2]);color=_stats(x[3]+y[3])
    zones={k:{**v,"p95_relative":v["p95"]/diag,"max_relative":v["max"]/diag} for k,v in x[4].items()}
    zone_ok=all(v["p95_relative"]<=settings["p95_relative"] and v["max_relative"]<=settings["max_relative"] for v in zones.values())
    valid=(relative["p95"]<=settings["p95_relative"] and relative["p99"]<=settings["p99_relative"] and relative["max"]<=settings["max_relative"] and
        bound<=settings["bounds_relative"] and zone_ok and (not attrs or normal["p95"]<=settings["normal_degrees"] and uv["p95"]<=settings["uv_tolerance"] and color["p95"]<=.10))
    return dict(valid=bool(valid),p50_world=q["p50"],p95_world=q["p95"],p99_world=q["p99"],max_world=q["max"],
       p50_relative=relative["p50"],p95_relative=relative["p95"],p99_relative=relative["p99"],max_relative=relative["max"],
       bounds_relative=bound,normal_degrees=normal,uv_error=uv,color_error=color,zones=zones,
       sampled=len(d),diagonal_world=diag,note="Distancia bidireccional muestreada; no Hausdorff exacta")
def edge_points(obj):
    me=obj.data;co,_=S.mesh_arrays(me,obj.matrix_world)
    uses={};uvdata=[l.data for l in me.uv_layers]
    for p in me.polygons:
        idx=list(p.loop_indices)
        for i,li in enumerate(idx):
            lj=idx[(i+1)%len(idx)];a=me.loops[li].vertex_index;b=me.loops[lj].vertex_index
            if a>b:a,b=b,a;li,lj=lj,li
            uses.setdefault((a,b),[]).append((p.material_index,[(tuple(l[li].uv),tuple(l[lj].uv)) for l in uvdata]))
    protected=set();edge_keys=[]
    for e in me.edges:
        key=tuple(sorted(e.vertices));u=uses.get(key,[])
        seam=len(u)==2 and (u[0][0]!=u[1][0] or any(np.max(np.abs(np.array(x)-np.array(y)))>1e-5 for x,y in zip(u[0][1],u[1][1])))
        if len(u)!=2 or seam or e.use_seam or e.use_edge_sharp:
            protected.update(key);edge_keys.append(key)
    if not edge_keys:return protected,np.empty((0,3))
    # Sample original boundary/seam densely enough to catch destroyed contours, bounded.
    keys=np.array(edge_keys);a,b=co[keys[:,0]],co[keys[:,1]]
    n=min(16000,max(1000,len(keys)*4));length=np.linalg.norm(b-a,axis=1)
    if length.sum()==0:return protected,a
    rng=np.random.default_rng(17);idx=rng.choice(len(keys),n,p=length/length.sum());t=rng.random(n)[:,None]
    return protected,np.concatenate([a[idx]+(b[idx]-a[idx])*t,co[list(protected)[:16000]]])
def edge_check(a,b,diag,settings):
    if not len(a):return dict(valid=True,p95_relative=0.,max_relative=0.)
    if not len(b):return dict(valid=False,reason="contorno desaparecido")
    def dist(x,y):
        tree=KDTree(len(y))
        for i,p in enumerate(y):tree.insert(Vector(p),i)
        tree.balance();return [tree.find(Vector(p))[2] for p in x]
    d=np.array(dist(a,b)+dist(b,a))/max(diag,1e-12);q=_stats(d)
    # Discrete sample density introduces noise; use same thresholds with modest allowance.
    return dict(valid=q["p95"]<=max(settings["p95_relative"]*2,.008) and q["max"]<=max(settings["max_relative"],.035),
                p95_relative=q["p95"],max_relative=q["max"])
def protected_groups(obj,settings,edge_ids):
    rig=S.skin_rig(obj);protected=set(edge_ids) if settings["protect_edges"] else set()
    if rig and settings["protect_face_hands"]:
        import re
        pattern=re.compile(r"head|face|jaw|eye|mouth|lip|hand|finger|thumb|index|middle|ring|pinky|wrist|elbow|knee",re.I)
        groups={g.index for g in obj.vertex_groups if pattern.search(g.name)}
        for v in obj.data.vertices:
            if any(g.group in groups and g.weight>.15 for g in v.groups):protected.add(v.index)
    return protected
def limit_weights(obj,limit,max_loss):
    rig=S.skin_rig(obj)
    if not rig:return dict(affected_vertices=0,max_discarded=0.,discarded_weight=0.,valid=True)
    deform={b.name for b in rig.data.bones if b.use_deform}
    groups={g.index:g for g in obj.vertex_groups if g.name in deform}
    affected=0;total_loss=0.;maximum=0.
    for v in obj.data.vertices:
        ws=sorted([(e.group,float(e.weight)) for e in v.groups if e.group in groups and e.weight>0],key=lambda x:(-x[1],x[0]))
        if not ws:return dict(valid=False,reason="vértice sin peso")
        total=sum(w for _,w in ws);keep=ws[:limit] if limit else ws;lost=sum(w for _,w in ws[len(keep):])/total
        total_loss+=lost;maximum=max(maximum,lost)
        if lost>max_loss:return dict(valid=False,reason="peso descartado supera tolerancia",max_discarded=maximum)
        if lost>0 or abs(total-1)>1e-6:
            affected+=1
            for g,_ in ws[len(keep):]:groups[g].remove([v.index])
            denom=sum(w for _,w in keep)
            for g,w in keep:groups[g].add([v.index],w/denom,"REPLACE")
    return dict(valid=True,affected_vertices=affected,discarded_weight=total_loss,max_discarded=maximum)
def select(obj):
    bpy.ops.object.select_all(action="DESELECT");obj.hide_set(False);obj.select_set(True);bpy.context.view_layer.objects.active=obj
def reduce(obj,target,settings,protected):
    before=S.mesh_counts(obj.data)[1]
    if target>=before:return
    select(obj)
    mod=obj.modifiers.new("_dvisual_collapse","DECIMATE");mod.decimate_type="COLLAPSE";mod.ratio=max(.0001,target/before);mod.use_collapse_triangulate=True
    if protected:
        # Blender collapse consumes local edges; no global nearest projection across disconnected parts.
        name="_dvisual_keep";group=obj.vertex_groups.new(name=name);name=group.name
        interior=[v.index for v in obj.data.vertices if v.index not in protected]
        if interior:group.add(interior,1.,"REPLACE")
        mod.vertex_group=name;mod.vertex_group_factor=1.;mod.invert_vertex_group=False
    else:name=None
    bpy.ops.object.modifier_move_to_index(modifier=mod.name,index=0)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    if name and obj.vertex_groups.get(name):obj.vertex_groups.remove(obj.vertex_groups[name])

def clean(obj,enabled):
    if not enabled:return 0
    # Conservative degenerate-face removal only: no vertex welding across seams.
    import bmesh
    me=obj.data;bm=bmesh.new();bm.from_mesh(me)
    box=np.asarray([tuple(v.co) for v in bm.verts]);diag=float(np.linalg.norm(np.ptp(box,axis=0))) if len(box) else 0
    doomed=[f for f in bm.faces if f.calc_area()<=max(diag**2*1e-12,1e-18)]
    if doomed:bmesh.ops.delete(bm,geom=doomed,context="FACES_ONLY");bm.to_mesh(me);me.update()
    n=len(doomed);bm.free();return n
