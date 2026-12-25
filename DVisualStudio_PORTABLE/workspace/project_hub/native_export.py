"""Explicit native export requests. Voice has no external runtime/synthesis for finalized takes."""
from pathlib import Path
from .storage import *
from .registry import Registry,native_stamp
from .ledger import Ledger

def voice_export(reg:Registry,link_id,destination,line_ids=None,concat=False):
    from voice_core.project import Project
    from voice_core.export import export
    from .publication import _dest
    n=next((v for v in reg.open_project()["native_projects"] if v["id"]==link_id and v["studio_id"]=="voice"),None)
    require(n is not None,"MISSING_RESOURCE","Vincula el proyecto Voice")
    source=resolve(reg.root,n["location"]);dest=_dest(reg,destination)
    require(dest.is_relative_to(reg.root),"UNSAFE_PATH","Selecciona una carpeta nueva dentro de la raíz del proyecto suite")
    ledger=Ledger(reg);before=native_stamp(source,"voice")
    job=ledger.start_job("voice.native_export",[{"native_project":n["id"],"revision":before}],str(dest))
    with lock(ledger.owner_path(job["job_id"],"jobs"),timeout=0):
        job=ledger.job(job,"running")
        try:
            p=Project.open(source)
            try:manifest=export(p,dest,line_ids,concat)
            finally:p.close()
            require(native_stamp(source,"voice")==before,"REVISION_CONFLICT","El proyecto Voice cambió durante la exportación")
            record=manifest["combined"] or manifest["lines"][0]
            r=reg.register_resource(reg.open_project()["revision"],"voice_audio",dest/record["path"])
            ledger.job(job,"succeeded",result={"resource_id":r["resource_id"],"revision":r["revision"],"path":str(dest),"manifest_sha256":fingerprint(dest/"manifest.json")["sha256"]})
            return r
        except Exception as e:
            ledger.job(job,"needs_review" if dest.exists() else "failed",error={"code":getattr(e,"code","IO_ERROR"),"message":str(e)[:500]});raise

# Public capabilities are explicit. Generation never follows a target preset implicitly.
GENERATORS={"character":("glb","fbx"),"motion":("canonical",),"animation":("canonical","glb","fbx"),
            "facial":("canonical","glb","fbx"),
            "optimization":("glb","fbx","obj","blend"),
            "npc":("neutral","bundle")}

def _wait_native(core,nid,cancel):
    sent=False
    while True:
        status=core.wait_job(nid,timeout_s=.25)
        if status["state"] not in ("pending","queued","running","cancelling"):return status
        if cancel and cancel() and not sent:core.cancel_job(nid);sent=True

def generate(reg,link_id,fmt,destination,selection=None,cancel=None):
    """Run in the selected native interpreter; publish to an isolated new artifact directory."""
    from .publication import _dest,_no_replace
    import shutil,tempfile
    n=next((v for v in reg.open_project()["native_projects"] if v["id"]==link_id),None)
    require(n is not None,"MISSING_RESOURCE","Proyecto nativo no vinculado")
    require(n["mode"]=="managed","INVALID_REQUEST","La generación requiere un proyecto gestionado; los enlaces de referencia siguen intactos")
    studio=n["studio_id"];require(fmt in GENERATORS.get(studio,()),"INVALID_FORMAT","Exportador no disponible para este formato")
    source=resolve(reg.root,n["location"]);dest=_dest(reg,destination)
    require(dest.is_relative_to(reg.root),"UNSAFE_PATH","Elige una carpeta nueva dentro de la raíz suite")
    stamp=native_stamp(source,studio);ledger=Ledger(reg)
    j=ledger.start_job(studio+".native_export",[{"native_project":link_id,"revision":stamp}],str(dest))
    with lock(ledger.owner_path(j["job_id"],"jobs"),timeout=0):
        j=ledger.job(j,"running");stage=Path(tempfile.mkdtemp(prefix=".dv-native-export-",dir=dest.parent));out=stage/"artifact"
        try:
            require(not cancel or not cancel(),"CANCELLED","Exportación cancelada")
            if studio=="character":
                from character_core.api import CharacterCore
                from character_core.project import Project
                p=Project.open(source);rev=p.data["revision"];p.revision_files(rev)
                core=CharacterCore();nid=core.export_character(source,fmt,destination=out,expected_revision=rev)
                status=_wait_native(core,nid,cancel);require(status["state"]=="succeeded","EXPORT_FAILED","Character no confirmó la exportación")
                report=read(out/"export_report.json")
                require(report.get("status")=="complete" and all(x.get("redistributable") is True for x in report.get("licenses",[])),"INVALID_FORMAT","Exportación parcial o licencias de redistribución no verificadas")
                candidates=[name for name,v in report["validation"].items() if name.endswith("."+fmt) and v.get("valid")]
                require(candidates,"INVALID_FORMAT","No hay modelo validado en formato solicitado")
                primary=out.joinpath(*relative(sorted(candidates)[0]).parts);require(primary.parent==out,"UNSUPPORTED","Salida anidada: registra la exportación mediante su layout nativo en el estudio");kind="character_rig"
            elif studio=="motion":
                from mocap_core.api import MocapCore
                core=MocapCore();require(selection in [c["clip_id"] for c in core.list_clips(source)],"INVALID_REQUEST","Clip Motion inexistente")
                require(not list((source/"exports").glob(selection+".*")),"DEST_EXISTS","La toma ya fue exportada; registra la salida existente.")
                nid=core.export_animation(source,selection,None,out,fmt="canonical");status=_wait_native(core,nid,cancel)
                require(status["state"]=="succeeded","EXPORT_FAILED","Motion no confirmó exportación")
                primary=out/(selection+".motion.npz");kind="motion_take"
            elif studio=="animation":
                from mocap_core.animation import AnimationProject
                p=AnimationProject(source);require(selection in p.snapshot()["clips"],"INVALID_REQUEST","Selecciona identificador real del clip")
                reply=p.export(selection,out,fmt,cancelled=cancel or (lambda:False))
                primary=next(Path(f) for f in reply["files"] if f.endswith(".motion.npz" if fmt=="canonical" else "."+fmt))
                kind="animation_clip"
            elif studio=="facial":
                from mocap_core.facial import Project,api,Job
                p=Project(source);require("evaluated" in p.state()["assets"],"INVALID_REQUEST","Evalúa primero en Facial")
                class BridgeJob(Job):
                    def cancelled(self):return super().cancelled() or bool(cancel and cancel())
                api.export(p,out,format=fmt,job=BridgeJob())
                primary=out/("curves.npz" if fmt=="canonical" else "performance."+fmt)
                require(primary.is_file(),"INVALID_FORMAT","Formato pedido no generado; no se acepta fallback silencioso")
                kind="facial_output"
            elif studio=="optimization":
                from optimization_core.core import Project
                p=Project(source);result=p.get_result(selection)
                reply=p.export(result,fmt,destination=out,cancelled=cancel or (lambda:False))
                primary=out/next(x["path"] for x in reply["files"] if x["path"].endswith("."+fmt))
                kind="optimized_asset"
            else:
                from npc_drawer.core.storage import Project
                from npc_drawer.core.errors import Job
                from npc_drawer.exporters.neutral import export_neutral_map,read_neutral_map
                from npc_drawer.exporters.package import export_bundle,read_bundle
                d=Project(source).load()
                if fmt=="neutral":export_neutral_map(d,out,Job(cancel=cancel));read_neutral_map(out)
                else:export_bundle(d,out,production=True,accept_warnings=False,job=Job(cancel=cancel));read_bundle(out)
                primary=out/"map.json";kind="npc_bundle"
            require(native_stamp(source,studio)==stamp,"REVISION_CONFLICT","Proyecto nativo modificado durante la exportación")
            require(not cancel or not cancel(),"CANCELLED","Exportación cancelada")
            require(primary.is_file(),"MISSING_RESOURCE","Exportador no entregó archivo principal")
            # Native exporters return approved output directory; never enumerate source trees.
            rel=primary.relative_to(out);files=[]
            for p in out.rglob("*"):
                local(p)
                if p.is_file() and p.suffix!=".log" and p!=primary:files.append(p.relative_to(out))
            require(len(files)<MAX_MEMBERS,"LIMIT_EXCEEDED","Demasiados archivos en exportación nativa")
            _dest(reg,dest);_no_replace(out,dest);sync_dir(dest.parent)
            register_extras=[dest/f for f in files] if studio in ("animation","facial","character","motion") else []
            rec=reg.register_resource(reg.open_project()["revision"],kind,dest/rel,sidecars=register_extras,native_id=n["native_id"],origin_revision=stamp)
            ledger.job(j,"succeeded",result={"resource_id":rec["resource_id"],"revision":rec["revision"],"path":str(dest)})
            return rec
        except Exception as e:
            ledger.job(j,"needs_review" if dest.exists() else "cancelled" if getattr(e,"code",None)=="CANCELLED" else "failed",error={"code":getattr(e,"code","IO_ERROR"),"message":str(e)[:500]});raise
        finally:shutil.rmtree(stage)
if __name__=="__main__":
    import sys,json
    from .registry import active_project
    request=decode(sys.argv[1].encode("utf8"));keys(request,("link_id","format","destination","selection","cancel_token"))
    r=active_project();require(r is not None,"MISSING_RESOURCE","Proyecto activo ausente")
    control=local(r.root/".dvisual"/"controls"/(identifier(request["cancel_token"])+".cancel"))
    print(json.dumps(generate(r,request["link_id"],request["format"],request["destination"],request["selection"],control.exists),ensure_ascii=False))
