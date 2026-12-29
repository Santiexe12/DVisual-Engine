"""Immutable export plans and atomic, no-clobber publication of existing artifacts."""
from __future__ import annotations
import ctypes,errno,hashlib,os,shutil,tempfile
from pathlib import Path
from .storage import *
from .registry import Registry
from .ledger import Ledger

TARGETS={"Godot":{"glb","gltf","wav","png","jpg","jpeg","json","npz"},
         "Unity":{"fbx","wav","png","jpg","jpeg","json","npz"},
         "Unreal":{"fbx","wav","png","jpg","jpeg","json","npz"},
         "Blender":{"glb","gltf","fbx","obj","blend","wav","png","jpg","jpeg","npz","json"}}
def compatibility(resource,target):
    require(target in TARGETS,"INVALID_FORMAT","Destino desconocido")
    fmt=resource["media_format"];kind=resource["kind"]
    if fmt not in TARGETS[target] or kind=="npc_world":return False,"Formato no compatible; utiliza una exportación nativa finalizada."
    if target=="Godot" and kind=="npc_bundle":return True,"Rutas lineales y marcadores en metros con Y vertical. Incluye patrullas por horario. Revisa los scripts antes de importar."
    if fmt in ("npz","json"):return True,"Datos neutrales; requiere integración propia. No es una escena nativa del motor."
    if kind=="optimized_asset":return True,"LOD y validación conservados; configura niveles y materiales en destino."
    return True,"Importa el formato real mediante el importador del destino; comprueba escala, ejes, rig y materiales. Motor no certificado."
def _plan_valid(d):
    keys(d,("schema","revision","plan_id","project_id","target","profile","sources","destination","estimated_bytes","warnings","consent","created_utc","updated_utc"))
    require(d["schema"]=="dv.export-plan/v1" and d["target"] in TARGETS and d["profile"]=="existing" and d["consent"] is True,"INVALID_SCHEMA","Plan incompatible")
    identifier(d["plan_id"]);identifier(d["project_id"]);integer(d["revision"]);integer(d["estimated_bytes"])
    local(d["destination"]);require(type(d["sources"]) is list and 1<=len(d["sources"])<=MAX_MEMBERS,"INVALID_SCHEMA","Selección inválida")
def _dest(reg,path,source_paths=()):
    path=local(path)
    require(path.parent.is_dir() and not path.exists(),"DEST_EXISTS","Elige una carpeta nueva en una ubicación existente")
    require(not path.is_relative_to(reg.root/".dvisual"),"UNSAFE_PATH","Destino reservado para metadatos")
    for n in reg.open_project()["native_projects"]:
        from .storage import resolve
        root=resolve(reg.root,n["location"])
        require(not path.is_relative_to(root),"UNSAFE_PATH","No publiques dentro de un proyecto nativo")
    for p in source_paths:require(not path.is_relative_to(p.parent) or p.parent==reg.root,"UNSAFE_PATH","Elige destino fuera de la carpeta de artefactos")
    require(not any((path.parent/name).exists() for name in ("project.godot","ProjectSettings","Content",".git")),"UNSAFE_PATH","No publiques directamente en proyecto de motor")
    return path
def plan(reg,selection,target,destination,consent=False,cancel=None):
    require(consent is True,"CANCELLED","Confirma las advertencias de publicación")
    sources=[];allpaths=[];warnings=[];size=0;seen=set()
    for rid,version in selection:
        require((rid,version) not in seen,"INVALID_SCHEMA","Recurso seleccionado dos veces");seen.add((rid,version))
        r,paths=reg.resolve_resource(rid,version,cancel=cancel)
        ok,w=compatibility(r,target);require(ok,"INVALID_FORMAT",w)
        require(r["metadata"].get("restricted") is not True,"INVALID_FORMAT","Recurso restringido")
        sources.append(r);allpaths.extend(paths);warnings.append(w);size+=sum(m["bytes"] for m in r["file_set"])
    dest=_dest(reg,destination,allpaths)
    require(shutil.disk_usage(dest.parent).free>size+8*1024**2,"DISK_SPACE","Espacio insuficiente para staging")
    now=utc();p=dict(schema="dv.export-plan/v1",revision=0,plan_id=identifier(),project_id=reg.open_project()["project_id"],target=target,profile="existing",sources=sources,destination=str(dest),estimated_bytes=size,warnings=list(dict.fromkeys(warnings)),consent=True,created_utc=now,updated_utc=now)
    folder=reg.root/".dvisual"/"export-plans";folder.mkdir(parents=True,exist_ok=True)
    with lock(folder/"index.lock"):
        require(sum(1 for _ in folder.glob("*.json"))<MAX_RECORDS,"LIMIT_EXCEEDED","Límite de planes alcanzado")
        Document(folder/(p["plan_id"]+".json"),_plan_valid).create(p)
    return p
def get_plan(reg,key):
    d=Document(reg.root/".dvisual"/"export-plans"/(identifier(key)+".json"),_plan_valid).load()
    require(d["project_id"]==reg.open_project()["project_id"],"REVISION_CONFLICT","Plan de otro proyecto")
    return d
def _no_replace(src,dest):
    if os.name=="nt":
        os.rename(src,dest)
    elif sys.platform.startswith("linux"):
        libc=ctypes.CDLL(None,use_errno=True)
        fn=getattr(libc,"renameat2",None);require(fn is not None,"UNSUPPORTED","Publicación sin reemplazo no disponible")
        fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
        if fn(-100,os.fsencode(src),-100,os.fsencode(dest),1):
            n=ctypes.get_errno()
            if n==errno.EEXIST:raise HubError("DEST_EXISTS","El destino apareció durante publicación")
            raise OSError(n,os.strerror(n))
    else:raise HubError("UNSUPPORTED","No se dispone de publicación atómica sin reemplazo en este sistema")
import sys
def _copy(src,dst,expected,cancel,progress):
    h=hashlib.sha256();n=0;dst.parent.mkdir(parents=True,exist_ok=True)
    with local(src).open("rb") as f,dst.open("xb") as out:
        for block in iter(lambda:f.read(BLOCK),b""):
            require(not cancel or not cancel(),"CANCELLED","Publicación cancelada")
            out.write(block);h.update(block);n+=len(block);progress(len(block))
        out.flush();os.fsync(out.fileno())
    require(n==expected["bytes"] and h.hexdigest()==expected["sha256"],"REVISION_CONFLICT","Fuente cambió durante la copia")
def verify_package(path,cancel=None):
    root=local(path);d=read(root/"package_manifest.json")
    require(d.get("schema")=="dv.export-package/v1","INVALID_FORMAT","Manifest de publicación incompatible")
    actual=set()
    for p in root.rglob("*"):
        local(p)
        if p.is_file():actual.add(p.relative_to(root).as_posix())
    rows=d["files"];require(actual==set(rows)|{"package_manifest.json"},"REVISION_CONFLICT","Inventario del paquete no coincide")
    for n,h in rows.items():
        p=root.joinpath(*relative(n).parts)
        require(fingerprint(p,cancel)==h,"REVISION_CONFLICT","Archivo del paquete alterado")
    return d
def _provenance(sources):
    return [{**r,"file_set":[{k:v for k,v in m.items() if k!="location"} for m in r["file_set"]]} for r in sources]

def publish(reg,plan_id,cancel=None,progress=lambda *_:None):
    p=get_plan(reg,plan_id);ledger=Ledger(reg);dest=Path(p["destination"])
    with lock(reg.root/".dvisual"/"export-plans"/(plan_id+".owner"),timeout=0):
        # Lost acknowledgement: validate exact plan/manifest, do not re-export.
        if dest.exists():
            receipt=verify_package(dest,cancel)
            require(receipt["plan_id"]==plan_id and receipt["project_id"]==p["project_id"] and receipt["sources"]==_provenance(p["sources"]),"DEST_EXISTS","Destino de otro plan")
            for row in ledger.list("jobs"):
                if row["operation"]=="publication" and row["destination"]==str(dest) and row["state"] in ("running","pending"):
                    ledger.job(row,"succeeded",result={"package_id":receipt["package_id"],"manifest_sha256":fingerprint(dest/"package_manifest.json")["sha256"],"path":str(dest)})
            return receipt
        job=ledger.start_job("publication",[{"resource_id":s["resource_id"],"revision":s["revision"]} for s in p["sources"]],str(dest))
        with lock(ledger.owner_path(job["job_id"],"jobs"),timeout=0):
            job=ledger.job(job,"running")
            stage=None;published=False
            try:
                entries=[];allpaths=[]
                for r in p["sources"]:
                    current,paths=reg.resolve_resource(r["resource_id"],r["revision"],cancel=cancel)
                    require(current==r,"REVISION_CONFLICT","El plan está desactualizado")
                    entries.append((r,paths));allpaths.extend(paths)
                _dest(reg,dest,allpaths)
                require(shutil.disk_usage(dest.parent).free>p["estimated_bytes"]+8*1024**2,"DISK_SPACE","Espacio insuficiente")
                stage=Path(tempfile.mkdtemp(prefix=".dv-publish-",dir=dest.parent));files={};items=[];copied=0
                def advance(n):
                    nonlocal copied
                    copied+=n;progress(copied,p["estimated_bytes"])
                for r,paths in entries:
                    prefix=f'{r["producer_studio"]}/{r["resource_id"]}/v{r["revision"]}'
                    member_rows=[]
                    for m,src in zip(r["file_set"],paths):
                        rel=prefix+"/"+m["name"];target=stage.joinpath(*relative(rel).parts)
                        h={k:m[k] for k in ("bytes","sha256")}
                        _copy(src,target,h,cancel,advance);files[rel]=h;member_rows.append({"path":rel,"role":m["role"],**h})
                    reg.resolve_resource(r["resource_id"],r["revision"],cancel=cancel)
                    items.append({"resource_id":r["resource_id"],"revision":r["revision"],"kind":r["kind"],"format":r["media_format"],"files":member_rows,"metadata":r["metadata"]})
                if p["target"]=="Godot":
                    from .workflow import godot_scene
                    godot_scene(stage,items,files)
                readme=stage/"README_IMPORTAR.md"
                readme.write_text("# Importar en "+p["target"]+"\n\n"+ "\n".join("- "+w for w in p["warnings"])+"\n\nImporta en una copia del proyecto; DVisual no lo modifica. Conserva las rutas relativas entre modelos y dependencias. No se han realizado conversiones ni se certifica el motor de destino.\n",encoding="utf8")
                if p["target"]=="Godot":
                    with readme.open("a",encoding="utf8") as doc:
                        doc.write("Godot 4 · Copia la carpeta completa en una copia de tu proyecto. Espera la importación y abre DVisual.tscn. Los modelos comparten origen. Los datos NPZ requieren integración propia.\nGodot 4 · Copy the entire folder into a project copy. Wait for import and open DVisual.tscn. Models share the origin. NPZ requires custom integration.\n")
                files[readme.name]=fingerprint(readme)
                manifest=dict(schema="dv.export-package/v1",package_id=identifier(),plan_id=plan_id,project_id=p["project_id"],release="0.29 Production Studio · Beta integration",target=p["target"],profile=p["profile"],published_utc=utc(),sources=_provenance(p["sources"]),items=items,files=files,warnings=p["warnings"],engine_verification="NOT_RUN")
                atomic(stage/"package_manifest.json",manifest);verify_package(stage,cancel)
                require(not cancel or not cancel(),"CANCELLED","Publicación cancelada")
                _dest(reg,dest,allpaths);_no_replace(stage,dest);published=True;sync_dir(dest.parent)
                ledger.job(job,"succeeded",result={"package_id":manifest["package_id"],"manifest_sha256":fingerprint(dest/"package_manifest.json")["sha256"],"path":str(dest)})
                return manifest
            except Exception as e:
                try:ledger.job(job,"needs_review" if published else ("cancelled" if getattr(e,"code",None)=="CANCELLED" else "failed"),error={"code":getattr(e,"code","IO_ERROR"),"message":str(e)[:500]})
                except Exception:pass
                raise
            finally:
                if stage and stage.exists():
                    local(stage);shutil.rmtree(stage)
