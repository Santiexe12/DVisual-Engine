"""Column-vector affine matrices, float64; source planar (x,0,z), world RH Y up."""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from .errors import check

def finite_array(x,shape=None):
    try:a=np.asarray(x,dtype=np.float64)
    except (TypeError,ValueError,OverflowError) as exc:
        from .errors import NDError
        raise NDError("BAD_NUMBER","Datos numéricos inválidos") from exc
    check((shape is None or a.shape==shape) and np.isfinite(a).all(),"BAD_NUMBER","Números no finitos o dimensiones inválidas")
    return a

def affine(m):
    a=finite_array(m,(4,4))
    check(np.allclose(a[3],[0,0,0,1],rtol=0,atol=1e-12),"BAD_MATRIX","Matriz no afín")
    s=np.linalg.svd(a[:3,:3],compute_uv=False)
    check(s[-1]>max(1e-15,s[0]*1e-12),"DEGENERATE_TRANSFORM","Transformación singular o mal condicionada")
    return a

@dataclass(frozen=True)
class MapTransform:
    matrix:np.ndarray
    units:str="map_unit"
    source_axes:str="X horizontal, Y arriba, Z plano"
    method:str="identity"
    residuals:tuple=()
    def __post_init__(self):
        m=affine(self.matrix).copy();m.flags.writeable=False
        object.__setattr__(self,"matrix",m)
        check(self.units in ("meter","map_unit"),"UNITS","Unidad no admitida")
        check(all(np.isfinite(self.residuals)),"BAD_NUMBER","Residuales inválidos")
    @property
    def inverse(self):return np.linalg.inv(self.matrix)
    @property
    def handedness(self):return "mirrored" if np.linalg.det(self.matrix[:3,:3])<0 else "preserved"
    def point(self,p):
        a=finite_array(p);check(a.ndim>=1 and a.shape[-1]==3,"COORDINATES","Se requieren puntos XYZ")
        return a@self.matrix[:3,:3].T+self.matrix[:3,3]
    def source(self,p):
        a=finite_array(p);check(a.ndim>=1 and a.shape[-1]==3,"COORDINATES","Se requieren puntos XYZ")
        inv=self.inverse;return a@inv[:3,:3].T+inv[:3,3]
    def vector(self,v):return finite_array(v)@self.matrix[:3,:3].T
    def normal(self,n):
        a=finite_array(n)@np.linalg.inv(self.matrix[:3,:3])
        l=np.linalg.norm(a,axis=-1,keepdims=True);check(np.all(l>1e-15),"NORMAL","Normal nula")
        return a/l
    def to_json(self):
        return {"world_from_source":self.matrix.tolist(),"source_from_world":self.inverse.tolist(),
                "convention":"row-major storage; column vectors; XYZ; Y up; right-handed world; XZ plane",
                "source_axes":self.source_axes,"units":self.units,"handedness":self.handedness,"method":self.method,
                "residuals":list(self.residuals)}
    @classmethod
    def from_json(cls,d):
        t=cls(d["world_from_source"],d["units"],d.get("source_axes","XYZ"),d.get("method","identity"),tuple(d.get("residuals",[])))
        check(np.allclose(finite_array(d["source_from_world"],(4,4)),t.inverse,rtol=1e-10,atol=1e-8),"BAD_MATRIX","Inversa persistida incoherente")
        return t
    @classmethod
    def planar(cls,scale=1.,angle_deg=0.,origin=(0.,0.,0.),flip_vertical=False,units="map_unit"):
        s=float(scale);check(np.isfinite(s) and s>0,"CALIBRATION","Escala debe ser positiva")
        a=np.deg2rad(float(angle_deg));c=np.cos(a);q=np.sin(a)
        rot=np.array([[c,-q],[q,c]])@np.diag([s,-s if flip_vertical else s])
        m=np.eye(4);m[np.ix_([0,2],[0,2])]=rot;m[:3,3]=finite_array(origin,(3,))
        return cls(m,units,"pixel x derecha, pixel v abajo; fuente [u,0,v]","planar")
    @classmethod
    def calibrate(cls,source_px,world_xz,*,flip_vertical=False,affine_requested=False,units="meter",height=0.,prior=None):
        p=finite_array(source_px);q=finite_array(world_xz)
        check(p.ndim==2 and p.shape==q.shape and p.shape[1]==2 and 1<=len(p)<=1000,"CALIBRATION","Pares de puntos inválidos")
        f=np.diag([1.,-1. if flip_vertical else 1.]);r=p@f.T
        if len(p)==1:
            lin=(prior.matrix[np.ix_([0,2],[0,2])] if prior else f);off=q[0]-lin@p[0]
        elif affine_requested:
            check(len(p)>=3,"CALIBRATION","Afín requiere tres puntos no colineales")
            x=np.c_[r,np.ones(len(r))];coef,_,rank,_=np.linalg.lstsq(x,q,rcond=None)
            check(rank==3,"DEGENERATE_TRANSFORM","Puntos colineales");lin=coef[:2].T@f;off=coef[2]
        else:
            # Least-squares similarity (direct rotation, no reflection except requested vertical flip).
            x=r-r.mean(0);y=q-q.mean(0);den=float((x*x).sum());check(den>1e-20,"DEGENERATE_TRANSFORM","Puntos de referencia coincidentes")
            a=float((x*y).sum()/den);b=float((x[:,0]*y[:,1]-x[:,1]*y[:,0]).sum()/den)
            lin=np.array([[a,-b],[b,a]])@f;off=q.mean(0)-lin@p.mean(0)
        m=np.eye(4);m[np.ix_([0,2],[0,2])]=lin;m[[0,2],3]=off;m[1,3]=height
        residual=np.linalg.norm(p@lin.T+off-q,axis=1)
        return cls(m,units,"pixel [u,0,v]","affine" if affine_requested else "reference",tuple(residual.tolist()))

def bounds_transform(bounds,t):
    a=finite_array(bounds,(2,3));lo,hi=a
    corners=np.array([[x,y,z] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])])
    p=t.point(corners);return [p.min(0).tolist(),p.max(0).tolist()]

def screen_from_plane(bounds,width,height,padding=0):
    b=finite_array(bounds,(4,));xmin,zmin,xmax,zmax=b
    check(xmax>xmin and zmax>zmin and width>2*padding and height>2*padding,"VIEWPORT","Extensión de vista inválida")
    scale=min((width-2*padding)/(xmax-xmin),(height-2*padding)/(zmax-zmin))
    return np.array([[scale,0,(width-scale*(xmin+xmax))/2],[0,scale,(height-scale*(zmin+zmax))/2],[0,0,1.]],np.float64)
