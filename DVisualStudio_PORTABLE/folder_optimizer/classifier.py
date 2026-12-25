"""Fast metadata classification, adapting the supplied Asset Studio tables."""
from pathlib import PurePosixPath
from .models import require,Rule,strict
import re,fnmatch
from functools import lru_cache
# Public Asset constants; its full scan expands ZIP metadata and reads contents, so not invoked.
from asset_core import core as asset
MODEL=asset.legacy.MODEL_EXT|{".blend",".dae",".3ds",".stl",".ply",".usd",".usdz"}
IMAGE=asset.legacy.IMAGE_EXT|{".dds",".exr",".hdr",".tif",".tiff",".bmp",".ktx",".ktx2"}
AUDIO=asset.legacy.SOUND_EXT|{".flac",".aac",".m4a"}
GROUPS={"modelos 3D":MODEL-{".fbx"},"texturas":IMAGE,"audio":AUDIO,"animaciones":{".bvh",".anim"},"materiales":{".mtl",".material",".sbsar",".gdshader",".gdshaderinc"},"vídeo":{".mp4",".mkv",".mov",".avi",".webm"},"documentos":{".txt",".md",".pdf",".doc",".docx",".odt",".csv",".xlsx"},"código":{".py",".gd",".cs",".cpp",".c",".h",".js",".ts",".html",".css",".json",".yaml",".toml",".ini",".cfg",".ps1",".bat"},"comprimidos":{".zip",".gz",".rar",".7z",".tar",".bz2",".xz"},"backups":{".bak",".blend1",".blend2",".backup",".old"},"cachés":{".tmp",".cache",".pyc"},"registros":{".log"}}
CATEGORY={ext:cat for cat,exts in GROUPS.items() for ext in exts}
def extension(name):
    # pathlib treats solitary dotfiles as no suffix, trailing dot as none in 3.11.
    return PurePosixPath(name).suffix.casefold()
def classify(name):
    e=extension(name)
    if e==".fbx":return "ambiguo 3D/animación"
    return CATEGORY.get(e,"otros")
def normalize_extensions(value):
    if isinstance(value,str):value=re.split(r"[\s,]+",value.strip())
    require(isinstance(value,(list,tuple)),"FILTER","Extensiones inválidas")
    out=[]
    for e in value:
        if not e:continue
        require(isinstance(e,str) and not any(x in e for x in '/\\:*?[]') and not any(ord(x)<32 or x.isspace() for x in e),"FILTER","Extensión no válida; * no significa todos")
        e=e.casefold()
        if e in ("<sin-extension>","<dotfile>"):out.append(e);continue
        e=e if e.startswith(".") else "."+e
        require(re.fullmatch(r"\.[\w+-]+(?:\.[\w+-]+)*",e,re.UNICODE) is not None,"FILTER","Extensión no válida")
        out.append(e)
    return sorted(set(out))
def ext_match(name,exts):
    n=PurePosixPath(name).name.casefold();e=extension(n)
    return any((x=="<sin-extension>" and not e and not n.startswith(".")) or (x=="<dotfile>" and n.startswith(".") and not e) or (not x.startswith("<") and (e==x if x.count(".")==1 else n.endswith(x) and len(n)>len(x))) for x in exts)
def matches(r,filters):
    if filters.get("extensions") and not ext_match(r.relative_path,filters["extensions"]):return False
    if filters.get("category") and r.category!=filters["category"]:return False
    if filters.get("min_bytes") is not None and r.size_bytes<filters["min_bytes"]:return False
    if filters.get("max_bytes") is not None and r.size_bytes>filters["max_bytes"]:return False
    if filters.get("since_ns") is not None and r.mtime_ns<filters["since_ns"]:return False
    if filters.get("before_ns") is not None and r.mtime_ns>=filters["before_ns"]:return False
    if filters.get("folder"):
        from .safety import safe_rel
        prefix=safe_rel(filters["folder"])
        if tuple(PurePosixPath(r.relative_path).parts[:len(prefix)])!=prefix:return False
    if filters.get("name") and not fnmatch.fnmatchcase(PurePosixPath(r.relative_path).name.casefold(),filters["name"].casefold()):return False
    return True
def pbr_groups(records):
    groups={}
    for r in records:
        if r.kind!="file" or r.category!="texturas":continue
        p=PurePosixPath(r.relative_path);key=asset.legacy._set_key(p.name)
        extra={w for words in asset.MAPS.values() for phrase in words for w in phrase.split()}
        key=" ".join(w for w in key.split() if w not in extra)
        # Reuse Asset's name normalizer and map vocabulary; no image processing.
        name=" "+asset.dic.normalize(p.stem)+" "
        role=next((k for k,words in asset.MAPS.items() if k!="color" and any(" "+w+" " in name for w in words)),"color")
        groups.setdefault((p.parent.as_posix(),key),[]).append(dict(record_id=r.record_id,path=r.relative_path,map=role))
    return [dict(folder=k[0],name=k[1],members=v,candidate=True) for k,v in sorted(groups.items()) if len(v)>1 and len({x["map"] for x in v})>1]
def parse_rules(doc):
    from .safety import safe_rel
    require(isinstance(doc,dict) and set(doc)=={"schema_version","rules"} and type(doc["schema_version"]) is int and doc["schema_version"]==1 and isinstance(doc["rules"],list),"SCHEMA","Preset v1 inválido")
    out=[];ids=set()
    for d in doc["rules"]:
        r=strict(Rule,d);require(isinstance(r.id,str) and r.id and r.id not in ids and type(r.priority)is int and type(r.enabled)is bool and isinstance(r.predicates,dict) and isinstance(r.exclusions,list),"RULE","Regla inválida")
        ids.add(r.id);safe_rel(r.destination)
        require(set(r.predicates)<={"extensions","name","path","min_bytes","max_bytes","before_ns","since_ns","category","folder"},"RULE","Predicado no reconocido")
        p=dict(r.predicates)
        if "extensions" in p:
            p["extensions"]=normalize_extensions(p["extensions"]);require(p["extensions"],"RULE","Filtro de extensiones vacío")
        for k in ("min_bytes","max_bytes","before_ns","since_ns"):
            if k in p:require(type(p[k]) is int and p[k]>=0,"RULE","Rango inválido")
        for k in ("name","path","category","folder"):
            if k in p:require(isinstance(p[k],str) and not any(ord(c)<32 for c in p[k]),"RULE","Texto inválido")
        if "folder" in p:safe_rel(p["folder"])
        require(all(isinstance(x,str) and not any(ord(c)<32 for c in x) for x in r.exclusions),"RULE","Exclusiones inválidas")
        out.append(Rule(r.id,r.priority,r.enabled,p,r.destination,r.exclusions))
    return sorted(out,key=lambda x:(-x.priority,x.id))
def rule_for(r,rules):
    for rule in rules:
        p=rule.predicates
        if rule.enabled and matches(r,p) and ("path" not in p or fnmatch.fnmatchcase(r.relative_path,p["path"])) and not any(fnmatch.fnmatchcase(r.relative_path,x) for x in rule.exclusions):return rule
    return None
