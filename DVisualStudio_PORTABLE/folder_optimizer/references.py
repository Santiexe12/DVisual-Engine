"""Conservative Godot 4 text graph. No edits, no Godot executable."""
from pathlib import Path,PurePosixPath
import re,os
from .models import *
from .safety import Parent,safe_rel,kind,SECRET
from .duplicates import read_fd
TEXT={".tscn",".tres",".gd",".gdshader",".gdshaderinc",".cs",".godot",".cfg",".gdextension",".json",".ini",".uid",".import"}
BIN={".scn",".res",".pck",".dll",".so",".dylib",".gdc",".gdignore"}
SOURCE={".gd",".cs",".gdshader",".gdshaderinc"}
URI=re.compile(r"""["](?P<k1>res|uid)://(?P<v1>[^"\r\n]*)["]|['](?P<k2>res|uid)://(?P<v2>[^'\r\n]*)[']""")
DYNAMIC=re.compile(r'(?i)\b(DirAccess|FileAccess|ResourceLoader|load|preload|GD\.Load)\b|\b(get_setting|JSON\.parse|ConfigFile)\b')
CALL=re.compile(r'(?i)\b(?:load|preload|GD\.Load|ResourceLoader\.load)\s*\(\s*([^\n\)]*)')
MAX_FILE=2*1024*1024;MAX_TOTAL=32*1024*1024
def ancestor_projects(root):
    out=[]
    for p in (Path(root),*Path(root).parents):
        q=p/"project.godot"
        try:
            q.lstat();out.append(p)
        except FileNotFoundError:pass
        except PermissionError:out.append(p)
        except OSError:pass
    return out
def graph(snapshot,cancel,progress):
    recs={r.relative_path:r for r in snapshot.records if r.kind=="file"}
    projects=[str(PurePosixPath(r.relative_path).parent) for r in snapshot.records if PurePosixPath(r.relative_path).name.casefold()=="project.godot"]
    ancestors=ancestor_projects(snapshot.root)
    if ancestors and ancestors[0]!=Path(snapshot.root):projects.append("ancestor:"+str(ancestors[0]))
    projects=sorted(set(projects));result=dict(projects=projects,edges=[],uid_index={},risks=[],classifications={},cache_candidates=[],sidecars={},missing=[])
    if not projects:return result
    consumed=0
    for project in projects:
        if project.startswith("ancestor:"):
            result["risks"].append(dict(path=".",reason="Selección dentro de proyecto superior: grafo incompleto"));continue
        prefix="" if project=="." else project+"/"
        nested=[q+"/" for q in projects if q not in (project,".") and not q.startswith("ancestor:") and q.startswith(prefix)]
        members={p[len(prefix):]:r for p,r in recs.items() if p.startswith(prefix) and not any(p.startswith(q) for q in nested)}
        uids={};refs=[];uncertain=False
        def risk(path,msg):
            nonlocal uncertain
            uncertain=True;result["risks"].append(dict(path=prefix+path,reason=msg))
        for rel,r in sorted(members.items()):
            cancel_check(cancel);name=PurePosixPath(rel).name;ext=r.extension
            if rel.startswith(".godot/"):
                if rel.startswith(".godot/shader_cache/"):result["cache_candidates"].append(prefix+rel)
                # Binary engine caches not interpreted and never moved automatically.
                continue
            if ext in BIN:risk(rel,"Binario, código compilado o formato no interpretado");continue
            if ext not in TEXT:
                if ext in (".yaml",".yml",".xml",".csv",".txt",".lua",".js",".py"):risk(rel,"Configuración/script no cubierto por parser")
                continue
            if name.casefold().startswith(".env") or SECRET.search(name) or name.casefold() in ("credentials","credentials.json","settings.json","config.json"):risk(rel,"Archivo sensible no leído");continue
            if r.size_bytes>MAX_FILE or consumed+r.size_bytes>MAX_TOTAL:risk(rel,"Límite de lectura textual");continue
            try:
                with Parent(snapshot.root,r.relative_path,snapshot.root_identity) as par:
                    fd=read_fd(par,r.identity)
                    try:
                        data=b""
                        while len(data)<=MAX_FILE:
                            cancel_check(cancel);block=os.read(fd,65536)
                            if not block:break
                            data+=block
                        from .safety import check_identity
                        check_identity(os.fstat(fd),r.identity);check_identity(par.lstat(),r.identity)
                    finally:os.close(fd)
                consumed+=len(data);s=data.decode("utf-8-sig")
            except Cancelled:raise
            except (OSError,UnicodeError,FOError) as e:risk(rel,"No se pudo leer archivo textual");continue
            if ext in (".uid",".import"):
                base=rel.rsplit(".",1)[0];result["sidecars"].setdefault(prefix+base,[]).append(prefix+rel)
                if ext==".uid":
                    uidval=s.strip()
                else:
                    mm=re.search(r'(?m)^uid\s*=\s*"(uid://[^"]+)"',s);uidval=mm.group(1) if mm else ""
                if uidval.startswith("uid://"):
                    old=uids.get(uidval)
                    if old and old!=base:risk(rel,"UID duplicado")
                    else:uids[uidval]=base
            if ext in (".tscn",".tres"):
                m=re.search(r'^\s*\[(?:gd_scene|gd_resource)[^\n]*\buid="(uid://[^"]+)"',s)
                if m:
                    old=uids.get(m.group(1))
                    if old and old!=rel:risk(rel,"UID duplicado")
                    else:uids[m.group(1)]=rel
            for m in URI.finditer(s):
                value=m.group("v1") if m.group("k1") else m.group("v2");scheme=m.group("k1") or m.group("k2")
                if scheme=="uid" and ext in (".uid",".import"):continue
                if scheme=="uid" and ext in (".tscn",".tres") and uids.get("uid://"+value)==rel:continue
                if scheme=="res":
                    try:safe_rel(value)
                    except FOError:risk(rel,"Referencia res:// insegura o no literal");continue
                    refs.append((rel,scheme,value))
                else:refs.append((rel,scheme,"uid://"+value))
            if ext in SOURCE:
                if re.search(r'(?i)\b(DirAccess|FileAccess|JSON\.parse|ConfigFile|get_setting)\b',s):risk(rel,"Acceso/carga dinámica o configuración externa")
                for m in CALL.finditer(s):
                    arg=m.group(1).strip()
                    if not re.fullmatch(r'["\'](?:res|uid)://[^"\']+["\']',arg):risk(rel,"Carga no literal o compuesta")
                if re.search(r'["\']res://[^"\']*["\']\s*[+%]',s):risk(rel,"Ruta concatenada/formateada")
                if re.search(r'(?i)\bResourceLoader\b',s) and not CALL.search(s):risk(rel,"Uso de ResourceLoader no resuelto")
            if ext in (".json",".ini",".cfg") and name not in ("project.godot","export_presets.cfg"):risk(rel,"Configuración externa: uso dinámico posible")
            progress.send("references",len(refs),None,consumed)
        incoming=set()
        for src,scheme,val in refs:
            path=uids.get(val) if scheme=="uid" else val
            edge=dict(source=prefix+src,reference=val,kind=scheme,target=prefix+path if path else None,resolved=bool(path and path in members))
            result["edges"].append(edge)
            if edge["resolved"]:incoming.add(path)
            else:result["missing"].append(edge);uncertain=True
        for k,v in uids.items():result["uid_index"][prefix+k]=prefix+v
        for rel,r in members.items():
            if rel.startswith(".godot/shader_cache/"):status="caché regenerable"
            elif rel.startswith((".godot/","addons/")) or r.extension in SOURCE|{".tscn",".tres",".uid",".import",".godot",".scn",".res",".pck"} or PurePosixPath(rel).name in ("project.godot","export_presets.cfg") or "protected" in r.flags:status="protegido"
            elif rel in incoming:status="referenciado"
            elif uncertain or not snapshot.complete:status="indeterminado"
            else:status="posible sin referencia estática"
            result["classifications"][prefix+rel]=status
    return result
