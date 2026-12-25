"""Versioned additive ND2 records and reference validation; ND1 files remain readable."""
from __future__ import annotations
import math,copy
from ..core.errors import check,NDError,diag
from ..core.models import uid,is_uuid
from .conditions import registry,validate_condition
from .geometry import Region
VERSION=1
EXTRA=("population_groups","nav_grids","templates")
COLLECTIONS=("routes","zones","profiles","agents","schedules","interactions","portals","events")+EXTRA
ROUTE_TYPES=("linear","pingpong","loop","stops","weighted_patrol","branched","origin_destination","wander","corridor","vehicle","boat","portal","cinematic")
STATES=("draft","validated","warning","disabled","archived")
MODES=("pedestrian","animal","vehicle","boat","air","other")
FALLBACKS=("wait","retry","alternative","return_safe","disable")
ANIMATION=("idle","walk","run","sit","work","interact")
def num(v,lo=0,hi=1e9,name="value"):
    check(type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi,"BEHAVIOR_RANGE","Valor fuera de rango",field=name)
    return float(v)
def integer(v,lo=0,hi=1000000,name="value"):
    check(type(v) is int and lo<=v<=hi,"BEHAVIOR_RANGE","Entero fuera de rango",field=name);return v
def position(v):
    check(isinstance(v,(list,tuple)) and len(v)==3,"POSITION","Se requiere XYZ");return [num(q,-1e12,1e12,"position") for q in v]
def enum(v,values,name):
    check(v in values,"BEHAVIOR_ENUM","Valor inválido",field=name,value=v);return v
def text(v,name,maxlen=1024):
    check(isinstance(v,str) and len(v)<=maxlen,"BEHAVIOR_TEXT","Texto inválido",field=name);return v
def names(v):
    check(isinstance(v,list) and len(v)<=256 and all(isinstance(i,str) and len(i)<=128 for i in v),"BEHAVIOR_TAGS","Etiquetas inválidas");return v
def init(doc):
    d=doc.data
    if "behavior_version" not in d:d["behavior_version"]=VERSION
    check(d["behavior_version"]==VERSION,"BEHAVIOR_VERSION","Versión ND2 incompatible")
    for k in EXTRA:d.setdefault(k,[])
    d.setdefault("condition_keys",{});d.setdefault("behavior_revision",0);return d
def base(name,**kw):return {"id":uid(),"name":name,**kw}
def profile(name="Peatón",**overrides):
    defaults={"mode":"pedestrian","radius":.3,"height":1.8,"max_slope_deg":45.,"step_height":.25,"max_speed":1.5,"acceleration":3.,"turn_radius":0.,
              "capabilities":["door","stairs","link"],"area_tags":[],"area_costs":{},"priority":0,"avoidance":True,"fallback":"retry","max_retries":3,"retry_cooldown":2.}
    return base(name,**(defaults|overrides))
def node(pos,surface_id,**kw):
    return {"id":uid(),"position":position(pos),"surface_id":surface_id,"arrival_radius":.15,"wait":0.,"orientation":None,"speed":None,
            "action_enter":"idle","action_exit":"walk","action_duration":0.,"protected":False,"handles":None,"restrictions":{},**kw}
def segment(a,b,**kw):
    return {"id":uid(),"from":a,"to":b,"type":"path","bidirectional":False,"cost":1.,"width":None,"speed":None,"portal_id":None,
            "curve":[],"flags":[],"state":"draft","weight":1.,"condition":None,**kw}
def route(name,nodes,kind="linear",**kw):
    r=base(name,description="",folder="",tags=[],color="#3DC7A2",icon="route",layer_id=None,level_id=None,type=kind,priority=0,status="draft",profile_ids=[],revision=0,
        order_key=0,locked=False,favorite=False,archived=False,strict=True,corridor_width=2.,nodes=copy.deepcopy(nodes),segments=[],original_stroke=[],**{})
    r.update(kw);reindex(r);rebuild_segments(r);return r
def reindex(r):
    for i,n in enumerate(r["nodes"]):n["route_node_index"]=i
def rebuild_segments(r):
    ns=r["nodes"];ids={n["id"] for n in ns};old={(s["from"],s["to"]):s for s in r.get("segments",[]) if s["from"] in ids and s["to"] in ids}
    pairs=[(a["id"],b["id"]) for a,b in zip(ns,ns[1:])]
    if r["type"] in ("loop","weighted_patrol") and len(ns)>1:pairs.append((ns[-1]["id"],ns[0]["id"]))
    if r["type"] in ("branched","weighted_patrol"):
        pairs=list(dict.fromkeys(pairs+list(old)))
    r["segments"]=[copy.deepcopy(old.get((a,b)) or segment(a,b,bidirectional=r["type"]=="pingpong")) for a,b in pairs]
    reindex(r)
def zone(name,surface_id,geometry,**kw):
    return base(name,surface_id=surface_id,level_id=None,geometry=geometry,tags=[],capacity=0,density=0.,weight=1.,priority=0,excluded=False,
      profile_ids=[],schedule_id=None,condition=None,color="#E6B569",source="manual",rules={},**{})|kw
def group(name,profile_id,**kw):
    return base(name,profile_id=profile_id,count=1,max_count=1000,density=0.,seed=0,spawn_zone_ids=[],home_zone_ids=[],work_zone_ids=[],route_ids=[],
        schedule_id=None,tags=[],roles=[],min_spacing=.8,spawn_policy="immediate",despawn_policy="never",persistent=True,variation_seconds=0,**{})|kw
def agent(name,profile_id,surface_id,pos,**kw):
    return base(name,profile_id=profile_id,surface_id=surface_id,position=position(pos),group_id=None,home_id=None,work_id=None,route_ids=[],schedule_id=None,
        asset_ref=None,animation_map={},tags=[],overrides={},interaction_id=None,state="INACTIVE",enabled=True,**{})|kw
def interaction(name,surface_id,pos,**kw):
    return base(name,surface_id=surface_id,position=position(pos),orientation=0.,radius=.5,capacity=1,tags=[],duration=2.,cooldown=0.,ttl=20.,
        action="interact",condition=None,portal_id=None,enabled=True,**{})|kw
def portal(name,from_surface,to_surface,start,end,**kw):
    return base(name,from_surface=from_surface,to_surface=to_surface,start=position(start),end=position(end),kind="link",bidirectional=True,enabled=True,
        cost=1.,duration=0.,capacity=1,min_width=1.,max_height=None,profile_ids=[],require_capability="link",condition=None,source="manual",
        entry_action="walk",exit_action="walk",**{})|kw
def schedule(name,entries,**kw):return base(name,entries=copy.deepcopy(entries),fallback="idle",**kw)
def entry(start,end,target_type,target_id,**kw):
    return {"id":uid(),"start":start,"end":end,"days":list(range(7)),"target_type":target_type,"target_id":target_id,"priority":0,"condition":None,
        "action":"walk","late_tolerance":0,"recurrence":"weekly","resume":"resume",**kw}
def grid(name,surface_id,origin,cell_size,cells,**kw):
    return base(name,surface_id=surface_id,origin=list(origin),cell_size=cell_size,cells=copy.deepcopy(cells),neighbors=8,source="manual",**{})|kw

def validate_behavior(doc):
    """Structural and reference safety. Orphaned spatial records preserved disabled on reimport."""
    d=doc.data
    if "behavior_version" not in d:return []
    check(d["behavior_version"]==VERSION,"BEHAVIOR_VERSION","Versión ND2 incompatible")
    integer(d.get("behavior_revision",0));keys=registry(d.get("condition_keys",{}))
    maps={k:{r["id"]:r for r in d.get(k,[])} for k in COLLECTIONS}
    ids={x["id"] for k in ("layers","surfaces","levels") for x in d[k]};surface_map={x["id"]:x for x in d["surfaces"]};sid=set(surface_map);lid={x["id"] for x in d["layers"]};levels={x["id"] for x in d["levels"]}
    diagnostics=[]
    def ident(x):
        check(is_uuid(x) and x not in ids,"DUPLICATE_ID","UUID ND2 inválido/duplicado",id=x);ids.add(x)
    def rows(k):
        items=d.get(k,[]);check(isinstance(items,list) and len(items)<=doc.limits.nodes,"BEHAVIOR_LIMIT","Colección excesiva",collection=k)
        for r in items:
            check(isinstance(r,dict),"BEHAVIOR","Registro inválido")
            ident(r.get("id"));text(r.get("name",""),"name")
        return items
    def ref(v,kind,optional=True):
        check((v is None and optional) or v in maps[kind],"BEHAVIOR_REFERENCE","Referencia ausente",collection=kind,id=v)
    def refs(v,kind):
        check(isinstance(v,list) and len(set(v))==len(v),"BEHAVIOR_REFERENCE","Lista de referencias inválida")
        for q in v:ref(q,kind,False)
    def spatial(row,key="surface_id",optional=False):
        v=row.get(key)
        if v is None and optional:return
        if v not in sid:
            check(row.get("orphaned") is True,"BEHAVIOR_SURFACE","Superficie inexistente",id=v)
            diagnostics.append(diag("ORPHAN_SURFACE","Referencia espacial huérfana; no planificar",entity=row.get("id")))
    def cond(c):validate_condition(c,keys)
    for k in COLLECTIONS:rows(k)
    for p in d["profiles"]:
        enum(p["mode"],MODES,"mode");num(p["radius"],.01,100,"radius");num(p["height"],.01,100,"height")
        num(p["max_slope_deg"],0,89.9,"slope");num(p["step_height"],0,100,"step");num(p["max_speed"],.01,1000,"speed");num(p["acceleration"],.01,1000,"acceleration")
        num(p.get("turn_radius",0),0,1000,"turn_radius");names(p.get("capabilities",[]));names(p.get("area_tags",[]));enum(p.get("fallback","retry"),FALLBACKS,"fallback")
        integer(p.get("priority",0),-10000,10000);check(type(p.get("avoidance",True)) is bool,"BEHAVIOR_TYPE","Evitación bool")
        integer(p.get("max_retries",3),0,100);num(p.get("retry_cooldown",2),.01,86400)
        for tag,cost in p.get("area_costs",{}).items():text(tag,"area");num(cost,0,100000,"cost")
    for r in d["routes"]:
        enum(r.get("type","linear"),ROUTE_TYPES,"route.type");enum(r.get("status","draft"),STATES,"route.status")
        refs(r.get("profile_ids",[]),"profiles");names(r.get("tags",[]));num(r.get("corridor_width",2),.01,10000);integer(r.get("priority",0),-10000,10000)
        check(r.get("layer_id") is None or r["layer_id"] in lid or r.get("orphaned"),"BEHAVIOR_REFERENCE","Capa de ruta no existe")
        check(r.get("level_id") is None or r["level_id"] in levels or r.get("orphaned"),"BEHAVIOR_REFERENCE","Piso de ruta no existe")
        ns=r.get("nodes",[]);check(isinstance(ns,list) and len(ns)<=doc.limits.nodes,"ROUTE_LIMIT","Demasiados nodos");nids=set()
        for i,n in enumerate(ns):
            ident(n["id"]);nids.add(n["id"]);position(n["position"]);spatial(n,optional=False)
            check(n.get("route_node_index",i)==i,"ROUTE_ORDER","Índice de nodo no coincide")
            num(n.get("arrival_radius",.15),0,1000);num(n.get("wait",0),0,86400);num(n.get("action_duration",0),0,86400)
            if n.get("speed") is not None:num(n["speed"],.01,1000)
            if n.get("orientation") is not None:num(n["orientation"],-3600,3600)
            for a in ("action_enter","action_exit"):text(n.get(a,"idle"),a,80)
            if n.get("handles") is not None:
                check(isinstance(n["handles"],list) and len(n["handles"])==2,"ROUTE_HANDLE","Dos tangentes");[position(h) for h in n["handles"]]
            ref(n.get("interaction_id"),"interactions");cond(n.get("condition"))
        ss=r.get("segments",[]);check(len(ss)<=doc.limits.nodes*2,"ROUTE_LIMIT","Demasiados segmentos")
        for s in ss:
            ident(s["id"]);check(s["from"] in nids and s["to"] in nids and s["from"]!=s["to"],"ROUTE_REFERENCE","Segmento inválido")
            num(s.get("cost",1),0,100000);num(s.get("weight",1),0,100000);cond(s.get("condition"));ref(s.get("portal_id"),"portals")
            for a in ("width","speed"):
                if s.get(a) is not None:num(s[a],.01,10000)
            check(len(s.get("curve",[]))<=10000,"ROUTE_LIMIT","Curva excesiva")
            for p in s.get("curve",[]):position(p)
    for z in d["zones"]:
        spatial(z);Region(z["geometry"]);names(z.get("tags",[]));refs(z.get("profile_ids",[]),"profiles");ref(z.get("schedule_id"),"schedules")
        integer(z.get("capacity",0),0,doc.limits.nodes);num(z.get("density",0),0,1000);num(z.get("weight",1),0,1e6);integer(z.get("priority",0),-10000,10000);cond(z.get("condition"))
    totalcells=0;grid_surfaces=set()
    for g in d.get("nav_grids",[]):
        spatial(g);check(g["surface_id"] not in grid_surfaces,"GRID_DUPLICATE","Solo un grid por superficie");grid_surfaces.add(g["surface_id"])
        check(len(g["origin"])==2,"GRID_ORIGIN","Origen XZ");[num(x,-1e12,1e12) for x in g["origin"]];num(g["cell_size"],.05,1000)
        enum(g.get("neighbors",8),(4,8),"neighbors");seen=set()
        for c in g["cells"]:
            check(isinstance(c,list) and 3<=len(c)<=5,"GRID_CELL","Celda [i,j,y,techo?,tag?]")
            x,y=integer(c[0],-1000000,1000000),integer(c[1],-1000000,1000000);check((x,y) not in seen,"GRID_DUPLICATE","Celda duplicada");seen.add((x,y));num(c[2],-1e12,1e12)
            if not g.get("orphaned") and g["surface_id"] in surface_map:
                lo,hi=surface_map[g["surface_id"]]["bounds"];cx=g["origin"][0]+(x+.5)*g["cell_size"];cz=g["origin"][1]+(y+.5)*g["cell_size"]
                check(lo[0]-1e-6<=cx<=hi[0]+1e-6 and lo[2]-1e-6<=cz<=hi[2]+1e-6 and lo[1]-1e-6<=c[2]<=hi[1]+1e-6,"GRID_BOUNDS","Celda fuera de superficie declarada")
            if len(c)>3 and c[3] is not None:num(c[3],c[2],1e12)
            if len(c)>4:text(c[4],"area tag",128)
        totalcells+=len(seen);check(totalcells<=doc.limits.cells,"GRID_LIMIT","Celdas acumuladas excedidas")
    for p in d["portals"]:
        # ND1 engine links can be unresolved. They are inert until surfaces assigned.
        if p.get("needs_surface_assignment") and not p.get("from_surface"):continue
        spatial(p,"from_surface");spatial(p,"to_surface");position(p["start"]);position(p["end"]);num(p.get("cost",1),0,1e9);num(p.get("duration",0),0,86400)
        integer(p.get("capacity",1),1,doc.limits.nodes);num(p.get("min_width",1),.01,10000)
        if p.get("max_height") is not None:num(p["max_height"],.01,10000)
        refs(p.get("profile_ids",[]),"profiles");cond(p.get("condition"));enum(p.get("kind","link"),("link","door","stairs","elevator","boarding","tunnel","teleport","jump"),"portal.kind")
    for i in d["interactions"]:
        spatial(i);position(i["position"]);integer(i.get("capacity",1),1,doc.limits.nodes);num(i.get("radius",.5),.01,1000);num(i.get("duration",2),0,86400);num(i.get("cooldown",0),0,86400);num(i.get("ttl",20),.01,86400);cond(i.get("condition"));ref(i.get("portal_id"),"portals")
    targets={"route":"routes","zone":"zones","interaction":"interactions"}
    for s in d["schedules"]:
        check(len(s.get("entries",[]))<=4096,"SCHEDULE_LIMIT","Entradas excesivas")
        for e in s.get("entries",[]):
            ident(e["id"]);integer(e["start"],0,86399);integer(e["end"],0,86400);check(e["start"]!=e["end"],"SCHEDULE_INTERVAL","Intervalo vacío")
            days=e.get("days",list(range(7)));check(len(days)==len(set(days)) and all(type(i) is int and 0<=i<=6 for i in days),"SCHEDULE_DAY","Días inválidos")
            typ=e["target_type"];enum(typ,("route","zone","interaction","idle"),"target");ref(e.get("target_id"),targets[typ],False) if typ!="idle" else None
            integer(e.get("priority",0),-10000,10000);integer(e.get("late_tolerance",0),0,86400);enum(e.get("recurrence","weekly"),("weekly","once"),"recurrence");integer(e.get("week",0),0,5200);cond(e.get("condition"))
    for g in d.get("population_groups",[]):
        ref(g["profile_id"],"profiles",False);integer(g.get("max_count",1000),0,doc.limits.nodes);integer(g.get("count",0),0,g.get("max_count",1000));num(g.get("density",0),0,1000)
        integer(g.get("seed",0),-2**31,2**31-1);num(g.get("min_spacing",.8),0,1000);integer(g.get("variation_seconds",0),0,86400)
        for k in ("spawn_zone_ids","home_zone_ids","work_zone_ids"):refs(g.get(k,[]),"zones")
        refs(g.get("route_ids",[]),"routes");ref(g.get("schedule_id"),"schedules")
    for a in d["agents"]:
        spatial(a);position(a["position"]);ref(a.get("profile_id"),"profiles",False);ref(a.get("group_id"),"population_groups");ref(a.get("home_id"),"zones");ref(a.get("work_id"),"zones")
        refs(a.get("route_ids",[]),"routes");ref(a.get("schedule_id"),"schedules");ref(a.get("interaction_id"),"interactions")
        for k,v in a.get("animation_map",{}).items():enum(k,ANIMATION,"animation signal");text(v,"clip reference")
        check(set(a.get("overrides",{}))<={"max_speed","priority","fallback","start_node_id","schedule_offset","route_id"},"AGENT_OVERRIDE","Override no soportado")
        ov=a.get("overrides",{});ref(ov.get("route_id"),"routes")
        if "max_speed" in ov:num(ov["max_speed"],.01,1000)
        if "priority" in ov:integer(ov["priority"],-10000,10000)
        if "fallback" in ov:enum(ov["fallback"],FALLBACKS,"fallback")
        if "schedule_offset" in ov:integer(ov["schedule_offset"],-86400,86400)
        if "start_node_id" in ov:
            check(any(ov["start_node_id"] in {n["id"] for n in maps["routes"][r]["nodes"]} for r in a.get("route_ids",[])+([ov["route_id"]] if ov.get("route_id") else [])),"ROUTE_REFERENCE","Nodo override inválido")
    for e in d["events"]:
        cond(e.get("condition"));cond(e.get("end_condition"));integer(e.get("priority",0),-10000,10000);num(e.get("duration",0),0,86400)
        typ=e.get("target_type","idle");enum(typ,("route","zone","interaction","idle"),"target");ref(e.get("target_id"),targets[typ],False) if typ!="idle" else None
        refs(e.get("agent_ids",[]),"agents");refs(e.get("group_ids",[]),"population_groups")
    return diagnostics
