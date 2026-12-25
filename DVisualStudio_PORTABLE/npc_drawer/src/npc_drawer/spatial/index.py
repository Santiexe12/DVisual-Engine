"""AABB BVH for projected rectangle queries and independent vertical ray hits."""
import numpy as np
from ..core.errors import check,Job
from ..core.coordinates import finite_array

class AABBTree:
    def __init__(self,v,f,job=None,leaf=32):
        self.v=v;self.f=f;self.job=job or Job();self.nodes=[];self.order=np.arange(len(f),dtype=np.int32);self.leaf=leaf
        self.lo=np.minimum(np.minimum(v[f[:,0]],v[f[:,1]]),v[f[:,2]])
        self.hi=np.maximum(np.maximum(v[f[:,0]],v[f[:,1]]),v[f[:,2]])
        center=(self.lo+self.hi)*.5
        def build(a,b):
            if len(self.nodes)%256==0:self.job.check()
            ids=self.order[a:b];low=self.lo[ids].min(0);high=self.hi[ids].max(0)
            k=len(self.nodes);self.nodes.append((low,high,a,b,-1,-1))
            if b-a>leaf:
                axis=int(np.argmax(np.ptp(center[ids],axis=0)));m=(a+b)//2
                self.order[a:b]=ids[np.argpartition(center[ids,axis],m-a)]
                l=build(a,m);r=build(m,b);self.nodes[k]=(low,high,a,b,l,r)
            return k
        build(0,len(f))
    def rect(self,bounds,y_range=None):
        x0,z0,x1,z1=finite_array(bounds,(4,));y0,y1=y_range if y_range else (-np.inf,np.inf)
        lo=np.array([x0,y0,z0]);hi=np.array([x1,y1,z1]);out=[];stack=[0]
        while stack:
            k=stack.pop();a,b,s,e,l,r=self.nodes[k]
            if np.any(b<lo) or np.any(a>hi):continue
            if l>=0:stack.extend([l,r])
            else:
                ids=self.order[s:e];m=np.all(self.hi[ids]>=lo,axis=1)&np.all(self.lo[ids]<=hi,axis=1);out.extend(ids[m].tolist())
        return np.array(out,np.int32)
    def hits(self,x,z,y_range=None):
        ids=self.rect([x,z,x,z],y_range)
        if not len(ids):return []
        p=self.v[self.f[ids]];a=p[:,0];b=p[:,1]-a;c=p[:,2]-a;dx=x-a[:,0];dz=z-a[:,2]
        det=b[:,0]*c[:,2]-b[:,2]*c[:,0];ok=abs(det)>1e-15;safe=np.where(ok,det,1.)
        u=(dx*c[:,2]-dz*c[:,0])/safe;v=(b[:,0]*dz-b[:,2]*dx)/safe;y=a[:,1]+u*b[:,1]+v*c[:,1]
        ok&=(u>=-1e-9)&(v>=-1e-9)&(u+v<=1+1e-9)
        if y_range:ok&=(y>=y_range[0])&(y<=y_range[1])
        return sorted([(int(i),float(h)) for i,h in zip(ids[ok],y[ok])],key=lambda r:(-r[1],r[0]))

class SpatialIndex:
    def __init__(self,doc,job=None):
        self.doc=doc;self.job=job or Job();self.meshes={}
        for l in doc.data["layers"]:
            if l["kind"]=="mesh":self.meshes[l["id"]]=(l,AABBTree(doc.array(l["vertices"]),doc.array(l["triangles"]),self.job),doc.array(l["triangle_surface"]))
    def query_height(self,x,z,*,surface_id=None,level_id=None,y_range=None,roles=None):
        x,z=finite_array([x,z],(2,));out=[];lookup={s["id"]:s for s in self.doc.data["surfaces"]}
        for l,tree,si in self.meshes.values():
            if roles and l["role"] not in roles:continue
            for tri,y in tree.hits(x,z,y_range):
                sid=l["surface_ids"][int(si[tri])];s=lookup[sid]
                if surface_id and sid!=surface_id or level_id and s["level_id"]!=level_id:continue
                out.append({"position":[float(x),y,float(z)],"surface_id":sid,"level_id":s["level_id"],"triangle_index":tri,
                    "layer_id":l["id"],"source":s["source"],"confidence":s["confidence"],"walkability":s["walkability"]})
        # Deduplicate triangles on shared edge of same component, not distinct vertical levels.
        result=[]
        for row in sorted(out,key=lambda r:(-r["position"][1],r["surface_id"],r["triangle_index"])):
            if not any(p["surface_id"]==row["surface_id"] and abs(p["position"][1]-row["position"][1])<=1e-8 for p in result):result.append(row)
        return result
