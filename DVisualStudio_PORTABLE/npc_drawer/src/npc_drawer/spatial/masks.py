"""Non-semantic raster selections and explicit manual geometry."""
import numpy as np
from collections import deque
from ..core.errors import check,Job
from ..core.models import uid
from ..core.coordinates import finite_array
from ..importers.raster import image_open
from .surfaces import triangulate,add_mesh

def color_mask(doc,layer_id,rgb,tolerance,job=None,seed=None):
    job=job or Job();l=next((x for x in doc.data["layers"] if x["id"]==layer_id and x["kind"]=="raster"),None)
    check(l is not None,"MASK_LAYER","Seleccione capa raster")
    c=finite_array(rgb,(3,));check(np.all((c>=0)&(c<=255)) and 0<=tolerance<=441.7,"MASK_OPTIONS","Color/tolerancia inválidos")
    with image_open(doc.path(l["image"]),doc.limits) as im:
        w,h=im.size;doc.limits.mem(w*h*32,"máscara de color")
        a=np.asarray(im.convert("RGB"),dtype=np.int16);delta=a-c.astype(np.int16)
    match=(np.sum(delta.astype(np.int32)**2,axis=2)<=tolerance**2)
    if seed is not None:
        x,y=map(int,seed);check(0<=x<w and 0<=y<h,"MASK_SEED","Semilla fuera de imagen")
        # Flood-fill via scanline runs, bounded queue; no semantic inference.
        out=np.zeros_like(match);q=deque([(x,y)]);processed=0
        while q:
            x,y=q.popleft()
            if out[y,x] or not match[y,x]:continue
            lft=rgt=x
            while lft and match[y,lft-1] and not out[y,lft-1]:lft-=1
            while rgt+1<w and match[y,rgt+1] and not out[y,rgt+1]:rgt+=1
            out[y,lft:rgt+1]=True
            for yy in (y-1,y+1):
                if 0<=yy<h:
                    row=match[yy,lft:rgt+1]&~out[yy,lft:rgt+1]
                    starts=np.flatnonzero(row&~np.r_[False,row[:-1]])
                    q.extend((lft+int(a),yy) for a in starts)
            processed+=1
            if processed%512==0:job.check()
            check(len(q)<=max(4096,w*h//8),"MASK_LIMIT","Región demasiado fragmentada")
        match=out
    job.check();key="mask:"+uid();doc.payloads[key]=match
    return doc.add_layer("Selección de color","mask",key,len(doc.data["layers"]),source="manual",confidence="ESTIMATED",
        mask=key,raster_layer_id=layer_id,source_size=l["source_size"],color=list(rgb),tolerance=tolerance,seed=seed,
        selected_pixels=int(match.sum()),semantic="unconfirmed")
def manual_polygon(doc,points,kind,job=None,height=0.):
    check(kind in ("walkable","obstacle"),"MANUAL_TYPE","Selección manual inválida")
    p=finite_array(points);check(p.ndim==2 and p.shape[1]==2 and len(p)>=3,"POLYGON","Puntos XZ requeridos")
    v=np.c_[p[:,0],np.full(len(p),float(height)),p[:,1]]
    f=np.array(triangulate(v),np.int32)
    # Ensure upward normals for manual plane.
    if np.cross(v[f[0,1]]-v[f[0,0]],v[f[0,2]]-v[f[0,0]])[1]<0:f=f[:,[0,2,1]]
    key="manual:"+uid();l=add_mesh(doc,"Área manual",key,v,f,job,role="manual",source="manual",confidence="MANUAL",tags=[kind])
    for s in doc.data["surfaces"]:
        if s["layer_id"]==l["id"]:s["walkability"]="confirmed" if kind=="walkable" else "blocked"
    return l
