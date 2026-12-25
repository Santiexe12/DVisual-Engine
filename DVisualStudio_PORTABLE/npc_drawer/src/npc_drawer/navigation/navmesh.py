"""Profile-aware triangle adjacency, portal funnel and conservative edge clearance."""
from __future__ import annotations
import math,heapq
from collections import defaultdict
import numpy as np
from ..core.errors import Job,check
from ..spatial.index import AABBTree
from ..behavior.geometry import segdist2,point_seg2,cross
from .types import Status,LocalPath,length,LRU
EPS=1e-8
def xz(p):return (float(p[0]),float(p[2]))
def same(a,b):return math.dist(a,b)<=EPS
def funnel(start,end,portals):
    """Simple-stupid funnel, portal endpoints ordered left/right in the XZ plane."""
    sequence=[(start,start)]+portals+[(end,end)]
    apex=left=right=start;ai=li=ri=0;out=[start];i=1
    while i<len(sequence):
        l,r=sequence[i]
        if cross(xz(apex),xz(right),xz(r))<=EPS:
            if same(apex,right) or cross(xz(apex),xz(left),xz(r))>EPS:right=r;ri=i
            else:
                out.append(left);apex=left;ai=li;left=right=apex;li=ri=ai;i=ai+1;continue
        if cross(xz(apex),xz(left),xz(l))>=-EPS:
            if same(apex,left) or cross(xz(apex),xz(right),xz(l))<-EPS:left=l;li=i
            else:
                out.append(right);apex=right;ai=ri;left=right=apex;li=ri=ai;i=ai+1;continue
        i+=1
    if not same(out[-1],end):out.append(end)
    return out

class Boundary:
    def __init__(self,segments,cell=2.):
        self.seg=segments;self.cell=cell;self.grid=defaultdict(list);self.wide=[]
        for i,(a,b) in enumerate(segments):
            x0=math.floor(min(a[0],b[0])/cell);x1=math.floor(max(a[0],b[0])/cell);z0=math.floor(min(a[1],b[1])/cell);z1=math.floor(max(a[1],b[1])/cell)
            if (x1-x0+1)*(z1-z0+1)>256:self.wide.append(i);continue
            for x in range(x0,x1+1):
                for z in range(z0,z1+1):self.grid[x,z].append(i)
    def clear(self,a,b,r):
        x0=math.floor((min(a[0],b[0])-r)/self.cell);x1=math.floor((max(a[0],b[0])+r)/self.cell)
        z0=math.floor((min(a[1],b[1])-r)/self.cell);z1=math.floor((max(a[1],b[1])+r)/self.cell)
        if (x1-x0+1)*(z1-z0+1)>16384:return False
        ids=set(self.wide)
        for x in range(x0,x1+1):
            for z in range(z0,z1+1):ids.update(self.grid.get((x,z),[]))
        for i in ids:
            d=segdist2(a,b,*self.seg[i])
            if d+EPS<r*r or d<=EPS**2:return False
        return True

class NavMeshSurface:
    def __init__(self,sid,v,f,regions,tags,job=None,blockers=(),triangle_tags=None,area_mapping_unknown=False):
        self.sid=sid;self.v=np.ascontiguousarray(v,np.float64);self.f=np.ascontiguousarray(f,np.int32);self.regions=regions;self.tags=tags;self.triangle_tags=triangle_tags or [tuple(tags)]*len(f);self.area_mapping_unknown=area_mapping_unknown;self.blockers=list(blockers);job=job or Job()
        p=self.v[self.f];self.centers=p.mean(1);normal=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]);self.slopes=np.degrees(np.arccos(np.clip(abs(normal[:,1])/np.maximum(np.linalg.norm(normal,axis=1),1e-20),0,1)))
        self.tree=AABBTree(self.v,self.f,job);self.edges=defaultdict(list);self.shared={};self.adj=defaultdict(list);self._profiles={}
        # Exact 3D edge match at explicit tolerance 1e-6, confirm true distance.
        def quant(v):return tuple(round(float(q)*1e6) for q in v)
        for i,tri in enumerate(self.f):
            if i%2048==0:job.check()
            for a,b in zip(tri,np.roll(tri,-1)):
                aa=tuple(self.v[a]);bb=tuple(self.v[b]);key=tuple(sorted((quant(aa),quant(bb))))
                self.edges[key].append((i,aa,bb))
        for owners in self.edges.values():
            if len(owners)==2:
                (i,a,b),(j,c,d)=owners
                if min(max(math.dist(a,c),math.dist(b,d)),max(math.dist(a,d),math.dist(b,c)))<=1e-6:
                    self.adj[i].append(j);self.adj[j].append(i);self.shared[i,j]=self.shared[j,i]=(a,b)
    def profile(self,p,signature):
        k=(float(p["max_slope_deg"]),tuple(p.get("area_tags",[])))
        if k not in self._profiles:
            allowed=self.slopes<=p["max_slope_deg"]+EPS
            if p.get("area_tags"):allowed&=np.array([bool(set(tags)&set(p["area_tags"])) for tags in self.triangle_tags],dtype=bool)
            edges=[]
            for owners in self.edges.values():
                good=[(i,a,b) for i,a,b in owners if allowed[i]]
                if len(good)==1:
                    _,a,b=good[0];edges.append((xz(a),xz(b)))
                elif len(good)==2 and (good[0][0],good[1][0]) not in self.shared:
                    edges.extend((xz(a),xz(b)) for _,a,b in good)
                elif len(good)>2:edges.extend((xz(a),xz(b)) for _,a,b in good)
            if len(self._profiles)>=4:self._profiles.pop(next(iter(self._profiles)))
            self._profiles[k]=(allowed,Boundary(edges))
        return self._profiles[k]
    def _regions(self,a,b,p):
        weight=1.;preferred=False
        for active,blocked,reg,w in self.regions:
            if active and reg.conflicts(xz(a),xz(b),p["radius"] if blocked else 0):
                if blocked:return None
                if not preferred:weight=w;preferred=True
        return weight
    def clear(self,a,b,p,bound):
        if self._regions(a,b,p) is None or not bound.clear(xz(a),xz(b),p["radius"]):return False
        # Explicit blocking surfaces, with floor-height interval association.
        for region,low,high in self.blockers:
            if min(a[1],b[1])<high+EPS and max(a[1],b[1])+p["height"]>low-EPS and region.conflicts(xz(a),xz(b),p["radius"]):return False
        return True
    def locate(self,pos,p,tol,ctx,signature):
        allowed,bound=self.profile(p,signature);x,y,z=pos;best=None
        hits=self.tree.hits(x,z)
        for i,h in hits:
            q=(x,h,z);dist=abs(h-y)
            if allowed[i] and dist<=tol+EPS and self.clear(q,q,p,bound):
                row=(dist,int(i),q);best=row if best is None or row<best else best
        if best:return best
        # Snap onto a point inside candidate triangle, not a different surface.
        # Closest boundary point needs radius; sample inward from each projected edge.
        for i in self.tree.rect([x-tol,z-tol,x+tol,z+tol],[y-tol,y+tol]):
            i=int(i)
            if not allowed[i]:continue
            points=self.v[self.f[i]];center=self.centers[i]
            for a,b in zip(points,np.roll(points,-1,axis=0)):
                ab=b-a;den=float(np.dot(ab,ab));t=np.clip(np.dot(np.array(pos)-a,ab)/den,0,1) if den else 0.
                q=a+t*ab
                inward=center-q;norm=np.linalg.norm(inward[[0,2]])
                for shift in (p["radius"]+EPS,2*p["radius"],norm):
                    if norm>EPS:q2=tuple(q+inward*min(1.,shift/norm))
                    else:q2=tuple(center)
                    dist=math.dist(q2,pos)
                    if dist<=tol+EPS and self.clear(q2,q2,p,bound):
                        row=(dist,i,q2);best=row if best is None or row<best else best
        return best
    def snap(self,pos,p,tol,ctx):return self.locate(pos,p,tol,ctx,None)
    def path(self,a,b,p,ctx,tol,partial,signature,job,max_expand):
        s=self.locate(a,p,tol,ctx,signature);e=self.locate(b,p,tol,ctx,signature)
        diagnostics=("CLEARANCE_HEIGHT_UNKNOWN","NAVMESH_PROFILE_CLEARANCE_CONSERVATIVE")+ (("NAV_AREA_MAPPING_UNKNOWN",) if self.area_mapping_unknown else ())
        if s is None:return LocalPath(Status.INVALID,[],[],reason="START_NOT_ON_NAVMESH",diagnostics=diagnostics)
        if e is None and not partial:return LocalPath(Status.INVALID,[],[],reason="END_NOT_ON_NAVMESH",diagnostics=diagnostics)
        permitted,bound=self.profile(p,signature);sk=s[1]
        # Multiple admissible portal samples per shared edge. States use the
        # actual entry point, so narrow triangles do not require their centroid
        # to be valid. Dijkstra is admissible even with zero cost factors.
        start=(sk,-1,0);coords={start:s[2]};best={start:0.};prev={};pq=[(0.,start)];visited=0;end_state=None;near=(math.dist(s[2],b),start);goal_cost=math.inf
        def factor(i):
            return min([p.get("area_costs",{}).get(t,1.) for t in self.triangle_tags[i]] or [1.])
        while pq:
            g,state=heapq.heappop(pq)
            if g!=best.get(state):continue
            if g>=goal_cost:break
            visited+=1
            if visited%128==0:job.check()
            i=state[0];q=coords[state];near=min(near,(math.dist(q,b),state))
            if e and i==e[1] and self.clear(q,e[2],p,bound):
                w=math.dist(q,e[2])*factor(i)*self._regions(q,e[2],p)
                if g+w<goal_cost:goal_cost=g+w;end_state=state
            if visited>=max_expand:break
            for j in self.adj[i]:
                if not permitted[j]:continue
                u,v=self.shared[i,j]
                w=math.dist(xz(u),xz(v))
                # Shared triangulation edges are not physical gaps; sample all
                # thirds, center, and inward points for a conservative search.
                if w<EPS:continue
                for m,t in enumerate((.15,.33,.5,.67,.85)):
                    pnt=tuple(u[k]+(v[k]-u[k])*t for k in range(3))
                    nstate=(j,i,m)
                    if not self.clear(q,pnt,p,bound):continue
                    cost=g+math.dist(q,pnt)*factor(i)*self._regions(q,pnt,p)
                    if cost+EPS<best.get(nstate,math.inf):
                        best[nstate]=cost;coords[nstate]=pnt;prev[nstate]=state;heapq.heappush(pq,(cost,nstate))
        if end_state is None:
            if not partial or near[1]==start:return LocalPath(Status.UNREACHABLE,[],[],reason="NO_CLEAR_NAVMESH_CORRIDOR",diagnostics=diagnostics)
            final=near[1];cost=best[final];status=Status.PARTIAL
        else:final=end_state;cost=goal_cost;status=Status.OK
        route=[final]
        while route[-1]!=start:route.append(prev[route[-1]])
        route.reverse();pts=[coords[q] for q in route];corr=[q[0] for q in route]
        if status==Status.OK:pts.append(e[2])
        # Run funnel on coplanar corridors only. On sloping/folded meshes use
        # actual portal crossings so Y stays on its triangle; reject shortcuts
        # that hit a boundary, keep the verified conservative sampled path.
        if status==Status.OK and len(corr)>1 and np.ptp(self.v[:,1])<=1e-7 and not p.get("area_costs"):
            portals=[]
            for i,j in zip(corr,corr[1:]):
                u,v=self.shared[i,j];delta=self.centers[j]-self.centers[i];mid=(np.array(u)+v)/2
                # Funnel convention uses right-side negative and left positive.
                side=delta[0]*(u[2]-mid[2])-delta[2]*(u[0]-mid[0])
                portals.append((u,v) if side>0 else (v,u))
            proposal=funnel(s[2],e[2],portals)
            if all(self.clear(a,b,p,bound) for a,b in zip(proposal,proposal[1:])) and not any(active and not blocked for active,blocked,*_ in self.regions):
                pts=proposal;cost=length(pts)
        return LocalPath(status,pts,corr,cost,"" if status==Status.OK else "PARTIAL_NAVMESH",diagnostics)
