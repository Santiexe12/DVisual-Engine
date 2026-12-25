"""API O1. El host solo usa stdlib; NumPy vive dentro del Blender existente."""
from __future__ import annotations
from pathlib import Path
from uuid import uuid4
import shutil,time,os
from .errors import OptimizationError,require
from .util import *
from . import sources,profiles,runner
from .contracts import validate_schema

VERSION="0.1.0"
def _id():return uuid4().hex
def _hex(s):return isinstance(s,str) and len(s)==64 and all(c in "0123456789abcdef" for c in s)
def _uuid(s):return isinstance(s,str) and len(s)==32 and all(c in "0123456789abcdef" for c in s)
def _engine_hash():
    base=Path(__file__).resolve().parent
    tracked=[(p.relative_to(base).as_posix(),sha(p)) for p in sorted(base.rglob("*.py")) if p.relative_to(base).parts[0] not in ("editor", "studio.py", "preview.py") and p.name!="preview_worker.py"]
    for name in ("audit.py","optimize.py","shading.py","rigging.py","common.py","parts.py","humanoid.py","naming.py"):
        p=runner.SUITE/"character_core"/"src"/"character_core"/"workers"/name;tracked.append(("character/"+name,sha(p)))
    for name in ("gltf_check.py",):
        p=runner.SUITE/"character_core"/"src"/"character_core"/"export"/name;tracked.append(("character/"+name,sha(p)))
    tracked.extend(("schema/"+p.name,sha(p)) for p in sorted((base.parents[1]/"schemas").glob("*.json")))
    tracked.append(("motion/blender_runner.py",sha(runner.SUITE/"multicam_mocap_core"/"src"/"mocap_core"/"export"/"blender_runner.py")))
    return digest(tracked)
def _verified_hash(data,key):
    require(isinstance(data,dict) and _hex(data.get(key)) and digest({k:v for k,v in data.items() if k!=key})==data[key],"INVALID_CONTRACT",f"Hash {key} inválido")
def _progress(progress,phase,value):progress(phase,max(0.,min(1.,float(value))))
class Project:
    def __init__(self,root,create=False):
        self.root=Path(root).absolute()
        require(not any(p.is_symlink() for p in (self.root,*self.root.parents)),"UNSAFE_PATH","Proyecto enlazado")
        self.root=self.root.resolve();self.file=self.root/"project.json"
        if create:
            self.root.mkdir(parents=True,exist_ok=True)
            with lock(safe(self.root,".optimization.lock")):
                if not self.file.exists():
                    require(not any(x.name!=".optimization.lock" for x in self.root.iterdir()),"PROJECT_EXISTS","Usa una carpeta vacía para proyecto")
                    for d in ("sources","reports","jobs","results","exports"): (self.root/d).mkdir()
                    write(self.file,dict(schema_version="1.0",kind="OptimizationProject",project_id=_id(),sources={},reports={},results={}))
        self.snapshot()
        for name in ("sources","reports","jobs","results","exports"):
            require(safe(self.root,name).is_dir(),"PROJECT_INVALID","Falta carpeta de proyecto",folder=name)
    @classmethod
    def create(cls,root):return cls(root,True)
    def snapshot(self):
        require(not self.file.is_symlink() and self.file.is_file(),"PROJECT_MISSING","No existe project.json. Usa init.")
        p=validate_schema("project",read(self.file))
        require(isinstance(p,dict) and p.get("schema_version")=="1.0" and p.get("kind")=="OptimizationProject" and _uuid(p.get("project_id")) and all(isinstance(p.get(k),dict) for k in ("sources","reports","results")),"PROJECT_INVALID","Contrato project.json inválido")
        return p
    def _recover(self):
        # Called only under OS lock: a running journal cannot belong to a live writer.
        project=self.snapshot();changed=False
        for j in (self.root/"jobs").iterdir():
            if j.is_symlink() or not j.is_dir() or not _uuid(j.name):continue
            f=j/"job.json"
            if f.is_file():
                data=read(f)
                if data.get("state")=="running":
                    # The process may have died after atomic directory rename but before the index update.
                    # Unindexed results are never advertised; keep them for forensic recovery.
                    final=safe(self.root,"results/"+j.name)
                    if data.get("kind")=="optimize" and (final/"result.json").is_file():
                        try:
                            result=read(final/"result.json");_verified_hash(result,"result_hash");verify(final,result["files"]);self._source(result["source"])
                            require(result["id"]==j.name and result["state"]=="ready" and result["validation"]["valid"],"INVALID_RESULT","Resultado de recuperación inválido")
                            key=digest([result["source"]["content_hash"],result["engine_hash"],result["blender_version"],result["plan"]["plan_hash"]])
                            project["results"][key]=j.name;changed=True
                            write(f,{**data,"state":"succeeded","result":j.name,"recovered":True})
                            continue
                        except (OptimizationError,KeyError,TypeError):pass
                    write(f,{**data,"state":"interrupted","message":"El proceso anterior no terminó; repetir trabajo si procede."})
        if changed:write(self.file,project)
    def _job(self,kind):
        jid=_id();path=safe(self.root,"jobs/"+jid);path.mkdir()
        (path/"staging").mkdir();write(path/"job.json",dict(schema_version="1.0",id=jid,kind=kind,state="running"))
        return jid,path
    def _finish(self,path,state,**extra):
        f=path/"job.json";write(f,{**read(f),"state":state,**extra})
    def _source(self,record):
        validate_schema("source",record);_verified_hash(record,"record_hash")
        require(record["content_hash"]==digest(record["files"]) and any(r["path"]==record["name"] and r["sha256"]==record["source_hash"] for r in record["files"]),"INVALID_CONTRACT","Fuente/hash incoherentes")
        root=safe(self.root,"sources/"+record["content_hash"])
        verify(root,record["files"])
        return root
    def inspect(self,source,options=None,progress=lambda phase,value:None,cancelled=lambda:False):
        opts=dict(options or {});require(set(opts)<= {"blender","timeout","force"},"INVALID_OPTIONS","Opciones de inspección desconocidas")
        exe,bv=runner.blender(opts.get("blender",""));engine=_engine_hash()
        with lock(safe(self.root,".optimization.lock")):
            self._recover();checkpoint(cancelled)
            record,original=sources.dependencies(source)
            record["record_hash"]=digest(record);key=digest([record["content_hash"],engine,bv])
            data=self.snapshot();cache=data["reports"].get(key)
            if cache and not opts.get("force"):
                self._source(data["sources"][record["content_hash"]])
                report=read(safe(self.root,cache))
                validate_schema("report",report);_verified_hash(report,"report_hash")
                require(report["source"]["content_hash"]==record["content_hash"] and report["engine_hash"]==engine and report["blender_version"]==bv,"INVALID_CACHE","Informe no corresponde a la fuente")
                _progress(progress,"cache_inspection",1)
                return report
            jid,job=self._job("inspect")
            try:
                start=time.monotonic()
                root=safe(self.root,"sources/"+record["content_hash"])
                if root.exists():verify(root,record["files"])
                else:
                    require(shutil.disk_usage(self.root).free>sum(x["bytes"] for x in record["files"])+64*1024**2,"DISK_SPACE","Espacio insuficiente para copiar fuente")
                    staging=job/"staging"/"source";sources.copy_source(record,original,staging,cancelled)
                    os.replace(staging,root)
                with runner.safe_temp() as d:
                    temp=Path(d);src=temp/"source";sources.copy_source(record,root,src,cancelled)
                    r=runner.execute(exe,{"op":"inspect","source":str(src/record["name"]),"source_root":str(src)},temp,job/"blender.log",progress,cancelled,opts.get("timeout",1800))
                checkpoint(cancelled)
                report={"schema_version":"1.0","kind":"AssetReport","source":record,"engine_version":VERSION,
                        "engine_hash":engine,"blender_version":bv,**r,"elapsed_s":round(time.monotonic()-start,3)}
                report["report_hash"]=digest(report);validate_schema("report",report)
                report_path="reports/"+key+".json";write(safe(self.root,report_path),report)
                data["sources"][record["content_hash"]]=record;data["reports"][key]=report_path;write(self.file,data)
                self._finish(job,"succeeded",report=report_path);return report
            except BaseException as e:
                self._finish(job,"cancelled" if getattr(e,"code",None)=="CANCELLED" or isinstance(e,KeyboardInterrupt) else "failed",message=str(e));raise
    def plan(self,report,profile,overrides=None):
        validate_schema("report",report);_verified_hash(report,"report_hash")
        require(report.get("kind")=="AssetReport","INVALID_REPORT","No es AssetReport")
        self._source(report["source"])
        return profiles.build(report,profile,overrides)
    def optimize(self,report,plan,*,options=None,progress=lambda phase,value:None,cancelled=lambda:False):
        validate_schema("report",report);validate_schema("plan",plan);_verified_hash(report,"report_hash");_verified_hash(plan,"plan_hash")
        require(plan.get("kind")=="Plan" and plan["report_hash"]==report["report_hash"] and plan["source_hash"]==report["source"]["content_hash"],"STALE_PLAN","El plan no corresponde al informe")
        recomputed=profiles.build(report,plan["profile"],plan.get("overrides",{}))
        require(plan==recomputed,"INVALID_PLAN","El plan no coincide con sus parámetros validados")
        opts=dict(options or {});require(set(opts)<={"blender","timeout","force"},"INVALID_OPTIONS","Opción de trabajo desconocida")
        exe,bv=runner.blender(opts.get("blender",""));engine=_engine_hash()
        require(report["engine_hash"]==engine and report["blender_version"]==bv,"STALE_REPORT","Versión del motor o Blender cambió; vuelve a inspeccionar")
        record=report["source"]
        with lock(safe(self.root,".optimization.lock")):
            self._recover();checkpoint(cancelled);root=self._source(record);data=self.snapshot()
            key=digest([record["content_hash"],engine,bv,plan["plan_hash"]])
            if not opts.get("force") and key in data["results"]:
                result=self.get_result(data["results"][key]);self.validate(result)
                _progress(progress,"cache_result",1);return result
            jid,job=self._job("optimize")
            try:
                start=time.monotonic()
                with runner.safe_temp() as d:
                    temp=Path(d);src=temp/"source";sources.copy_source(record,root,src,cancelled)
                    output=temp/"output";output.mkdir()
                    reply=runner.execute(exe,{"op":"optimize","source":str(src/record["name"]),"source_root":str(src),
                        "plan":plan,"report":report,"output":str(output)},temp,job/"blender.log",progress,cancelled,opts.get("timeout",1800))
                    checkpoint(cancelled)
                    require(reply.get("validation",{}).get("valid") is True,"VALIDATION_FAILED","No se publica un resultado no válido")
                    staged=job/"staging"/"result";shutil.copytree(output,staged)
                verify(root,record["files"]);checkpoint(cancelled)
                if any(r["path"]=="rig.json" for r in record["files"]):
                    shutil.copyfile(root/"rig.json",staged/"rig_source.json")
                    # Do not claim Character semantics without exact exported bone/parent match.
                    _refresh_rig_contract(root/"rig.json",staged,reply)
                if any(r["path"]=="CREDITS.md" for r in record["files"]):shutil.copyfile(root/"CREDITS.md",staged/"CREDITS.md")
                artifacts=inventory(staged)
                result={"schema_version":"1.0","kind":"Result","id":jid,"state":"ready","profile":plan["profile"],"source":record,
                        "plan":plan,"engine_version":VERSION,"engine_hash":engine,"blender_version":bv,**reply,
                        "elapsed_s":round(time.monotonic()-start,3),"files":artifacts}
                result["result_hash"]=digest(result);validate_schema("result",result);write(staged/"result.json",result)
                verify(staged,artifacts);checkpoint(cancelled)
                final=safe(self.root,"results/"+jid);os.replace(staged,final)
                data["results"][key]=jid;write(self.file,data)
                self._finish(job,"succeeded",result=jid);return result
            except BaseException as e:
                self._finish(job,"cancelled" if getattr(e,"code",None)=="CANCELLED" or isinstance(e,KeyboardInterrupt) else "failed",message=str(e));raise
    def get_result(self,result_id):
        require(_uuid(result_id),"INVALID_RESULT","ID de resultado inválido")
        return read(safe(self.root,"results/"+result_id+"/result.json"))
    def validate(self,result,source_contract=None,thresholds=None):
        validate_schema("result",result);_verified_hash(result,"result_hash")
        require(result.get("kind")=="Result" and result.get("state")=="ready" and _uuid(result.get("id")),"INVALID_RESULT","Resultado no listo")
        root=safe(self.root,"results/"+result["id"])
        stored=read(root/"result.json");require(stored==result,"INVALID_RESULT","Resultado no coincide con índice guardado")
        verify(root,result["files"]);self._source(result["source"])
        require({x["path"]:x for x in inventory(root)}=={x["path"]:x for x in [*result["files"],dict(path="result.json",sha256=sha(root/"result.json"),bytes=(root/"result.json").stat().st_size)]},"HASH_MISMATCH","Resultado contiene archivos no declarados")
        findings=dict(result["validation"]);findings["hashes_verified"]=True
        if source_contract is not None:
            require(isinstance(source_contract,dict) and source_contract.get("content_hash")==result["source"]["content_hash"],"SOURCE_CONTRACT","Contrato de origen distinto")
        if thresholds:
            require(isinstance(thresholds,dict) and set(thresholds)<={"p95_relative","p99_relative","max_relative"},"INVALID_THRESHOLDS","Tolerancias desconocidas")
            problems=[]
            for level in result["levels"]:
                for row in level["objects"]:
                    q=row.get("quality",{})
                    for k,v in thresholds.items():
                        require(finite_number(v,0.,.5),"INVALID_THRESHOLDS","Tolerancia inválida",field=k)
                        if q.get(k,0)>v:problems.append(dict(level=level["lod"],id=row["id"],metric=k,value=q[k],limit=v))
            findings["threshold_failures"]=problems;findings["valid"]=findings["valid"] and not problems
        return findings
    def export(self,result,format=None,layout="files",destination=None,progress=lambda phase,value:None,cancelled=lambda:False):
        require(layout=="files","UNSUPPORTED_LAYOUT","O1 usa un archivo por LOD; no se superponen niveles")
        require(self.validate(result)["valid"],"VALIDATION_FAILED","Resultado bloqueado")
        formats=result["plan"]["settings"]["formats"]
        require(format is None or format in formats,"FORMAT_NOT_AVAILABLE","Formato no generado; vuelve a procesar con ese formato")
        destination=Path(destination or self.root/"exports"/result["id"]).absolute()
        require(not any(p.is_symlink() for p in (destination,*destination.parents)),"UNSAFE_PATH","Destino enlazado")
        require(not destination.exists(),"DEST_EXISTS","Elige una carpeta nueva; no se sobrescriben archivos")
        src=safe(self.root,"results/"+result["id"]);dest=destination.resolve()
        require(not dest.is_relative_to(self.root/"sources") and not dest.is_relative_to(self.root/"results") and not dest.is_relative_to(self.root/"jobs"),"UNSAFE_PATH","Destino dentro de datos inmutables")
        dest.parent.mkdir(parents=True,exist_ok=True)
        with lock(safe(self.root,".optimization.lock")):
            stage=dest.parent/(".dvisual-export-"+_id());stage.mkdir()
            try:
                rows=[]
                for r in result["files"]:
                    rel=r["path"]
                    # each format sits in its own folder; reports/provenance at root.
                    if format and rel.split("/")[0] in ("glb","fbx","obj","blend") and rel.split("/")[0]!=format:continue
                    checkpoint(cancelled);target=safe(stage,rel);target.parent.mkdir(parents=True,exist_ok=True);copy_file(safe(src,rel),target,cancelled);rows.append(r)
                verify(stage,rows)
                package_levels=result["levels"]
                if format:
                    package_levels=[{**l,"exports":[e for e in l["exports"] if e["format"]==format]} for l in package_levels]
                    lods=read(stage/"lod_manifest.json")
                    for l in lods["levels"]:l["files"]=[f for f in l["files"] if f.startswith(format+"/")]
                    write(stage/"lod_manifest.json",lods)
                    rows=inventory(stage)
                manifest=dict(schema_version="1.0",kind="Manifest",engine_version=VERSION,blender_version=result["blender_version"],
                   source_hash=result["source"]["source_hash"],source_content_hash=result["source"]["content_hash"],source=result["source"],
                   profile=result["profile"],settings=result["plan"]["settings"],result_hash=result["result_hash"],format=format or "all",
                   levels=package_levels,validation=result["validation"],files=rows)
                manifest["package_bytes"]=sum(r["bytes"] for r in rows);validate_schema("manifest",manifest);write(stage/"manifest.json",manifest)
                require(not dest.exists(),"DEST_EXISTS","Destino ya existe")
                checkpoint(cancelled);os.replace(stage,dest);_progress(progress,"export",1);return manifest
            finally:
                if stage.exists():shutil.rmtree(stage)
def _refresh_rig_contract(original,staged,reply):
    try:
        old=read(original);fresh=read(staged/"rig_LOD0.json")
        semantic=old.get("semantic",{})
        bones=old.get("bones",[])
        if not isinstance(semantic,dict) or not isinstance(bones,list) or len(fresh["rigs"])!=1:return
        rig=fresh["rigs"][0];now={b["name"]:b for b in rig["bones"]};previous={b["name"]:b for b in bones}
        if set(now)!=set(previous) or any(now[n]["parent"]!=previous[n].get("parent") for n in now) or not set(semantic.values())<=set(now):return
        back={v:k for k,v in semantic.items()}
        updated=[]
        for b in rig["bones"]:
            n=b["name"];oldb=previous[n]
            updated.append({**b,"semantic_id":back.get(n),"mixamo_alias":oldb.get("mixamo_alias"),"rotation_limits":oldb.get("rotation_limits")})
        # All mesh dependent values recalculated from the derived level.
        data=dict(schema_version="1.0",profile=old.get("profile","external"),unit="m" if fresh["unit"].get("known") and fresh["unit"].get("scale_length")==1 else "unknown",
          space="Blender: matrices de reposo en espacio del esqueleto +Z arriba",rotation_convention="matrices 4x4 por filas",
          semantic=semantic,bones=updated,morph_targets=fresh["morphs"],clips=[c["name"] for c in fresh["clips"]],
          weights=fresh["weights"],source_contract_sha256=sha(original),note="Semántica original conservada tras comprobar nombres/parents; pesos y morphs recalculados. rig_source.json es procedencia.")
        write(staged/"rig.json",data)
        reply["validation"]["character_rig_contract"]="rig.json actualizado; rig_source.json conserva el original"
    except (OptimizationError,KeyError,TypeError,AttributeError,ValueError):
        reply["validation"]["character_rig_contract"]="Solo procedencia; rig_LOD0.json es contrato genérico medido."
def inspect(source,options=None,*,project,progress=lambda phase,value:None,cancelled=lambda:False):
    return Project(project).inspect(source,options,progress,cancelled)
def plan(report,profile,overrides=None):return profiles.build(report,profile,overrides)
def optimize(source,plan,output_dir,progress=lambda phase,value:None,cancelled=lambda:False,*,project,report,options=None):
    # Source can be a path to original or the content hash; reject a changed original.
    if source!=report["source"]["content_hash"]:
        record,_=sources.dependencies(source);require(record["content_hash"]==report["source"]["content_hash"],"SOURCE_CHANGED","Fuente cambió desde inspección")
    p=Project(project);r=p.optimize(report,plan,options=options,progress=progress,cancelled=cancelled)
    if output_dir is not None:p.export(r,destination=output_dir,progress=progress,cancelled=cancelled)
    return r
def validate(result,source_contract=None,thresholds=None,*,project):return Project(project).validate(result,source_contract,thresholds)
def export(result,format,layout,destination,*,project):return Project(project).export(result,format,layout,destination)
