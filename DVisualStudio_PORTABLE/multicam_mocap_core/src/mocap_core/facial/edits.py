"""F2 non-destructive editable keyframes, aligned to the uncut common clock."""
from __future__ import annotations
import math,tempfile
from pathlib import Path
import numpy as np
from .contracts import Track,empty_track,output_times,read_json,require,AUTHORED,LOST
from .project import Job
from . import audio,rig
from ..paths import write_json

HEAD_CHANNELS=("headRotationX","headRotationY","headRotationZ")
CHANNELS=("eyeBlinkLeft","eyeBlinkRight","eyeWideLeft","eyeWideRight","browInnerUp",
          "browOuterUpLeft","browOuterUpRight","browDownLeft","browDownRight","jawOpen",
          "mouthClose","mouthSmileLeft","mouthSmileRight","mouthFrownLeft","mouthFrownRight",
          "mouthPucker","mouthFunnel","cheekPuff",*audio.VISEMES,*HEAD_CHANNELS)

def head_rotation(track):
    """Principal signed rotation vector in the recorded neutral-relative camera frame."""
    q=track.head_quat_xyzw.astype(np.float64)
    q=np.where(q[:,3:4]<0,-q,q);n=np.linalg.norm(q[:,:3],axis=1)
    theta=2*np.arctan2(n,np.clip(q[:,3],0,1))
    return q[:,:3]*(theta/np.maximum(n,1e-12))[:,None]

def add_head_channels(track):
    if not track.head_valid.any():return track
    names=tuple(dict.fromkeys((*track.channels,*HEAD_CHANNELS)))
    result=empty_track(track.times_ns,names);n=len(track.channels)
    for key in ("weights","state","confidence"):getattr(result,key)[:,:n]=getattr(track,key)
    for key in ("flags","head_quat_xyzw","head_valid"):getattr(result,key)[:]=getattr(track,key)
    valid=track.head_valid;rot=head_rotation(track)
    for j,c in enumerate(HEAD_CHANNELS):
        i=names.index(c);result.weights[valid,i]=np.clip(abs(rot[valid,j])/math.pi,0,1)
        result.state[valid,i]=2;result.confidence[valid,i]=1
    result.metadata=dict(track.metadata or {})
    return result.validate()

def silence_ranges(state):
    rows=state.get("editor_silence",[]);require(isinstance(rows,list) and len(rows)<=1000,"Silencios inválidos")
    last=0.
    for row in rows:
        require(isinstance(row,list) and len(row)==2 and all(type(x) in (int,float) and math.isfinite(x) for x in row)
                and last<=row[0]<row[1]<=3600,"Silencios deben estar ordenados y no solaparse")
        last=row[1]
    return rows

def save_silence(project,ranges,job=None):
    state=project.state();state["editor_silence"]=ranges;silence_ranges(state)
    for k in ("evaluated","evaluated_report"):state["assets"].pop(k,None)
    project.commit(state,job)

def mute_channels(track,settings,ranges):
    """Mute only audio-derived articulation, not recorded expressions or manual keys."""
    if not ranges:return track
    ts=track.times_ns/1e9;mask=np.zeros(len(ts),bool)
    for a,b in ranges:mask|=(ts>=a)&(ts<b)
    for j,c in enumerate(track.channels):
        source=settings["channel_controls"].get(c,{}).get("source",settings["mouth_mode"] if c.startswith(("mouth","jaw","viseme_")) else "video")
        if source in ("energy","cues"):track.weights[mask,j]=0
    return track

def output_to_source(time,cuts):
    if not cuts:return max(0.,float(time))
    t=max(0.,float(time));cursor=0.
    for a,b in cuts:
        if t<cursor+b-a:return a+t-cursor
        cursor+=b-a
    return float(cuts[-1][1])

def source_segments(start,end,cuts):
    if not cuts:return [(start,end)]
    out=[];cursor=0.
    for a,b in cuts:
        lo,hi=max(start,a),min(end,b)
        if hi>lo:out.append((cursor+lo-a,cursor+hi-a))
        cursor+=b-a
    return out

def validate(doc):
    require(isinstance(doc,dict) and doc.get("schema")==1 and isinstance(doc.get("keys"),dict),"Edición de pesos inválida")
    result={};count=0
    for c,keys in doc["keys"].items():
        require(isinstance(c,str) and 0<len(c)<=128 and not c.startswith("_") and isinstance(keys,list),"Canal inválido")
        last=-1.;out=[]
        for k in keys:
            require(isinstance(k,list) and len(k)==2 and all(type(v) in (float,int) and math.isfinite(v) for v in k),"Clave inválida")
            t,w=k;require(last<t<=3600 and t>=0 and 0<=w<=1,"Claves no crecientes o peso inválido")
            out.append([float(t),float(w)]);last=t
        count+=len(out)
        if out:result[c]=out
    require(count<=20000 and len(result)<=256,"Demasiadas claves")
    return {"schema":1,"keys":result}

def read_keys(project,state):
    ref=state["assets"].get("edits")
    return validate(read_json(project.asset(ref))) if ref else {"schema":1,"keys":{}}

def assign_key(project,channel,source_time,value=None,*,job=None):
    """Value None deletes closest existing key, otherwise insert/replace at uncut time."""
    job=job or Job();state=project.state();doc=read_keys(project,state)
    require(isinstance(channel,str) and 0<len(channel)<=128 and not channel.startswith("_"),"Canal inválido")
    t=float(source_time);require(math.isfinite(t) and 0<=t<=3600,"Tiempo inválido")
    keys=doc["keys"].setdefault(channel,[])
    if value is None:
        require(keys,"No hay clave para borrar")
        i=min(range(len(keys)),key=lambda i:abs(keys[i][0]-t));require(abs(keys[i][0]-t)<=max(.04,.5/float(__import__("fractions").Fraction(state["settings"]["fps"]))),"Ninguna clave cerca del marcador")
        del keys[i]
    else:
        v=float(value);require(math.isfinite(v) and 0<=v<=1,"Peso inválido")
        keys[:]=[k for k in keys if abs(k[0]-t)>1e-6]+[[t,v]];keys.sort()
    doc=validate(doc)
    with tempfile.TemporaryDirectory(prefix="facial_edits_") as d:
        p=Path(d)/"keys.json";write_json(p,doc);state["assets"]["edits"]=project.put(p,job)
    state["assets"].pop("evaluated",None);state["assets"].pop("evaluated_report",None)
    project.commit(state,job);return doc

def apply_keys(track,doc,fps,disabled=()):
    doc=validate(doc);keys={c:k for c,k in doc["keys"].items() if c not in disabled}
    if not keys:return audio.enforce_conflicts(track).validate()
    names=tuple(dict.fromkeys((*track.channels,*keys)))
    result=empty_track(track.times_ns,names)
    n=len(track.channels);result.weights[:,:n]=track.weights;result.state[:,:n]=track.state;result.confidence[:,:n]=track.confidence
    result.flags[:]=track.flags;result.head_quat_xyzw[:]=track.head_quat_xyzw;result.head_valid[:]=track.head_valid
    t=result.times_ns/1e9;half=.5/float(fps)+1e-9
    for channel,values in keys.items():
        j=names.index(channel);a=np.array(values)
        # Within the keyframe span use linear interpolation; outside keep the source.
        # Single keys affect the nearest output instant only (within half a frame).
        valid=(t>=a[0,0]-half)&(t<=a[-1,0]+half)
        result.weights[valid,j]=np.interp(t[valid],a[:,0],a[:,1])
        result.state[valid,j]=AUTHORED;result.confidence[valid,j]=1
    audio.enforce_conflicts(result)
    result.metadata={**(track.metadata or {}),"manual_keys":True,"key_timebase":"uncut_common_seconds"}
    return result.validate()

def neutral_track(project,duration,job=None):
    """Explicit authored neutral track, not a fabricated detection."""
    job=job or Job();state=project.state();duration=float(duration)
    require(math.isfinite(duration) and .1<=duration<=3600,"Duración inválida")
    names=list(CHANNELS)
    if "mapping" in state["assets"]:
        p=read_json(project.asset(state["assets"]["mapping"]))
        names+= [c for e in p["entries"] for c in e["channels"]]
    tr=empty_track(output_times(round(duration*1e9),state["settings"]["fps"]),tuple(dict.fromkeys(names)))
    tr.state[:]=AUTHORED;tr.confidence[:]=1;tr.metadata={"origin":"manual_neutral","not_detection":True}
    with tempfile.TemporaryDirectory(prefix="facial_manual_") as d:
        path=Path(d)/"track.npz";tr.save(path);state["assets"]["track"]=project.put(path,job)
    for k in ("raw_track","edits","evaluated","evaluated_report"):state["assets"].pop(k,None)
    project.commit(state,job)

def save_mapping(project,profile,job=None):
    """Validate against the cached F1 inspection, not a new Blender invocation."""
    job=job or Job();state=project.state();a=state["assets"]
    info=read_json(project.asset(a["rig"]))
    channels=Track.load(project.asset(a["track"])).channels if "track" in a else ()
    channels=tuple(dict.fromkeys((*channels,*CHANNELS,*[c for e in profile["entries"] for c in e["channels"] if c in CHANNELS])))
    profile["confirmed"]=True
    rig.validate_profile(profile,info,channels)
    with tempfile.TemporaryDirectory(prefix="facial_profile_") as d:
        p=Path(d)/"mapping.json";write_json(p,profile);a["mapping"]=project.put(p,job)
    for k in ("evaluated","evaluated_report"):a.pop(k,None)
    project.commit(state,job);return profile
