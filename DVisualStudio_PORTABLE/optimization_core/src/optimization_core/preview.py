"""Preview cache; the worker uses the same staged source and verified export as O1."""
from __future__ import annotations
from pathlib import Path
import os,shutil,time
from . import runner,sources
from .util import digest,sha,read,write,safe,checkpoint,copy_file
from .errors import require

def fetch(project,report,*,result=None,lod=0,clip=None,morph=None,blender="",progress=lambda p,v:None,cancelled=lambda:False):
    exe,bv=runner.blender(blender)
    rec=report["source"];source=project._source(rec);name_map={}
    if result:
        require(project.validate(result)["valid"] and result["source"]["content_hash"]==rec["content_hash"],"INVALID_RESULT","Resultado no verificable o pertenece a otra fuente")
        level=next(x for x in result["levels"] if x["lod"]==lod)
        exp=next((e for fmt in ("glb","blend","fbx","obj") for e in level["exports"] if e["format"]==fmt),None)
        require(exp is not None,"PREVIEW_FORMAT","Sin archivo exportado")
        path=exp["path"]
        contract=exp["contract"]
        name_map={v:k for k,v in contract.get("mapping_names",{}).items()}
        if clip:clip=contract.get("mapping_clips",{}).get(clip,clip)
        root=safe(project.root,"results/"+result["id"])
    else:root=source;path=rec["name"]
    fingerprint=digest([rec["content_hash"],result["result_hash"] if result else "",lod,clip,morph,bv,sha(Path(__file__).parent/"workers/preview_worker.py")])
    cache=safe(project.root,"preview_cache");cache.mkdir(exist_ok=True)
    target=safe(cache,fingerprint+".npz");metadata=safe(cache,fingerprint+".json")
    if target.is_file() and metadata.is_file():
        data=read(metadata)
        if data.get("sha256")==sha(target):
            progress("cache_preview",1);os.utime(metadata,None);return target,data
    with runner.safe_temp() as temp:
        d=Path(temp);stage=d/"source"
        if result:
            stage.mkdir()
            prefix=Path(path).parts[0]+"/"
            for row in result["files"]:
                if row["path"].startswith(prefix):
                    checkpoint(cancelled);dest=safe(stage,row["path"]);dest.parent.mkdir(parents=True,exist_ok=True);copy_file(safe(root,row["path"]),dest,cancelled)
        else:sources.copy_source(rec,source,stage,cancelled)
        data=runner.execute(exe,dict(op="preview",source=str(stage/path),source_root=str(stage),npz=str(d/"preview.npz"),clip=clip,morph=morph,name_map=name_map),d,safe(cache,"preview.log"),progress,cancelled,240)
        checkpoint(cancelled)
        require((d/"preview.npz").stat().st_size<=180*1024**2,"PREVIEW_LIMIT","Vista previa demasiado grande")
        tmp=cache/(fingerprint+".tmp");shutil.copyfile(d/"preview.npz",tmp);os.replace(tmp,target)
        data["sha256"]=sha(target);write(metadata,data)
    # Only remove our own complete cached pairs, oldest first, max 512 MB or 24.
    entries=sorted(cache.glob("*.json"),key=lambda x:x.stat().st_mtime,reverse=True)
    total=0
    for i,p in enumerate(entries):
        f=p.with_suffix(".npz")
        if not f.is_file():continue
        total+=f.stat().st_size
        if i>=24 or total>512*1024**2:
            if f!=target:p.unlink(missing_ok=True);f.unlink(missing_ok=True)
    return target,data

def load(pair):
    import numpy as np
    path,meta=pair
    require(sha(path)==meta["sha256"],"PREVIEW_CACHE","Cache alterado")
    arrays={}
    with np.load(path,allow_pickle=False) as file:
        for groups in meta["frames"]:
            for g in groups:
                k=g["key"];n=g["vertices"]
                require(0<n<=135000 and n%3==0,"PREVIEW_CACHE","Malla fuera de límites")
                for suffix,dim in (("_v",3),("_n",3),("_uv",2)):
                    if suffix=="_uv" and not g["uv"]:continue
                    a=file[k+suffix];require(a.shape==(n,dim) and np.isfinite(a).all(),"PREVIEW_CACHE","Datos de malla inválidos")
                    arrays[k+suffix]=np.ascontiguousarray(a,np.float32)
                t=g["material"]["texture"]
                if t and t not in arrays:
                    a=file[t];require(a.ndim==3 and a.shape[2]==4 and max(a.shape[:2])<=256 and a.dtype==np.uint8,"PREVIEW_CACHE","Textura inválida");arrays[t]=a
    return meta,arrays
