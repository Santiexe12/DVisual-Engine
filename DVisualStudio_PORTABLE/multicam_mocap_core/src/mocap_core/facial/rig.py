"""Deterministic literal target matching and explicit reproducible mapping profiles."""
from __future__ import annotations
import math
import re
import numpy as np
from ..paths import sha256_json
from .contracts import require, FacialError, LOST

def normalized(s): return re.sub(r"[^a-z0-9]","",s.lower().removeprefix("blendshape.").removeprefix("arkit_"))

# Only aliases with verified semantic meaning; Character's legacy compound keys are special.
CHARACTER={"smile":(["mouthSmileLeft","mouthSmileRight"],"max"),
           "surprise":(["browInnerUp","eyeWideLeft","eyeWideRight"],"max"),
           "frown":(["browDownLeft","browDownRight","mouthFrownLeft","mouthFrownRight"],"max"),
           "blink":(["eyeBlinkLeft","eyeBlinkRight"],"max"),
           "mouthopen":(["jawOpen"],"max")}
VISEME_ALIASES={f"viseme_{s}":{normalized(f"viseme_{s}"),normalized(f"viseme.{s}")} for s in ("A","E","I","O","U","MBP","FV","S")}
for v,alias in {"A":"aa","I":"ih","O":"oh","U":"ou"}.items(): VISEME_ALIASES["viseme_"+v].add("viseme"+alias)
VISEME_ALIASES["viseme_MBP"]|={"visemepp","visemembp"}
VISEME_ALIASES["viseme_FV"]|={"visemeff"}
VISEME_ALIASES["viseme_S"]|={"visemess"}

def zone(c):
    name=c.lower()
    if name.startswith("eye"): return "eyes"
    if name.startswith("brow"): return "brows"
    if name.startswith("jaw"): return "jaw"
    if name.startswith(("mouth","viseme","tongue")): return "mouth"
    if name.startswith(("cheek","nose")): return "cheeks"
    if name.startswith("head"): return "head"
    return "other"

def fingerprint(rig):
    return sha256_json({"meshes":rig["meshes"],"armatures":rig["armatures"]})

def propose(rig,channels):
    """Only genuine nonzero targets; ambiguous matches need explicit confirmation."""
    channels=tuple(dict.fromkeys((*channels,*VISEME_ALIASES)))
    proposed=[]; used=set(); ambiguous=[]
    shapes=[(m["name"],s) for m in rig["meshes"] for s in m["shapes"] if s["max_delta"]>1e-8 and s["min"]<=0<s["max"]]
    for c in channels:
        if c.startswith(("_","headRotation")): continue
        aliases=VISEME_ALIASES.get(c,{normalized(c)})
        options=[(m,s) for m,s in shapes if normalized(s["name"]) in aliases]
        if len(options)>1:
            ambiguous.append({"channel":c,"targets":[[m,s["name"]] for m,s in options]});continue
        if len(options)==1:
            m,s=options[0]
            proposed.append(entry(m,s,[c],"max","exact semantic alias"));used.add((m,s["name"]))
    for alias,(inputs,combine) in CHARACTER.items():
        available=[c for c in inputs if c in channels and (alias!="frown" or not any(c in e["channels"] for e in proposed))]
        if not available: continue
        options=[(m,s) for m,s in shapes if normalized(s["name"])==alias and (m,s["name"]) not in used]
        if len(options)>1:
            ambiguous.append({"channel":"+".join(available),"targets":[[m,s["name"]] for m,s in options]})
        elif len(options)==1:
            m,s=options[0];proposed.append(entry(m,s,available,combine,"Character compound morph; not independent"))
            used.add((m,s["name"]))
    covered={x for e in proposed for x in e["channels"]}
    amb={x for v in ambiguous for x in v["channel"].split("+")}
    status={c:"mapped" if c in covered else "ambiguous" if c in amb else "missing" for c in channels if not c.startswith("_")}
    coverage={z:{s:sum(zone(c)==z and v==s for c,v in status.items()) for s in ("mapped","ambiguous","missing")}
              for z in ("eyes","brows","mouth","jaw","cheeks","head")}
    coverage["head"].update({"disabled":True,"reason":"head rotation is recorded; no automatic transfer"})
    return {"schema":1,"fingerprint":fingerprint(rig),"confirmed":False,"entries":proposed,
            "ambiguous":ambiguous,"status":status,"coverage":coverage,"head_enabled":False}

def entry(mesh,shape,channels,combine,origin):
    return {"kind":"shape","mesh":mesh,"shape":shape["name"],"channels":channels,"combine":combine,
            "scale":1.0,"sign":1,"offset":0.0,"min":max(0.0,shape["min"]),"max":min(1.0,shape["max"]),"origin":origin}

def validate_profile(profile,rig,channels):
    require(isinstance(profile,dict) and profile.get("schema")==1 and profile.get("fingerprint")==fingerprint(rig)
            and profile.get("confirmed") is True,"Perfil no confirmado o fingerprint de rig cambiado")
    entries=profile.get("entries")
    require(isinstance(entries,list) and 0<len(entries)<=512,"Rig sin destino facial confirmado")
    shapes={(m["name"],s["name"]):s for m in rig["meshes"] for s in m["shapes"]}
    bones={(a["name"],b["name"]):b for a in rig["armatures"] for b in a["bones"]}
    from .edits import CHANNELS,HEAD_CHANNELS
    seen=set(); all_channels=set(channels)|set(VISEME_ALIASES)|set(CHANNELS)|{c for cs,_ in CHARACTER.values() for c in cs}
    for e in entries:
        require(isinstance(e,dict),"Mapeo inválido")
        kind=e.get("kind")
        require(kind in ("shape","bone"),"Tipo de destino inválido")
        if kind=="shape":
            key=(e.get("mesh"),e.get("shape")); s=shapes.get(key)
            require(s is not None and s["max_delta"]>1e-8,"Morph inexistente o inerte")
            minimum,maximum=s["min"],s["max"]
        else:
            key=(e.get("armature"),e.get("bone"),e.get("axis"))
            require(key[:2] in bones and key[2] in ("X","Y","Z") and e.get("verified_axis") is True and
                    isinstance(e.get("origin"),str) and e["origin"].strip(),"Hueso/eje no verificado explícitamente")
            bone_name=normalized(e["bone"])
            if bone_name.startswith(("head","neck")):
                require(profile.get("head_enabled") is True and e.get("head") is True,"Cabeza/cuello requieren consentimiento explícito")
            require(not bone_name.startswith(("root","pelvis","hips","spine","chest","thigh","calf","upperarm","forearm")),
                    "No se permite usar huesos corporales como destino facial")
            require(profile.get("head_enabled") is True or not e.get("head",False),"Cabeza desactivada")
            minimum,maximum=-math.pi,math.pi
        require(key not in seen,"Destino duplicado");seen.add(key)
        cs=e.get("channels")
        require(isinstance(cs,list) and cs and len(cs)==len(set(cs)) and set(cs)<=all_channels and
                e.get("combine") in ("max","mean","sum"),"Canales/combinación inválidos")
        if any(c in HEAD_CHANNELS for c in cs):
            require(kind=="bone" and e.get("head") is True and len(cs)==1,"Rotación observada requiere un hueso de cabeza/eje local confirmado")
        require(all(type(e.get(k)) in (int,float) and math.isfinite(e[k]) for k in ("min","max","scale","sign","offset"))
                and minimum<=e["min"]<e["max"]<=maximum and e["sign"] in (-1,1) and 0<=e["scale"]<=10
                and e["min"]<=e["offset"]<=e["max"],"Rango, escala u offset inválido")
    # Recompute coverage from confirmed entries, not stale proposal labels.
    status={c:"mapped" if any(c in e["channels"] for e in entries) else
            "ambiguous" if any(c in a["channel"].split("+") for a in profile.get("ambiguous",[])) else "missing"
            for c in all_channels if not c.startswith("_")}
    profile["status"]=status
    profile["coverage"]={z:{s:sum(zone(c)==z and v==s for c,v in status.items()) for s in ("mapped","ambiguous","missing")}
                         for z in ("eyes","brows","mouth","jaw","cheeks","head")}
    profile["coverage"]["head"]["disabled"]=not profile.get("head_enabled",False)
    return profile

def evaluate_targets(track,rig,profile,*,as_arrays=False):
    profile=validate_profile(profile,rig,track.channels)
    require(len(track.times_ns)*len(profile["entries"])<=2_000_000,"Demasiadas curvas; reduzca duración o destinos")
    out=[]
    for e in profile["entries"]:
        indexes=[track.channels.index(c) for c in e["channels"] if c in track.channels]
        if not indexes: continue
        w=track.weights[:,indexes]; st=track.state[:,indexes]
        valid=(st!=LOST).any(axis=1)
        if e["combine"]=="max": vals=w.max(axis=1)
        elif e["combine"]=="mean": vals=w.sum(axis=1)/np.maximum(1,(st!=LOST).sum(axis=1))
        else: vals=np.minimum(1,w.sum(axis=1))
        from .edits import HEAD_CHANNELS,head_rotation
        if e["channels"][0] in HEAD_CHANNELS:
            axis=HEAD_CHANNELS.index(e["channels"][0]);direction=np.where(head_rotation(track)[:,axis]<0,-1.,1.)
            vals=vals*direction*math.pi
        mapped=np.clip(e["offset"]+e["sign"]*e["scale"]*vals,e["min"],e["max"])
        # Neutral on missing frames is an explicit export policy, not reconstructed motion.
        mapped[~valid]=e["offset"]
        out.append({"entry":e,"values":mapped.astype(np.float32) if as_arrays else mapped.tolist(),"lost_frames":int((~valid).sum())})
    require(out,"Ningún canal de la pista tiene un destino")
    return out
