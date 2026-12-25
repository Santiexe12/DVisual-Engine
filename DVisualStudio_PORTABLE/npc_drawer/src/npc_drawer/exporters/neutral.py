"""ND1 neutral-map exchange. Publish new directory atomically; no source asset copies."""
from pathlib import Path
import copy,hashlib,os,shutil,tempfile
from ..core.errors import check,Job,NDError
from ..core.models import MapDocument
from ..core.safeio import atomic_write,canonical,inside,digest_file,load_json_bytes,read_json_file

def export_neutral_map(doc,dest,job=None):
    job=job or Job();doc.validate();dest=Path(dest).absolute()
    check(not dest.exists() and dest.parent.is_dir(),"OUTPUT_EXISTS","Destino nuevo requerido")
    d=copy.deepcopy(doc.data);d["schema"]="dvnav";d["schema_version"]=1;d["stage"]="ND2_behavior_preview" if d.get("behavior_version") else "ND1_spatial_only";d["certification"]="preview_not_game_physics" if d.get("behavior_version") else "geometry_only_not_pathfinding"
    # Keep source provenance hashes/names, not original source files. Raster and atlas
    # payloads may coincide with original bytes: omit by default; record missing visual data.
    used=set()
    for l in d["layers"]:
        for k in ("vertices","triangles","triangle_surface","mask"):
            if k in l:used.add(l[k])
        for r in l.get("chunks",[]):used.add(r["payload"])
        if "image" in l:l["image_omitted"]=True;l.pop("image")
    for ts in d.get("tilesets",[]):
        if "image" in ts:ts["image_omitted"]=True;ts.pop("image")
        for r in ts["tiles"].values():
            if "image" in r:r["image_omitted"]=True;r.pop("image")
    for r in d["source_files"]:r.pop("payload",None)
    d["payloads"]={}
    with tempfile.TemporaryDirectory(prefix=".nd-export-",dir=dest.parent) as tmp:
        root=Path(tmp)/"export";root.mkdir();(root/"arrays").mkdir()
        import numpy as np
        for i,k in enumerate(sorted(used)):
            job.step("export",i,len(used));a=doc.array(k);tmpfile=root/"arrays"/(str(i)+".npy")
            with open(tmpfile,"wb") as f:np.save(f,np.ascontiguousarray(a),allow_pickle=False)
            h=digest_file(tmpfile,job);name=f"arrays/{h}.npy";p=root/name
            if p.exists():tmpfile.unlink()
            else:os.replace(tmpfile,p)
            d["payloads"][k]={"path":name,"bytes":p.stat().st_size,"sha256":h,"kind":"npy"}
        raw=canonical(d);atomic_write(root/"map.json",raw)
        manifest={"schema":"dvnav-map-manifest","schema_version":1,"stage":"ND2" if d.get("behavior_version") else "ND1","map":"map.json","map_sha256":hashlib.sha256(raw).hexdigest(),
                  "project_id":d["project_id"],"revision":d["revision"],"units":d["units"],
                  "visual_assets":"omitted; raster/tiles metadata only","navigation_certified":False}
        atomic_write(root/"manifest.json",canonical(manifest));job.check();check(not dest.exists(),"OUTPUT_EXISTS","Destino apareció durante exportación");os.rename(root,dest)
    return manifest

def read_neutral_map(root,limits=None):
    from ..core.errors import Limits
    from ..core.safeio import load_array
    lim=limits or Limits();root=Path(root)
    m=read_json_file(inside(root,"manifest.json"),lim)
    check(m.get("schema")=="dvnav-map-manifest" and m.get("schema_version")==1,"SCHEMA_VERSION","Manifest neutral incompatible")
    p=inside(root,m["map"]);check(digest_file(p)==m["map_sha256"],"PAYLOAD_HASH","Mapa neutral alterado")
    d=read_json_file(p,lim);check(d.get("schema")=="dvnav" and d.get("schema_version")==1,"SCHEMA_VERSION","dvnav incompatible")
    check(d["project_id"]==m["project_id"] and d["revision"]==m["revision"],"REFERENCE","Identidad neutral inconsistente")
    payloads={}
    for k,r in d["payloads"].items():
        p=inside(root,r["path"]);check(p.stat().st_size==r["bytes"] and digest_file(p)==r["sha256"],"PAYLOAD_HASH","Array neutral alterado");load_array(p,lim);payloads[k]=p
    # Validate geometry subset through same document contract. Not a replacement for source project.
    test=copy.deepcopy(d);test["schema"]="dvworld"
    doc=MapDocument(test,payloads,lim);doc.validate()
    return d,payloads
