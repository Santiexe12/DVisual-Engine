"""O2 project ledger, serial jobs, folders, and batch export. No GUI dependency."""
from __future__ import annotations
import copy, hashlib, os, re, threading, queue, time
from pathlib import Path
from .core import Project,_engine_hash,_verified_hash
from .errors import OptimizationError,require
from . import profiles,runner
from .util import read,write,safe,checkpoint,lock,sha
from .contracts import validate_schema

EXT={".glb",".gltf",".fbx",".obj",".blend"}
LIMIT=512

def scan(folder,recursive=True):
    folder=Path(folder).absolute()
    require(folder.is_dir() and not any(p.is_symlink() for p in (folder,*folder.parents)),"UNSAFE_PATH","Elige una carpeta real")
    result=[]
    for base,dirs,files in os.walk(folder,followlinks=False):
        dirs[:]=sorted(d for d in dirs if recursive and not (Path(base)/d).is_symlink() and not (Path(base)/d/"project.json").exists())
        for name in sorted(files):
            p=Path(base)/name
            if p.suffix.lower() in EXT and not p.is_symlink() and p.is_file():
                result.append((p,p.relative_to(folder).as_posix()))
                require(len(result)<=LIMIT,"BATCH_LIMIT",f"Máximo {LIMIT} activos por selección")
    return sorted(result,key=lambda x:(x[1].casefold(),x[1]))

def slug(name):
    s=re.sub(r'[^\w.-]+','_',name,flags=re.UNICODE).strip(' ._')[:64]
    return s or "activo"

class Studio:
    def __init__(self,root,create=False):
        self.project=Project(root,create);self.root=self.project.root
        self.file=safe(self.root,"editor.json")
        self.assets={}
        self.blender=""
        if self.file.exists():
            data=read(self.file);require(data.get("version")==1 and isinstance(data.get("assets"),dict),"EDITOR_INVALID","Registro O2 inválido")
            self.assets=data["assets"];self.blender=data.get("blender","")
            for key,a in self.assets.items():
                require(re.fullmatch(r"[0-9a-f]{20}",key) and isinstance(a,dict) and a.get("id")==key,"EDITOR_INVALID","Entrada inválida")
                if a.get("state")=="processing":a.update(state="interrupted",error="Trabajo anterior interrumpido")
        else:
            # Reopen a CLI project without requiring the original external files.
            snap=self.project.snapshot()
            for location in snap["reports"].values():
                r=read(safe(self.root,location)); rec=r["source"]
                p=safe(self.root,"sources/"+rec["content_hash"]+"/"+rec["name"])
                a=self.add(p,rec["name"]);a["report"]=location;a["state"]="inspected"
                choices=[self.project.get_result(i) for i in snap["results"].values()]
                choices=[x for x in choices if x["source"]["content_hash"]==rec["content_hash"] and x["plan"]["report_hash"]==r["report_hash"]]
                if choices:
                    x=max(choices,key=lambda x:(safe(self.root,"results/"+x["id"]+"/result.json").stat().st_mtime_ns,x["id"]))
                    a.update(result=x["id"],profile=x["profile"],overrides=x["plan"]["overrides"],state="ready")
            self.save()
    def save(self):
        write(self.file,dict(version=1,blender=self.blender,assets=self.assets))
    def add(self,path,relative=None,profile="mobile_balanced",overrides=None,*,save=True):
        p=Path(path).absolute()
        require(p.suffix.lower() in EXT and p.is_file() and not any(x.is_symlink() for x in (p,*p.parents)),"UNSAFE_PATH","Archivo no compatible o enlazado")
        key=hashlib.sha256(os.path.normcase(str(p)).encode()).hexdigest()[:20]
        if key not in self.assets:
            require(len(self.assets)<LIMIT,"BATCH_LIMIT",f"Máximo {LIMIT} activos")
            self.assets[key]=dict(id=key,source=str(p),relative=relative or p.name,profile=profile,overrides=copy.deepcopy(overrides or {}),state="pending",report=None,result=None,error="")
        if save:self.save()
        return self.assets[key]
    def add_folder(self,folder,recursive=True,profile="mobile_balanced",overrides=None):
        require(not Path(folder).resolve().is_relative_to(self.root),"UNSAFE_PATH","No escanear la carpeta del proyecto")
        items=scan(folder,recursive)
        out=[self.add(p,r,profile,overrides,save=False) for p,r in items if not p.is_relative_to(self.root)]
        self.save();return out
    def report(self,a):
        location=a.get("report")
        if not location:return None
        require(location in self.project.snapshot()["reports"].values(),"INVALID_REPORT","Informe no indexado")
        r=read(safe(self.root,location));validate_schema("report",r);_verified_hash(r,"report_hash");return r
    def result(self,a):
        return self.project.get_result(a["result"]) if a.get("result") else None
    def plan(self,a):
        r=self.report(a)
        return profiles.build(r,a["profile"],a["overrides"]) if r else None
    def set_options(self,a,profile,overrides):
        profiles.resolve(profile,overrides)
        if self.report(a):profiles.build(self.report(a),profile,overrides)
        a.update(profile=profile,overrides=copy.deepcopy(overrides))
        if a.get("result") and a["state"] in ("ready","dirty","inspected"):
            a["state"]="ready" if self.current(a) else "dirty"
        self.save()
    def current(self,a,result=None):
        result=result or self.result(a);plan=self.plan(a)
        return bool(result and plan and result["plan"]["plan_hash"]==plan["plan_hash"] and result["validation"]["valid"])
    def inspect(self,a,progress,cancelled,refresh=False):
        prev=self.report(a)
        # Immutable snapshots by default; explicit reload uses the external original.
        if prev and not refresh:
            record=prev["source"];p=self.project._source(record)/record["name"]
        else:p=Path(a["source"])
        r=self.project.inspect(p,{"blender":self.blender},progress,cancelled)
        a["report"]=next(v for v in self.project.snapshot()["reports"].values() if read(safe(self.root,v))["report_hash"]==r["report_hash"])
        # New source may have changed the list of parts.
        ids={m["id"] for m in r["meshes"]};o=a["overrides"]
        if "protected" in o:o["protected"]=[k for k in o["protected"] if k in ids]
        for k in ("importance","object_targets"):
            if k in o:o[k]={i:v for i,v in o[k].items() if i in ids}
        a.update(state="inspected",error="");self.save();return r
    def run(self,ids,mode,progress,cancelled):
        require(mode in ("inspect","reload","process","retry"),"INVALID_JOB","Trabajo desconocido")
        summary=[]
        for i,key in enumerate(ids):
            if cancelled():break
            a=self.assets[key];actual=a.get("last_mode","process") if mode=="retry" else mode
            a.update(state="processing",error="",last_log="",last_mode=actual);self.save()
            def tick(phase,value):
                progress(key,phase,value,(i+value)/max(1,len(ids)))
            try:
                r=self.report(a)
                needs=actual!="process" or not r or r["engine_hash"]!=_engine_hash() or r["blender_version"]!=runner.blender(self.blender)[1]
                if needs:
                    r=self.inspect(a,lambda ph,v:tick(ph,v*.25 if actual=="process" else v),cancelled,refresh=actual=="reload")
                if actual=="process":
                    plan=self.project.plan(r,a["profile"],a["overrides"])
                    result=self.project.optimize(r,plan,options={"blender":self.blender},progress=lambda ph,v:tick(ph,.25+.75*v if needs else v),cancelled=cancelled)
                    require(self.project.validate(result)["valid"],"VALIDATION_FAILED","Resultado no válido")
                    a.update(result=result["id"],state="ready")
                if actual!="process" and self.current(a):a["state"]="ready"
                a["error"]="";summary.append((key,a["state"],""))
            except Exception as e:
                a.update(state="cancelled" if getattr(e,"code","")=="CANCELLED" else "failed",error=str(e))
                candidates=sorted((self.root/"jobs").glob("*/job.json"),key=lambda x:x.stat().st_mtime,reverse=True)
                for file in candidates:
                    try:
                        if read(file).get("message")==str(e) and (file.parent/"blender.log").is_file():
                            a["last_log"]=(file.parent/"blender.log").relative_to(self.root).as_posix();break
                    except Exception:pass
                summary.append((key,a["state"],str(e)))
            self.save();progress(key,a["state"],1,(i+1)/max(1,len(ids)))
            if cancelled():break
        return summary
    def retry_ids(self):
        return [k for k,a in self.assets.items() if a["state"]=="failed"]
    def export(self,ids,destination,fmt,structure,progress,cancelled):
        dest=Path(destination).absolute()
        require(not dest.exists() and not any(p.is_symlink() for p in (dest,*dest.parents)),"DEST_EXISTS","Elige una carpeta nueva sin enlaces")
        require(not dest.is_relative_to(self.root/"sources") and not dest.is_relative_to(self.root/"results") and not dest.is_relative_to(self.root/"jobs"),"UNSAFE_PATH","Destino dentro de datos protegidos")
        dest.mkdir(parents=True)
        summary=[]
        for i,key in enumerate(ids):
            if cancelled():break
            a=self.assets[key]
            try:
                result=self.result(a)
                require(self.current(a,result),"STALE_RESULT","Procesa el plan actual antes de exportar")
                parts=Path(a["relative"]).parts
                parent=Path(*[slug(x) for x in parts[:-1] if x not in ("/","..",".")]) if structure else Path()
                target=safe(dest,(parent/(slug(Path(a["relative"]).stem)+"_"+key[:12])).as_posix())
                manifest=self.project.export(result,format=fmt,destination=target,progress=lambda ph,v:progress(key,ph,v,(i+v)/len(ids)),cancelled=cancelled)
                summary.append(dict(id=key,status="exported",path=target.relative_to(dest).as_posix(),package_bytes=manifest["package_bytes"]))
            except Exception as e:summary.append(dict(id=key,status="cancelled" if cancelled() else "failed",error=str(e)))
            progress(key,"export",1,(i+1)/len(ids))
        guide=dest/"LEEME_MOTOR.md"
        guide.write_text("""# D’Visual — integrar resultados 3D
- Cada carpeta de activo tiene manifest.json con hashes de los archivos y lod_manifest.json con los niveles.
- Godot 4.x: copia solo el formato deseado (GLB recomendado) y sus dependencias al proyecto. Comprueba escala, ejes, materiales, UV, skin, clips y morphs en el importador de tu versión. No asumas LOD automático.
- Importa asset_LOD0 y cada asset_LODn como recursos separados. Elige un único nivel visible en cada instante; asocia las transiciones a tamaño proyectado o distancias ajustadas al tamaño del activo, FOV y resolución del juego. lod_manifest.json ofrece fracciones de pantalla sugeridas (no un script ni distancias universales).
- FBX: revisa importador, mapas externos, materiales y compatibilidad de acciones/morphs. OBJ no conserva rig/animación. BLEND es una copia editable; comprueba dependencias y exporta al formato final.
- Unity / Unreal: importa cada nivel por separado y configura manualmente sus grupos LOD. Ningún motor externo ha sido ejecutado por este exportador.
- No sobreescribas fuentes; verifica el rendimiento y el aspecto en tu hardware destino antes de publicar.
""",encoding="utf-8")
        write(dest/"batch_manifest.json",dict(version=1,results=summary,pending=[k for k in ids if k not in {r["id"] for r in summary}],guide=dict(path=guide.name,sha256=sha(guide))))
        return summary

class Jobs:
    """Single thread and cancellation token; only queue messages cross into Tk."""
    def __init__(self):
        self.events=queue.Queue();self.thread=None;self.cancel_event=threading.Event()
    @property
    def busy(self):return self.thread is not None and self.thread.is_alive()
    def start(self,name,fn):
        require(not self.busy,"BUSY","Ya existe un trabajo activo")
        self.cancel_event.clear()
        def execute():
            try:
                obj=fn(lambda *args:self.events.put(("progress",args)),self.cancel_event.is_set)
                self.events.put(("done",(name,obj)))
            except Exception as e:self.events.put(("error",(name,str(e))))
        self.thread=threading.Thread(target=execute,name="Optimization O2",daemon=False);self.thread.start()
    def cancel(self):self.cancel_event.set()
