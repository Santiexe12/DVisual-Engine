"""API persistente de Animation A. Cada mutación publica una revisión atómica."""
from __future__ import annotations

import copy
import functools
import json
import os
import shutil
import tempfile
from pathlib import Path

import numpy as np

from ..export import clips, engine, retarget, rig as rig_mod, blender_runner, validation
from ..errors import MocapError
from ..paths import read_json, write_json, sha256_file, sha256_json, safe_join, session_lock, atomic_open
from ..schema import validate
from ..reconstruction.orientation import continuous, to_matrix, to_quat, slerp
from ..reconstruction.skeleton import NAMES, INDEX, PARENTS, pack, CONTACT
from . import correction as fix, timeline, mapping
from .data import (AXES, MAX_FRAMES, identifier, canonical, checked_asset, fail, finite,
                   load_npz, save_npz, quat)

VERSION="1.0"
ALGORITHM="animation-B-1"
EMPTY={"takes":{},"clips":{},"target":None}


def default_profile():
    path=Path(__file__).resolve().parents[3]/"configs"/"retarget_mixamo.json"
    if path.exists(): return read_json(path)
    bones={j:[j.title()] for j in ("hips","spine","neck","head")}
    bones["chest"]=["Spine2","Spine1","Chest","Spine"]
    parts={"shoulder":"Shoulder","arm":"Arm","forearm":"ForeArm","hand":"Hand","upleg":"UpLeg","leg":"Leg","foot":"Foot","toe":"ToeBase"}
    for s in ("left","right"):
        for j,n in parts.items(): bones[s+"_"+j]=[s.title()+n]
        for f in ("thumb","index","middle","ring","pinky"):
            for k in ("1","2","3","tip"):
                bones[f"{s}_{f}_{k}"]=[s.title()+"Hand"+f.title()+("4" if k=="tip" else k)]
    return {"schema_version":"1.0","profile_id":"mixamo_standard","armature":None,"bones":bones,"overrides":{}}


def _json_size(data):
    try: size=len(json.dumps(data,allow_nan=False,ensure_ascii=False))
    except (ValueError,TypeError) as e: fail(f"JSON inválido: {e}")
    if size>24*1024**2: fail("Proyecto JSON supera 24 MiB")


class AnimationProject:
    def __init__(self, path):
        self.root=Path(path).resolve()
        self.path=self.root/"animation.json"
        self._expected_revision=None
        self._read()

    @classmethod
    def create(cls,path,project_id):
        p=Path(path).resolve(); identifier(project_id)
        p.mkdir(parents=True,exist_ok=True)
        with session_lock(p):
            if (p/"animation.json").exists(): fail("El proyecto ya existe","PROJECT_EXISTS")
            write_json(p/"animation.json",{"schema_version":VERSION,"project_id":project_id,"revision":0,"cursor":0,"history":[copy.deepcopy(EMPTY)]})
        return cls(p)

    def _read(self):
        if not self.path.is_file() or self.path.stat().st_size>24*1024**2: fail("Proyecto ausente o demasiado grande")
        p=read_json(self.path); _json_size(p); validate(p,"animation_project")
        if p["cursor"]>=len(p["history"]): fail("Cursor de revisión fuera de rango")
        identifier(p["project_id"])
        return p

    def _state(self):
        p=self._read()
        return p["history"][p["cursor"]]

    def guard_revision(self,revision):
        """Control optimista para clientes; la comparación de mutación ocurre bajo el lock."""
        self._expected_revision=int(revision)

    def _check_revision(self,p):
        if self._expected_revision is not None and p["revision"]!=self._expected_revision:
            fail("Revisión externa modificada; actualice el proyecto","REVISION_CHANGED")

    def _commit(self, mutate):
        with session_lock(self.root):
            p=self._read(); self._check_revision(p); d=copy.deepcopy(p["history"][p["cursor"]])
            result=mutate(d)
            self._check_state(d)
            p["history"]=p["history"][:p["cursor"]+1]+[d]
            p["history"]=p["history"][-128:]; p["cursor"]=len(p["history"])-1; p["revision"]+=1
            validate(p,"animation_project"); _json_size(p); write_json(self.path,p)
            if self._expected_revision is not None:self._expected_revision=p["revision"]
        return result if result is not None else {"revision":p["revision"]}

    def _check_state(self,d):
        for k,v in d["takes"].items():
            identifier(k)
            if v["id"]!=k: fail("ID de toma incoherente")
        for k,c in d["clips"].items():
            identifier(k)
            if c["id"]!=k: fail("ID de clip incoherente")
            dur=timeline.duration(c["timeline"],d["takes"])
            n,b=clips.fps_ratio(float(c["fps"]))
            if not 2 <= round(dur*n/b) <= MAX_FRAMES-1 or dur>3600:
                fail("Duración/FPS exceden límites o clip demasiado corto")
            if c["root_mode"] not in ("root_motion","in_place"): fail("Modo raíz inválido")
            finite(c.get("initial_root_m",[0,0,0]),(3,))
            if c["loop"] and not 0<=c["loop_blend_s"]<=dur/2: fail("Fundido de bucle inválido")
            ids=set()
            for op in c["operations"]:
                identifier(op["id"])
                if op["id"] in ids: fail("Operación duplicada")
                ids.add(op["id"])
                if op["kind"] not in ("smooth","keyframes","feet","contact","guitar"): fail("Operación no admitida")
                fix.interval(op,np.array([0.,dur]))
                if op["kind"] in ("contact","guitar") and op.get("object_id") not in c["props"]: fail("Objeto de contacto inexistente")
                if op["kind"]=="contact": fix.limb(op["effector"])
            for k,p in c["props"].items():
                identifier(k); fix.prop_track(p,np.array([0.,dur]))
                if "mesh" in p: checked_asset(self.root,p["mesh"])
            for m in c["markers"]:
                if not 0<=m["time_s"]<=dur: fail("Marcador fuera del clip")

    def snapshot(self):
        p=self._read(); d=p["history"][p["cursor"]]
        self._check_state(d)
        return {"schema_version":VERSION,"project_id":p["project_id"],"revision":p["revision"],"can_undo":p["cursor"]>0,
                "can_redo":p["cursor"]+1<len(p["history"]),"axes":AXES,"unit":"m",**d}

    def undo(self): return self._travel(-1)
    def redo(self): return self._travel(1)
    def _travel(self,step):
        with session_lock(self.root):
            p=self._read();self._check_revision(p)
            next_cursor=p["cursor"]+step
            if not 0<=next_cursor<len(p["history"]): fail("No hay revisión en esa dirección","NO_REVISION")
            p["cursor"]=next_cursor;p["revision"]+=1;write_json(self.path,p)
            if self._expected_revision is not None:self._expected_revision=p["revision"]
        return self.snapshot()

    def _copy_asset(self,path, allowed):
        p=Path(path).resolve()
        if not p.is_file() or p.suffix.lower() not in allowed or p.stat().st_size>768*1024**2:
            fail("Asset no admitido o excede tamaño")
        digest=sha256_file(p); rel=f"assets/{digest}{p.suffix.lower()}"
        dest=safe_join(self.root,rel)
        if not dest.exists():
            with p.open("rb") as a, atomic_open(dest,"wb") as b: shutil.copyfileobj(a,b,1024*1024)
        if sha256_file(dest)!=digest: fail("Asset modificado al copiar","ASSET_CHANGED")
        return {"path":rel,"sha256":digest}

    def import_take(self,take_id,source=None,*,core=None,session_ref=None,corrected=True,origin=None,cuts_s=None):
        """source: NPZ aprobado. O bien API Motion get_skeleton (sin escribir sesión)."""
        identifier(take_id)
        if core is not None:
            if source is not None: fail("Indique fuente o sesión, no las dos")
            raw=core.get_skeleton(session_ref,corrected=corrected)
            if cuts_s is None:
                cuts_s=core.get_edits(session_ref).get("cuts_s",[])
            origin=origin or ("session_corrected" if corrected and np.any(raw["joint_state"] & CONTACT) else "session")
        elif source is not None:
            raw=load_npz(Path(source))
            origin=origin or ("corrected_canonical" if np.any(raw.get("joint_state",0)&CONTACT) else "canonical")
        else: fail("Falta fuente de toma")
        return self._import_arrays(take_id,raw,origin,cuts_s or [])

    def _import_arrays(self,take_id,raw,origin,cuts_s,source_asset=None):
        data=canonical(raw)
        dur=float(data["times_s"][-1])
        cuts=finite(cuts_s).tolist()
        if any(not 0<x<dur for x in cuts): fail("Corte fuente fuera del tiempo")
        # serialización inmutable y direccionada por contenido
        self.root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            p=Path(tmp)/"source.npz";save_npz(p,data);ref=self._copy_asset(p,{".npz"})
        take={**ref,"id":take_id,"version":1,"duration_s":dur,"origin":str(origin),"cuts_s":cuts,
              "origin_ns":int(data["origin_ns"]),"source_quality":engine._source_quality(data["joint_state"])}
        if source_asset: take["source_asset"]=source_asset
        def edit(d):
            if take_id in d["takes"]: fail("ID de toma existente")
            d["takes"][take_id]=take
            return take
        return self._commit(edit)

    def import_rigged_animation(self,take_id,path,*,profile=None,contract=None,action=None,armature=None,blender="",
                                cancelled=lambda:False,progress=lambda *a:None):
        identifier(take_id)
        if Path(path).suffix.lower() not in (".fbx",".glb"): fail("Importación de animación admite FBX/GLB")
        ref=self._copy_asset(path,{".fbx",".glb"}); src=checked_asset(self.root,ref)
        profile=profile or default_profile()
        armature=armature or profile["armature"]
        progress("inspect_source",.1)
        rig=engine.inspect(src,armature,blender,self.root/"logs"/"animation_blender.log",cancelled)
        proposal=mapping.propose(rig,profile,read_json(Path(contract)) if contract else None)
        if proposal["blocked"]:fail("Rig fuente ambiguo o incompleto","RIG_MAPPING_BLOCKED",blocked=proposal["blocked"])
        target=rig_mod.Target(rig,proposal["mapping"])
        exe,ver=blender_runner.require(blender)
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            output=Path(tmp)/"samples.npz"
            info=blender_runner.run("read_animation.py",{"rig":str(src),"armature":rig["armature"],"action":action,
                "max_frames":min(MAX_FRAMES,12000),"output":str(output)},exe,self.root/"logs"/"animation_blender.log",cancelled)
            raw=load_npz(output)
        fix.checkpoint(cancelled)
        if raw["names"].tolist()!=target.names:fail("El rig fuente cambió")
        glob=np.tile(np.eye(3),(len(raw["times_s"]),len(NAMES),1,1))
        state=np.zeros(glob.shape[:2],np.uint8)
        from ..reconstruction.skeleton import ESTIMATED, DEFAULT
        for j,parent in enumerate(PARENTS):
            name=NAMES[j]
            if name in target.mapping:
                i=target.names.index(target.mapping[name])
                rest=target.rw@target.rest[i,:3,:3]
                glob[:,j]=target.axes.T@raw["rotations"][:,i]@rest.T@target.align[name].T@target.axes
                state[:,j]=ESTIMATED
            else:
                if parent>=0:glob[:,j]=glob[:,parent]
                state[:,j]=DEFAULT
        local=glob.copy()
        for j,parent in enumerate(PARENTS):
            if parent>=0:local[:,j]=glob[:,parent].transpose(0,2,1)@glob[:,j]
        hips=target.names.index(target.mapping["hips"])
        root=(raw["heads"][:,hips]-target.point["hips"])@target.axes
        pose=pack(local,root,target.offsets,state);pose["times_s"]=raw["times_s"]
        expected=retarget.apply(local,root,target)
        error=np.linalg.norm(raw["heads"]-expected["heads_world"],axis=-1)
        driven=[target.names.index(n) for n in target.mapping.values()]
        if error[:,driven].max()>.005:
            fail("La acción tiene traslaciones de huesos u otras deformaciones no representables en el canónico",
                 "ANIMATION_UNSUPPORTED",max_error_m=float(error[:,driven].max()))
        progress("import_source",.9)
        result=self._import_arrays(take_id,pose,"rigged_animation",[],ref)
        progress("import_source",1.)
        return {**result,"source_asset":ref,"action":info["action"],"max_error_m":float(error[:,driven].max())}

    def inspect_target(self,path,*,contract=None,profile=None,armature=None,blender="",cancelled=lambda:False,progress=lambda *a:None):
        fix.checkpoint(cancelled)
        ref=self._copy_asset(path,{".fbx",".glb",".blend"})
        profile=copy.deepcopy(profile or default_profile())
        validate(profile,"rig_profile")
        armature=armature or profile["armature"]
        progress("inspect",.1)
        rig=engine.inspect(checked_asset(self.root,ref),armature,blender,self.root/"logs"/"animation_blender.log",cancelled)
        c=None; cr=None
        if contract:
            cr=self._copy_asset(contract,{".json"}); c=read_json(checked_asset(self.root,cr))
        proposal=mapping.propose(rig,profile,c)
        target={"asset":ref,"contract":cr,"rig":rig,"profile":profile,"overrides":{},"proposal":proposal,
                "fingerprint":sha256_json({"asset":ref,"rig":rig,"contract":cr})}
        fix.checkpoint(cancelled)
        self._commit(lambda d:d.update(target=target))
        progress("inspect",1.)
        return proposal

    def propose_mapping(self):
        target=self._state()["target"]
        if target is None: fail("No hay rig destino")
        checked_asset(self.root,target["asset"])
        return copy.deepcopy(target["proposal"])

    def set_mapping(self,overrides,fingerprint=None):
        def edit(d):
            t=d["target"]
            if t is None: fail("No hay rig destino")
            checked_asset(self.root,t["asset"])
            if fingerprint and fingerprint!=t["fingerprint"]: fail("El rig cambió; vuelva a inspeccionar","ASSET_CHANGED")
            contract=read_json(checked_asset(self.root,t["contract"])) if t["contract"] else None
            t["overrides"]={**t["overrides"],**overrides}
            t["proposal"]=mapping.propose(t["rig"],t["profile"],contract,t["overrides"])
            return copy.deepcopy(t["proposal"])
        return self._commit(edit)

    def create_clip(self,clip_id,take_id,*,name=None,fps=30.,root_mode="root_motion",tags=None,category="other"):
        identifier(clip_id);identifier(take_id)
        def edit(d):
            if clip_id in d["clips"] or take_id not in d["takes"]: fail("ID duplicado o toma inexistente")
            c={"id":clip_id,"name":name or clip_id,"tags":tags or [],"category":category,"timeline":{"kind":"source","take":take_id},
               "fps":fps,"loop":False,"loop_blend_s":0.,"root_mode":root_mode,"initial_root_m":[0,0,0],
               "operations":[],"markers":[],"props":{},"quality":{}}
            d["clips"][clip_id]=c;return c
        return self._commit(edit)

    def edit_clip(self,clip_id,**changes):
        allowed={"name","tags","category","fps","loop","loop_blend_s","root_mode","initial_root_m"}
        if set(changes)-allowed: fail("Campo de clip no editable")
        return self._commit(lambda d:d["clips"][clip_id].update(changes,quality={}))

    def duplicate(self,clip_id,new_id):
        identifier(new_id)
        def edit(d):
            if new_id in d["clips"]: fail("ID de clip existente")
            d["clips"][new_id]={**copy.deepcopy(d["clips"][clip_id]),"id":new_id,"name":new_id}
        return self._commit(edit)

    def _displacement(self,d,c,end_s):
        arrays,off=self._arrays(d,c["timeline"])
        _,r,_=timeline.sample_node(c["timeline"],np.array([0.,end_s]),d["takes"],arrays)
        delta=r[1]-r[0]
        if c["root_mode"]=="in_place":delta[[0,2]]=0
        target=d["target"]
        ratio=1.
        if target and not target["proposal"]["blocked"]:
            ratio=retarget.body_ratio(rig_mod.Target(target["rig"],target["proposal"]["mapping"]),off)
        return delta,delta*ratio

    @staticmethod
    def _shift_annotations(c,source_delta,target_delta):
        for p in c["props"].values():
            for k in p["keys"]: k["position_m"]=(np.asarray(k["position_m"])+target_delta).tolist()
        for op in c["operations"]:
            if op["kind"]=="keyframes" and op.get("channel")=="root":
                for k in op["keys"]: k["position_m"]=(np.asarray(k["position_m"])+source_delta).tolist()

    def transform(self,clip_id,kind,**args):
        def edit(d):
            c=d["clips"][clip_id]; old=c["timeline"]; dur=timeline.duration(old,d["takes"])
            node={"kind":kind,"child":old,**args}; nd=timeline.duration(node,d["takes"])
            if kind=="trim":
                new=timeline.remap_annotations(c,args["start_s"],args["end_s"])
                sd,td=self._displacement(d,c,args["start_s"]);self._shift_annotations(new,-sd,-td)
            elif kind=="speed": new=timeline.remap_annotations(c,0,dur,1/args["factor"])
            elif kind=="reverse":
                new=timeline.remap_annotations(c,0,dur,reverse=True)
                sd,td=self._displacement(d,c,dur);self._shift_annotations(new,-sd,-td)
            elif kind=="repeat":
                new=copy.deepcopy(c)
                for i in range(1,args["count"]):
                    section=timeline.remap_annotations(c,0,dur,shift=i*dur)
                    sd,td=self._displacement(d,c,dur);self._shift_annotations(section,sd*i,td*i)
                    self._merge_annotations(new,section,f"r{i}_")
            else: fail("Transformación temporal no admitida")
            new["timeline"]=node;new["quality"]={};new["loop_blend_s"]=min(new["loop_blend_s"],nd/2)
            d["clips"][clip_id]=new
        return self._commit(edit)

    @staticmethod
    def _merge_annotations(a,b,prefix):
        names={k:identifier((prefix+k)[:64]) for k in b["props"]}
        for k,v in b["props"].items():
            if names[k] in a["props"]: fail("Colisión ID de objeto")
            a["props"][names[k]]=copy.deepcopy(v)
        for o in b["operations"]:
            x=copy.deepcopy(o); x["id"]=identifier((prefix+x["id"])[:64])
            if "object_id" in x:x["object_id"]=names[x["object_id"]]
            a["operations"].append(x)
        a["markers"]+=b["markers"];a["markers"].sort(key=lambda m:m["time_s"])

    def split(self,clip_id,at_s,left_id,right_id):
        identifier(left_id);identifier(right_id)
        def edit(d):
            c=d["clips"][clip_id]; dur=timeline.duration(c["timeline"],d["takes"])
            if left_id==right_id or any(x in d["clips"] for x in (left_id,right_id)): fail("ID existente")
            if not 0<at_s<dur: fail("División fuera de rango")
            for k,a,b in ((left_id,0,at_s),(right_id,at_s,dur)):
                x=timeline.remap_annotations(c,a,b);x.update(id=k,name=k,quality={},loop=False,loop_blend_s=0.,
                   timeline={"kind":"trim","child":copy.deepcopy(c["timeline"]),"start_s":a,"end_s":b})
                sd,td=self._displacement(d,c,a);self._shift_annotations(x,-sd,-td)
                d["clips"][k]=x
        return self._commit(edit)

    def join(self,first,second,new_id,fade_s=0.):
        identifier(new_id)
        def edit(d):
            if new_id in d["clips"]:fail("ID existente")
            a,b=d["clips"][first],d["clips"][second]
            if a["root_mode"]!=b["root_mode"]:fail("Modos root incompatibles")
            node={"kind":"join","a":copy.deepcopy(a["timeline"]),"b":copy.deepcopy(b["timeline"]),"fade_s":fade_s}
            dur=timeline.duration(node,d["takes"])
            da,db=[timeline.duration(c["timeline"],d["takes"]) for c in (a,b)]
            # validar compatibilidad ósea antes de guardar
            self._arrays(d,node)
            x=timeline.remap_annotations(a,0,da-fade_s/2) if fade_s else copy.deepcopy(a)
            x.update(id=new_id,name=new_id,timeline=node,quality={},loop=False,loop_blend_s=0.)
            section=timeline.remap_annotations(b,fade_s/2,db,shift=da-fade_s/2)
            sd,td=self._displacement(d,a,da-fade_s);self._shift_annotations(section,sd,td)
            self._merge_annotations(x,section,"b_")
            d["clips"][new_id]=x
        return self._commit(edit)

    def add_operation(self,clip_id,operation):
        operation=copy.deepcopy(operation);identifier(operation["id"])
        def edit(d):
            c=d["clips"][clip_id];c["operations"].append(operation);c["quality"]={}
        return self._commit(edit)

    def add_contact(self,clip_id,contact):
        return self.add_operation(clip_id,{**contact,"kind":"contact"})

    def reset_operation(self,clip_id,operation_id):
        def edit(d):
            c=d["clips"][clip_id]
            if not any(o["id"]==operation_id for o in c["operations"]):fail("Operación inexistente")
            c["operations"]=[o for o in c["operations"] if o["id"]!=operation_id];c["quality"]={}
        return self._commit(edit)

    def set_prop(self,clip_id,object_id,keys,mesh=None,scale=1.):
        identifier(object_id);fix.magnitude({"scale":scale},"scale",1,.001,100)
        ref=self._copy_asset(mesh,{".glb",".fbx",".obj"}) if mesh else None
        def edit(d):
            c=d["clips"][clip_id];old=c["props"].get(object_id,{})
            c["props"][object_id]={"keys":keys,"scale":scale,**({"mesh":ref} if ref else {"mesh":old["mesh"]} if "mesh" in old else {})}
            c["quality"]={}
        return self._commit(edit)

    def replace_prop_mesh(self,clip_id,object_id,mesh):
        ref=self._copy_asset(mesh,{".glb",".fbx",".obj"})
        return self._commit(lambda d:d["clips"][clip_id]["props"][object_id].update(mesh=ref))

    def add_marker(self,clip_id,name,time_s):
        return self._commit(lambda d:d["clips"][clip_id]["markers"].append({"name":str(name)[:128],"time_s":time_s}))

    def _arrays(self,d,node):
        out={k:canonical(load_npz(checked_asset(self.root,d["takes"][k]))) for k in timeline.source_ids(node)}
        off=next(iter(out.values()))["rest_offsets_m"]
        if any(not np.allclose(v["rest_offsets_m"],off,atol=1e-5) for v in out.values()):
            fail("Tomas con proporciones distintas: requiere retarget explícito")
        return out,off

    def _prepare(self,clip_id,use_target):
        d=self._state();self._check_state(d)
        if clip_id not in d["clips"]: fail("Clip inexistente")
        c=d["clips"][clip_id];t=d["target"] if use_target else None
        for k in timeline.source_ids(c["timeline"]):
            take=d["takes"][k];checked_asset(self.root,take)
            if take.get("source_asset"):checked_asset(self.root,take["source_asset"])
        if t:
            checked_asset(self.root,t["asset"])
            if t["contract"]: checked_asset(self.root,t["contract"])
            if t["fingerprint"]!=sha256_json({"asset":t["asset"],"rig":t["rig"],"contract":t["contract"]}): fail("Fingerprint de inspección inválido","ASSET_CHANGED")
            if t["proposal"]["blocked"]: fail("Rig con correcciones pendientes","RIG_MAPPING_BLOCKED",blocked=t["proposal"]["blocked"])
        fingerprint=sha256_json({"algorithm":ALGORITHM,"clip":{k:v for k,v in c.items() if k!="quality"},
                                 "takes":{k:d["takes"][k] for k in sorted(timeline.source_ids(c["timeline"]))},"target":t})
        return d,c,t,fingerprint

    def evaluate(self,clip_id,*,use_target=True,cache=True,cancelled=lambda:False,progress=lambda *a:None):
        fix.checkpoint(cancelled)
        d,c,t,fingerprint=self._prepare(clip_id,use_target)
        folder=self.root/"cache"/fingerprint
        if cache and (folder/"result.json").exists() and (folder/"pose.npz").exists():
            try:
                report=read_json(folder/"result.json")
                if report.get("fingerprint")==fingerprint and sha256_file(folder/"pose.npz")==report.get("pose_sha256"):
                    cached=load_npz(folder/"pose.npz")
                    progress("cache",1.);return cached,report
            except (MocapError,OSError,ValueError):
                pass  # reconstruir caché derivada; nunca reparar fuente por sustitución silenciosa
        arrays,offsets=self._arrays(d,c["timeline"])
        duration=timeline.duration(c["timeline"],d["takes"])
        n,b=clips.fps_ratio(c["fps"]);fps=n/b
        clip_def={"start_s":0.,"end_s":duration,"fps":c["fps"],"loop":c["loop"]}
        at=clips.frame_times(clip_def)
        # La grille del núcleo puede redondear el final; el sampler limita a la duración.
        q,root,state=timeline.sample_node(c["timeline"],at,d["takes"],arrays)
        root=root.copy()
        if c["loop"] and c["loop_blend_s"]>0:
            start=duration-c["loop_blend_s"];rows=np.flatnonzero(at>start)
            u=np.clip((at[rows]-start)/c["loop_blend_s"],0,1);u=u*u*(3-2*u)
            q0,r0,_=timeline.sample_node(c["timeline"],np.zeros(len(rows)),d["takes"],arrays)
            q[rows]=slerp(q[rows],q0,np.broadcast_to(u[:,None],q[rows].shape[:2]))
            root[rows]=root[rows]*(1-u[:,None])+r0*u[:,None]
        # raíz relativa al primer cuadro; in_place suprime solamente traslación horizontal.
        root-=root[0].copy()
        if c["root_mode"]=="in_place":root[:,[0,2]]=0
        manual=np.zeros(state.shape,bool)
        if any("manual_mask" in x for x in arrays.values()):
            masks={k:{**v,"joint_state":np.asarray(v.get("manual_mask",np.zeros_like(v["joint_state"])),np.uint8)*128} for k,v in arrays.items()}
            _,_,mask=timeline.sample_node(c["timeline"],at,d["takes"],masks)
            manual=(mask&128)!=0
        cuts=timeline.cuts(c["timeline"],d["takes"],arrays)
        progress("timeline",.2)
        raw_q=continuous(q.copy());raw_root=root.copy(); source_quality=engine._source_quality(state)
        # keyframes y suavizado en orden de revisión, antes de transferir.
        for op in c["operations"]:
            fix.checkpoint(cancelled)
            if op["kind"]=="smooth":q=fix.smooth(q,state,at,op,cuts,manual,cancelled)
            elif op["kind"]=="keyframes":fix.keyframes(q,root,at,op,manual)
        editor_q=continuous(q.copy());editor_root=root.copy()
        local=to_matrix(q);target=None;ratio=1.
        if t:
            mapping.validate_rig(t["rig"])
            resolved,_=rig_mod.resolve(t["rig"],{"schema_version":"1.0","profile_id":"animation","armature":t["rig"]["armature"],"bones":{},"overrides":t["proposal"]["mapping"]})
            target=rig_mod.Target(t["rig"],resolved)
            ratio=retarget.body_ratio(target,offsets)
            if not np.isfinite(ratio) or not .01<=ratio<=100:fail("Proporción corporal inválida")
            local=retarget.adapt(local,target);root*=ratio;offsets=target.offsets;present=target.present
        else: present=np.ones(len(NAMES),bool);present[np.linalg.norm(offsets,axis=1)<1e-8]=False;present[0]=True
        root+=np.asarray(c["initial_root_m"])
        props={k:fix.prop_track(p,at) for k,p in c["props"].items()}
        for op in c["operations"]:
            if op["kind"]=="contact": op.setdefault("anchor_scale",c["props"][op["object_id"]]["scale"])
        records=[];warnings=list(t["proposal"]["warnings"]) if t else []
        progress("retarget",.45)
        manual_ops=[o for o in c["operations"] if o["kind"]=="contact"]
        for op in c["operations"]:
            if op["kind"]=="feet":
                records.extend(fix.feet(local,root,offsets,state,at,op,manual,present,cuts,cancelled,manual_ops))
            elif op["kind"]=="guitar":
                if any(np.any(arrays[k]["joint_state"] & CONTACT) for k in arrays):
                    fail("Fuente ya corregida: importe toma sin contactos para recalcular guitarra","CONTACT_ALREADY_CORRECTED")
                info=fix.guitar(local,root,offsets,state,at,op,props,manual,present,cancelled)
                records.extend(info["contacts"]); warnings+=info["warnings"]
                if info["skipped"]:warnings.append("Dedos no disponibles: "+", ".join(info["skipped"]))
        records.extend(fix.contacts(local,root,offsets,state,at,manual_ops,props,manual,present,cancelled))
        fix.checkpoint(cancelled)
        result=pack(local,root,offsets,state)
        for record in records:
            if "anchor_m" not in record:continue
            rows=(at>=record["start_s"])&(at<=record["end_s"])
            errors=np.linalg.norm(result["positions_m"][rows,INDEX[record["effector"]]]-record["anchor_m"],axis=-1)
            record["final_including_blend_max_m"]=float(errors.max()) if len(errors) else None
        result.update(times_s=at,manual_mask=manual,source_local_quat_xyzw=raw_q,source_root_position_m=raw_root, editor_local_quat_xyzw=editor_q, editor_root_position_m=editor_root)
        if target:
            applied=retarget.apply(local,root,target)
            result.update(rig_bones=np.asarray(target.names),rig_basis_quat_wxyz=applied["basis_wxyz"],
                          rig_root_location=applied["root_location"],rig_heads_world_m=applied["heads_world"],
                          rig_rotations_world=applied["rotations_world"])
        for k,v in props.items():result["prop_"+k+"_matrix"]=v
        report={"schema_version":VERSION,"fingerprint":fingerprint,"clip_id":clip_id,"fps":fps,"frames":len(at),
                "duration_s":float(at[-1]),"timeline_duration_s":duration,"axes":AXES,"body_ratio":ratio,"origin_ns_by_take":{k:d["takes"][k]["origin_ns"] for k in arrays},
                "source_quality":source_quality,"evaluated_quality":engine._source_quality(state),"manual_joint_samples":int(manual.sum()),"contacts":records,
                "warnings":warnings,"markers":c["markers"],"props":{k:{"scale":c["props"][k]["scale"],"mesh":c["props"][k].get("mesh"),"track":"prop_"+k+"_matrix"} for k in props},"target_fingerprint":t["fingerprint"] if t else None}
        if target:
            report["rig_axes_canonical_to_blender"]=target.axes.tolist();report["rig_origin_world_m"]=target.point["hips"].tolist()
            report["rig_mapping"]=target.mapping
        if props:report["warnings"].append("Props exportados como track canónico separado, no malla animada dentro de FBX/GLB.")
        if not all(np.isfinite(v).all() for v in result.values() if v.dtype.kind in "fc"):fail("Evaluación no finita")
        if cache:
            save_npz(folder/"pose.npz",result);report["pose_sha256"]=sha256_file(folder/"pose.npz");write_json(folder/"result.json",report)
        progress("evaluate",1.)
        return result,report

    def library_list(self,query="",tag=None,category=None):
        d=self._state();out=[]
        for k,c in d["clips"].items():
            if query.casefold() not in (c["name"]+" "+k+" "+" ".join(c["tags"])).casefold():continue
            if tag and tag not in c["tags"] or category and category!=c["category"]:continue
            refs=[d["takes"][i] for i in timeline.source_ids(c["timeline"])]
            missing=[]
            for ref in refs:
                try:checked_asset(self.root,ref)
                except Exception:missing.append(ref["id"])
            quality=c["quality"] or {"status":"not_evaluated"}
            try:
                fp=self._prepare(k,True)[3]; cached=self.root/"cache"/fp/"result.json"
                if cached.exists():
                    q=read_json(cached); quality={key:q[key] for key in ("source_quality","manual_joint_samples","contacts","warnings")}
            except Exception: pass
            out.append({"id":k,"name":c["name"],"tags":c["tags"],"category":c["category"],
                        "duration_s":timeline.duration(c["timeline"],d["takes"]),"fps":c["fps"],
                        "rig":d["target"]["fingerprint"] if d["target"] else None,"quality":quality,
                        "missing_sources":missing})
        return out

    def export(self,clip_id,output_dir,fmt="canonical",*,blender="",cancelled=lambda:False,progress=lambda *a:None):
        identifier(clip_id)
        if fmt not in ("canonical","fbx","glb"):fail("Formato no admitido")
        # Captura fingerprint antes de evaluar y comprueba revisión antes de publicar.
        d,c,t,fp=self._prepare(clip_id,True)
        if fmt!="canonical" and t is None:fail("Seleccione un rig para FBX/GLB")
        pose,report=self.evaluate(clip_id,cancelled=cancelled,progress=progress)
        if fp!=report["fingerprint"]:fail("Edición cambió durante exportación; reintente","REVISION_CHANGED")
        output=Path(output_dir).resolve()
        if output.is_relative_to(self.root/"assets") or output.is_relative_to(self.root/"cache") or output.is_relative_to(self.root/"logs"):
            fail("No exporte dentro de assets/cache")
        output.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".animation_",dir=output) as tmp:
            tmp=Path(tmp); files={}
            save_npz(tmp/"motion.npz",pose);files["motion.npz"]=tmp/"motion.npz"
            if fmt!="canonical":
                exe,ver=blender_runner.require(blender)
                target=rig_mod.Target(t["rig"],t["proposal"]["mapping"])
                np.savez(tmp/"worker.npz",bones=pose["rig_bones"],basis_wxyz=pose["rig_basis_quat_wxyz"],
                         root_location=pose["rig_root_location"],root_bone=np.asarray(target.mapping["hips"]))
                log=self.root/"logs"/"animation_blender.log"; model=checked_asset(self.root,t["asset"])
                fps_pair=clips.fps_ratio(c["fps"])
                exported=tmp/f"clip.{fmt}"
                progress("blender_export",.7)
                blender_runner.run("export_animation.py",{"rig":str(model),"armature":t["rig"]["armature"],
                    "motion":str(tmp/"worker.npz"),"clip":clip_id,"fps":list(fps_pair),"include_mesh":True,
                    "outputs":[{"format":fmt,"path":str(exported)}],
                    "markers":[{"name":m["name"],"frame":min(len(pose["times_s"])-1,round(m["time_s"]*report["fps"]))} for m in c["markers"]]},
                    exe,log,cancelled)
                reply=blender_runner.run("verify_export.py",{"file":str(exported),"frames":report["frames"],"fps":report["fps"],
                    "output":str(tmp/"verify.npz")},exe,log,cancelled)
                report["validation"]=validation.compare({"names":target.names,"heads_world":pose["rig_heads_world_m"],
                    "rotations_world":pose["rig_rotations_world"]},reply,load_npz(tmp/"verify.npz"),t["rig"],report["frames"],report["fps"],fmt)
                report["blender"]=ver;files[fmt]=exported
            report["format"]=fmt;report["project_id"]=self._read()["project_id"]
            report["godot"]={"status":"not tested in Godot","recommendation":"GLB; inspect animation import and root motion",
                             "blender_reimport_verified":fmt!="canonical"}
            if fp!=self._prepare(clip_id,True)[3]:fail("Edición cambió durante exportación","REVISION_CHANGED")
            fix.checkpoint(cancelled)

            # Outputs no reemplazan entradas; archivo estable y cada publicación atómica.
            old_report=output/f"{clip_id}.report.json"
            previous=read_json(old_report) if old_report.is_file() else {}
            own=previous.get("project_id")==report["project_id"] and previous.get("clip_id")==clip_id
            published=previous.get("published_files",{}) if own else {}
            for suffix,p in files.items():
                dest=output/f"{clip_id}.{suffix}"
                if dest.exists():
                    if not own or published.get(suffix)!=sha256_file(dest):
                        fail("Salida existente no identificada como exportación propia; elija otra carpeta","OUTPUT_EXISTS",file=dest.name)
                    if dest.is_symlink():fail("Salida con enlace simbólico no admitida")

            if old_report.exists() and not own:fail("Informe existente no pertenece a este proyecto","OUTPUT_EXISTS")
            report["published_files"]={**published,**{suffix:sha256_file(p) for suffix,p in files.items()}}
            write_json(tmp/"report.json",report);files["report.json"]=tmp/"report.json"
            for suffix,p in files.items():os.replace(p,output/f"{clip_id}.{suffix}")
        progress("export",1.)
        return {"files":[str(output/f"{clip_id}.{s}") for s in files],"report":report}


def _structured(method):
    @functools.wraps(method)
    def guarded(*args,**kwargs):
        try:
            return method(*args,**kwargs)
        except MocapError: raise
        except (KeyError,TypeError,ValueError,IndexError,OSError,OverflowError,RecursionError) as exc:
            fail(str(exc),"ANIMATION_INVALID")
    return guarded


for _name in ("import_take","import_rigged_animation","inspect_target","propose_mapping","set_mapping",
              "snapshot","create_clip","edit_clip","duplicate","transform","split","join","add_operation",
              "add_contact","reset_operation","set_prop","replace_prop_mesh","add_marker","evaluate","library_list","export"):
    setattr(AnimationProject,_name,_structured(getattr(AnimationProject,_name)))

create_animation_project=AnimationProject.create
