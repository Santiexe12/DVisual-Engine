"""Propuestas explicables sobre la inspección real, no sobre el nombre del archivo."""
from __future__ import annotations

import re
import numpy as np

from ..export import rig as base
from ..reconstruction.skeleton import NAMES, INDEX, PARENTS, FINGERS
from .data import fail, finite

PARTS = {"shoulder":"clavicle","arm":"upper_arm","forearm":"forearm","hand":"hand",
         "upleg":"thigh","leg":"shin","foot":"foot","toe":"toes"}
ALIASES = {"shoulder":["clavicle","collar","shoulder"],"arm":["upperarm","arm","upperarm01"],
           "forearm":["forearm","lowerarm","lowerarm01"],"hand":["hand","wrist"],
           "upleg":["thigh","upperleg","upleg"],"leg":["shin","calf","lowerleg","leg"],
           "foot":["foot"],"toe":["toes","toe","ball","toebase"]}
ESSENTIAL = set(base.REQUIRED) | {s+"_"+part for s in ("left","right") for part in ("upleg","leg","foot")}


def norm(n):
    n = re.sub(r"^(j_bip_c|j_bip|bip0*1|def|org)[_ .-]*","",base.normalize(n))
    return re.sub(r"[^a-z0-9]","",n)


def semantic(j):
    if j.startswith(("left_","right_")):
        side, part = j.split("_",1)
        return PARTS.get(part,part.replace("_",".")) + (".L" if side=="left" else ".R")
    return j


def validate_rig(rig):
    bones = rig.get("bones", [])
    if not 1 <= len(bones) <= 512:
        fail("Cantidad de huesos inválida","RIG_INVALID")
    names = [b["name"] for b in bones]
    if len(set(names)) != len(names):
        fail("Nombres duplicados","RIG_INVALID")
    parents = {b["name"]:b["parent"] for b in bones}
    for b in bones:
        traversed = {b["name"]}
        p = b["parent"]
        while p is not None:
            if p not in parents or p in traversed:
                fail("Jerarquía cíclica o padre inexistente","RIG_INVALID")
            traversed.add(p)
            p = parents[p]
        m = finite(b["matrix_local"],(4,4))
        head,tail = finite(b["head"],(3,)),finite(b["tail"],(3,))
        if not np.allclose(m[3],[0,0,0,1]) or not np.allclose(m[:3,3],head,atol=1e-4) or np.linalg.norm(tail-head)<1e-8:
            fail("Reposo degenerado: "+b["name"],"RIG_INVALID")
    w = finite(rig["matrix_world"],(4,4))
    scale = np.linalg.norm(w[:3,0])
    if scale < 1e-9 or not np.allclose(w[:3,:3].T @ w[:3,:3],np.eye(3)*scale**2, rtol=1e-4,atol=scale**2*1e-4):
        fail("Escala o cizalla de objeto no admitida","RIG_INVALID")
    if not np.allclose(w[3],[0,0,0,1]) or abs(rig.get("scene_unit_scale",1)-1)>1e-6:
        fail("Unidad de escena distinta de metro no verificada","RIG_INVALID")
    return base.check(rig)


def propose(rig, profile, contract=None, overrides=None):
    warnings = validate_rig(rig)
    names = [b["name"] for b in rig["bones"]]
    actual = {b["name"]:b for b in rig["bones"]}
    overrides = {**profile.get("overrides",{}), **(overrides or {})}
    if set(overrides)-set(NAMES):
        fail("Articulación manual desconocida")
    hints = {}
    if contract:
        if contract.get("schema_version") != "1.0" or contract.get("unit") != "m":
            fail("Contrato Character no compatible")
        declared = {b["name"]:b for b in contract.get("bones",[])}
        for j in NAMES:
            n = contract.get("semantic",{}).get(semantic(j))
            if n not in actual or n not in declared:
                continue
            b,d = actual[n],declared[n]
            parent = d.get("parent")
            # El importador glTF puede redefinir ejes locales: no asumir su equivalencia.
            # Comparación de la cabeza y jerarquía en espacio armature; si difiere, usar aliases.
            rest = d.get("rest_global")
            if rest is not None and parent == b["parent"]:
                m = finite(rest,(4,4))
                bm = np.asarray(b["matrix_local"])
                if np.allclose(m[:3,3],bm[:3,3],atol=.005):
                    hints[j] = n
                else:
                    warnings.append(f"Contrato {n}: reposo no coincide; se usa inspección/aliases")
    rows, chosen = [], {}
    for j in NAMES:
        alternatives = []
        evidence = ""
        if j in overrides:
            n = overrides[j]
            if n is not None and n not in names:
                fail(f"Override inexistente {j}: {n}")
            alternatives = [n] if n else []
            evidence = "override"
        elif j in hints:
            alternatives, evidence = [hints[j]], "Character: nombre, padre y cabeza contrastados; ejes de inspección real"
        else:
            for candidate in profile.get("bones",{}).get(j,[]):
                alternatives = [n for n in names if base.normalize(n)==base.normalize(candidate)]
                if alternatives:
                    evidence="perfil explícito"
                    break
            if not alternatives:
                keys = {norm(j)}
                if "_" in j and j.startswith(("left_","right_")):
                    s,part=j.split("_",1)
                    words=(s,s[0])
                    for a in ALIASES.get(part,[part.replace("_","")]):
                        keys.update(w+a for w in words)
                        keys.update(a+w for w in words)
                alternatives=[n for n in names if norm(n) in keys]
                evidence="alias normalizado y lateralidad nominal"
        status = "manual" if j in overrides and alternatives else "mapped" if len(alternatives)==1 else "ambiguous" if alternatives else "missing"
        if status in ("mapped","manual"):
            chosen[j]=alternatives[0]
        rows.append({"semantic_id":j,"candidate":alternatives[0] if len(alternatives)==1 else None,
                     "alternatives":alternatives,"evidence":evidence,"status":status})
    # No asignar dos articulaciones a un hueso; columna simple admite omitir spine.
    if chosen.get("spine") and chosen.get("spine")==chosen.get("chest") and "spine" not in overrides:
        chosen.pop("spine")
        rows[INDEX["spine"]].update(status="missing",candidate=None,evidence="columna de un solo hueso")
    for j,n in list(chosen.items()):
        dup=[k for k,v in chosen.items() if v==n]
        if len(dup)>1:
            for k in dup:
                rows[INDEX[k]].update(status="ambiguous",candidate=None,evidence="hueso compartido; override necesario")
    blocked=[r["semantic_id"] for r in rows if r["status"]=="ambiguous" or (r["semantic_id"] in ESSENTIAL and r["status"]=="missing")]
    mapping={r["semantic_id"]:r["candidate"] for r in rows if r["status"] in ("mapped","manual")}
    if not blocked:
        try:
            mapping,more=base.resolve(rig,{"schema_version":"1.0","profile_id":"animation","armature":rig.get("armature"),
                                          "bones":{},"overrides":mapping})
            warnings+=more
            target=base.Target(rig,mapping)
            if not np.isfinite(target.offsets).all() or not np.isfinite(list(target.align.values())).all():
                fail("Orientación de reposo degenerada","RIG_INVALID")
        except Exception as e:
            blocked.append(str(e))
    regions={"torso":[j for j in NAMES if "_" not in j],"limbs":[j for j in NAMES if j.split("_")[-1] in PARTS],
             "fingers":[j for j in NAMES if any("_"+f+"_" in j for f in FINGERS) and not j.endswith("_tip")]}
    return {"rows":rows,"mapping":mapping,"blocked":blocked,"warnings":warnings,
            "coverage":{k:{"mapped":sum(j in mapping for j in v),"total":len(v)} for k,v in regions.items()}}
