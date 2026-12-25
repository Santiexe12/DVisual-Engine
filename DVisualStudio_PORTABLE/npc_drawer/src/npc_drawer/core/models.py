"""Versioned immutable-ish document plus lazily accessible typed payloads."""
from __future__ import annotations
import uuid, copy, hashlib, math
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from .errors import NDError,check,diag,Limits
from .coordinates import MapTransform,finite_array
from .safeio import canonical,load_array,depth_check

def uid():return str(uuid.uuid4())
def is_uuid(s):
    try:return isinstance(s,str) and str(uuid.UUID(s))==s
    except (ValueError,TypeError,AttributeError):return False
CAPABILITIES=("image","geometry","heights","collision","navigation","layers","units","objects","materials","metadata")
STATUS=("REAL","ESTIMATED","MANUAL","UNAVAILABLE")
COLLECTIONS=("layers","surfaces","routes","zones","profiles","agents","schedules","interactions","portals","events")
def capa(**k):
    return {n:k.get(n,"UNAVAILABLE") for n in CAPABILITIES}
def layer(name,kind,key,order=0,level_id=None,source="import",confidence="REAL",**kw):
    return {"id":uid(),"name":str(name),"kind":kind,"source_key":key,"order_key":order,"level_id":level_id,"source":source,
            "confidence":confidence,"visible":True,"locked":False,"opacity":1.,**kw}

@dataclass
class NDResult:
    document:object
    diagnostics:list

class MapDocument:
    def __init__(self,data=None,payloads=None,limits=None,sources=None):
        self.limits=limits or Limits();self.sources=sources
        self.data=data if data is not None else {"schema":"dvworld","schema_version":1,"project_id":uid(),"revision":0,
            "source_fingerprint":"0"*64,"source_files":[],"importer":"","import_options":{},"coordinate_system":{"handedness":"right","up":"Y","plane":"XZ"},
            "units":"map_unit","transform":MapTransform(np.eye(4)).to_json(),"capabilities":capa(),"levels":[],
            "bounds":[[0.,0.,0.],[1.,0.,1.]],"diagnostics":[],"payloads":{},**{k:[] for k in COLLECTIONS}}
        self.payloads=payloads or {}
    @property
    def transform(self):return MapTransform.from_json(self.data["transform"])
    def set_transform(self,t):
        self.data["transform"]=t.to_json();self.data["units"]=t.units;self.data["capabilities"]["units"]="MANUAL" if t.units=="meter" else "UNAVAILABLE"
    def array(self,k):
        check(k in self.payloads,"MISSING_PAYLOAD","Array ausente",key=k)
        a=self.payloads[k];return a if isinstance(a,np.ndarray) else load_array(a,self.limits)
    def path(self,k):
        check(k in self.payloads,"MISSING_PAYLOAD","Binario ausente",key=k)
        v=self.payloads[k];check(isinstance(v,Path),"PAYLOAD_TYPE","Se requiere archivo");return v
    def warn(self,code,message,**kw):self.data["diagnostics"].append(diag(code,message,**kw))
    def add_layer(self,*a,**kw):
        l=layer(*a,**kw);self.data["layers"].append(l);return l
    def close(self):
        if self.sources:self.sources.close();self.sources=None
    def validate(self,deep=True):
        try:return self._validate(deep)
        except NDError:raise
        except (KeyError,TypeError,ValueError,AttributeError,IndexError,OverflowError) as exc:
            raise NDError("DOCUMENT","Documento malformado",error=str(exc)[:300]) from exc
    def _validate(self,deep=True):
        d=self.data;check(d.get("schema")=="dvworld" and d.get("schema_version")==1,"SCHEMA_VERSION","Versión dvworld incompatible")
        check(is_uuid(d.get("project_id")) and type(d.get("revision"))==int and d["revision"]>=0,"DOCUMENT","Proyecto/revisión inválido")
        check(isinstance(d.get("source_fingerprint"),str) and len(d["source_fingerprint"])==64 and all(c in "0123456789abcdef" for c in d["source_fingerprint"]),"DOCUMENT","Fingerprint inválido")
        depth_check(d,self.limits);t=self.transform;check(t.units==d["units"],"UNITS","Unidades inconsistentes")
        check(d["coordinate_system"]=={"handedness":"right","up":"Y","plane":"XZ"},"COORDINATES","Sistema interno inválido")
        b=finite_array(d["bounds"],(2,3));check(np.all(b[1]>=b[0]),"BOUNDS","Bounds invertidos")
        check(set(d["capabilities"])==set(CAPABILITIES) and set(d["capabilities"].values())<=set(STATUS),"CAPABILITIES","Procedencia inválida")
        ids=set();level_ids=set()
        for l in d["levels"]:
            check(is_uuid(l.get("id")) and l["id"] not in ids,"DUPLICATE_ID","ID de piso inválido")
            level_ids.add(l["id"]);ids.add(l["id"])
        for key in COLLECTIONS:
            rows=d.get(key);check(isinstance(rows,list) and len(rows)<=self.limits.nodes,"DOCUMENT","Colección inválida",collection=key)
            for row in rows:
                check(isinstance(row,dict) and is_uuid(row.get("id")) and row["id"] not in ids,"DUPLICATE_ID","ID inválido/duplicado",collection=key)
                ids.add(row["id"])
                if key in ("layers","surfaces"):
                    check(row.get("confidence") in STATUS and (row.get("level_id") is None or row["level_id"] in level_ids),"REFERENCE","Piso/procedencia inválido")
                    if key=="layers":
                        check(type(row["visible"]) is bool and type(row["locked"]) is bool and 0<=row["opacity"]<=1 and type(row["order_key"]) in (int,float),"LAYER","Estado de capa inválido")
        mesh_layers=[l for l in d["layers"] if l.get("kind")=="mesh"]
        check(sum(l["vertex_count"] for l in mesh_layers)<=self.limits.vertices and sum(l["triangle_count"] for l in mesh_layers)<=self.limits.triangles,"MESH_LIMIT","Presupuesto acumulado de mallas")
        surface_map={s["id"]:s for s in d["surfaces"]};surface_ids=set(surface_map);layer_ids={l["id"] for l in d["layers"]}
        for s in d["surfaces"]:
            check(s.get("layer_id") in layer_ids and s.get("walkability") in ("unknown","suggested","confirmed","blocked"),"REFERENCE","Superficie inválida")
            b=finite_array(s["bounds"],(2,3));check(np.all(b[1]>=b[0]),"BOUNDS","Superficie con bounds invertidos")
        for l in d["layers"]:
            for k in ("image","vertices","triangles","triangle_surface","mask"):
                if k in l:check(l[k] in self.payloads,"MISSING_PAYLOAD","Capa sin payload",field=k,layer=l["id"])
            if l.get("kind")=="tilelayer":
                for ch in l.get("chunks",[]):
                    check(ch["payload"] in self.payloads,"MISSING_PAYLOAD","Chunk ausente")
                    if deep:
                        a=self.array(ch["payload"]);check(a.dtype==np.uint32 and a.shape==(ch["height"],ch["width"]),"TILED_DATA","Chunk persistido inválido")
            if deep and l.get("kind")=="mesh":
                v=self.array(l["vertices"]);f=self.array(l["triangles"]);si=self.array(l["triangle_surface"])
                check(v.dtype==np.float64 and v.ndim==2 and v.shape[1]==3 and 0<len(v)<=self.limits.vertices and np.isfinite(v).all(),"MESH","Vértices inválidos")
                check(f.dtype.kind in "iu" and f.ndim==2 and f.shape[1]==3 and 0<len(f)<=self.limits.triangles and int(f.min())>=0 and int(f.max())<len(v),"MESH","Índices inválidos")
                check(len(v)==l["vertex_count"] and len(f)==l["triangle_count"],"MESH","Conteos no coinciden con binarios")
                keys=l.get("surface_ids",[])
                check(si.dtype.kind in "iu" and si.shape==(len(f),) and si.min()>=0 and si.max()<len(keys) and len(set(keys))==len(keys) and set(keys)<=surface_ids,"REFERENCE","Asignación de superficies inválida")
                check(all(surface_map[k]["layer_id"]==l["id"] for k in keys),"REFERENCE","Superficie de otra capa")
        for ts in d.get("tilesets",[]):
            for row in [ts,*ts.get("tiles",{}).values()]:
                if "image" in row:check(row["image"] in self.payloads,"MISSING_PAYLOAD","Imagen de tileset ausente")
        for route in d["routes"]:
            for n in route.get("nodes",[]):
                if n.get("surface_id") not in surface_ids:
                    check(n.get("orphaned") is True,"REFERENCE","Nodo sin superficie y no marcado huérfano")
                finite_array(n.get("position"),(3,))
        from ..behavior.models import validate_behavior
        return list(d["diagnostics"])+validate_behavior(self)
    def summary(self):
        d=self.data
        return {k:d[k] for k in ("project_id","revision","source_fingerprint","importer","units","transform","bounds","capabilities","diagnostics")}|{"layers":len(d["layers"]),"levels":len(d["levels"]),"surfaces":len(d["surfaces"]),"metric_certification":False}
