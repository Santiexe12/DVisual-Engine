"""Deterministic groups and explicit capacity-aware zone sampling."""
from __future__ import annotations
import math,random,uuid,copy
from collections import defaultdict
from ..core.errors import check,Job
from .models import group,agent,uid,init,validate_behavior
from .geometry import Region
from .commands import CommandHistory
class SpatialHash:
    def __init__(self,cell=1.):self.cell=max(.01,cell);self.buckets=defaultdict(list)
    def key(self,pos,sid):return (sid,math.floor(pos[0]/self.cell),math.floor(pos[2]/self.cell))
    def add(self,id,pos,sid,value=None):self.buckets[self.key(pos,sid)].append((id,pos,value))
    def neighbors(self,pos,sid,radius,limit=None):
        _,x,z=self.key(pos,sid);n=min(256,math.ceil(radius/self.cell));rr=radius*radius;result=[]
        for i in range(x-n,x+n+1):
            for j in range(z-n,z+n+1):
                items=self.buckets.get((sid,i,j),[])
                # Limited preview only: inspect at most limit per bucket, not all densely packed agents.
                for id,p,val in items if limit is None else items[:limit]:
                    dx=pos[0]-p[0];dz=pos[2]-p[2];ds=dx*dx+dz*dz
                    if ds<=rr:result.append((ds,id,p,val))
        if limit is not None:return sorted(result,key=lambda q:(q[0],q[1]))[:limit]
        return result
class ZoneSampler:
    def __init__(self,doc,provider,job=None):
        self.doc=doc;self.nav=provider;self.job=job or Job();self.by={z["id"]:(z,Region(z["geometry"])) for z in doc.data["zones"] if not z.get("orphaned")}
    def compatible(self,id,profile_id):
        if id not in self.by:return False
        z,_=self.by[id]
        return self.nav.zactive.get(id,True) and not z.get("excluded") and "forbidden" not in z.get("tags",[]) and (not z.get("profile_ids") or profile_id in z["profile_ids"])
    def capacity(self,id):
        z,r=self.by[id]
        return z.get("capacity") or (max(0,math.floor(r.area*z["density"])) if z.get("density",0) else 10**9)
    def sample(self,id,profile_id,rng,spacing=None,min_dist=0.,attempts=40):
        if not self.compatible(id,profile_id):return None
        z,r=self.by[id];x0,z0,x1,z1=r.bounds;sid=z["surface_id"]
        surf=self.nav.surfaces.get(sid)
        if not surf:return None
        lo,hi=surf["bounds"];height=(lo[1]+hi[1])/2
        for i in range(attempts):
            if i%16==0:self.job.check()
            x=rng.uniform(x0,x1);zz=rng.uniform(z0,z1)
            if not r.contains((x,zz)):continue
            # Explicit grid heights or ND1 vertical query on selected surface.
            provider=self.nav.providers.get(sid)
            if provider is None:return None
            if hasattr(provider,"key"):
                cell=provider.cells.get(provider.key((x,height,zz)))
                if cell is None:continue
                h=cell[0]
            else:
                hits=provider.tree.hits(x,zz)
                if not hits:continue
                # Multiple heights in one mesh component: choose closest floor reference.
                h=min(hits,key=lambda q:abs(q[1]-height))[1]
            q=self.nav.snap((x,h,zz),sid,profile_id,.15)
            if q is None or not r.contains((q[2][0],q[2][2])):continue
            if spacing is not None and any(ds<min_dist*min_dist-1e-9 for ds,*_ in spacing.neighbors(q[2],sid,min_dist)):continue
            return sid,tuple(q[2])
        return None
    def weighted(self,ids,profile_id,rng,occupancy):
        ids=sorted(z for z in ids if self.compatible(z,profile_id) and occupancy[z]<self.capacity(z) and self.by[z][0].get("weight",1)>0)
        if not ids:return None
        highest=max(self.by[z][0].get("priority",0) for z in ids);ids=[z for z in ids if self.by[z][0].get("priority",0)==highest]
        weights=[self.by[z][0].get("weight",1)*max(.001,self.by[z][1].area) for z in ids]
        return rng.choices(ids,weights=weights,k=1)[0]

def stable_agent_id(g,index):return str(uuid.uuid5(uuid.UUID(g["id"]),f"ND2:{g.get('seed',0)}:{index}"))
def generate(doc,provider,group_id=None,seed=None,job=None,commit=True):
    job=job or Job();d=init(doc);groups=[g for g in d["population_groups"] if group_id is None or g["id"]==group_id];check(groups,"POPULATION_GROUP","Grupo no encontrado")
    groups=sorted(groups,key=lambda g:g["id"]);ids={g["id"] for g in groups};existing=[a for a in d["agents"] if a.get("group_id") not in ids];old={a["id"]:a for a in d["agents"]}
    sampler=ZoneSampler(doc,provider,job);occ=defaultdict(int);spawn_occ=defaultdict(int)
    for a in existing:
        for k in ("home_id","work_id"):
            if a.get(k):occ[(k,a[k])]+=1
        if a.get("spawn_zone_id"):spawn_occ[a["spawn_zone_id"]]+=1
    all_rows=[];report=[]
    max_spacing=max([g.get("min_spacing",.8) for g in groups]+[.1])
    spacing=SpatialHash(max(max_spacing,.25))
    for a in existing:
        if a.get("enabled",True):spacing.add(a["id"],a["position"],a["surface_id"])
    total=0
    for g in groups:
        requested=g.get("count",0)
        if requested==0 and g.get("density",0):requested=min(g.get("max_count",1000),math.floor(sum(sampler.by[z][1].area for z in g["spawn_zone_ids"] if z in sampler.by)*g["density"]))
        total+=requested;check(total+len(existing)<=doc.limits.nodes,"POPULATION_LIMIT","Agentes exceden presupuesto")
        rng=random.Random(f"{g['id']}:{g.get('seed',0)}:{seed if seed is not None else 0}")
        prof=provider.profiles[g["profile_id"]];stats={"group_id":g["id"],"configured":requested,"generated":0,"unassigned_spawn":0,"unassigned_home":0,"unassigned_work":0}
        for index in range(requested):
            job.step("population",index,requested);ident=stable_agent_id(g,index);region=sampler.weighted(g["spawn_zone_ids"],g["profile_id"],rng,spawn_occ)
            pos=None
            tried=set()
            for _ in range(min(8,len(g["spawn_zone_ids"]))):
                if not region:break
                tried.add(region);pos=sampler.sample(region,g["profile_id"],rng,spacing,max(g.get("min_spacing",.8),prof["radius"]*2),40)
                if pos:break
                region=sampler.weighted([z for z in g["spawn_zone_ids"] if z not in tried],g["profile_id"],rng,spawn_occ)
            if pos is None:stats["unassigned_spawn"]+=1;continue
            sid,pt=pos;spawn_occ[region]+=1;spacing.add(ident,pt,sid)
            assigned={}
            for k,refs in (("home_id",g["home_zone_ids"]),("work_id",g["work_zone_ids"])):
                occupancy={z:occ[(k,z)] for z in refs};z=sampler.weighted(refs,g["profile_id"],rng,defaultdict(int,occupancy))
                if z:occ[k,z]+=1
                elif refs:stats["unassigned_"+("home" if k=="home_id" else "work")]+=1
                assigned[k]=z
            variation=g.get("variation_seconds",0)
            row=agent(f"{g['name']} {index+1}",g["profile_id"],sid,pt,id=ident,group_id=g["id"],route_ids=list(g.get("route_ids",[])),schedule_id=g.get("schedule_id"),
                tags=list(g.get("tags",[])),spawn_zone_id=region,overrides={"schedule_offset":rng.randint(-variation,variation)} if variation else {},**assigned)
            if g.get("roles"):row["role"]=rng.choice(g["roles"])
            if ident in old and g.get("persistent",True):
                # Regenerating this group may choose new spawn layout; preserve
                # identity and user's individual visual/route overrides.
                for key in ("asset_ref","animation_map","overrides","name"):
                    if key in old[ident]:row[key]=copy.deepcopy(old[ident][key])
            all_rows.append(row);stats["generated"]+=1
        report.append(stats)
    job.check()
    if commit:
        history=CommandHistory(doc);history.transact("generar población",lambda d:d.update(agents=existing+copy.deepcopy(all_rows)))
    return {"groups":report,"agents":all_rows,"total_generated":len(all_rows),"other_agents_preserved":len(existing),"unassigned":sum(x["unassigned_spawn"] for x in report)}

TEMPLATES={
 "patrol":{"roles":["guard"],"tags":["patrol"],"spawn_policy":"immediate"},
 "merchant":{"roles":["merchant"],"tags":["work"],"variation_seconds":300},
 "worker":{"roles":["worker"],"tags":["work"],"variation_seconds":600},
 "student":{"roles":["student"],"tags":["study"],"variation_seconds":300},
 "pedestrian":{"roles":["pedestrian"],"tags":["walk"],"variation_seconds":120},
 "territorial_animal":{"roles":["animal"],"tags":["territory"],"variation_seconds":120},
 "transport":{"roles":["driver"],"tags":["transport"],"variation_seconds":120}}
def template_record(kind,name=None):
    check(kind in TEMPLATES,"TEMPLATE","Plantilla no reconocida")
    return {"schema":"dvpopulation-template","schema_version":1,"name":name or kind,"kind":kind,"parameters":copy.deepcopy(TEMPLATES[kind]),"dependencies":["profile_id","spawn_zone_ids"]}
def apply_template(record,profile_id,spawn_zone_ids,**overrides):
    check(record.get("schema")=="dvpopulation-template" and record.get("schema_version")==1,"TEMPLATE","Esquema incompatible")
    allowed={"roles","tags","variation_seconds","spawn_policy","despawn_policy","count","max_count","density","min_spacing","seed"}
    p=record["parameters"];check(set(p)<=allowed,"TEMPLATE","Parámetros no permitidos")
    return group(record["name"],profile_id,spawn_zone_ids=spawn_zone_ids,**(p|overrides))
