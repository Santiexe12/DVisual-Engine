"""Open dvmap JSON contract; explicit roles and engine-provided geometry, links."""
import numpy as np
from ..core.errors import check,Job
from ..core.coordinates import finite_array,MapTransform
from ..core.models import uid
from ..spatial.surfaces import add_mesh,triangulate
from .mesh import root_transform

def neutral(sources,doc,options,job):
    d=sources.json(sources.main)
    check(d.get("schema")=="dvmap" and d.get("schema_version")==1,"SCHEMA_VERSION","dvmap v1 requerido")
    cs=d.get("coordinate_system");check(isinstance(cs,dict) and cs.get("up") in ("Y","Z") and cs.get("handedness") in ("right","left") and d.get("units") in ("meter","map_unit"),"COORDINATES","dvmap requiere ejes/unidades declarados")
    t=root_transform({"source_up":cs["up"],"source_handedness":cs["handedness"],"units":d["units"],**options});doc.set_transform(t)
    if d["units"]=="meter" and not options:doc.data["capabilities"]["units"]="REAL"
    keys=set()
    for i,l in enumerate(d.get("layers",[])):
        key=l.get("key",str(i));check(isinstance(key,str) and key not in keys,"DV_MAP_LAYER","Clave de origen duplicada");keys.add(key)
        role=l.get("role","visual");check(role in ("visual","collision","navigation"),"DV_MAP_ROLE","Rol inválido")
        v=finite_array(l.get("vertices"));check(v.ndim==2 and v.shape[1]==3 and 0<len(v)<=doc.limits.vertices,"MESH_LIMIT","Vértices dvmap inválidos")
        if "triangles" in l:
            f=np.asarray(l["triangles"]);check(f.dtype.kind in "iu" and f.ndim==2 and f.shape[1]==3,"MESH_INDEX","Índices enteros requeridos")
        else:
            rows=[]
            for poly in l.get("polygons",[]):
                check(isinstance(poly,list) and len(poly)>=3 and all(type(x)==int and 0<=x<len(v) for x in poly),"MESH_INDEX","Polígono dvmap inválido")
                rows.extend([[poly[x] for x in tri] for tri in triangulate(v[poly])])
                check(len(rows)<=doc.limits.triangles,"MESH_LIMIT","Demasiados polígonos")
            f=np.asarray(rows,np.int32)
        world=t.point(v)
        if t.handedness=="mirrored":f=f[:,[0,2,1]]
        la=add_mesh(doc,l.get("name",key),f"dvmap/{key}",world,f,job,role=role,tags=l.get("tags",[]),level_label=l.get("level"),
                    material=l.get("material"))
        if "polygons" in l:la["original_polygons"]=l["polygons"]
        la["engine_metadata"]=l.get("metadata",{});la["areas"]=l.get("areas",[])
        if role=="navigation" and la["engine_metadata"].get("enabled") is False:
            for su in doc.data["surfaces"]:
                if su["layer_id"]==la["id"]:su["walkability"]="blocked"
            doc.warn("NAV_DISABLED","Región de navegación desactivada por el motor",layer=la["id"])
    check(any(l["kind"]=="mesh" for l in doc.data["layers"]),"DV_MAP_EMPTY","dvmap sin geometría")
    for i,r in enumerate(d.get("links",[])):
        p=t.point(finite_array([r.get("start"),r.get("end")],(2,3)))
        doc.data["portals"].append({"id":uid(),"name":r.get("name","Link"),"source_key":f"dvmap/link/{i}",
            "start":p[0].tolist(),"end":p[1].tolist(),"bidirectional":bool(r.get("bidirectional",True)),"enabled":bool(r.get("enabled",True)),
            "source":"import","confidence":"REAL","needs_surface_assignment":True,"metadata":r.get("metadata",{})})
    doc.data["engine_objects"]=d.get("objects",[])
    if doc.data["engine_objects"]:doc.data["capabilities"]["objects"]="REAL"
    doc.data["capabilities"]["metadata"]="REAL"
    for w in d.get("warnings",[]):doc.warn("ENGINE_LIMITATION",str(w))
    doc.warn("NAV_LINKS_UNRESOLVED","Links de motor preservados; conectividad solo después de asignación explícita de superficies (ND2)")
