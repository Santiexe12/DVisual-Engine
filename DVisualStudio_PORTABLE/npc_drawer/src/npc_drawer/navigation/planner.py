"""Provider composition, directed portals and bounded versioned path request queue."""
from __future__ import annotations
from collections import OrderedDict,defaultdict
from dataclasses import dataclass
import copy,heapq,math
import numpy as np
from ..core.errors import Job,NDError,check
from ..core.safeio import canonical
from ..behavior.conditions import evaluate,registry
from ..behavior.geometry import Region
from ..behavior.models import init,validate_behavior
from ..behavior.schedules import choose
from .types import PathRequest,PathResult,Waypoint,Status,LRU,LocalPath,length
from .grid import GridSurface
from .navmesh import NavMeshSurface
class NavigationState:
    def __init__(self,revision=0,context=None):
        self.revision=int(revision);self.context=dict(context or {});self.portal_overrides={};self.zone_overrides={}
class NavigationProvider:
    def __init__(self,doc,job=None,max_expand=25000,max_portals=128,cache_entries=512):
        self.doc=doc;self.job=job or Job();self.max_expand=max_expand;self.max_portals=max_portals
        self.limits=doc.limits;d=doc.data;self.keys=registry(d.get("condition_keys",{}))
        self.profiles={r["id"]:copy.deepcopy(r) for r in d["profiles"]};self.surfaces={r["id"]:r for r in d["surfaces"]}
        self.zones=[(copy.deepcopy(z),Region(z["geometry"])) for z in d["zones"] if not z.get("orphaned") and z.get("surface_id") in self.surfaces]
        self.schedules={s["id"]:s for s in d["schedules"]}
        self.links=[copy.deepcopy(r) for r in d["portals"] if r.get("from_surface") in self.surfaces and r.get("to_surface") in self.surfaces and not r.get("orphaned")]
        check(len(self.links)<=max_portals,"NAV_PORTAL_LIMIT","Demasiados portales activos; segmentar mapa o ampliar presupuesto")
        self.state=NavigationState(int(d.get("behavior_revision",0))+int(d["revision"]));self.cache=LRU(cache_entries,200000);self.local_cache=LRU(cache_entries*2,200000);self.providers={};self.effective=None
        self.profile_regions={};self.metric=d["units"]=="meter";self.query_count=0;self.local_count=0
        # Manual grid data is explicit occupancy, never infer it from pixels.
        for g in d.get("nav_grids",[]):
            if g.get("orphaned") or g["surface_id"] not in self.surfaces or self.surfaces[g["surface_id"]].get("needs_review"):continue
            sid=g["surface_id"];check(self.surfaces[sid]["walkability"]!="blocked","GRID_SURFACE","Grid en superficie bloqueada")
            self.limits.mem(len(g["cells"])*300,"grid ND2")
            self.providers[sid]=GridSurface(g,[],self.job)
        # Confirmed ND1 surfaces (engine navigation or user-authored walkable).
        mesh_surfaces=[s for s in d["surfaces"] if s["walkability"]=="confirmed" and s["id"] not in self.providers and not s.get("needs_review")]
        tri_total=sum(s["triangle_count"] for s in mesh_surfaces)
        self.limits.mem(tri_total*1150+sum(len(g["cells"])*300 for g in d.get("nav_grids",[])),"índice ND2")
        # Explicit manual obstacle polygons are projected only at overlapping
        # Y/height and used as physical exclusions; collision mesh floors are
        # not treated as obstacles by guessing semantics.
        mesh_layers={l["id"]:l for l in d["layers"] if l["kind"]=="mesh"};manual_blocks=[]
        for s in d["surfaces"]:
            if s["walkability"]!="blocked" or s.get("source")!="manual":continue
            l=mesh_layers[s["layer_id"]];v=doc.array(l["vertices"]);f=doc.array(l["triangles"]);si=doc.array(l["triangle_surface"]);n=l["surface_ids"].index(s["id"])
            for t in f[si==n]:
                q=v[t];ring=q[:,[0,2]].tolist();area=sum(ring[i][0]*ring[(i+1)%3][1]-ring[(i+1)%3][0]*ring[i][1] for i in range(3))
                if abs(area)>1e-9:
                    if area<0:ring.reverse()
                    manual_blocks.append((Region({"type":"polygon","outer":ring}),float(q[:,1].min()),float(q[:,1].max())))
            check(len(manual_blocks)<=10000,"NAV_OBSTACLE_LIMIT","Exceso de obstáculos manuales")
        for i,s in enumerate(mesh_surfaces):
            self.job.step("navmesh",i,len(mesh_surfaces));l=mesh_layers[s["layer_id"]]
            v=doc.array(l["vertices"]);fs=doc.array(l["triangles"]);si=doc.array(l["triangle_surface"]);f=fs[si==l["surface_ids"].index(s["id"])]
            # Compact by actual referenced vertices without copying the full visual mesh.
            used,inv=np.unique(f,return_inverse=True);f=inv.reshape(-1,3)
            raw_areas=l.get("areas",[]);areas=None
            if raw_areas:
                polys=l.get("original_polygons",[])
                if polys and len(raw_areas)==len(polys) and sum(len(q)-2 for q in polys)==len(fs):
                    areas=[a for a,q in zip(raw_areas,polys) for _ in range(len(q)-2)]
                elif len(raw_areas)==len(fs):areas=raw_areas
            triangle_tags=None
            if areas is not None:
                triangle_tags=[tuple(s.get("tags",[]))+("area:"+str(areas[i]),) for i in np.flatnonzero(si==l["surface_ids"].index(s["id"]))]
            self.providers[s["id"]]=NavMeshSurface(s["id"],v[used],f,[],s.get("tags",[]),self.job,manual_blocks,triangle_tags,bool(raw_areas and areas is None))
        self.manual_blocks=manual_blocks
        self._refresh()
    def _zone_active(self,z):
        if z["id"] in self.state.zone_overrides and not self.state.zone_overrides[z["id"]]:return False
        if evaluate(z.get("condition"),self.state.context,self.keys) is not True:
            # Unknown exclusion conditions fail closed. Explicit false deactivates.
            if not (z.get("excluded") and evaluate(z.get("condition"),self.state.context,self.keys) is None):return False
        if z.get("schedule_id"):
            if choose(self.schedules[z["schedule_id"]],self.state.context.get("game_seconds",0),self.state.context,self.keys) is None:return False
        return True
    def _link_active(self,l):
        return bool(l.get("enabled",True) and self.state.portal_overrides.get(l["id"],True) and evaluate(l.get("condition"),self.state.context,self.keys) is True)
    def _refresh(self):
        zflags=tuple((z["id"],self._zone_active(z)) for z,_ in self.zones);lflags=tuple((l["id"],self._link_active(l)) for l in self.links)
        signature=(zflags,lflags)
        if self.effective is not None and signature!=self.effective:
            self.state.revision+=1;self.cache.clear();self.local_cache.clear();self.profile_regions.clear()
        self.effective=signature
        self.zactive=dict(zflags);self.lactive=dict(lflags)
    def update(self,context=None,portals=None,zones=None):
        if context is not None:self.state.context.update(context)
        if portals:
            check(all(k in {l["id"] for l in self.links} and type(v) is bool for k,v in portals.items()),"NAV_PORTAL","Override inválido")
            self.state.portal_overrides.update(portals)
        if zones:
            check(all(k in {z["id"] for z,_ in self.zones} and type(v) is bool for k,v in zones.items()),"NAV_ZONE","Override inválido")
            self.state.zone_overrides.update(zones)
        self._refresh();return self.state.revision
    def _prepare(self,sid,p):
        provider=self.providers.get(sid)
        if provider is None:return None
        key=(sid,p["id"],self.state.revision)
        if key not in self.profile_regions:
            regs=[]
            for z,region in sorted(self.zones,key=lambda item:(-item[0].get("priority",0),item[0]["id"])):
                if z["surface_id"]!=sid or (z.get("profile_ids") and p["id"] not in z["profile_ids"]):continue
                regs.append((self.zactive[z["id"]],bool(z.get("excluded") or "forbidden" in z.get("tags",[])),region,1/max(1e-6,z.get("weight",1)) if z.get("weight",1)>0 else 1.))
            if isinstance(provider,GridSurface):
                lo,hi=self.surfaces[sid]["bounds"]
                regs.extend((True,True,r,1.) for r,a,b in self.manual_blocks if lo[1]<b+1e-8 and hi[1]+p["height"]>a-1e-8)
            # The number of active expensive regions is explicitly bounded.
            check(len(regs)<=2048,"NAV_ZONE_LIMIT","Exceso zonas por superficie")
            if len(self.profile_regions)>=256:self.profile_regions.pop(next(iter(self.profile_regions)))
            self.profile_regions[key]=regs
        provider.regions=self.profile_regions[key]
        return provider
    def snap(self,pos,sid,profile_id,tolerance=.5):
        if not self.metric:return None
        p=self.profiles.get(profile_id)
        if not p:return None
        provider=self._prepare(sid,p)
        return provider.snap(pos,p,tolerance,self.state.context) if provider else None
    def segment_valid(self,a,b,sid,profile_id,tolerance=1e-5):
        """Check strict drawn/smoothed segment, not merely reachability via detour."""
        p=self.profiles.get(profile_id);provider=self._prepare(sid,p) if p else None
        if not self.metric or not provider:return False
        s=provider.snap(a,p,tolerance,self.state.context);e=provider.snap(b,p,tolerance,self.state.context)
        if not s or not e:return False
        if isinstance(provider,GridSurface):
            # Non-flat grid: only local transitions, not a long chord above an
            # intermediate elevation. Flat grid may be checked end to end.
            if provider.flat_height is None and math.hypot(a[0]-b[0],a[2]-b[2])>provider.cell*math.sqrt(2)+1e-8:return False
            return provider.segment_ok(s[2],e[2],p,self.state.context)
        allowed,bound=provider.profile(p,None)
        if not provider.clear(s[2],e[2],p,bound):return False
        # Sample elevations and admissible triangles. For non-flat mesh, path
        # waypoints must respect the actual Y surface; no fake straight shortcut.
        count=max(1,math.ceil(math.dist(a,b)/.25))
        if count>4096:return False
        for i in range(count+1):
            j=i/count;q=tuple(a[k]+(b[k]-a[k])*j for k in range(3))
            if not any(allowed[t] and abs(h-q[1])<=max(tolerance,1e-5) for t,h in provider.tree.hits(q[0],q[2])):return False
        return True
    def _local(self,sid,a,b,p,tol,partial,job):
        provider=self._prepare(sid,p)
        if not provider:return LocalPath(Status.INVALID,[],[],reason="NO_CONFIRMED_SPATIAL_DATA")
        # Exact endpoints: no cache hit can shift a user's coordinates across a
        # wall or into a different floor. Key includes effective revision/profile.
        signature=(self.state.revision,p["id"]);key=(signature,sid,tuple(a),tuple(b),tol,partial)
        hit=self.local_cache.get(key)
        if hit is not None:return hit
        self.local_count+=1;v=provider.path(a,b,p,self.state.context,tol,partial,signature,job,self.max_expand)
        self.local_cache.put(key,v,len(v.points)+len(v.corridor)+1);return v
    def allowed_link(self,l,p):
        return self.lactive.get(l["id"],False) and (not l.get("profile_ids") or p["id"] in l["profile_ids"]) and (not l.get("require_capability") or l["require_capability"] in p.get("capabilities",[])) and l.get("min_width",1)+1e-9>=2*p["radius"] and (l.get("max_height") is None or l["max_height"]>=p["height"])
    def key(self,r):return (r.revision,r.start,r.end,r.start_surface,r.end_surface,r.profile_id,r.snap_tolerance,r.allow_partial,r.required_portal)
    def query(self,request,job=None):
        job=job or self.job
        try:
            job.check()
            if request.revision!=self.state.revision:return PathResult(Status.STALE,self.state.revision,reason="NAV_REVISION_CHANGED")
            if not self.metric:return PathResult(Status.INVALID,self.state.revision,reason="UNCALIBRATED_MAP",diagnostics=("MAP_UNIT_NOT_METERS",))
            p=self.profiles.get(request.profile_id)
            if p is None or request.start_surface not in self.providers or request.end_surface not in self.providers:return PathResult(Status.INVALID,self.state.revision,reason="PROFILE_OR_SURFACE_UNAVAILABLE")
            key=self.key(request);cached=self.cache.get(key)
            if cached is not None:return cached
            self.query_count+=1
            result=self._query(request,p,job)
            self.cache.put(key,result,len(result.waypoints)+len(result.corridor)+1);return result
        except NDError as e:
            if e.code=="CANCELLED":return PathResult(Status.CANCELLED,self.state.revision,reason="CANCELLED")
            raise
    def _query(self,r,p,job):
        rev=self.state.revision;start_snap=self.snap(r.start,r.start_surface,p["id"],r.snap_tolerance);end_snap=self.snap(r.end,r.end_surface,p["id"],r.snap_tolerance)
        if start_snap is None:return PathResult(Status.INVALID,rev,reason="START_NOT_ON_SURFACE")
        if end_snap is None and not r.allow_partial:return PathResult(Status.INVALID,rev,reason="END_NOT_ON_SURFACE")
        # Portal directed graph. Endpoints are separate states, not proximity edges.
        # For each reachable endpoint path, solve within its own provider.
        links=defaultdict(list)
        for l in sorted(self.links,key=lambda x:x["id"]):
            if not self.allowed_link(l,p):continue
            links[l["from_surface"]].append((l,l["from_surface"],l["start"],l["to_surface"],l["end"],0))
            if l.get("bidirectional",True):links[l["to_surface"]].append((l,l["to_surface"],l["end"],l["from_surface"],l["start"],1))
        start_key=("start",0,False);states={start_key:(r.start_surface,start_snap[2])};best={start_key:0.};paths={start_key:([],[],set())};pq=[(0.,start_key)];winner=None;partial_result=None;calls=0
        while pq:
            job.check();g,state=heapq.heappop(pq)
            if g!=best.get(state):continue
            if winner and g>=winner[0]:break
            sid,pos=states[state];prefix,corr,ds=paths[state];used=state[2]
            if sid==r.end_surface and (r.required_portal is None or used):
                local=self._local(sid,pos,r.end,p,r.snap_tolerance,r.allow_partial,job);calls+=1
                if local.status in (Status.OK,Status.PARTIAL):
                    wp=[*prefix,*[Waypoint(tuple(q),sid) for q in local.points]]
                    cand=(g+local.cost,wp,corr+[(sid,q) for q in local.corridor],ds|set(local.diagnostics))
                    if local.status==Status.OK and (winner is None or cand[0]<winner[0]):winner=cand
                    elif local.status==Status.PARTIAL:
                        score=math.dist(wp[-1].position,r.end)
                        if partial_result is None or score<partial_result[0]:partial_result=(score,cand)
            if calls>=256:break
            for l,src,a,dst,b,di in links.get(sid,[]):
                if dst not in self.providers:continue
                if calls>=256:break
                local=self._local(sid,pos,a,p,r.snap_tolerance,False,job);calls+=1
                if local.status!=Status.OK:continue
                exit=self.snap(b,dst,p["id"],r.snap_tolerance)
                if exit is None:continue
                ns=(l["id"],di,used or l["id"]==r.required_portal)
                nc=g+local.cost+l.get("cost",1)+l.get("duration",0)
                if nc+1e-12>=best.get(ns,math.inf):continue
                pts=[*prefix,*[Waypoint(tuple(q),sid) for q in local.points],Waypoint(tuple(exit[2]),dst,l["id"],float(l.get("duration",0)))]
                paths[ns]=(pts,corr+[(sid,q) for q in local.corridor]+[("portal",l["id"])],ds|set(local.diagnostics));states[ns]=(dst,exit[2]);best[ns]=nc
                heapq.heappush(pq,(nc,ns))
        cand=winner or (partial_result[1] if partial_result else None)
        if cand is None:return PathResult(Status.UNREACHABLE,rev,reason="NO_CONNECTED_ROUTE_OR_PORTAL")
        cost,wp,corr,ds=cand;pts=[]
        for q in wp:
            if not pts or q.portal_id or q.position!=pts[-1].position or q.surface_id!=pts[-1].surface_id:pts.append(q)
        return PathResult(Status.OK if winner else Status.PARTIAL,rev,tuple(pts),tuple(corr),cost,length([q.position for q in pts]),"" if winner else "PARTIAL_NOT_ARRIVAL",tuple(sorted(ds)),math.dist(r.start,pts[0].position),math.dist(r.end,pts[-1].position) if winner else 0.)
    def diagnostics(self):
        return {"revision":self.state.revision,"surfaces":len(self.providers),"queries":self.query_count,"local_queries":self.local_count,
          "cache_hits":self.cache.hits,"cache_misses":self.cache.misses,"cache_entries":len(self.cache.items),"cache_points":self.cache.size,
          "local_cache_entries":len(self.local_cache.items),"portal_count":len(self.links),"metric":self.metric}

class PathQueue:
    """Single-owner priority queue; bounded, deduplicated requests per revision."""
    def __init__(self,provider,max_pending=1024,max_waiters=4096,queries_per_tick=16):
        self.provider=provider;self.max_pending=max_pending;self.max_waiters=max_waiters;self.queries_per_tick=queries_per_tick;self.pending={};self.waiters={};self.seq=0;self.rejected=0
    def request(self,agent_id,request,priority=0):
        self.cancel(agent_id);key=self.provider.key(request)
        if len(self.waiters)>=self.max_waiters or (key not in self.pending and len(self.pending)>=self.max_pending):
            self.rejected+=1;return False
        if key not in self.pending:
            self.seq+=1;self.pending[key]=[priority,self.seq,request,set()]
        self.pending[key][0]=max(priority,self.pending[key][0]);self.pending[key][3].add(agent_id);self.waiters[agent_id]=key;return True
    def cancel(self,agent_id):
        key=self.waiters.pop(agent_id,None)
        if key in self.pending:
            self.pending[key][3].discard(agent_id)
            if not self.pending[key][3]:self.pending.pop(key)
    def clear(self):self.pending.clear();self.waiters.clear()
    def step(self,job=None):
        job=job or Job();out={}
        work=sorted(self.pending.items(),key=lambda a:(-a[1][0],a[1][1]))[:self.queries_per_tick]
        for key,row in work:
            job.check();self.pending.pop(key,None);result=self.provider.query(row[2],job)
            for aid in sorted(row[3]):self.waiters.pop(aid,None);out[aid]=result
        return out
