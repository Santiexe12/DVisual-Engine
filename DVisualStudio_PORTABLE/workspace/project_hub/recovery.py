"""Native verification; reopening is explicit and never rewrites a native pointer."""
from pathlib import Path
from .storage import *
from .ledger import Ledger,current_checkpoint

def verify_candidate(row):
    studio=row["studio"];p=local(row["native"]);saved=row["saved"]
    require(saved is not None,"UNSUPPORTED","Solo contexto; abre el flujo nativo para revisar.")
    require(current_checkpoint(studio,p)==saved,"REVISION_CONFLICT","El último puntero cambió; verifica en el estudio nativo.")
    if studio=="animation":
        from mocap_core.animation import AnimationProject
        native=AnimationProject(p);d=native.snapshot()
        for clip in d["clips"].values():
            require(isinstance(clip,dict),"INVALID_FORMAT","Clip inválido")
        for t in d["takes"].values():
            source=local(p.joinpath(*relative(t["path"]).parts));require(source.is_file(),"MISSING_RESOURCE","Toma ausente")
        rev=d["revision"]
    elif studio=="facial":
        from mocap_core.facial import Project
        native=Project(p);state=native.state()
        for ref in state["assets"].values():native.asset(ref)
        rev=native.revision
    elif studio=="voice":
        from voice_core.project import Project,safe
        from voice_core.audio import inspect
        native=Project.open(p)
        try:
            for line in native.lines:
                if line.get("status")=="ready":
                    take=native.current_take(line);require(take is not None,"MISSING_RESOURCE","Falta una toma actual")
                    media=safe(p,take["path"]);require(fingerprint(media)["sha256"]==take["sha256"],"REVISION_CONFLICT","Toma modificada");inspect(media)
            rev=saved["sha256"]
        finally:native.close()
    elif studio=="npc":
        from npc_drawer.core.storage import Project
        rev=Project(p).load().data["revision"]
    elif studio=="optimization":
        from optimization_core.core import Project
        native=Project(p);d=native.snapshot()
        for entry in d["results"].values():
            # Do not recover or rerun jobs. Native result validation is explicit.
            if isinstance(entry,str):
                result=native.get_result(entry);require(native.validate(result)["valid"],"INVALID_FORMAT","Resultado Optimization no válido")
        rev=saved["sha256"]
    elif studio=="motion":
        from mocap_core.session import Session
        native=Session(p);rev=native.data["state"]
    elif studio=="character":
        from character_core.project import Project
        native=Project.open(p);rev=native.data["revision"]
        if rev:native.revision_files(rev)
    else:raise HubError("UNSUPPORTED","Revisión disponible únicamente en la herramienta nativa")
    require(current_checkpoint(studio,p)==saved,"REVISION_CONFLICT","Cambió durante la verificación")
    return {"studio":studio,"path":str(p),"native_revision":str(rev),"checkpoint":saved}

def npc_candidates(row):
    from npc_drawer.core.storage import Project
    require(row["studio"]=="npc","INVALID_REQUEST","No es NPC")
    p=Project(local(row["native"]))
    return {"token":p.token(),"candidates":p.recover()}

def npc_restore(row,revision,token):
    from npc_drawer.core.storage import Project
    p=Project(local(row["native"]));require(p.token()==token,"REVISION_CONFLICT","Puntero NPC cambiado")
    try:p.load();valid=True
    except Exception:valid=False
    if valid:p.restore(revision,token)
    else:p.recover_revision(revision,token)
    return {"revision":p.load().data["revision"],"token":p.token()}

def motion_recover(row):
    from mocap_core.api import MocapCore
    require(row["studio"]=="motion","INVALID_REQUEST","No es Motion")
    require(current_checkpoint("motion",row["native"])==row["saved"],"REVISION_CONFLICT","Sesión Motion cambió")
    return MocapCore().recover(row["native"])

if __name__=="__main__":
    import sys,json
    from .registry import active_project
    r=active_project();require(r is not None,"MISSING_RESOURCE","Proyecto activo ausente")
    row=Ledger(r).doc("sessions",sys.argv[1]).load()
    require(row["state"]=="interrupted","INVALID_REQUEST","Solo recuperación explícita de una sesión interrumpida")
    mode=sys.argv[2] if len(sys.argv)>2 else "verify"
    if mode=="verify":out=verify_candidate(row)
    elif mode=="npc-list":out=npc_candidates(row)
    elif mode=="npc-restore":out=npc_restore(row,int(sys.argv[3]),None if sys.argv[4]=="none" else sys.argv[4])
    elif mode=="motion-recover":out=motion_recover(row)
    else:raise HubError("INVALID_REQUEST","Acción de recuperación inválida")
    print(json.dumps(out,ensure_ascii=False))
