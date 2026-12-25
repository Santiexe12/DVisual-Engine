"""Staging inmutable y dependencias locales; no ZIP ni URI remotas."""
from pathlib import Path
import json,shlex,re,struct,shutil
from urllib.parse import unquote,urlsplit
from .errors import require,OptimizationError
from .util import safe,sha,digest,verify,inventory,checkpoint,copy_file
SUPPORTED={".glb",".gltf",".fbx",".obj",".blend"}
IMAGE_EXT={".png",".jpg",".jpeg",".tga",".bmp",".tif",".tiff",".exr",".webp",".dds",".hdr"}
MAX_BYTES=2*1024**3;MAX_FILES=512

def gltf_json(p):
    if p.suffix.lower()==".gltf":
        require(p.stat().st_size<=64*1024**2,"ASSET_TOO_LARGE","JSON glTF excede 64 MiB")
        return json.loads(p.read_text("utf-8-sig"))
    with p.open("rb") as f:
        h=f.read(12);require(len(h)==12,"INVALID_GLTF","Cabecera GLB incompleta")
        magic,version,size=struct.unpack("<4sII",h)
        require(magic==b"glTF" and version==2 and size==p.stat().st_size,"INVALID_GLTF","Cabecera GLB inválida")
        header=f.read(8);require(len(header)==8,"INVALID_GLTF","Chunk GLB incompleto")
        length,kind=struct.unpack("<I4s",header)
        require(kind==b"JSON" and length<=64*1024**2 and length<=size-20,"INVALID_GLTF","Chunk JSON inválido")
        return json.loads(f.read(length).decode("utf-8"))

def rel_uri(uri):
    require(isinstance(uri,str),"INVALID_URI","URI glTF inválida")
    if uri.startswith("data:"):return None
    u=urlsplit(uri)
    require(not (u.scheme or u.netloc or u.query or u.fragment),"UNSAFE_PATH","Solo referencias locales relativas",uri=uri[:180])
    return unquote(u.path)

def dependencies(source):
    source=Path(source).absolute()
    require(source.is_file() and not source.is_symlink(),"SOURCE_MISSING","Elige un archivo local regular")
    # Inspect parents too: reject symlink source aliases rather than silently following.
    require(not any(p.is_symlink() for p in source.parents),"UNSAFE_PATH","La fuente usa una carpeta enlazada")
    source=source.resolve();ext=source.suffix.lower()
    require(ext in SUPPORTED,"UNSUPPORTED_FORMAT","Formatos: GLB, glTF, FBX, OBJ, BLEND")
    root=source.parent; names={source.name};missing=[]
    def add(rel,required=True):
        p=safe(root,rel)
        if p.is_file():names.add(p.relative_to(root).as_posix())
        elif required:missing.append(str(rel))
    if ext in (".gltf",".glb"):
        try:doc=gltf_json(source)
        except (ValueError,OSError,struct.error) as e:raise OptimizationError("INVALID_GLTF",f"glTF ilegible: {e}") from e
        require(isinstance(doc,dict) and str(doc.get("asset",{}).get("version","")).startswith("2."),"INVALID_GLTF","Se necesita glTF 2")
        for section in ("buffers","images"):
            for item in doc.get(section,[]):
                if "uri" in item:
                    r=rel_uri(item["uri"])
                    if r is not None:add(r)
    elif ext==".obj":
        # OBJ/MTL filenames with spaces supported; MTL options are parsed by Blender,
        # candidate image files in the declared library's local directory are staged.
        require(source.stat().st_size<=MAX_BYTES,"ASSET_TOO_LARGE","OBJ demasiado grande")
        with source.open(encoding="utf-8",errors="replace") as f:
            for line in f:
                if line.lstrip().startswith("mtllib "):
                    raw=line.strip().split(None,1)[1].strip().strip('"')
                    if safe(root,raw).is_file():add(raw)
                    else:
                        for name in shlex.split(raw):add(name)
        for rel in tuple(names):
            if Path(rel).suffix.lower()!=".mtl":continue
            parent=Path(rel).parent
            with safe(root,rel).open(encoding="utf-8",errors="replace") as f:
                for line in f:
                    parts=line.strip().split(None,1)
                    if len(parts)!=2 or not (parts[0].lower().startswith("map_") or parts[0].lower() in ("bump","disp","refl","norm")):continue
                    raw=parts[1].strip().strip('"')
                    if not raw.startswith("-"):add((parent/raw).as_posix())
                    else:
                        # Parse well-known options; reject unknown/ambiguous path syntax instead of traversal.
                        args=shlex.split(parts[1]);i=0
                        arity={"-blendu":1,"-blendv":1,"-boost":1,"-mm":2,"-texres":1,"-clamp":1,"-bm":1,"-imfchan":1,"-type":1,"-cc":1}
                        while i<len(args) and args[i].startswith("-"):
                            op=args[i];i+=1
                            if op in ("-o","-s","-t"):
                                count=0
                                while i<len(args) and count<3:
                                    try:float(args[i])
                                    except ValueError:break
                                    i+=1;count+=1
                            else:
                                require(op in arity,"UNSUPPORTED_MTL","Opción MTL no reconocida",option=op);i+=arity[op]
                        require(i<len(args),"INVALID_MTL","Mapa MTL sin ruta")
                        add((parent/" ".join(args[i:])).as_posix())
    if ext in (".fbx",".blend"):
        # The formats can contain opaque embedded references. Copy only approved
        # sibling image files / standard local texture folders; no recursive source tree.
        for p in root.iterdir():
            if p.is_symlink():continue
            if p.is_file() and p.suffix.lower() in IMAGE_EXT:add(p.name)
            elif p.is_dir() and (p.name.lower() in ("textures","maps","images","materials",source.stem.lower()+".fbm")):
                for q in p.rglob("*"):
                    if q.is_file() and q.suffix.lower() in IMAGE_EXT and not q.is_symlink():
                        add(q.relative_to(root).as_posix())
                        require(len(names)<=MAX_FILES,"ASSET_TOO_LARGE","Demasiadas dependencias")
    for n in ("rig.json","CREDITS.md"):
        if (root/n).is_file() and source.name!=n:add(n,False)
    require(not missing,"MISSING_DEPENDENCY","Faltan dependencias locales",missing=missing)
    require(len(names)<=MAX_FILES,"ASSET_TOO_LARGE","Demasiadas dependencias")
    rows=[];size=0
    for name in sorted(names):
        p=safe(root,name);size+=p.stat().st_size
        require(size<=MAX_BYTES,"ASSET_TOO_LARGE","Fuente y mapas exceden 2 GiB")
        rows.append(dict(path=name,bytes=p.stat().st_size,sha256=sha(p)))
    return dict(schema_version="1.0",name=source.name,format=ext[1:],source_hash=next(r["sha256"] for r in rows if r["path"]==source.name),
                content_hash=digest(rows),files=rows),root

def copy_source(record,root,destination,cancelled=lambda:False):
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=False)
    for row in record["files"]:
        checkpoint(cancelled)
        src=safe(root,row["path"]);dst=safe(destination,row["path"])
        copy_file(src,dst,cancelled)
    verify(destination,record["files"])
