"""Sparse occupancy provider. Unknown cells are obstacles, with conservative clearance."""
from __future__ import annotations
import heapq,math
from .types import LocalPath,Status,length,LRU
from ..behavior.geometry import point_seg2,segdist2
from ..core.errors import Job,check
EPS=1e-8
def rect_distance(a,b,x0,z0,x1,z1):
    def inside(q):return x0<=q[0]<=x1 and z0<=q[1]<=z1
    if inside(a) or inside(b):return 0.
    r=[(x0,z0),(x1,z0),(x1,z1),(x0,z1)]
    return min(segdist2(a,b,r[i],r[(i+1)%4]) for i in range(4))
class GridSurface:
    def __init__(self,record,regions,job=None):
        self.sid=record["surface_id"];self.cell=float(record["cell_size"]);self.ox,self.oz=map(float,record["origin"]);self.cells={}
        self.neighbor_count=record.get("neighbors",8);self.regions=regions;job=job or Job()
        self.has_unknown_roof=False
        for i,c in enumerate(record["cells"]):
            if i%2048==0:job.check()
            roof=c[3] if len(c)>3 else None;tag=c[4] if len(c)>4 else ""
            if roof is None:self.has_unknown_roof=True
            self.cells[c[0],c[1]]=(float(c[2]),roof,tag)
        self.flat_height=next(iter(self.cells.values()))[0] if self.cells and len({v[0] for v in self.cells.values()})==1 else None
        cap=min(20000,max(256,len(self.cells)*8));self._edge_cache=LRU(cap,cap)
    def key(self,p):return (math.floor((p[0]-self.ox)/self.cell),math.floor((p[2]-self.oz)/self.cell))
    def center(self,k):
        return (self.ox+(k[0]+.5)*self.cell,self.cells[k][0],self.oz+(k[1]+.5)*self.cell)
    def base_ok(self,k,p):
        c=self.cells.get(k)
        if c is None:return False
        y,roof,tag=c
        return (roof is None or roof-y+EPS>=p["height"]) and (not p.get("area_tags") or tag in p["area_tags"])
    def zone_cost(self,a,b,prof,ctx):
        cost=1.;preferred=False
        for z in self.regions:
            active,blocked,region,weight=z
            if active and region.conflicts((a[0],a[2]),(b[0],b[2]),prof["radius"] if blocked else 0.):
                if blocked:return None
                if not preferred:cost=weight;preferred=True
        return cost
    def segment_ok(self,a,b,p,ctx,*,step=True):
        # Exact swept-disc vs every potentially touched unknown/blocked cell rectangle.
        # Long direct shortcut bounded; graph traversal uses immediate neighbors.
        sx,sz=a[0],a[2];ex,ez=b[0],b[2];r=p["radius"];c=self.cell
        x0=math.floor((min(sx,ex)-r-self.ox)/c);x1=math.floor((max(sx,ex)+r-self.ox)/c)
        z0=math.floor((min(sz,ez)-r-self.oz)/c);z1=math.floor((max(sz,ez)+r-self.oz)/c)
        if (x1-x0+1)*(z1-z0+1)>16384:return False
        if step:
            d=math.hypot(ex-sx,ez-sz);dy=abs(b[1]-a[1])
            if dy>p["step_height"]+EPS or (d>EPS and math.degrees(math.atan2(dy,d))>p["max_slope_deg"]+EPS):return False
        aa=(sx,sz);bb=(ex,ez)
        for j in range(z0,z1+1):
            for i in range(x0,x1+1):
                k=(i,j)
                # If a swept footprint contacts a cell with radically differing height or no headroom,
                # conservatively exclude it. A floor at a different level is never in this grid.
                acceptable=self.base_ok(k,p)
                if acceptable:
                    h=self.cells[k][0]
                    acceptable=min(a[1],b[1])-p["step_height"]-EPS<=h<=max(a[1],b[1])+p["step_height"]+EPS
                if not acceptable:
                    x=self.ox+i*c;z=self.oz+j*c
                    if rect_distance(aa,bb,x,z,x+c,z+c)<r*r+EPS:return False
        return self.zone_cost(a,b,p,ctx) is not None
    def snap(self,pos,p,tol,ctx):
        k=self.key(pos);result=[]
        if self.base_ok(k,p):
            cen=self.center(k);q=(pos[0],cen[1],pos[2]);dist=math.dist(q,pos)
            if dist<=tol+EPS and self.segment_ok(q,cen,p,ctx):return (dist,k,q)
        n=min(128,math.ceil(tol/self.cell)+1)
        for j in range(k[1]-n,k[1]+n+1):
            for i in range(k[0]-n,k[0]+n+1):
                key=(i,j)
                if not self.base_ok(key,p):continue
                cen=self.center(key)
                if key==k:
                    q=(pos[0],cen[1],pos[2])
                    if math.dist(q,pos)<=tol+EPS and self.segment_ok(q,cen,p,ctx):result.append((math.dist(q,pos),key,q))
                if math.dist(cen,pos)<=tol+EPS and self.segment_ok(cen,cen,p,ctx):result.append((math.dist(cen,pos),key,cen))
        return min(result,key=lambda x:(x[0],x[1],x[2])) if result else None
    def _neighbors(self,k,p,ctx,signature):
        a=self.center(k);dirs=[(-1,0),(0,-1),(0,1),(1,0)]
        if self.neighbor_count==8:dirs += [(-1,-1),(-1,1),(1,-1),(1,1)]
        for dx,dz in dirs:
            q=(k[0]+dx,k[1]+dz)
            if not self.base_ok(q,p):continue
            # Diagonal must have both orthogonal flank cells, independently of radius.
            if dx and dz and (not self.base_ok((k[0]+dx,k[1]),p) or not self.base_ok((k[0],k[1]+dz),p)):continue
            key=(signature,k,q);cached=self._edge_cache.get(key)
            if cached is None:
                b=self.center(q);valid=self.segment_ok(a,b,p,ctx)
                tag=self.cells[q][2];w=self.zone_cost(a,b,p,ctx)
                factor=p.get("area_costs",{}).get(tag,1.)
                cached=(valid and w is not None,math.dist(a,b)*factor*(w or 0.))
                self._edge_cache.put(key,cached)
            if cached[0]:yield q,cached[1]
    def path(self,a,b,p,ctx,tol,partial,signature,job,max_expand):
        s=self.snap(a,p,tol,ctx);e=self.snap(b,p,tol,ctx)
        if not s:return LocalPath(Status.INVALID,[],[],reason="START_NOT_ON_SURFACE")
        if not e and not partial:return LocalPath(Status.INVALID,[],[],reason="END_NOT_ON_SURFACE")
        sk=s[1];dest=e[1] if e else self.key(b);endpos=e[2] if e else b
        diag=("CLEARANCE_HEIGHT_UNKNOWN",) if self.has_unknown_roof else ()
        if e and (s[1]==e[1] or (self.flat_height is not None and not p.get("area_costs") and not any(active and not blocked for active,blocked,*_ in self.regions))) and self.segment_ok(s[2],e[2],p,ctx):
            return LocalPath(Status.OK,[s[2],e[2]],[sk],math.dist(s[2],e[2])*p.get("area_costs",{}).get(self.cells[sk][2],1.)*self.zone_cost(s[2],e[2],p,ctx),diagnostics=diag)
        # Zero heuristic is admissible with arbitrary non-negative area/zone costs.
        min_factor=min([1.,*p.get("area_costs",{}).values()])
        for active,blocked,region,w in self.regions:
            if active and not blocked:min_factor*=min(1.,w)
        def heuristic(k):return math.hypot(k[0]-dest[0],k[1]-dest[1])*self.cell*min_factor
        pq=[(heuristic(sk),0.,sk)];best={sk:0.};prev={};near=(math.dist(self.center(sk),endpos),sk);reached=False;vis=0
        while pq:
            if vis%128==0:job.check()
            _,cost,k=heapq.heappop(pq)
            if cost!=best.get(k):continue
            vis+=1
            near=min(near,(math.dist(self.center(k),endpos),k))
            if e and k==e[1]:reached=True;near=(0.,k);break
            if vis>=max_expand:break
            for q,w in self._neighbors(k,p,ctx,signature):
                nc=cost+w
                if nc+1e-12<best.get(q,math.inf):
                    best[q]=nc;prev[q]=k;heapq.heappush(pq,(nc+heuristic(q),nc,q))
        k=near[1]
        if not reached and (not partial or k==sk):return LocalPath(Status.UNREACHABLE,[],[],reason="SEARCH_BUDGET" if vis>=max_expand else "NO_CONNECTED_CELLS",diagnostics=diag)
        cells=[k]
        while k!=sk:k=prev[k];cells.append(k)
        cells.reverse();pts=[s[2]]+[self.center(k) for k in cells]+([e[2]] if reached else [])
        pts=[q for i,q in enumerate(pts) if i==0 or q!=pts[i-1]]
        # Keep graph path, shortcuts only on flat paths, with equivalent cost.
        if not p.get("area_costs") and not any(active for active,blocked,_,_ in self.regions if not blocked):
            i=0;reduced=[pts[0]]
            while i<len(pts)-1:
                j=i+1
                for m in range(min(len(pts)-1,i+16),i+1,-1):
                    if all(abs(q[1]-pts[i][1])<EPS for q in pts[i:m+1]) and self.segment_ok(pts[i],pts[m],p,ctx):j=m;break
                reduced.append(pts[j]);i=j
            pts=reduced
        cost=best[near[1]]+math.dist(s[2],self.center(sk))+(math.dist(self.center(e[1]),e[2]) if reached else 0.)
        return LocalPath(Status.OK if reached else Status.PARTIAL,pts,cells,cost,"" if reached else "END_UNREACHABLE_OR_BUDGET",diag)
