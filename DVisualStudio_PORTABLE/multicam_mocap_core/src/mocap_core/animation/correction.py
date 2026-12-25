"""Correcciones finales sobre proporciones destino; todas las distancias se expresan en metros."""
from __future__ import annotations

import numpy as np

from ..reconstruction import filters
from ..reconstruction.orientation import axis_angle, continuous, slerp, to_matrix, to_quat
from ..reconstruction.skeleton import (INDEX, PARENTS, NAMES, OBSERVED, DEFAULT, HELD, CONTACT, INTERPOLATED,
                                       forward_kinematics)
from ..instrument.contact import ramp
from ..instrument.geometry import Instrument
from ..instrument.engine import solve_contacts
from ..instrument.fingering import reference
from ..instrument import annotations
from ..config import DEFAULTS
from .data import fail, finite, quat


def checkpoint(cancelled):
    if cancelled():
        fail("Operación cancelada", "CANCELLED")


def interval(op, t):
    a,b = float(op.get("start_s",0)),float(op.get("end_s",t[-1]))
    if not np.isfinite([a,b]).all() or not 0 <= a <= b <= t[-1]+(max(1e-6,1.51*np.median(np.diff(t))) if len(t)>2 else 1e-6):
        fail("Intervalo de edición fuera del clip")
    return a,b


def magnitude(op, key, default, lo, hi):
    v=float(op.get(key,default))
    if not np.isfinite(v) or not lo<=v<=hi:
        fail(f"{key} fuera de rango ({lo}, {hi})")
    return v


def smooth(q, state, t, op, cuts, manual, cancelled):
    a,b=interval(op,t)
    gain=magnitude(op,"strength",.5,0,1)
    fast=magnitude(op,"preserve_rad_s",6,.1,100)
    joints=[INDEX[j] for j in op.get("joints",NAMES)]
    for segment in filters.segments(np.rint(t*1e9).astype(np.int64),cuts):
        for f in range(max(1,segment.start+1),min(segment.stop-1,len(t)-1)):
            if f%64==0: checkpoint(cancelled)
        inds=np.arange(segment.start+1,segment.stop-1)
        inds=inds[(t[inds]>=a)&(t[inds]<=b)]
        if not len(inds): continue
        j=np.asarray(joints,int)
        if not len(j): continue
        prev,cur,nex=[q[np.ix_(inds+d,j)] for d in (-1,0,1)]
        w=(t[inds]-t[inds-1])/(t[inds+1]-t[inds-1])
        average=slerp(prev,nex,np.broadcast_to(w[:,None],cur.shape[:2]))
        speed=2*np.arccos(np.clip(abs((prev*nex).sum(-1)),0,1))/(t[inds+1]-t[inds-1])[:,None]
        bad=((state[np.ix_(inds-1,j)]|state[np.ix_(inds,j)]|state[np.ix_(inds+1,j)]) & (DEFAULT|HELD))!=0
        alpha=gain*np.clip(1-speed/fast,0,1)*~bad
        q[np.ix_(inds,j)]=slerp(cur,average,alpha)
        manual[np.ix_(inds,j)] |= alpha>0
    return continuous(q)


def keyframes(q,root,t,op,manual):
    a,b=interval(op,t)
    mask=(t>=a-1e-8)&(t<=b+1e-8)
    times=finite([k["time_s"] for k in op["keys"]])
    if not len(times) or np.any(np.diff(times)<=0) or times[0]<a-1e-8 or times[-1]>b+1e-8:
        fail("Keyframes no crecientes o fuera de intervalo")
    at=t[mask]
    if op.get("channel")=="root":
        vals=finite([k["position_m"] for k in op["keys"]],(len(times),3))
        axes=op.get("axes",[True,True,True])
        if len(axes)!=3 or not all(isinstance(v,bool) for v in axes): fail("Máscara root inválida")
        for k,enabled in enumerate(axes):
            if enabled: root[mask,k]=np.interp(at,times,vals[:,k])
        manual[mask,0]=True
    else:
        j=INDEX[op["joint"]]
        vals=continuous(quat([k["quat_xyzw"] for k in op["keys"]],(len(times),4)))
        if len(times)==1:
            q[mask,j]=vals[0]
        else:
            i=np.clip(np.searchsorted(times,at),1,len(times)-1)
            w=np.clip((at-times[i-1])/(times[i]-times[i-1]),0,1)
            q[mask,j]=slerp(vals[i-1],vals[i],w)
        manual[mask,j]=True


def _unit(v, fallback):
    n=np.linalg.norm(v)
    return v/n if n>1e-9 else np.asarray(fallback,float)


def swing(u,v):
    u,v=_unit(u,[1,0,0]),_unit(v,[1,0,0])
    c=np.clip(u@v,-1,1)
    axis=np.cross(u,v)
    n=np.linalg.norm(axis)
    if n<1e-8:
        if c>0: return np.eye(3)
        axis=np.cross(u,np.eye(3)[np.argmin(abs(u))])
        return axis_angle(_unit(axis,[0,1,0]),np.pi)
    return axis_angle(axis/n,np.arctan2(n,c))


def _fk(local,root,offsets):
    g,p=forward_kinematics(local[None],root[None],offsets)
    return g[0],p[0]


def reach(local,root,offsets,chain,goal,orientation=None,weight=1.,pole=None):
    """Dos segmentos analíticos, límites geométricos y giro conservado. No cambia offsets."""
    a,b,c=chain
    g,p=_fk(local,root,offsets)
    old=local.copy()
    upper,lower=np.linalg.norm(offsets[b]),np.linalg.norm(offsets[c])
    if min(upper,lower)<1e-5: return float(np.linalg.norm(goal-p[c]))
    delta=goal-p[a]
    u=_unit(delta,_unit(p[c]-p[a],[0,-1,0]))
    distance=np.clip(np.linalg.norm(delta),abs(upper-lower)+1e-5,upper+lower-1e-5)
    bend=(p[b]-p[a]) if pole is None else np.asarray(pole)-p[a]
    bend-=u*(bend@u)
    if np.linalg.norm(bend)<1e-5:
        bend=np.array([0.,0.,1.]); bend-=u*(bend@u)
    if np.linalg.norm(bend)<1e-5:
        bend=np.eye(3)[np.argmin(abs(u))]; bend-=u*(bend@u)
    bend=_unit(bend,[0,0,1])
    along=(upper**2+distance**2-lower**2)/(2*distance)
    mid=p[a]+u*along+bend*np.sqrt(max(0,upper**2-along**2))
    end=p[a]+u*distance
    ga=swing(p[b]-p[a],mid-p[a]) @ g[a]
    gb=swing(g[b]@offsets[c],end-mid) @ g[b]
    par=g[PARENTS[a]] if PARENTS[a]>=0 else np.eye(3)
    local[a]=par.T@ga
    local[b]=ga.T@gb
    local[c]=gb.T@(g[c] if orientation is None else orientation)
    for j in chain:
        local[j]=to_matrix(slerp(to_quat(old[j]),to_quat(local[j]),weight))
    return float(np.linalg.norm(goal-_fk(local,root,offsets)[1][c]))


def limb(j):
    side,part=j.split("_",1)
    chain=("upleg","leg","foot") if part=="foot" else ("arm","forearm","hand") if part=="hand" else None
    if side not in ("left","right") or chain is None:
        fail("Efector admitido: left/right_foot o left/right_hand")
    return [INDEX[f"{side}_{p}"] for p in chain]


def available(chain,present):
    return all(present[j] for j in chain)


def feet(local,root,offsets,state,t,op,manual,present,cuts,cancelled,excluded=()):
    _,pos=forward_kinematics(local,root,offsets)
    feet_idx=[INDEX[s+"_foot"] for s in ("left","right")]
    # El umbral se mide en el tobillo. Si se da plano del suelo, indicar clearance del tobillo.
    ground=float(op.get("ground_y_m",np.percentile(pos[:,feet_idx,1],5)))
    clearance=magnitude(op,"ankle_clearance_m",0.,0,.3)
    height=magnitude(op,"height_m",.055,.005,.3)
    velocity=magnitude(op,"speed_m_s",.20,.01,2)
    minimum=magnitude(op,"min_contact_s",.14,.03,2)
    blend=magnitude(op,"blend_s",.08,0,.5)
    pelvis=magnitude(op,"pelvis_max_m",.035,0,.15)
    a,b=interval(op,t)
    records=[]
    for fidx in feet_idx:
        chain=limb(NAMES[fidx])
        if not available(chain,present):
            records.append({"effector":NAMES[fidx],"warning":"cadena ausente"}); continue
        points=pos[:,fidx]
        speed=np.linalg.norm(np.gradient(points,t,axis=0),axis=1)
        good=((state[:,chain] & (DEFAULT|HELD))==0).all(axis=1) & ((state[:,chain]&OBSERVED)!=0).any(axis=1)
        runs=[]
        for segment in filters.segments(np.rint(t*1e9).astype(np.int64),cuts):
            start=None
            for f in range(segment.start,segment.stop):
                lim=1.35 if start is not None else 1.
                # evita el apoyo automático de un actor sentado: pelvis demasiado baja para su pierna.
                leglen=sum(np.linalg.norm(offsets[j]) for j in chain[1:])
                stance=root[f,1]-ground-clearance >= leglen*.60
                reserved=any(c["effector"]==NAMES[fidx] and c["start_s"]-c.get("blend_s",0)<=t[f]<=c["end_s"]+c.get("blend_s",0) for c in excluded)
                hit=(a<=t[f]<=b and good[f] and stance and not reserved and
                     abs(points[f,1]-ground-clearance)<=height*lim and speed[f]<=velocity*lim)
                if hit and start is None: start=f
                elif not hit and start is not None:
                    if t[f-1]-t[start]>=minimum: runs.append((start,f))
                    start=None
            if start is not None and t[segment.stop-1]-t[start]>=minimum: runs.append((start,segment.stop))
        for start,end in runs:
            checkpoint(cancelled)
            anchor=np.median(points[start:end],axis=0); anchor[1]=ground+clearance
            before=float(np.max(np.linalg.norm(points[start:end]-anchor,axis=1)))
            errors=[]
            for f in range(start,end):
                checkpoint(cancelled)
                w=1. if blend==0 else min(1.,(t[f]-t[start])/blend,(t[end-1]-t[f])/blend)
                w=w*w*(3-2*w)
                g,p=_fk(local[f],root[f],offsets)
                # pelvis solo si la meta excede alcance; desplazamiento vertical pequeño y ponderado
                distance=np.linalg.norm(anchor-p[chain[0]])
                maxreach=sum(np.linalg.norm(offsets[j]) for j in chain[1:])-.0001
                excess=max(0.,distance-maxreach)
                if excess and pelvis and not (state[f,0]&CONTACT):
                    root[f,1]-=min(pelvis,excess)*w
                    state[f,0]|=CONTACT
                    manual[f,0]=True
                err=reach(local[f],root[f],offsets,chain,anchor,weight=w)
                if w>.95: errors.append(err)
                if w>0:
                    state[f,chain]|=CONTACT; manual[f,chain]=True
            records.append({"effector":NAMES[fidx],"start_s":float(t[start]),"end_s":float(t[end-1]),
                            "anchor_m":anchor.tolist(),"before_max_m":before,"residual_max_m":max(errors) if errors else None,
                            "satisfied":bool(errors and max(errors)<=.02)})
    return records


def prop_track(prop,t):
    keys=prop["keys"]
    tm=finite([k["time_s"] for k in keys])
    if not len(tm) or np.any(np.diff(tm)<=0): fail("Claves de objeto no crecientes")
    p=finite([k["position_m"] for k in keys],(len(tm),3))
    q=continuous(quat([k["quat_xyzw"] for k in keys],(len(tm),4)))
    pos=np.stack([np.interp(t,tm,p[:,j]) for j in range(3)],axis=-1)
    if len(tm)==1: rotations=np.broadcast_to(q[0],(len(t),4))
    else:
        i=np.clip(np.searchsorted(tm,t),1,len(tm)-1)
        rotations=slerp(q[i-1],q[i],np.clip((t-tm[i-1])/(tm[i]-tm[i-1]),0,1))
    pose=np.tile(np.eye(4),(len(t),1,1)); pose[:,:3,3]=pos; pose[:,:3,:3]=to_matrix(rotations)
    return pose


def contacts(local,root,offsets,state,t,ops,props,manual,present,cancelled):
    records=[]
    # mayor prioridad se aplica al final; un mismo efector solo recibe el ganador por cuadro
    weights=[]
    for op in ops:
        a,b=interval(op,t)
        weights.append(ramp(t,a,b,magnitude(op,"blend_s",.08,0,1))*magnitude(op,"weight",1.,0,1))
    for k,op in enumerate(ops):
        checkpoint(cancelled)
        chain=limb(op["effector"])
        if not available(chain,present):
            records.append({"id":op["id"],"satisfied":False,"warning":"cadena ausente"}); continue
        track=props[op["object_id"]]
        scale=magnitude(op,"anchor_scale",1.,.001,100)
        point=finite(op["anchor_m"],(3,))*scale
        rotation=to_matrix(quat(op["anchor_quat_xyzw"],(4,))) if "anchor_quat_xyzw" in op else None
        resid=[];angles=[]
        for f in np.flatnonzero(weights[k]>1e-5):
            checkpoint(cancelled)
            if any(i!=k and other["effector"]==op["effector"] and weights[i][f]>1e-5 and
                   (other.get("priority",0),i)>(op.get("priority",0),k) for i,other in enumerate(ops)): continue
            r=track[f,:3,:3]
            goal=r@point+track[f,:3,3]
            # limita desplazamiento voluntario, incluso si el objeto está fuera de alcance
            _,p=_fk(local[f],root[f],offsets)
            delta=goal-p[chain[-1]]
            maxmove=magnitude(op,"max_move_m",.5,0,2)
            bounded=p[chain[-1]]+delta*min(1,maxmove/max(np.linalg.norm(delta),1e-9))
            reach(local[f],root[f],offsets,chain,bounded,None if rotation is None else r@rotation,float(weights[k][f]))
            err=float(np.linalg.norm(goal-_fk(local[f],root[f],offsets)[1][chain[-1]]))
            if op["start_s"]<=t[f]<=op["end_s"]:
                resid.append(err)
                if rotation is not None:
                    g,_=_fk(local[f],root[f],offsets)
                    angles.append(float(np.degrees(np.arccos(np.clip((np.trace(g[chain[-1]].T@r@rotation)-1)/2,-1,1)))))
            state[f,chain]|=CONTACT; manual[f,chain]=True
        records.append({"id":op["id"],"frames":len(resid),"residual_max_m":max(resid) if resid else None,
                        "orientation_error_max_deg":max(angles) if angles else None,
                        "satisfied":bool(resid and max(resid)<=.02 and (not angles or max(angles)<=5))})
    return records


def guitar(local,root,offsets,state,t,op,props,manual,present,cancelled):
    profile=op["profile"]; instrument=Instrument(profile)
    events=op["events"]
    for e in events:
        if e["type"] not in ("chord_hold","strum","pluck"): fail("Evento de guitarra no admitido; pose se define mediante prop")
        if e["type"]=="chord_hold":
            interval(e,t)
            if e.get("chord") not in ("C","G","Am","Em","Dm","F") and "finger_contacts" not in e:
                fail("Acorde no incluido; indique digitación manual")
    annotations.check({"schema_version":"1.0","events":events},profile)
    cfg={**DEFAULTS["instrument"],**op.get("settings",{})}
    # Solo parámetros relevantes, límites acotados.
    for key,lo,hi in (("blend_s",0,1),("max_correction_m",0,.6),("hand_rotation_max_deg",0,180),("tolerance_m",.0001,.1)):
        magnitude(cfg,key,cfg[key],lo,hi)
    before=local.copy(); before_state=state.copy()
    skipped=[]
    records=solve_contacts(local,root,offsets,state,props[op["object_id"]],np.ones(len(t),bool),t,events,profile,instrument,cfg,cancelled,
                           available=lambda hand,finger: available(limb(hand+"_hand"),present) and
                           all(present[INDEX[f"{hand}_{finger}_{k}"]] for k in "123"),
                           skipped=skipped)
    checkpoint(cancelled)
    # En rigs sin falanges, el solver base no debe publicar cambios en articulaciones no conducidas.
    local[:,~present]=before[:,~present]
    state[:,~present]=before_state[:,~present]
    manual |= np.max(abs(local-before),axis=(-2,-1))>1e-8
    # La cejilla se aproxima mediante punta y nudillo: medir ambos, no fingir presión de cada cuerda.
    _,positions=forward_kinematics(local,root,offsets)
    poses=props[op["object_id"]]
    for record in records:
        if "barre_strings" not in record: continue
        e=events[record["event"]]; rows=(t>=e["start_s"])&(t<e["end_s"])
        if not rows.any(): continue
        near=min(record["barre_strings"])
        goal=instrument.press_point(near,record["fret"])+[0,0,.006]
        actual=positions[rows,INDEX[f"{record['hand']}_{record['finger']}_1"]]
        world=poses[rows,:3,:3]@goal+poses[rows,:3,3]
        near_mm=float(np.percentile(np.linalg.norm(actual-world,axis=-1),95)*1000)
        record["barre_near_p95_mm"]=round(near_mm,2)
        record["barre_model"]="tip and knuckle approximation; individual string pressure not simulated"
        record["satisfied"]=bool(record["satisfied"] and near_mm<=cfg["tolerance_m"]*1000)

    return {"contacts":records,"skipped":sorted(set(skipped)),"warnings":instrument.warnings,
            "origin":"manual reference; not audio/video recognition"}
