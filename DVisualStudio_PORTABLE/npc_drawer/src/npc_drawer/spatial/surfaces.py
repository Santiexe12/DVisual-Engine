"""Geometry primitives, polygon triangulation, height-aware surface components."""
import hashlib, math
import numpy as np
from ..core.errors import check,Job
from ..core.models import uid

def triangulate(points):
    p=np.asarray(points,np.float64);n=len(p)
    check(3<=n<=4096 and p.shape==(n,3) and np.isfinite(p).all(),"POLYGON","Polígono inválido")
    if n==3:return [[0,1,2]]
    # Newell projection, validate planarity; ear clipping preserves concave boundaries.
    normal=np.cross(p,np.roll(p,-1,axis=0)).sum(0);ln=np.linalg.norm(normal)
    check(ln>1e-12,"POLYGON","Polígono degenerado")
    q=p-p[0];scale=max(1.,float(np.ptp(p,axis=0).max()));check(np.max(abs(q@normal/ln))<=scale*1e-6,"POLYGON","Polígono no planar")
    a=np.delete(q,int(np.argmax(abs(normal))),axis=1)
    def cross(x,y):return float(x[0]*y[1]-x[1]*y[0])
    sign=1. if sum(cross(a[i],a[(i+1)%n]) for i in range(n))>0 else -1.
    eps=1e-12*scale*scale
    def cc(i,j,k):return sign*cross(a[j]-a[i],a[k]-a[i])
    # Reject crossing nonadjacent edges (including contact/collinear overlap).
    def intersects(i,j,k,l):
        x,y,z,w=a[[i,j,k,l]]
        if np.any(np.maximum(np.minimum(x,y),np.minimum(z,w))>np.minimum(np.maximum(x,y),np.maximum(z,w))+1e-10):return False
        v=[cross(y-x,z-x),cross(y-x,w-x),cross(w-z,x-z),cross(w-z,y-z)]
        return v[0]*v[1]<=eps and v[2]*v[3]<=eps
    check(n<=512,"POLYGON_LIMIT","Polígono muy grande; triangule en herramienta de origen")
    for i in range(n):
        for j in range(i+2,n):
            if i==0 and j==n-1:continue
            check(not intersects(i,(i+1)%n,j,(j+1)%n),"POLYGON","Polígono auto-intersectado")
    ids=list(range(n));out=[]
    while len(ids)>3:
        found=False
        for k,j in enumerate(ids):
            i,l=ids[k-1],ids[(k+1)%len(ids)]
            if cc(i,j,l)<=eps:continue
            if any(cc(i,j,m)>=-eps and cc(j,l,m)>=-eps and cc(l,i,m)>=-eps for m in ids if m not in (i,j,l)):continue
            out.append([i,j,l]);ids.pop(k);found=True;break
        check(found,"POLYGON","No se pudo triangular; colinealidad o topología inválida")
    out.append(ids);return out

def mesh_arrays(vertices,triangles,limits):
    v=np.asarray(vertices,np.float64);f=np.asarray(triangles)
    check(v.ndim==2 and v.shape[1]==3 and 0<len(v)<=limits.vertices and np.isfinite(v).all(),"MESH_LIMIT","Vértices inválidos/excesivos")
    check(f.dtype.kind in "iu" and f.ndim==2 and f.shape[1]==3 and 0<len(f)<=limits.triangles and f.min()>=0 and f.max()<len(v),"MESH_INDEX","Triángulos/índices inválidos")
    limits.mem(v.nbytes+len(f)*300+len(v)*80,"malla y componentes")
    f=np.ascontiguousarray(f,np.int32)
    cross=np.cross(v[f[:,1]]-v[f[:,0]],v[f[:,2]]-v[f[:,0]])
    area=np.linalg.norm(cross,axis=1);good=area>1e-14
    check(good.any(),"MESH_DEGENERATE","Malla sin triángulos no degenerados")
    return np.ascontiguousarray(v),f[good],cross[good]/area[good,None],int((~good).sum())

def components(v,f,normals,job,slope=45.):
    # Weld only exact 3D positions (incl. UV seams); no XZ-only welding.
    _,weld=np.unique(v,axis=0,return_inverse=True);weld=weld.reshape(-1)
    fv=weld[f];nt=len(f)
    # Flat/upward candidate vs walls/downward. No automatic nav connectivity.
    cls=np.where(normals[:,1]>=math.cos(math.radians(slope)),1,np.where(normals[:,1]<=-math.cos(math.radians(slope)),-1,0))
    edges=np.concatenate([fv[:,[0,1]],fv[:,[1,2]],fv[:,[2,0]]]);edges.sort(axis=1)
    owner=np.tile(np.arange(nt,dtype=np.int32),3)
    ix=np.lexsort((edges[:,1],edges[:,0]));edges=edges[ix];owner=owner[ix]
    same=np.all(edges[1:]==edges[:-1],axis=1)
    breaks=np.r_[0,np.flatnonzero(~same)+1,len(edges)]
    parent=np.arange(nt,dtype=np.int32);rank=np.zeros(nt,np.uint8);bound=np.zeros(nt,np.int32)
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=int(parent[i])
        return i
    def join(i,j):
        a,b=root(i),root(j)
        if a==b:return
        if rank[a]<rank[b]:a,b=b,a
        parent[b]=a
        if rank[a]==rank[b]:rank[a]+=1
    for k,(st,en) in enumerate(zip(breaks[:-1],breaks[1:])):
        if k%10000==0:job.step("surface_components",k,len(breaks)-1)
        # Non-manifold edges don't imply connectivity. Different slopes split.
        if en-st==2:
            i,j=map(int,owner[st:en])
            if cls[i]==cls[j]:join(i,j)
            else:bound[i]+=1;bound[j]+=1
        else:np.add.at(bound,owner[st:en],1)
    roots=np.array([root(i) for i in range(nt)],np.int32)
    _,first,inv=np.unique(roots,return_index=True,return_inverse=True)
    order=np.argsort(first);remap=np.empty(len(order),np.int32);remap[order]=np.arange(len(order),dtype=np.int32)
    return remap[inv.reshape(-1)],cls,bound

def add_mesh(doc,name,key,vertices,triangles,job=None,*,role="visual",tags=None,level_label=None,source="import",confidence="REAL",slope=45.,material=None):
    job=job or Job();lim=doc.limits
    check(role in ("visual","collision","navigation","manual"),"MESH_ROLE","Rol de malla inválido")
    existing=[l for l in doc.data["layers"] if l.get("kind")=="mesh"]
    totalv=sum(l["vertex_count"] for l in existing)+len(vertices);totalf=sum(l["triangle_count"] for l in existing)+len(triangles)
    check(totalv<=lim.vertices and totalf<=lim.triangles,"MESH_LIMIT","Presupuesto acumulado de mallas")
    lim.mem(totalv*104+totalf*320,"geometría agregada e índice")
    v,f,n,deg=mesh_arrays(vertices,triangles,lim)
    if deg:doc.warn("DEGENERATE_TRIANGLES","Triángulos degenerados descartados",count=deg,layer=name)
    si,cl,bound=components(v,f,n,job,slope);count=int(si.max())+1
    check(count+len(doc.data["surfaces"])<=lim.nodes,"SURFACE_LIMIT","Demasiadas superficies")
    la=doc.add_layer(name,"mesh",key,len(doc.data["layers"]),source=source,confidence=confidence,role=role,
                    vertex_count=len(v),triangle_count=len(f),tags=tags or [],material=material)
    token=la["id"];la.update(vertices=token+":v",triangles=token+":f",triangle_surface=token+":s",surface_ids=[])
    doc.payloads[la["vertices"]]=v;doc.payloads[la["triangles"]]=f;doc.payloads[la["triangle_surface"]]=si.astype(np.int32)
    order=np.argsort(si,kind="stable");starts=np.r_[0,np.cumsum(np.bincount(si,minlength=count))]
    for i in range(count):
        ix=order[starts[i]:starts[i+1]];points=v[f[ix]]
        lo=points.min((0,1));hi=points.max((0,1))
        candidate=bool(cl[ix[0]]==1)
        # A level represents a connected 3D surface component, not proximity in plan.
        lname=level_label or (f"Cota {float((lo[1]+hi[1])/2):.3f}" if candidate else "Geometría no horizontal")
        lv={"id":uid(),"name":lname,"source_key":f"{key}/level/{i}","source":source,"height_range":[float(lo[1]),float(hi[1])]}
        doc.data["levels"].append(lv)
        h=hashlib.sha256(np.ascontiguousarray(points,dtype="<f8").tobytes()).hexdigest()
        su={"id":uid(),"source_key":f"{key}/component/{i}","name":f"{name} · {i+1}","layer_id":la["id"],"level_id":lv["id"],
            "bounds":[lo.tolist(),hi.tolist()],"geometry_hash":h,"triangle_count":len(ix),"revision":0,"source":source,
            "confidence":confidence,"walkability":"confirmed" if role=="navigation" else ("suggested" if role=="manual" else "unknown"),
            "slope_degrees":[float(np.degrees(np.arccos(np.clip(n[ix,1].max(),-1,1)))),float(np.degrees(np.arccos(np.clip(n[ix,1].min(),-1,1))))],
            "slope_candidate":candidate,"boundary_edges":int(bound[ix].sum()),"tags":tags or [],"role":role}
        doc.data["surfaces"].append(su);la["surface_ids"].append(su["id"])
    if existing or any(l["kind"]!="mesh" for l in doc.data["layers"]):
        b=np.array(doc.data["bounds"]);doc.data["bounds"]=[np.minimum(b[0],v.min(0)).tolist(),np.maximum(b[1],v.max(0)).tolist()]
    else:doc.data["bounds"]=[v.min(0).tolist(),v.max(0).tolist()]
    doc.data["capabilities"]["geometry"]="REAL" if source=="import" else doc.data["capabilities"]["geometry"]
    doc.data["capabilities"]["heights"]="REAL" if source=="import" else doc.data["capabilities"]["heights"]
    doc.data["capabilities"]["layers"]="REAL";doc.data["capabilities"]["collision"]="REAL" if role=="collision" else doc.data["capabilities"]["collision"]
    doc.data["capabilities"]["navigation"]="REAL" if role=="navigation" else doc.data["capabilities"]["navigation"]
    return la
