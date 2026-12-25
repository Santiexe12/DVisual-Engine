"""Transactional content-addressed .dvworld. Manifest pointer published last."""
from __future__ import annotations
import copy, hashlib, json, os, shutil, tempfile, zipfile
from pathlib import Path
from contextlib import contextmanager
import numpy as np
from .errors import NDError,check,Limits,Job,diag
from .safeio import atomic_write,canonical,digest_file,inside,load_json_bytes,load_array,zip_extract,linklike,read_json_file
from .models import MapDocument,uid

class Project:
    def __init__(self,root,limits=None):
        self.root=Path(root).absolute();self.limits=limits or Limits()
        check(self.root.suffix==".dvworld","PROJECT_PATH","Proyecto debe ser directorio .dvworld")
        check(not self.root.exists() or not linklike(self.root),"UNSAFE_PATH","No se permiten proyectos enlazados")
    def _manifest(self):
        p=inside(self.root,"manifest.json");d=read_json_file(p,self.limits)
        check(d.get("schema")=="dvworld-pointer" and d.get("schema_version")==1,"SCHEMA_VERSION","Manifest incompatible")
        check(type(d.get("revision"))==int and d["revision"]>=1 and isinstance(d.get("revisions"),list) and 1<=len(d["revisions"])<=10000,"PROJECT_CORRUPT","Puntero inválido")
        check(d.get("current") in d["revisions"],"PROJECT_CORRUPT","Revisión no referenciada")
        return d
    @contextmanager
    def _lock(self):
        self.root.mkdir(parents=True,exist_ok=True)
        p=self.root/".write-lock"
        try:fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError as ex:raise NDError("PROJECT_LOCKED","Proyecto ocupado; si hubo cierre brusco, retire .write-lock manualmente solo tras comprobar que no existe escritor") from ex
        try:
            os.write(fd,str(os.getpid()).encode());os.close(fd);yield
        finally:p.unlink(missing_ok=True)
    def token(self):
        p=self.root/"manifest.json"
        return digest_file(inside(self.root,"manifest.json")) if p.exists() else None
    def load(self,revision=None,verify=True):
        m=self._manifest();ref=m["current"] if revision is None else next((r for r in m["revisions"] if r["revision"]==revision),None)
        check(ref is not None,"REVISION","Revisión no encontrada")
        p=inside(self.root,ref["path"]);check(digest_file(p)==ref["sha256"],"PROJECT_CORRUPT","Hash revisión incorrecto")
        d=read_json_file(p,self.limits)
        check(d["revision"]==ref["revision"] and d["project_id"]==m["project_id"],"PROJECT_CORRUPT","Revisión/ID no coincide")
        payloads={};total=0
        for key,r in d["payloads"].items():
            q=inside(self.root,r["path"]);check(q.is_file() and q.stat().st_size==r["bytes"],"MISSING_PAYLOAD","Binario ausente/dañado",key=key)
            if verify:check(digest_file(q)==r["sha256"],"PAYLOAD_HASH","Binario cambiado",key=key)
            total+=r["bytes"];check(total<=self.limits.expanded_bytes*3,"DATA_LIMIT","Proyecto excede lectura permitida")
            payloads[key]=q
        doc=MapDocument(d,payloads,self.limits);doc.validate();return doc
    def save(self,doc,expected_token=None,job=None):
        job=job or Job();doc.validate();job.check()
        with self._lock():
            actual=self.token();check(actual==expected_token,"EXTERNAL_CHANGE","Manifest cambió desde apertura; recargue antes de guardar")
            old=self._manifest() if actual else None
            check(not old or old["project_id"]==doc.data["project_id"],"PROJECT_ID","Proyecto diferente")
            check(old is not None or not any(p.name not in (".write-lock","blobs","revisions","cache") for p in self.root.iterdir()),"PROJECT_EXISTS","Carpeta no vacía")
            for folder in ("blobs","revisions","cache"):
                p=inside(self.root,folder,False);p.mkdir(exist_ok=True)
            d=copy.deepcopy(doc.data);d["revision"]=1 if old is None else old["revision"]+1;refs={}
            for i,(key,v) in enumerate(sorted(doc.payloads.items())):
                job.step("save_blobs",i,len(doc.payloads))
                fd,tmp=tempfile.mkstemp(prefix=".blob-",dir=self.root/"blobs");os.close(fd);tmp=Path(tmp)
                try:
                    suffix=".npy" if isinstance(v,np.ndarray) or (isinstance(v,Path) and v.suffix==".npy") else ".bin"
                    # NPY source files are retained as raw bytes unless used as geometry.
                    if isinstance(v,np.ndarray):
                        with open(tmp,"wb") as f:np.save(f,np.ascontiguousarray(v),allow_pickle=False);f.flush();os.fsync(f.fileno())
                    else:
                        with open(v,"rb") as src,open(tmp,"wb") as dst:
                            while b:=src.read(1024*1024):job.check();dst.write(b)
                            dst.flush();os.fsync(dst.fileno())
                    h=digest_file(tmp,job);size=tmp.stat().st_size;rel=f"blobs/{h}{suffix}";target=inside(self.root,rel,False)
                    if target.exists():check(target.stat().st_size==size and digest_file(target,job)==h,"PAYLOAD_HASH","Blob existente alterado")
                    else:os.replace(tmp,target)
                    refs[key]={"path":rel,"sha256":h,"bytes":size,"kind":"npy" if suffix==".npy" else "binary"}
                finally:tmp.unlink(missing_ok=True)
            d["payloads"]=refs;raw=canonical(d);h=hashlib.sha256(raw).hexdigest();rel=f"revisions/{d['revision']:08d}-{h}.json"
            job.check();atomic_write(self.root/rel,raw);job.check()
            ref={"revision":d["revision"],"path":rel,"sha256":h}
            m={"schema":"dvworld-pointer","schema_version":1,"project_id":d["project_id"],"revision":d["revision"],"current":ref,
                "revisions":(old["revisions"] if old else [])+[ref]}
            check(len(m["revisions"])<=10000,"HISTORY_LIMIT","Historial excede límite; crear proyecto nuevo/archivar")
            job.check();check(self.token()==actual,"EXTERNAL_CHANGE","Manifest cambió durante escritura")
            atomic_write(self.root/"manifest.json",canonical(m))
            return d["revision"]
    def restore(self,revision,expected_token,job=None):
        d=self.load(revision);return self.save(d,expected_token,job)
    def recover(self):
        """If pointer is readable, do not change it. Otherwise list verified snapshots.
        User can explicitly recover one with recover_revision; no automatic rollback."""
        rows=[]
        if not (self.root/"revisions").is_dir():return rows
        for p in sorted((self.root/"revisions").glob("*.json")):
            try:
                check(not linklike(p),"UNSAFE_PATH","Snapshot enlazado");d=read_json_file(p,self.limits);h=digest_file(p)
                check(p.name==f"{d['revision']:08d}-{h}.json","PROJECT_CORRUPT","Nombre/hash no coincide")
                for r in d["payloads"].values():check(digest_file(inside(self.root,r["path"]))==r["sha256"],"PAYLOAD_HASH","Blob alterado")
                rows.append({"revision":d["revision"],"path":p.relative_to(self.root).as_posix(),"sha256":h,"project_id":d["project_id"]})
            except (NDError,OSError,KeyError,TypeError):continue
        return rows
    def recover_revision(self,revision,expected_token):
        with self._lock():
            check(self.token()==expected_token,"EXTERNAL_CHANGE","Puntero cambió")
            choices=self.recover();chosen=next((x for x in choices if x["revision"]==revision),None)
            check(chosen is not None,"RECOVERY","Snapshot no verificable")
            refs=[{k:v for k,v in x.items() if k!="project_id"} for x in choices if x["project_id"]==chosen["project_id"]]
            current={k:v for k,v in chosen.items() if k!="project_id"}
            p=self.root/"manifest.json"
            if p.exists():atomic_write(self.root/("manifest-recovery-"+uid()+".json"),p.read_bytes())
            atomic_write(p,canonical({"schema":"dvworld-pointer","schema_version":1,"project_id":chosen["project_id"],
                "revision":max(x["revision"] for x in refs),"current":current,"revisions":refs}))
    def portable(self,dst,job=None):
        job=job or Job();m=self._manifest();files={"manifest.json"}
        for ref in m["revisions"]:
            p=inside(self.root,ref["path"]);check(digest_file(p)==ref["sha256"],"PROJECT_CORRUPT","Snapshot alterado")
            d=read_json_file(p,self.limits);files.add(ref["path"])
            for r in d["payloads"].values():
                q=inside(self.root,r["path"]);check(digest_file(q)==r["sha256"],"PAYLOAD_HASH","Blob alterado");files.add(r["path"])
        dst=Path(dst);check(not dst.exists(),"OUTPUT_EXISTS","No se sobrescribe ZIP")
        fd,tm=tempfile.mkstemp(dir=dst.parent,suffix=".zip");os.close(fd)
        try:
            # STORE avoids compression bombs in portable archives of zero-heavy grids.
            with zipfile.ZipFile(tm,"w",compression=zipfile.ZIP_STORED) as z:
                for i,f in enumerate(sorted(files)):job.step("archive",i,len(files));z.write(inside(self.root,f),f)
            job.check();check(not dst.exists(),"OUTPUT_EXISTS","ZIP apareció durante trabajo");os.replace(tm,dst)
        finally:Path(tm).unlink(missing_ok=True)
    @classmethod
    def unpack(cls,src,dst,limits=None,job=None):
        limits=limits or Limits();job=job or Job();dst=Path(dst).absolute()
        check(dst.suffix==".dvworld" and not dst.exists(),"PROJECT_PATH","Destino nuevo .dvworld requerido")
        with tempfile.TemporaryDirectory(dir=dst.parent,prefix=".dv-import-") as tmp:
            p=Path(tmp)/"unpacked.dvworld";p.mkdir()
            zip_extract(src,p,limits,job);pr=cls(p,limits);pr.load();job.check();check(not dst.exists(),"OUTPUT_EXISTS","Destino apareció");os.rename(p,dst)
        return cls(dst,limits)

def reconcile(old,new,accept=False):
    """Match stable structural source keys, never derive UUID from names. Preserve user collections."""
    a,b=old.data,new.data;changes={"transform_changed":a["transform"]!=b["transform"],"source_changed":a["source_fingerprint"]!=b["source_fingerprint"],"orphan_surfaces":[],"matched_surfaces":[],"changed_surfaces":[],"added_surfaces":[]}
    mappings={}
    def assign(item,hit):
        mappings[item["id"]]=hit["id"];item["id"]=hit["id"]
    # Match layer structure before components; use exact geometry first, never
    # equate a shifted component ordinal with an unrelated floor after deletion.
    prev_layers={x["source_key"]:x for x in a["layers"] if x.get("source")!="manual"}
    for item in b["layers"]:
        hit=prev_layers.get(item["source_key"])
        if hit:
            assign(item,hit)
            for k in ("name","order_key","opacity","visible","locked"):item[k]=hit[k]
    prev=[x for x in a["surfaces"] if x.get("source")!="manual"]
    used=set();matched={};by_geometry={}
    for x in prev:by_geometry.setdefault((x["layer_id"],x["geometry_hash"]),[]).append(x)
    for item in b["surfaces"]:
        candidates=[x for x in by_geometry.get((mappings.get(item["layer_id"],item["layer_id"]),item["geometry_hash"]),[]) if x["id"] not in used]
        if len(candidates)==1:
            matched[item["id"]]=candidates[0];used.add(candidates[0]["id"])
    # Geometry changed: only uniquely corresponding structural components with
    # the same layer and overlapping 3D bounds are candidates for review.
    by_key={x["source_key"]:x for x in prev}
    import numpy as np
    for item in b["surfaces"]:
        if item["id"] in matched:continue
        hit=by_key.get(item["source_key"])
        if hit and hit["id"] not in used and hit["layer_id"]==mappings.get(item["layer_id"]):
            lo,hi=np.array(hit["bounds"]);nlo,nhi=np.array(item["bounds"])
            if changes["transform_changed"] or np.all(np.minimum(hi,nhi)>=np.maximum(lo,nlo)-1e-8):
                matched[item["id"]]=hit;used.add(hit["id"])
    old_levels={x["id"]:x for x in a["levels"]};new_levels={x["id"]:x for x in b["levels"]}
    for item in b["surfaces"]:
        hit=matched.get(item["id"])
        if hit:
            assign(new_levels[item["level_id"]],old_levels[hit["level_id"]])
            assign(item,hit)
            changes["matched_surfaces"].append(item["id"])
            if hit.get("geometry_hash")!=item.get("geometry_hash") or changes["transform_changed"]:
                changes["changed_surfaces"].append(item["id"]);item["needs_review"]=True
        else:changes["added_surfaces"].append(item["id"])
    for item in b["layers"]+b["surfaces"]:
        for k in ("layer_id","level_id"):
            if item.get(k) in mappings:item[k]=mappings[item[k]]
        if "surface_ids" in item:item["surface_ids"]=[mappings.get(x,x) for x in item["surface_ids"]]
    new_ids={s["id"] for s in b["surfaces"]}
    changes["orphan_surfaces"]=[s["id"] for s in a["surfaces"] if s["id"] not in new_ids and s["source"]!="manual"]
    if (changes["transform_changed"] or changes["source_changed"]) and not accept:
        raise NDError("REIMPORT_CONFIRM","Fuente/opciones cambiaron: confirme diff antes de publicar",diff=changes)
    for k in ("routes","zones","profiles","agents","schedules","interactions","events"):b[k]=copy.deepcopy(a[k])
    old_links={x.get("source_key"):x for x in a["portals"] if x.get("source")=="import"}
    for link in b["portals"]:
        hit=old_links.get(link.get("source_key"))
        if hit:link["id"]=hit["id"]
    b["portals"].extend(copy.deepcopy(x) for x in a["portals"] if x.get("source")!="import")
    # Manual data persist exactly, never silently remapped. Copy related payloads.
    for k in ("levels","layers","surfaces"):
        for row in a[k]:
            if row.get("source")=="manual":
                row=copy.deepcopy(row);row["needs_review"]=changes["transform_changed"] or changes["source_changed"]
                b[k].append(row)
                if k=="surfaces":
                    bounds=np.asarray(b["bounds"]);rb=np.asarray(row["bounds"]);b["bounds"]=[np.minimum(bounds[0],rb[0]).tolist(),np.maximum(bounds[1],rb[1]).tolist()]
                for p in ("image","vertices","triangles","triangle_surface","mask"):
                    if p in row:new.payloads[row[p]]=old.payloads[row[p]]
    new_ids={s["id"] for s in b["surfaces"]}
    for route in b["routes"]:
        for n in route.get("nodes",[]):
            if n.get("surface_id") not in new_ids:
                n["orphaned"]=True;new.warn("ORPHAN_SURFACE","Nodo conserva coordenada; superficie desaparecida",node_id=n.get("id"))
            elif changes["transform_changed"] or n.get("surface_id") in changes["changed_surfaces"]:n["needs_review"]=True
    for s in changes["orphan_surfaces"]:new.warn("ORPHAN_SURFACE","Superficie anterior ausente",surface_id=s)
    if a.get("behavior_version") is not None:
        b["behavior_version"]=a["behavior_version"];b["behavior_revision"]=a.get("behavior_revision",0)+1
        for k in ("population_groups","nav_grids","templates","condition_keys"):b[k]=copy.deepcopy(a.get(k,{} if k=="condition_keys" else []))
        # Preserve all behavior references, including engine links removed
        # by reimport; disable or mark spatial data for explicit review.
        old_portals={r["id"]:r for r in a["portals"]};present={r["id"] for r in b["portals"]}
        for link in b["portals"]:
            previous=old_portals.get(link["id"])
            if previous and previous.get("from_surface"):
                original=copy.deepcopy(link)
                link.update(copy.deepcopy(previous));link["start"]=original["start"];link["end"]=original["end"]
                if original["start"]!=previous["start"] or original["end"]!=previous["end"] or changes["transform_changed"]:
                    link["orphaned"]=True;link["enabled"]=False;link["needs_review"]=True
        for id,row in old_portals.items():
            if id not in present:
                x=copy.deepcopy(row);x["orphaned"]=True;x["enabled"]=False;b["portals"].append(x)
        new_levels={l["id"] for l in b["levels"]};new_layers={l["id"] for l in b["layers"]}
        for col in ("zones","nav_grids","agents","interactions","portals"):
            for row in b[col]:
                refs=[row[k] for k in ("surface_id","from_surface","to_surface") if row.get(k)]
                if any(r not in new_ids for r in refs) or changes["transform_changed"] or any(r in changes["changed_surfaces"] for r in refs):
                    row["orphaned"]=True;row["needs_review"]=True;new.warn("BEHAVIOR_SPATIAL_REVIEW","Dato ND2 conservado; requiere revisión",record_id=row["id"])
        for r in b["routes"]:
            if (r.get("level_id") and r["level_id"] not in new_levels) or (r.get("layer_id") and r["layer_id"] not in new_layers):r["orphaned"]=True
            if changes["source_changed"] or changes["transform_changed"]:r["status"]="draft"
    b["project_id"]=a["project_id"];b["revision"]=a["revision"];b["reimport_diff"]=changes
    new.validate();return changes
