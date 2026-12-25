"""ND3 open data bundle. Reuses ND1/ND2 neutral serializer; no assets or scripts."""
from pathlib import Path
import copy, csv, os, tempfile, hashlib
from ..core.safeio import atomic_write,canonical,read_json_file,digest_file,inside
from ..core.models import MapDocument
from ..core.errors import Job,check
from ..behavior.models import COLLECTIONS
from ..behavior.routes import route_report
from ..navigation.planner import NavigationProvider
from .neutral import export_neutral_map,read_neutral_map

RECORDS=COLLECTIONS+("layers","surfaces","levels")
FILES=("surfaces","routes","zones","agents","profiles","population_groups","schedules","interactions","portals","events","diagnostics","nav_grids","templates")
def references(value,ids):
    if isinstance(value,str):
        if value in ids:yield value
    elif isinstance(value,list):
        for v in value:yield from references(v,ids)
    elif isinstance(value,dict):
        for k,v in value.items():
            if k!="id":yield from references(v,ids)
def subset(doc,selected):
    """Keep spatial context intact (including all mesh components), prune behavior by transitive IDs."""
    if selected is None:return doc
    d=copy.deepcopy(doc.data);rows={r["id"]:(k,r) for k in RECORDS for r in d.get(k,[])}
    ids=set(rows);selected=set(selected);check(selected<=ids,"SUBSET","Selección desconocida")
    spatial=set(i for i in selected if rows[i][0] in ("layers","levels","surfaces"))
    if spatial:
        for s in d["surfaces"]:
            if s["layer_id"] in spatial or s["level_id"] in spatial:spatial.add(s["id"])
        for k in COLLECTIONS:
            for r in d.get(k,[]):
                if set(references(r,ids))&spatial:selected.add(r["id"])
    # Include group agents and their definitions; all selected entities' forward dependencies.
    keep=set(selected);pending=list(selected)
    while pending:
        i=pending.pop();k,r=rows[i]
        deps=set(references(r,ids))
        if k=="population_groups":deps.update(a["id"] for a in d.get("agents",[]) if a.get("group_id")==i)
        if k in ("layers","surfaces","levels"):deps=set()
        for j in deps-keep:keep.add(j);pending.append(j)
    for k in COLLECTIONS:d[k]=[r for r in d.get(k,[]) if r["id"] in keep or (k=="nav_grids" and r.get("surface_id") in keep)]
    test=MapDocument(d,doc.payloads,doc.limits);test.validate();return test

def validate_export(doc,job=None):
    job=job or Job();diagnostics=list(doc.validate());reports=[]
    nav=NavigationProvider(doc,job)
    for r in doc.data["routes"]:
        if r.get("status") in ("disabled","archived") or r.get("archived"):continue
        profiles=r.get("profile_ids") or [p["id"] for p in doc.data["profiles"]]
        if not profiles:diagnostics.append({"code":"NO_PROFILE","severity":"error","message":"Ruta sin perfil","details":{"entity":r["id"]}})
        for pid in profiles:
            job.check();report=route_report(doc,r,pid,nav,job);reports.append(report)
            if not report["valid"] and not report["errors"]:diagnostics.append({"code":"ROUTE_UNCERTIFIED","severity":"error","message":r["name"],"details":{"entity":r["id"]}})
            for error in report["errors"]:diagnostics.append({"code":error,"severity":"error","message":r["name"],"details":{"entity":r["id"]}})
            for warning in report["warnings"]:diagnostics.append({"code":warning,"severity":"warning","message":r["name"],"details":{"entity":r["id"]}})
    if doc.data["units"]!="meter":diagnostics.append({"code":"UNCALIBRATED","severity":"error","message":"Mapa sin escala métrica"})
    return diagnostics,reports

def export_bundle(doc,destination,selected=None,production=False,accept_warnings=False,previous=None,job=None):
    job=job or Job();dest=Path(destination).absolute()
    check(not dest.exists() and dest.parent.is_dir(),"OUTPUT_EXISTS","Seleccione carpeta nueva")
    d=subset(doc,selected);diagnostics,reports=validate_export(d,job)
    if production:
        check(not any(x.get("severity")=="error" for x in diagnostics),"EXPORT_INVALID","Errores críticos: revise problemas")
        check(accept_warnings or not any(x.get("severity")=="warning" for x in diagnostics),"EXPORT_WARNINGS","Debe aceptar advertencias explícitamente")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".nd3-") as tmp:
        root=Path(tmp)/"bundle";m=export_neutral_map(d,root,job)
        data,_=read_neutral_map(root)
        files={"map_transform.json":data["transform"],"validation.json":{"diagnostics":diagnostics,"routes":reports}}
        for k in FILES:files[k+".json"]=data.get(k,[])
        for n,v in files.items():atomic_write(root/n,canonical(v))
        schema=Path(__file__).resolve().parents[3]/"schemas"/"dvnav.schema.json"
        atomic_write(root/"dvnav.schema.json",schema.read_bytes())
        atomic_write(root/"README.txt",b"dvnav v1; XYZ Y up, XZ horizontal. map.json authoritative. No game physics certification. See NPC Drawer SDK.\n")
        with (root/"waypoints.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.writer(f);w.writerow(["route_id","node_id","index","x","y","z","surface_id","wait"])
            for r in data["routes"]:
                for i,n in enumerate(r["nodes"]):w.writerow([r["id"],n["id"],i,*n["position"],n["surface_id"],n.get("wait",0)])
        old={}
        if previous:
            old_data,_=read_neutral_map(previous);check(old_data["project_id"]==data["project_id"],"PROJECT_ID","Comparación de otro proyecto")
            old={r["id"]:hashlib.sha256(canonical(r)).hexdigest() for r in old_data["routes"]}
        now={r["id"]:hashlib.sha256(canonical(r)).hexdigest() for r in data["routes"]}
        diff={"added":sorted(now.keys()-old.keys()),"removed":sorted(old.keys()-now.keys()),"modified":sorted(k for k in now.keys()&old.keys() if now[k]!=old[k])}
        atomic_write(root/"changes.json",canonical(diff))
        m.update(stage="ND3",mode="production" if production else "draft",navigation_certified=False,warning_count=sum(x.get("severity")=="warning" for x in diagnostics),error_count=sum(x.get("severity")=="error" for x in diagnostics),files={p.relative_to(root).as_posix():digest_file(p,job) for p in sorted(root.rglob("*")) if p.is_file() and p.name!="manifest.json"})
        atomic_write(root/"manifest.json",canonical(m));job.check();check(not dest.exists(),"OUTPUT_EXISTS","Destino apareció");os.rename(root,dest)
    return m

def read_bundle(root):
    root=Path(root);data,payloads=read_neutral_map(root);m=read_json_file(root/"manifest.json",MapDocument().limits)
    check(m.get("stage")=="ND3","SCHEMA_VERSION","No es bundle ND3")
    for name,h in m["files"].items():check(digest_file(inside(root,name))==h,"PAYLOAD_HASH","Archivo alterado",name=name)
    for k in FILES:check(read_json_file(root/(k+".json"),MapDocument().limits)==data.get(k,[]),"EXPORT_MISMATCH","Colección no coincide",collection=k)
    return data,payloads
