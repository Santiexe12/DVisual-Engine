"""UI-independent editing session. Uses existing domain commands and atomic project storage."""
from pathlib import Path
import copy
from ..core.storage import Project
from ..core.models import MapDocument
from ..core.safeio import canonical
from ..core.errors import check,Job
from ..behavior.models import init,profile,node,route,zone,group,schedule,entry,interaction,portal
from ..behavior.routes import RouteEditor,find
from ..behavior.commands import CommandHistory
from ..behavior.geometry import paint_mask
from ..behavior.population import generate
from ..navigation.planner import NavigationProvider
from ..spatial.index import SpatialIndex
from ..spatial.masks import manual_polygon
from ..importers.registry import import_map

class Session:
    def __init__(self,p,doc=None):
        self.project=p;self.token=p.token();self.doc=doc or p.load()
        self.history=CommandHistory(self.doc);self.routes=RouteEditor(self.doc,self.history)
        self.dirty=False;self.generation=0;self.stack=[];self.redos=[];self.spatial_revision=0;self.index=None
    @classmethod
    def create(cls,source,dest,options=None,job=None):
        p=Project(dest);check(p.token() is None and not p.root.exists(),"PROJECT_EXISTS","Destino nuevo")
        doc=import_map(source,options or {},job=job)
        try:p.save(doc,None,job)
        finally:doc.close()
        return cls(p)
    def snapshot(self):
        return MapDocument(copy.deepcopy(self.doc.data),dict(self.doc.payloads),self.doc.limits)
    def touch(self):self.generation+=1;self.dirty=True
    def behavior(self,label,fn):
        before=self.doc.data["behavior_revision"];out=fn()
        if self.doc.data["behavior_revision"]!=before:
            self.stack.append(("behavior",None));self.redos.clear();self.touch()
            # ND2 history can compact; stop at its oldest retained command.
            while len(self.stack)>256:self.stack.pop(0)
        return out
    def spatial(self,label,fn):
        keys=("layers","levels","surfaces","bounds","diagnostics","capabilities","units","transform","import_options")
        before={k:copy.deepcopy(self.doc.data[k]) for k in keys};payloads=dict(self.doc.payloads)
        try:
            out=fn();self.doc.validate()
            after={k:copy.deepcopy(self.doc.data[k]) for k in keys};newp=dict(self.doc.payloads)
            check(len(canonical(before))+len(canonical(after))<=8*1024**2,"UNDO_BUDGET","Operación espacial grande")
        except BaseException:self.doc.data.update(before);self.doc.payloads=payloads;raise
        self.stack.append(("spatial",(before,payloads,after,newp)));self.redos.clear();self.history.bytes-=sum(x.bytes for x in self.history.redo_stack);self.history.redo_stack.clear()
        if len(self.stack)>32:self.stack=self.stack[-32:]
        self.spatial_revision+=1;self.index=None;self.touch();return out
    def undo(self,redo=False):
        source,target=(self.redos,self.stack) if redo else (self.stack,self.redos)
        if not source:return False
        kind,record=source[-1]
        if kind=="behavior":
            if not (self.history.redo() if redo else self.history.undo()):return False
        else:
            before,payloads,after,newp=record;self.doc.data.update(copy.deepcopy(after if redo else before));self.doc.payloads=dict(newp if redo else payloads)
            self.doc.validate();self.spatial_revision+=1;self.index=None
        target.append(source.pop());self.touch();return True
    def calibrate_planar(self,scale,rotation,origin,flip=False):
        from ..core.coordinates import MapTransform,bounds_transform
        d=self.doc.data
        check(not d["surfaces"] and not any(d[k] for k in ("routes","zones","agents","interactions","portals")),"CALIBRATION_CONFLICT","Calibra antes de crear geometría mundo; reimportación requiere revisión explícita")
        check(len(d["layers"])==1 and d["layers"][0]["kind"]=="raster","CALIBRATION","Calibración directa de raster; otros formatos usan opciones de importación")
        t=MapTransform.planar(scale,rotation,origin,flip,"meter")
        def op():
            self.doc.set_transform(t);w,h=d["layers"][0]["source_size"];d["bounds"]=bounds_transform([[0,0,0],[w,0,h]],t);d["import_options"].update(scale=scale,rotation=rotation,origin=list(origin),flip_vertical=flip,units="meter")
        self.spatial("Calibrar",op)
    def ensure_profile(self):
        if not self.doc.data["profiles"]:
            p=profile();self.behavior("Perfil",lambda:self.history.transact("Perfil",lambda d:d["profiles"].append(p)))
        return self.doc.data["profiles"][0]["id"]
    def point(self,x,z,sid):
        if self.index is None:self.index=SpatialIndex(self.doc)
        hits=self.index.query_height(x,z,surface_id=sid)
        check(bool(hits),"NO_SURFACE","El punto no está sobre la superficie seleccionada")
        return [float(x),float(hits[0]["position"][1]),float(z)]
    def add_route(self,name,points,sid,kind="linear",snap=False):
        pid=self.ensure_profile();ns=[node(p,sid) for p in points]
        check(len(ns)>=2,"ROUTE","Dibuja al menos dos nodos")
        if snap:
            nav=NavigationProvider(self.doc)
            for n in ns:
                p=nav.snap(n["position"],sid,pid,.5)
                if p:n["position"]=list(p[2])
        s=next(s for s in self.doc.data["surfaces"] if s["id"]==sid)
        r=route(name,ns,kind,profile_ids=[pid],layer_id=s["layer_id"],level_id=s["level_id"])
        return self.behavior("Ruta",lambda:self.routes.add(r))
    def brush(self,name,stroke,sid,radius,selected=None,erase=False):
        z=next((z for z in self.doc.data["zones"] if z["id"]==selected and z["surface_id"]==sid and z["geometry"]["type"]=="mask"),None)
        check(not erase or z is not None,"ZONE_BRUSH","Selecciona una zona pintada del piso")
        previous=z["geometry"] if z else None
        geom=paint_mask(stroke,previous["cell_size"] if previous else .5,radius,tuple(previous["origin"]) if previous else (0,0),erase,previous)
        rec=zone(name,sid,geom) if z is None else dict(z,geometry=geom)
        def op(d):d["zones"]=[x for x in d["zones"] if x["id"]!=rec["id"]]+[rec]
        self.behavior("Pincel",lambda:self.history.transact("Pincel",op));return rec["id"]
    def patch(self,collection,ids,values):
        def op(d):
            for r in d[collection]:
                if r["id"] in ids:r.update(copy.deepcopy(values))
        return self.behavior("Editar",lambda:self.history.transact("Editar",op))
    def add(self,k,r):
        self.behavior("Añadir",lambda:self.history.transact("Añadir",lambda d:d[k].append(r)));return r["id"]
    def save_snapshot(self,snapshot,token,job):
        return self.project.save(snapshot,token,job)
    def saved(self,generation,revision):
        self.token=self.project.token();self.doc.data["revision"]=revision
        if generation==self.generation:self.dirty=False
    def save(self,job=None):
        rev=self.save_snapshot(self.snapshot(),self.token,job or Job());self.saved(self.generation,rev);return rev
