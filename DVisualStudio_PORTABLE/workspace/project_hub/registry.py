"""Version dv.project/v1. The registry references finalized files, never native media copies."""
from __future__ import annotations
import hashlib
import struct
import wave
from pathlib import Path
from urllib.parse import unquote,urlsplit
from .storage import *

STUDIOS=("character","motion","animation","facial","optimization","asset","npc","folder_optimizer","voice")
KINDS={
 "character_rig":("character",{"glb","fbx"}),
 "motion_take":("motion",{"npz"}),
 "animation_clip":("animation",{"npz","glb","fbx"}),
 "voice_audio":("voice",{"wav"}),
 "facial_output":("facial",{"glb","fbx","wav","npz"}),
 "asset":("asset",{"glb","gltf","fbx","obj","png","jpg","jpeg","wav","blend"}),
 "optimized_asset":("optimization",{"glb","gltf","fbx","obj","blend"}),
 "npc_world":("npc",{"json"}),
 "npc_bundle":("npc",{"json","zip"}),
}
NATIVE_POINTER={"character":"project.json","motion":"session.json","animation":"animation.json","facial":"project.json",
                "optimization":"project.json","voice":"project.json","npc":"manifest.json","folder_optimizer":None,"asset":None}

def _loc(root,value):
    resolve(root,value)

def _member(root,m):
    keys(m,("role","location","name","bytes","sha256"))
    require(m["role"] in ("primary","dependency","sidecar"),"INVALID_SCHEMA","Rol inválido")
    _loc(root,m["location"]);relative(m["name"]);integer(m["bytes"])
    require(isinstance(m["sha256"],str) and HASH.fullmatch(m["sha256"]),"INVALID_SCHEMA","Huella inválida")

def validate(root,d):
    keys(d,("schema","schema_version","project_id","display_name","created_utc","updated_utc","revision","native_projects","resources"))
    require(d["schema"]=="dv.project/v1" and d["schema_version"]==1,"INVALID_SCHEMA","Versión de proyecto no compatible")
    identifier(d["project_id"]);string(d["display_name"],160);string(d["created_utc"],40);string(d["updated_utc"],40);integer(d["revision"])
    require(type(d["native_projects"]) is list and type(d["resources"]) is list,"INVALID_SCHEMA","Listas inválidas")
    seen=set()
    for n in d["native_projects"]:
        keys(n,("id","studio_id","native_id","location","format","last_verified_revision","mode"))
        identifier(n["id"]);require(n["id"] not in seen,"INVALID_SCHEMA","ID repetido");seen.add(n["id"])
        require(n["studio_id"] in STUDIOS and n["format"]==n["studio_id"] and n["mode"] in ("reference","managed"),"INVALID_SCHEMA","Proyecto nativo inválido")
        string(n["native_id"],256,True);string(n["last_verified_revision"],256,True);_loc(root,n["location"])
    resource_ids=set()
    for r in d["resources"]:
        keys(r,("resource_id","revision","name","kind","producer_studio","origin_native_id","origin_revision","media_format","file_set","metadata","derived_from","created_utc"))
        identifier(r["resource_id"]);integer(r["revision"],1);key=(r["resource_id"],r["revision"])
        require(key not in resource_ids,"INVALID_SCHEMA","Revisión duplicada");resource_ids.add(key)
        string(r["name"],160);string(r["created_utc"],40);string(r["origin_native_id"],256,True);string(r["origin_revision"],256,True)
        require(r["kind"] in KINDS and r["producer_studio"]==KINDS[r["kind"]][0] and r["media_format"] in KINDS[r["kind"]][1],"INVALID_SCHEMA","Formato de recurso inválido")
        fs=r["file_set"];require(type(fs) is list and 1<=len(fs)<=MAX_MEMBERS,"INVALID_SCHEMA","Conjunto de archivos inválido")
        names=set()
        for m in fs:
            _member(root,m);key=m["name"].casefold();require(key not in names,"UNSAFE_PATH","Colisión de nombres");names.add(key)
        require(sum(m["role"]=="primary" for m in fs)==1,"INVALID_SCHEMA","Debe existir un archivo principal")
        require(type(r["metadata"]) is dict and type(r["derived_from"]) is list,"INVALID_SCHEMA","Metadatos inválidos")
        for link in r["derived_from"]:
            keys(link,("resource_id","revision"));identifier(link["resource_id"]);integer(link["revision"],1)
    return d

def _native_read(path):
    """Producer JSON is not suite metadata. Retain native record cardinality while
    bounding bytes/depth and never embed native arrays in the registry."""
    import json,math
    path=local(path)
    require(path.stat().st_size<=32*1024*1024,"INVALID_FORMAT","Manifiesto nativo supera 32 MiB")
    def pairs(items):
        out={}
        for k,v in items:
            require(k not in out,"INVALID_FORMAT","Clave nativa duplicada");out[k]=v
        return out
    try:
        d=json.loads(path.read_bytes().decode("utf-8-sig"),object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Número no finito")))
        stack=[(d,0)];n=0
        while stack:
            v,depth=stack.pop();n+=1
            require(depth<=64 and n<=2_000_000,"INVALID_FORMAT","Manifiesto nativo supera el presupuesto de lectura")
            if isinstance(v,dict):stack.extend((x,depth+1) for x in v.values())
            elif isinstance(v,list):stack.extend((x,depth+1) for x in v)
            elif isinstance(v,float):require(math.isfinite(v),"INVALID_FORMAT","Número no finito")
        require(type(d) is dict,"INVALID_FORMAT","Manifiesto nativo inválido")
        return d
    except (UnicodeError,ValueError,RecursionError) as e:
        if isinstance(e,HubError):raise
        raise HubError("INVALID_FORMAT","JSON nativo inválido") from e

def _native_pointer(root,studio):
    name=NATIVE_POINTER[studio]
    if name is None:return None,None
    pointer=local(root/name)
    d=_native_read(pointer)
    native=d.get("project_id") or d.get("session_id")
    rev=d.get("revision",d.get("cursor",d.get("current")))
    if isinstance(rev,dict):rev=rev.get("revision")
    return str(native) if native is not None else None, str(rev) if rev is not None else None

def native_stamp(root,studio):
    name=NATIVE_POINTER[studio]
    return fingerprint(local(root/name))["sha256"] if name else None

def _gltf_dependencies(path):
    if path.suffix.lower()==".glb":
        with path.open("rb") as f:
            header=f.read(20)
            require(len(header)==20,"INVALID_FORMAT","GLB incompleto")
            magic,version,total,size,kind=struct.unpack("<4sIII4s",header)
            require(magic==b"glTF" and version==2 and total==path.stat().st_size and kind==b"JSON" and size<=MAX_JSON,"INVALID_FORMAT","Cabecera GLB inválida")
            doc=decode(f.read(size).rstrip(b" \0"))
    elif path.suffix.lower()==".gltf":
        doc=read(path)
    else:return []
    require(isinstance(doc.get("asset"),dict) and doc["asset"].get("version")=="2.0","INVALID_FORMAT","glTF no válido")
    result=[]
    for key in ("buffers","images"):
        for entry in doc.get(key,[]):
            uri=entry.get("uri")
            if uri is None or uri.startswith("data:"):continue
            u=urlsplit(uri);require(not (u.scheme or u.netloc or u.query or u.fragment),"UNSAFE_PATH","Dependencia no local")
            rel=relative(unquote(u.path));dep=local(path.parent.joinpath(*rel.parts))
            if dep not in result:result.append(dep)
    return result

def _voice_metadata(primary,manifest):
    doc=read(manifest)
    require(doc.get("schema")==1 and doc.get("synthetic") is True,"INVALID_FORMAT","Manifiesto Voice no válido")
    rows=list(doc.get("lines",[]))
    if doc.get("combined"):rows.append(doc["combined"])
    row=next((x for x in rows if x.get("path")==primary.name),None)
    require(row is not None,"INVALID_FORMAT","WAV no incluido en el manifiesto Voice")
    f=fingerprint(primary)
    require(f["sha256"]==row.get("sha256"),"REVISION_CONFLICT","WAV Voice alterado")
    with wave.open(str(primary),"rb") as w:
        rate=w.getframerate();frames=w.getnframes()
        require(w.getnchannels()==1 and w.getsampwidth()==2 and w.getcomptype()=="NONE" and frames>0 and
                rate==row.get("rate") and frames==row.get("frames"),"INVALID_FORMAT","PCM no coincide con Voice")
    return {"rate":rate,"frames":frames,"duration":frames/rate,"synthetic":True},str(doc.get("project_id")),str(row.get("revision") or row.get("sha256"))

class Registry:
    def __init__(self,root):
        self.root=local(root);require(self.root.is_dir(),"MISSING_RESOURCE","Carpeta de proyecto ausente")
        self.document=Document(self.root/".dvisual"/"project.json",lambda x:validate(self.root,x))
    @classmethod
    def create_project(cls,root,name):
        r=cls(root);string(name,160);now=utc()
        r.document.create(dict(schema="dv.project/v1",schema_version=1,project_id=identifier(),display_name=name,
            created_utc=now,updated_utc=now,revision=0,native_projects=[],resources=[]))
        return r
    def open_project(self):return self.document.load()
    def register_native_project(self,revision,studio,path,external=False,managed=False):
        require(studio in STUDIOS,"INVALID_FORMAT","Estudio desconocido")
        path=local(path);require(path.is_dir(),"MISSING_RESOURCE","Proyecto nativo ausente")
        native,rev=_native_pointer(path,studio)
        rec=dict(id=identifier(),studio_id=studio,native_id=native,location=location(self.root,path,external),format=studio,last_verified_revision=rev,mode="managed" if managed else "reference")
        self.document.change(revision,lambda d:d["native_projects"].append(rec))
        return rec
    def register_resource(self,revision,kind,primary,*,external=False,native_id=None,origin_revision=None,sidecars=(),derived_from=(),resource_id=None,cancel=None):
        require(kind in KINDS,"INVALID_FORMAT","Tipo de recurso desconocido")
        primary=local(primary);fmt=primary.suffix.lower().lstrip(".")
        require(fmt in KINDS[kind][1],"INVALID_FORMAT","Formato no compatible")
        extras=list(_gltf_dependencies(primary));metadata={};base=primary.parent;expected={}
        if primary.suffix.lower()==".obj":
            with primary.open("rb") as f:
                # Native Asset exporter similarly rejects external MTL.
                require(not any(line.lstrip().lower().startswith(b"mtllib ") for line in f),"INVALID_FORMAT","OBJ con MTL externo: usa paquete validado")
        sidecars=[local(x) for x in sidecars]
        if kind=="character_rig" and (primary.parent/"rig.json").is_file():
            sidecars.append(local(primary.parent/"rig.json"))
        if kind=="voice_audio":
            mf=local(primary.parent/"manifest.json")
            metadata,native_id,origin_revision=_voice_metadata(primary,mf)
            sidecars.append(mf)
            voice=read(mf)
            for row in [*voice["lines"],*([voice["combined"]] if voice.get("combined") else [])]:
                path=local(base.joinpath(*relative(row["path"]).parts))
                sidecars.append(path);expected[path]=row["sha256"]
            csv=primary.parent/"dialogue.csv"
            if csv.is_file():sidecars.append(local(csv))
        if kind=="optimized_asset":
            mf=next((q/"manifest.json" for q in (primary.parent,primary.parent.parent) if (q/"manifest.json").is_file()),None)
            require(mf is not None,"INVALID_FORMAT","Selecciona un archivo de una exportación Optimization validada")
            base=mf.parent;doc=_native_read(mf)
            require(doc.get("kind")=="Manifest" and doc.get("validation",{}).get("valid") is True,"INVALID_FORMAT","Resultado Optimization no validado")
            sidecars.append(mf)
            for row in doc["files"]:
                path=local(base.joinpath(*relative(row["path"]).parts));sidecars.append(path);expected[path]=row["sha256"]
            require(primary in expected,"INVALID_FORMAT","Modelo no declarado en manifest")
            metadata.update(result_hash=doc["result_hash"],source_hash=doc["source_content_hash"],format=doc["format"])
        if kind in ("npc_world","npc_bundle"):
            require(fmt=="json","INVALID_FORMAT","Selecciona manifest.json; no se extraen ZIP sin validación nativa")
            mf=base/"manifest.json";doc=read(mf);sidecars.append(mf)
            if kind=="npc_world":
                require(doc.get("schema")=="dvworld-pointer" and doc.get("schema_version")==1,"INVALID_FORMAT","Puntero NPC inválido")
                row=doc["current"];snap=local(base.joinpath(*relative(row["path"]).parts));sidecars.append(snap);expected[snap]=row["sha256"]
                world=_native_read(snap)
                for item in world["payloads"].values():
                    path=local(base.joinpath(*relative(item["path"]).parts));sidecars.append(path);expected[path]=item["sha256"]
                require(primary in (mf,snap),"INVALID_FORMAT","Selecciona manifest.json o la revisión declarada")
            else:
                require(doc.get("schema")=="dvnav-map-manifest" and doc.get("schema_version")==1,"INVALID_FORMAT","Manifest neutral NPC inválido")
                mapfile=local(base.joinpath(*relative(doc["map"]).parts));sidecars.append(mapfile);expected[mapfile]=doc["map_sha256"]
                world=_native_read(mapfile)
                for row in world["payloads"].values():
                    path=local(base.joinpath(*relative(row["path"]).parts));sidecars.append(path);expected[path]=row["sha256"]
                for name,sha in doc.get("files",{}).items():
                    path=local(base.joinpath(*relative(name).parts));sidecars.append(path);expected[path]=sha
                require(primary in (mf,mapfile),"INVALID_FORMAT","Selecciona manifest.json o map.json del paquete")
            native_id=str(doc["project_id"]);origin_revision=str(doc["revision"]);metadata={"units":world.get("units"),"navigation_certified":False}
        members=[]
        seen=set()
        for role,p in [("primary",primary),*[("dependency",p) for p in extras],*[("sidecar",p) for p in sidecars]]:
            if p in seen:continue
            require(p.is_relative_to(base),"UNSAFE_PATH","Los acompañantes deben mantener su estructura relativa")
            seen.add(p);info=fingerprint(p,cancel)
            require(p not in expected or info["sha256"]==expected[p],"REVISION_CONFLICT","Archivo no coincide con su manifiesto nativo")
            members.append(dict(role=role,location=location(self.root,p,external),name=p.relative_to(base).as_posix(),**info))
        old=self.open_project();require(old["revision"]==revision,"REVISION_CONFLICT","Actualiza el proyecto")
        rid=identifier(resource_id) if resource_id else identifier()
        versions=[r["revision"] for r in old["resources"] if r["resource_id"]==rid]
        rec=dict(resource_id=rid,revision=max(versions,default=0)+1,name=primary.name,kind=kind,producer_studio=KINDS[kind][0],
                 origin_native_id=native_id,origin_revision=origin_revision,media_format=fmt,file_set=members,
                 metadata=metadata,derived_from=list(derived_from),created_utc=utc())
        self.document.change(revision,lambda d:d["resources"].append(rec))
        return rec
    def list_resources(self):
        return self.open_project()["resources"]
    def get(self,rid,revision):
        r=next((r for r in self.list_resources() if r["resource_id"]==rid and r["revision"]==revision),None)
        require(r is not None,"MISSING_RESOURCE","Revisión de recurso ausente")
        return r
    def resolve_resource(self,rid,revision,verify=True,cancel=None):
        r=self.get(rid,revision);paths=[]
        for entry in r["file_set"]:
            p=resolve(self.root,entry["location"]);require(p.is_file(),"MISSING_RESOURCE","Archivo asociado ausente")
            if verify:require(fingerprint(p,cancel)=={k:entry[k] for k in ("bytes","sha256")},"REVISION_CONFLICT","Contenido cambiado; registra una revisión nueva")
            paths.append(p)
        return r,paths
    def relink_resource(self,revision,rid,resource_revision,new_primary,external=False,cancel=None):
        rec=self.get(rid,resource_revision);primary_member=next(m for m in rec["file_set"] if m["role"]=="primary");base=local(new_primary).parents[len(relative(primary_member["name"]).parts)-1]
        files=[]
        for m in rec["file_set"]:
            p=local(new_primary) if m["role"]=="primary" else local(base.joinpath(*relative(m["name"]).parts))
            require(fingerprint(p,cancel)=={k:m[k] for k in ("bytes","sha256")},"REVISION_CONFLICT","El archivo relocalizado debe tener exactamente los mismos bytes")
            files.append({**m,"location":location(self.root,p,external)})
        def edit(d):
            for r in d["resources"]:
                if (r["resource_id"],r["revision"])==(rid,resource_revision):r["file_set"]=files
        return self.document.change(revision,edit)
    def unlink_resource(self,revision,rid,resource_revision):
        self.get(rid,resource_revision)
        return self.document.change(revision,lambda d:d.update(resources=[r for r in d["resources"] if (r["resource_id"],r["revision"])!=(rid,resource_revision)]))

def _active_valid(d):
    keys(d,("schema","revision","updated_utc","root","project_id"))
    require(d["schema"]=="dv.active/v1","INVALID_SCHEMA","Referencia activa incompatible");integer(d["revision"])
    if d["root"] is not None:local(d["root"]);identifier(d["project_id"])
    else:require(d["project_id"] is None,"INVALID_SCHEMA","Referencia activa inválida")

def set_active_project(registry,base=None):
    doc=Document((Path(base) if base else home())/"project-hub"/"active.json",_active_valid)
    root=str(registry.root) if registry else None;pid=registry.open_project()["project_id"] if registry else None
    if doc.path.exists():return doc.change(doc.load()["revision"],lambda d:d.update(root=root,project_id=pid))
    return doc.create(dict(schema="dv.active/v1",revision=0,updated_utc=utc(),root=root,project_id=pid))

def active_project(base=None):
    p=(Path(base) if base else home())/"project-hub"/"active.json"
    if not p.exists():return None
    data=Document(p,_active_valid).load()
    if not data["root"]:return None
    registry=Registry(data["root"])
    require(registry.open_project()["project_id"]==data["project_id"],"REVISION_CONFLICT","La raíz activa pertenece a otro proyecto")
    return registry
