"""Árbol temporal inmutable. Muestreo final único; recortes y velocidad no degradan la fuente."""
from __future__ import annotations

import copy
import numpy as np

from ..export.clips import Sampler
from ..reconstruction.orientation import slerp
from ..reconstruction.skeleton import INTERPOLATED
from .data import fail, MAX_FRAMES
from .correction import magnitude


def duration(node,takes,depth=0):
    if depth>24: fail("Árbol de timeline demasiado profundo")
    kind=node["kind"]
    if kind=="source":
        return takes[node["take"]]["duration_s"]
    if kind=="join":
        a=duration(node["a"],takes,depth+1); b=duration(node["b"],takes,depth+1)
        fade=magnitude(node,"fade_s",0,0,min(a,b)/2)
        return a+b-fade
    d=duration(node["child"],takes,depth+1)
    if kind=="trim":
        a,b=float(node["start_s"]),float(node["end_s"])
        if not 0<=a<b<=d+1e-8: fail("Recorte fuera de rango")
        return b-a
    if kind=="speed": return d/magnitude(node,"factor",1,.05,20)
    if kind=="reverse": return d
    if kind=="repeat":
        count=node["count"]
        if type(count)!=int or not 1<=count<=100: fail("Repeticiones fuera de rango")
        return count*d
    fail("Operación temporal desconocida")


def source_ids(node):
    if node["kind"]=="source": return {node["take"]}
    if node["kind"]=="join": return source_ids(node["a"])|source_ids(node["b"])
    return source_ids(node["child"])


def sample_node(node,at,takes,arrays):
    kind=node["kind"]
    d=duration(node,takes)
    at=np.clip(at,0,d)
    if kind=="source":
        data=arrays[node["take"]]; t=data["times_s"]
        s=Sampler(t,data["local_quat_xyzw"],data["root_position_m"],data["joint_state"])
        q,r,state=s(at)
        a,b,w=s.weights(at)
        state=state.copy()
        interpolated=(w>1e-6)&(w<1-1e-6)
        state[interpolated] |= INTERPOLATED
        return q,r,state
    if kind=="join":
        a,b=node["a"],node["b"]
        da=duration(a,takes); start=da-node.get("fade_s",0)
        aq,ar,ast=sample_node(a,np.minimum(at,da),takes,arrays)
        bq,br,bst=sample_node(b,np.maximum(at-start,0),takes,arrays)
        # raíz del segundo se alinea al inicio de transición (sin rotar la orientación corporal)
        _,end,_=sample_node(a,np.array([start]),takes,arrays)
        _,begin,_=sample_node(b,np.array([0.]),takes,arrays)
        br=br+end[0]-begin[0]
        fade=node.get("fade_s",0)
        w=np.clip((at-start)/fade,0,1) if fade else (at>=start).astype(float)
        w=w*w*(3-2*w)
        q=slerp(aq,bq,np.broadcast_to(w[:,None],aq.shape[:2]))
        r=ar*(1-w[:,None])+br*w[:,None]
        st=np.where(w[:,None]>.5,bst,ast)
        st[(w>0)&(w<1)] |= INTERPOLATED
        return q,r,st
    child=node["child"]; cd=duration(child,takes)
    if kind=="trim": return sample_node(child,at+node["start_s"],takes,arrays)
    if kind=="reverse": return sample_node(child,cd-at,takes,arrays)
    if kind=="speed": return sample_node(child,at*node["factor"],takes,arrays)
    if kind=="repeat":
        index=np.minimum(np.floor(at/cd),node["count"]-1)
        q,r,s=sample_node(child,at-index*cd,takes,arrays)
        _,ends,_=sample_node(child,np.array([0.,cd]),takes,arrays)
        r+=index[:,None]*(ends[1]-ends[0])
        return q,r,s
    fail("Timeline desconocido")


def cuts(node,takes,arrays):
    k=node["kind"]; d=duration(node,takes)
    if k=="source":
        t=arrays[node["take"]]["times_s"]
        gaps=np.diff(t)
        return t[1:][gaps>max(.25,3.5*np.median(gaps))].tolist()+takes[node["take"]].get("cuts_s",[])
    if k=="join":
        start=duration(node["a"],takes)-node.get("fade_s",0)
        return cuts(node["a"],takes,arrays)+[start+x for x in cuts(node["b"],takes,arrays)]+[start]
    c=cuts(node["child"],takes,arrays)
    if k=="trim": return [x-node["start_s"] for x in c if node["start_s"]<x<node["end_s"]]
    if k=="reverse": return sorted(d-x for x in c)
    if k=="speed": return [x/node["factor"] for x in c]
    if k=="repeat":
        cd=duration(node["child"],takes)
        return [x+i*cd for i in range(node["count"]) for x in c]+[i*cd for i in range(1,node["count"])]
    return []


def remap_annotations(clip, start,end, factor=1., reverse=False, shift=0.):
    """Recorta y transforma ventanas, marcadores y tracks de objetos.
    Los keyframes/prop en bordes se interpolan antes de recortar."""
    from .correction import prop_track
    from ..reconstruction.orientation import to_quat
    new=copy.deepcopy(clip)
    def time(x):
        return shift+((end-x) if reverse else (x-start))*factor
    def window(o):
        a=max(start,o.get("start_s",start)); b=min(end,o.get("end_s",end))
        if b<a or (b==a and o.get("kind")!="keyframes"): return None
        x=copy.deepcopy(o)
        x["start_s"],x["end_s"]=sorted([time(a),time(b)])
        if "blend_s" in x: x["blend_s"]*=factor
        return x
    ops=[]
    for o in clip["operations"]:
        x=window(o)
        if x is None: continue
        if x["kind"]=="guitar":
            events=[]
            for ev in o["events"]:
                if ev["type"]=="chord_hold":
                    v=window(ev)
                    if v and v["end_s"]>v["start_s"]: events.append(v)
                elif ev["type"]=="strum":
                    lo=max(start,ev["time_s"]); hi=min(end,ev["time_s"]+ev.get("duration_s",.12))
                    if hi>lo:
                        v=copy.deepcopy(ev); v["time_s"]=min(time(lo),time(hi)); v["duration_s"]=(hi-lo)*factor
                        if reverse:
                            v["direction"]="up" if v["direction"]=="down" else "down"; v["strings"]=v["strings"][::-1]
                        events.append(v)
                elif start<=ev.get("time_s",-1)<=end:
                    v=copy.deepcopy(ev); v["time_s"]=time(ev["time_s"]); events.append(v)
            x["events"]=events
            if not events: continue
        if x["kind"]=="keyframes":
            keys=o["keys"]; kt=np.array([v["time_s"] for v in keys])
            a=max(start,o.get("start_s",start)); b=min(end,o.get("end_s",end))
            ts=sorted(set([a,b]+[v for v in kt if a<v<b]))
            key="position_m" if o.get("channel")=="root" else "quat_xyzw"
            vals=np.array([v[key] for v in keys])
            if key=="position_m":
                data=np.stack([np.interp(ts,kt,vals[:,i]) for i in range(3)],axis=-1)
            elif len(kt)==1: data=np.repeat(vals,len(ts),axis=0)
            else:
                u=np.clip(np.searchsorted(kt,ts),1,len(kt)-1)
                data=slerp(vals[u-1],vals[u],np.clip((np.array(ts)-kt[u-1])/(kt[u]-kt[u-1]),0,1))
            x["keys"]=sorted([{"time_s":time(t),key:v.tolist()} for t,v in zip(ts,data)],key=lambda v:v["time_s"])
        ops.append(x)
    new["operations"]=ops
    new["markers"]=sorted([{**m,"time_s":time(m["time_s"])} for m in clip["markers"] if start<=m["time_s"]<=end],key=lambda m:m["time_s"])
    for key,p in new["props"].items():
        ts=sorted(set([start,end]+[k["time_s"] for k in p["keys"] if start<k["time_s"]<end]))
        poses=prop_track(p,np.asarray(ts))
        p["keys"]=sorted([{"time_s":time(t),"position_m":m[:3,3].tolist(),"quat_xyzw":to_quat(m[:3,:3]).tolist()}
                          for t,m in zip(ts,poses)],key=lambda v:v["time_s"])
    return new
