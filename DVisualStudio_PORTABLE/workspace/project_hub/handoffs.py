"""Allowlisted handoffs; native writes are acknowledged only after verification."""
from __future__ import annotations
import copy
import os
from pathlib import Path
from .storage import *
from .registry import Registry, active_project, native_stamp, KINDS, STUDIOS

# Format is part of the capability, so unsupported inputs cannot reach the native APIs.
CAPABILITIES={
 ("motion","motion_take","npz","animation"):"import_take",
 ("character","character_rig","glb","animation"):"inspect_rig",
 ("character","character_rig","fbx","animation"):"inspect_rig",
 ("character","character_rig","glb","facial"):"map_rig",
 ("character","character_rig","fbx","facial"):"map_rig",
 ("voice","voice_audio","wav","facial"):"import_voice",
 ("animation","animation_clip","glb","asset"):"index_asset",
 ("animation","animation_clip","fbx","asset"):"index_asset",
 ("animation","animation_clip","glb","facial"):"map_rig",
 ("animation","animation_clip","fbx","facial"):"map_rig",
 ("asset","asset","glb","optimization"):"inspect_asset",
 ("asset","asset","gltf","optimization"):"inspect_asset",
 ("asset","asset","fbx","optimization"):"inspect_asset",
 ("asset","asset","obj","optimization"):"inspect_asset",
 ("asset","asset","blend","optimization"):"inspect_asset",
 ("optimization","optimized_asset","glb","asset"):"index_asset",
 ("optimization","optimized_asset","gltf","asset"):"index_asset",
 ("optimization","optimized_asset","fbx","asset"):"index_asset",
 ("optimization","optimized_asset","obj","asset"):"index_asset",
}
TERMINAL={"completed","failed","cancelled","needs_review"}
TRANSITIONS={"pending":{"accepted","cancelled","failed"},"accepted":{"running","failed","cancelled"},"running":TERMINAL}

def capability(resource,receiver):
    action=CAPABILITIES.get((resource["producer_studio"],resource["kind"],resource["media_format"],receiver))
    if action in ("inspect_rig","map_rig") and any(m["role"]=="dependency" for m in resource["file_set"]):
        return None # Existing native rig import copies only a self-contained GLB/FBX.
    return action

def targets(resource):
    return {studio:action for studio in STUDIOS if (action:=capability(resource,studio))}

def validate(d):
    keys(d,("schema","revision","request_id","project_id","resource","receiver","action","target","target_stamp","state","attempt","created_utc","updated_utc","result","error"))
    require(d["schema"]=="dv.handoff/v1","INVALID_SCHEMA","Handoff incompatible")
    identifier(d["request_id"]);identifier(d["project_id"]);integer(d["revision"]);integer(d["attempt"],1,100)
    require(d["state"] in set(TRANSITIONS)|TERMINAL and d["receiver"] in STUDIOS,"INVALID_SCHEMA","Estado de transferencia inválido")
    require(d["action"]==capability(d["resource"],d["receiver"]) and d["action"] is not None,"INVALID_FORMAT","Transferencia no admitida")
    require(d["target"] is None or type(d["target"]) is dict,"INVALID_SCHEMA","Destino inválido")
    require(d["result"] is None or type(d["result"]) is dict,"INVALID_SCHEMA","Recibo inválido")
    require(d["error"] is None or type(d["error"]) is dict,"INVALID_SCHEMA","Error inválido")

class Handoffs:
    def __init__(self,registry):
        self.registry=registry;self.folder=registry.root/".dvisual"/"handoffs"
    def doc(self,rid):return Document(self.folder/(identifier(rid)+".json"),validate)
    def get(self,rid):
        d=self.doc(rid).load()
        require(d["project_id"]==self.registry.open_project()["project_id"],"REVISION_CONFLICT","Transferencia de otro proyecto")
        return d
    def list(self):
        if not self.folder.exists():return []
        rows=[]
        for p in sorted(local(self.folder).glob("*.json"))[:MAX_RECORDS]:
            try:rows.append(self.get(p.stem))
            except (HubError,OSError):continue
        for i,row in enumerate(rows):
            if row["state"] not in ("accepted","running"):continue
            try:
                with lock(self.folder/(row["request_id"]+".owner"),timeout=0):
                    rows[i]=self.transition(row["request_id"],row["revision"],"needs_review" if row["state"]=="running" else "failed",error={"code":"INTERRUPTED","message":"Proceso interrumpido; revisa el proyecto nativo sin repetir automáticamente."})
            except HubError:pass
        return sorted(rows,key=lambda r:r["updated_utc"],reverse=True)
    def create(self,rid,version,receiver,target_id=None,cancel=None):
        project=self.registry.open_project();resource,paths=self.registry.resolve_resource(rid,version,cancel=cancel)
        action=capability(resource,receiver)
        require(action is not None,"INVALID_FORMAT","Formato o dependencia incompatible con el receptor")
        target=None;stamp=None
        if action!="index_asset":
            target=next((n for n in project["native_projects"] if n["id"]==target_id and n["studio_id"]==receiver),None)
            require(target is not None and target["mode"]=="managed","INVALID_REQUEST","Selecciona un proyecto nativo gestionado del receptor")
            stamp=native_stamp(resolve(self.registry.root,target["location"]),receiver)
        self.folder.mkdir(parents=True,exist_ok=True)
        with lock(self.folder/"index.lock"):
            require(sum(1 for _ in self.folder.glob("*.json"))<MAX_RECORDS,"LIMIT_EXCEEDED","Historial lleno")
            now=utc();request_id=identifier()
            d=dict(schema="dv.handoff/v1",revision=0,request_id=request_id,project_id=project["project_id"],resource=resource,
                   receiver=receiver,action=action,target=target,target_stamp=stamp,state="pending",attempt=1,created_utc=now,updated_utc=now,result=None,error=None)
            return self.doc(request_id).create(d)
    def transition(self,rid,revision,state,result=None,error=None):
        def change(d):
            require(state in TRANSITIONS.get(d["state"],set()),"REVISION_CONFLICT","Transferencia ya ejecutada o estado no permitido")
            d.update(state=state,result=result,error=error)
        return self.doc(rid).change(revision,change)
    def verify(self,d,cancel=None):
        r,paths=self.registry.resolve_resource(d["resource"]["resource_id"],d["resource"]["revision"],cancel=cancel)
        require(r==d["resource"],"REVISION_CONFLICT","Recurso modificado o relocalizado")
        target=None
        if d["target"]:
            n=next((x for x in self.registry.open_project()["native_projects"] if x["id"]==d["target"]["id"]),None)
            require(n==d["target"],"REVISION_CONFLICT","Enlace destino modificado")
            target=resolve(self.registry.root,n["location"])
            require(native_stamp(target,n["studio_id"])==d["target_stamp"],"REVISION_CONFLICT","Proyecto receptor modificado")
        return r,paths,target

def native_result(registry,d,paths,target):
    """Only the chosen receiver process imports native code."""
    r=d["resource"];primary=next(p for m,p in zip(r["file_set"],paths) if m["role"]=="primary")
    action=d["action"];token=d["request_id"].replace("-","")
    rig=next((p for m,p in zip(r["file_set"],paths) if p.name=="rig.json" and m["role"]=="sidecar"),None)
    if action in ("import_take","inspect_rig"):
        from mocap_core.animation.project import AnimationProject
        p=AnimationProject(target);before=p.snapshot();p.guard_revision(before["revision"])
        if action=="import_take":
            import numpy as np
            from mocap_core.animation.data import canonical,load_npz
            data=canonical(load_npz(primary))
            fps=float(1/np.median(np.diff(data["times_s"])))
            require(1<=fps<=240,"INVALID_FORMAT","Frecuencia de toma fuera del rango de Animation")
            take="take_"+token;clip="clip_"+token
            p.import_take(take,primary)
            p.create_clip(clip,take,name=r["name"],fps=fps)
            after=p.snapshot();evaluation=p.evaluate(clip,use_target=False,cache=False)
            require(clip in after["clips"],"IO_ERROR","Clip no confirmado")
            out={"native_id":clip,"take_id":take,"duration":after["takes"][take]["duration_s"],"fps":fps}
        else:
            proposal=p.inspect_target(primary,contract=rig)
            after=p.snapshot()
            out={"native_id":after["target"]["fingerprint"],"mapping_blocked":proposal["blocked"]}
        out.update(native_project_id=after["project_id"],native_revision=after["revision"])
    elif action in ("import_voice","map_rig"):
        from mocap_core.facial import Project, Job, api
        p=Project(target);before=p.revision;job=Job()
        if action=="import_voice":
            api.import_audio(p,primary,job=job,preserve_pcm=True)
            state=p.state();pcm=p.asset(state["assets"]["pcm"])
            require(fingerprint(pcm)["sha256"]==fingerprint(primary)["sha256"],"IO_ERROR","PCM importado no conserva su contenido")
            out={"native_id":state["assets"]["pcm"]["sha256"],"rate":r["metadata"]["rate"],"frames":r["metadata"]["frames"],"duration":state["audio_duration_s"]}
        else:
            mapping=api.map_target(p,primary,rig_json=rig,accept=False,job=job)
            state=p.state();out={"native_id":state["assets"]["mapping"]["sha256"],"mapping_status":mapping.get("status",{}),"confirmed":mapping.get("confirmed",False)}
        require(p.revision!=before,"IO_ERROR","Revisión Facial no confirmada")
        out.update(native_revision=p.revision)
    elif action=="inspect_asset":
        from optimization_core.core import Project
        p=Project(target);result=p.inspect(primary)
        state=p.snapshot()
        out={"native_id":str(result.get("source_id") or result.get("id") or result.get("source",{}).get("content_hash")),"native_project_id":state["project_id"],"native_revision":native_stamp(target,"optimization")}
        require(out["native_id"]!="None","IO_ERROR","Inspección sin identificador nativo")
    elif action=="index_asset":
        from asset_core import core
        item=core.Item(primary,length=primary.stat().st_size)
        item.info=core.legacy._read_info(item);core.legacy._classify(item)
        require(not item.info.get("error"),"INVALID_FORMAT",str(item.info.get("error")))
        out={"native_id":item.key,"native_revision":fingerprint(primary)["sha256"],"asset_kind":item.kind}
    else:raise HubError("INVALID_FORMAT","Acción no registrada")
    out["source_sha256"]=next(m["sha256"] for m in r["file_set"] if m["role"]=="primary")
    # Detect a source change after a native commit rather than rerun it.
    registry.resolve_resource(r["resource_id"],r["revision"])
    return out

def execute(registry,request_id,receiver):
    h=Handoffs(registry);d=h.get(request_id)
    with lock(h.folder/(request_id+".owner"),timeout=0):
        key=d["target"]["id"] if d["target"] else receiver
        with lock(h.folder/("receiver-"+key+".lock"),timeout=0):
            return _execute(registry,request_id,receiver)

def _execute(registry,request_id,receiver):
    h=Handoffs(registry);d=h.get(request_id)
    require(d["state"]=="pending" and d["receiver"]==receiver,"REVISION_CONFLICT","Transferencia no disponible")
    d=h.transition(request_id,d["revision"],"accepted")
    try:
        r,paths,target=h.verify(d)
    except Exception as e:
        return h.transition(request_id,d["revision"],"failed",error={"code":getattr(e,"code","IO_ERROR"),"message":str(e)[:500]})
    d=h.transition(request_id,d["revision"],"running")
    try:
        result=native_result(registry,d,paths,target)
    except Exception as e:
        # Native operations may have committed before an exception. Never replay automatically.
        return h.transition(request_id,d["revision"],"needs_review",error={"code":getattr(e,"code","IO_ERROR"),"message":str(e)[:500]})
    return h.transition(request_id,d["revision"],"completed",result=result)

def receiver_entry():
    import sys
    if len(sys.argv)!=3:raise SystemExit(2)
    registry=active_project()
    require(registry is not None,"MISSING_RESOURCE","No hay proyecto activo")
    result=execute(registry,sys.argv[1],sys.argv[2])
    return 0 if result["state"]=="completed" else 1

if __name__=="__main__":
    raise SystemExit(receiver_entry())
