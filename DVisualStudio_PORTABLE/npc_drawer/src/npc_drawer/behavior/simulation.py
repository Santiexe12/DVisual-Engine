"""Fixed-step deterministic ND2 preview. No game nodes, rendering or user scripts."""
from __future__ import annotations
from dataclasses import dataclass,field,asdict
from collections import Counter,deque,defaultdict
import copy,math,random,time
from ..core.errors import Job,NDError,check
from .models import validate_behavior,num
from .geometry import point_seg2
from .conditions import evaluate,registry
from .schedules import choose
from .routes import next_node
from .population import SpatialHash,ZoneSampler
from .reservations import ReservationPool
from .events import EventEngine
from ..navigation.planner import NavigationProvider,PathQueue
from ..navigation.types import PathRequest,Status,Waypoint

@dataclass
class AgentState:
    id:str
    position:tuple
    surface_id:str
    safe_position:tuple
    safe_surface:str
    state:str="INACTIVE"
    animation:str="idle"
    velocity:float=0.
    goal:tuple|None=None
    goal_surface:str|None=None
    goal_kind:str|None=None
    goal_id:str|None=None
    intent:tuple|None=None
    route_id:str|None=None
    node_id:str|None=None
    target_node:str|None=None
    direction:int=1
    edge:dict|None=None
    path:tuple=()
    cursor:int=0
    path_revision:int=-1
    until:float=0.
    wait_reason:str=""
    retries:int=0
    last_progress:float=0.
    spawn_at:float=0.
    virtualized:bool=False
    suspended:dict|None=None
    reservation:str|None=None
    reservation_wait:float=0.
    link_from:tuple|None=None
    link_at:float=0.
    link_end:float=0.
    journey_complete:bool=False
    disabled_reason:str=""
    returning:bool=False
    failed_routes:set=field(default_factory=set)
    completed_routes:set=field(default_factory=set)
    def json(self):
        d=asdict(self);d["failed_routes"]=sorted(self.failed_routes);d["completed_routes"]=sorted(self.completed_routes);return d

class Simulation:
    def __init__(self,doc,seed=0,dt=.1,*,provider=None,queries_per_tick=16,max_pending=1024,timeline_limit=4096,neighbor_limit=12,interest_center=None,interest_radius=None,job=None):
        validate_behavior(doc);self.doc=doc;self.seed=int(seed);self.dt=num(dt,.01,1,"fixed dt");self.job=job or Job()
        self.nav=provider or NavigationProvider(doc,self.job);self.queue=PathQueue(self.nav,max_pending,max(max_pending,4096),queries_per_tick)
        d=doc.data;self.profiles=self.nav.profiles;doc.limits.mem(len(d["agents"])*7000,"estados de simulación ND2");self.defs={a["id"]:copy.deepcopy(a) for a in d["agents"]};self.groups={g["id"]:g for g in d.get("population_groups",[])}
        self.routes={r["id"]:r for r in d["routes"]};self.schedules={q["id"]:q for q in d["schedules"]};self.interactions={q["id"]:q for q in d["interactions"]};self.links={p["id"]:p for p in self.nav.links}
        self.zone_sampler=ZoneSampler(doc,self.nav,self.job);self.keys=registry(d.get("condition_keys",{}));self.context={"weather":"clear","alarm":False,"day_phase":"day","game_seconds":0,"quest_flag":False,"occupancy":0}
        self.events=EventEngine(d["events"],self.keys);self.interact_pools={k:ReservationPool(v.get("capacity",1),v.get("ttl",20),v.get("cooldown",0)) for k,v in self.interactions.items()}
        self.portal_pools={k:ReservationPool(v.get("capacity",1),max(30.,v.get("duration",0)+30.)) for k,v in self.links.items()}
        self.states={};self.rng={};self.metrics=Counter();self.timeline=deque(maxlen=timeline_limit);self.timeline_total=0
        self.tick_index=0;self.elapsed=0.;self.game_seconds=0.;self.clock_rate=1.;self.speed=1;self.accumulator=0.;self.paused=False;self.cancelled=False;self.last_intent_second=None;self.dirty_context=True
        self.timing=deque(maxlen=20000);self.neighbor_limit=max(1,min(16,int(neighbor_limit)));self.interest_center=interest_center;self.interest_radius=interest_radius
        self.max_radius=max([p["radius"] for p in self.profiles.values()]+[.3]);self.max_speed=max([p["max_speed"] for p in self.profiles.values()]+[1.5])
        self.order=sorted(self.defs)
        for aid in self.order:
            a=self.defs[aid];p=tuple(a["position"]);s=AgentState(aid,p,a["surface_id"],p,a["surface_id"]);self.states[aid]=s
            self.rng[aid]=random.Random(f"{seed}:{aid}")
            if not a.get("enabled",True) or a.get("orphaned"):s.disabled_reason="DISABLED_OR_ORPHANED"
            elif not self.nav.metric:s.disabled_reason="UNCALIBRATED_MAP"
            elif not self.nav.snap(p,s.surface_id,a["profile_id"],1e-5):s.disabled_reason="SPAWN_NOT_ON_SURFACE"
            else:s.state="SPAWNING"
        self.nav.update(self.context)
    def _log(self,typ,s=None,**data):
        self.timeline_total+=1;self.timeline.append({"tick":self.tick_index,"time":round(self.elapsed,6),"game_time":int(self.game_seconds),"event":typ,**({"agent_id":s.id} if s else {}),**data})
    def _state(self,s,state,reason=""):
        if s.state!=state:
            previous=s.state;s.state=state;self._log("transition",s,previous=previous,state=state,reason=reason)
        if state!="MOVING":s.velocity=0.
        s.animation="walk" if state=="MOVING" else "interact" if state=="INTERACTING" else "idle"
    def _profile(self,s):return self.profiles[self.defs[s.id]["profile_id"]]
    def _priority(self,s):return self.defs[s.id].get("overrides",{}).get("priority",self._profile(s).get("priority",0))
    def _release(self,s):
        self.queue.cancel(s.id)
        if s.reservation:
            kind,id=s.reservation.split(":",1);pools=self.interact_pools if kind=="interaction" else self.portal_pools
            if id in pools:pools[id].release(s.id,self.elapsed)
            s.reservation=None
        s.link_from=None;s.link_at=s.link_end=0.
    def set_context(self,values):
        from .conditions import value_type
        check(isinstance(values,dict) and all(k in self.keys and value_type(v,self.keys[k]) for k,v in values.items()),"SIM_CONTEXT","Contexto inválido")
        self.context.update(values);self.dirty_context=True
    def set_portal(self,id,enabled):
        self.nav.update(portals={id:enabled});self.dirty_context=True
        if not enabled and id in self.portal_pools:
            # Existing committed crossing can finish; queued entrants are
            # invalidated. New paths see the closed graph immediately.
            pool=self.portal_pools[id];pool.enabled=False;pool.queue.clear()
        elif enabled and id in self.portal_pools:self.portal_pools[id].enable()
        self._log("portal_changed",portal_id=id,enabled=enabled)
    def set_zone(self,id,enabled):self.nav.update(zones={id:enabled});self.dirty_context=True;self._log("zone_changed",zone_id=id,enabled=enabled)
    def emit(self,event_id,instance_id,payload=None):
        ok=self.events.emit(event_id,instance_id,payload or {},self.game_seconds,self.context)
        if ok:self.dirty_context=True;self._log("event_emitted",event_id=event_id,instance_id=instance_id)
        return ok
    def set_clock_rate(self,rate):self.clock_rate=num(rate,.01,10000,"clock rate")
    def skip_time(self,seconds,policy="preserve"):
        check(policy=="preserve","SIM_JUMP_POLICY","ND2 conserva posición física al saltar reloj")
        self.game_seconds=float(num(seconds,0,60*86400*365,"game time"));self.last_intent_second=None;self.dirty_context=True
        self._log("clock_jump",policy=policy);self._refresh_intent(force=True)
    def _intent(self,s):
        a=self.defs[s.id];g=self.groups.get(a.get("group_id"),{});ov=a.get("overrides",{});sch=self.schedules.get(a.get("schedule_id") or g.get("schedule_id"))
        e=choose(sch,int(self.game_seconds)+ov.get("schedule_offset",0),self.context,self.keys);event=self.events.best(a)
        if event and (e is None or event.get("priority",0)>=e.get("priority",0)):
            return ("event",event["id"],event.get("target_type","idle"),event.get("target_id")),event
        if e:return ("schedule",e["id"],e["target_type"],e.get("target_id")),e
        rs=[ov["route_id"]] if ov.get("route_id") else a.get("route_ids") or g.get("route_ids",[])
        for id in rs:
            if id in self.routes and id not in s.failed_routes and id not in s.completed_routes:
                return ("default",id,"route",id),None
        if a.get("interaction_id"):return ("default",a["interaction_id"],"interaction",a["interaction_id"]),None
        return ("idle",None,"idle",None),None
    def _refresh_intent(self,force=False):
        sec=int(self.game_seconds)
        if not force and sec==self.last_intent_second and not self.dirty_context:return
        self.last_intent_second=sec;self.dirty_context=False
        self.context["game_seconds"]=sec;self.context["day_phase"]="day" if 6*3600<=sec%86400<18*3600 else "night"
        self.nav.update(self.context)
        for typ,id in self.events.refresh(self.game_seconds,self.context):self._log(typ,event_id=id)
        for id,i in self.interactions.items():
            enabled=i.get("enabled",True) and evaluate(i.get("condition"),self.context,self.keys) is True
            pool=self.interact_pools[id]
            if not enabled and pool.enabled:
                for aid in pool.invalidate():
                    if aid in self.states:
                        s=self.states[aid];s.reservation=None;self._blocked(s,"INTERACTION_INVALIDATED")
            elif enabled and not pool.enabled:pool.enable()
        for id,pool in self.portal_pools.items():
            if self.nav.lactive.get(id,False):pool.enable()
            elif pool.enabled:pool.enabled=False;pool.queue.clear()
        for aid in self.order:
            s=self.states[aid]
            if s.virtualized or s.state=="DESPAWNING" or s.link_from is not None:continue
            if s.state=="INACTIVE":
                if s.disabled_reason=="DESPAWNED_BY_SCHEDULE" and self._intent(s)[0][0]=="schedule":
                    s.intent=None;s.disabled_reason="";self._state(s,"SPAWNING","agenda reactivada")
                else:continue
            g=self.groups.get(self.defs[aid].get("group_id"),{})
            # Explicit group spawn/despawn policy: on_schedule only active when a task exists.
            intent,meta=self._intent(s)
            if g.get("spawn_policy")=="on_schedule" and intent[0]!="schedule" and s.state=="SPAWNING":continue
            if g.get("despawn_policy")=="outside_schedule" and intent[0]=="idle":
                self._release(s);self._state(s,"DESPAWNING","schedule ended");continue
            if s.intent!=intent or force:
                self._switch(s,intent,meta)
    def _switch(self,s,intent,meta=None):
        old=s.intent
        if intent[0]=="event" and old and old[0]!="event":
            s.suspended={"intent":old,"route_id":s.route_id,"node_id":s.node_id,"target_node":s.target_node,"direction":s.direction,
                         "goal":s.goal,"goal_surface":s.goal_surface,"goal_kind":s.goal_kind,"goal_id":s.goal_id}
        resume=s.suspended if old and old[0]=="event" and s.suspended and s.suspended["intent"]==intent else None
        if old and old[0]=="event" and self.events.events.get(old[1],{}).get("resume","resume")!="resume":resume=None
        self._release(s);s.path=();s.cursor=0;s.goal=None;s.target_node=None;s.node_id=None;s.route_id=None;s.edge=None;s.direction=1;s.retries=0;s.journey_complete=False;s.returning=False
        s.intent=intent;self._log("intent",s,source=intent[0],target_type=intent[2],target_id=intent[3])
        if resume:
            s.route_id=resume["route_id"];s.node_id=resume["node_id"];s.target_node=resume["target_node"];s.direction=resume["direction"];s.suspended=None
            if resume["goal"]:
                self._goal(s,resume["goal"],resume["goal_surface"],resume["goal_kind"],resume["goal_id"]);self._log("task_resumed",s);return
        elif old and old[0]=="event":s.suspended=None
        typ,id=intent[2:]
        if typ=="route":self._start_route(s,id)
        elif typ=="zone":
            pos=self.zone_sampler.sample(id,self.defs[s.id]["profile_id"],self.rng[s.id])
            if pos:self._goal(s,pos[1],pos[0],"zone",id)
            else:self._blocked(s,"ZONE_NO_TRANSITABLE_SAMPLE")
        elif typ=="interaction":
            target=self.interactions.get(id)
            if target and not target.get("orphaned") and self.interact_pools[id].enabled:self._goal(s,target["position"],target["surface_id"],"interaction",id)
            else:self._blocked(s,"INTERACTION_UNAVAILABLE")
        else:self._state(s,"IDLE","no task")
    def _start_route(self,s,id):
        r=self.routes.get(id);p=self._profile(s)
        if not r or r.get("archived") or r.get("status") in ("disabled","archived") or not r["nodes"] or (r.get("profile_ids") and p["id"] not in r["profile_ids"]):
            self._blocked(s,"ROUTE_UNAVAILABLE");return
        if r.get("type")=="boat" and p["mode"]!="boat" or r.get("type")=="vehicle" and p["mode"]!="vehicle" or p["mode"]=="air":
            self._blocked(s,"PROFILE_ROUTE_MODE");return
        s.route_id=id;s.node_id=None;s.direction=1
        n=next((n for n in r["nodes"] if n["id"]==self.defs[s.id].get("overrides",{}).get("start_node_id")),r["nodes"][0]);self._route_goal(s,n["id"],None)
    def _route_goal(self,s,id,edge):
        r=self.routes[s.route_id];n=next(n for n in r["nodes"] if n["id"]==id);s.target_node=id;s.edge=edge
        if n.get("orphaned") or n.get("needs_review") or evaluate(n.get("condition"),self.context,self.keys) is not True:
            self._blocked(s,"ROUTE_NODE_UNAVAILABLE");return
        if edge and edge.get("width") is not None and edge["width"]<2*self._profile(s)["radius"]:
            self._blocked(s,"ROUTE_NARROW");return
        self._goal(s,n["position"],n["surface_id"],"route",id)
    def _goal(self,s,pos,sid,kind,id):
        if s.link_from is None:self._release(s)
        s.goal=tuple(pos);s.goal_surface=sid;s.goal_kind=kind;s.goal_id=id;s.path=();s.cursor=0;s.path_revision=-1;s.velocity=0.;self._state(s,"PLANNING")
        self._enqueue(s)
    def _enqueue(self,s):
        if s.goal is None:self._blocked(s,"GOAL_MISSING");return
        a=self.defs[s.id];rev=self.nav.state.revision
        r=PathRequest(s.position,s.goal,s.surface_id,s.goal_surface,a["profile_id"],rev,.5,True,s.edge.get("portal_id") if s.edge else None)
        if not self.queue.request(s.id,r,self._priority(s)):
            self.metrics["queue_rejected"]+=1;s.until=self.elapsed+self.dt;s.wait_reason="queue";self._state(s,"WAITING","queue full")
    def _path_result(self,s,result):
        if result.status==Status.STALE:self._enqueue(s);return
        if result.status==Status.CANCELLED:raise NDError("CANCELLED","Simulación cancelada")
        if result.status!=Status.OK:
            self.metrics["partial_paths" if result.status==Status.PARTIAL else "failed_paths"]+=1
            self._log("path_failed",s,status=result.status.value,reason=result.reason);self._blocked(s,result.status.value);return
        # Never teleport to a snap point. Require exact physical start. A
        # destination can be adjusted within its explicit node arrival radius.
        node=next((n for n in self.routes.get(s.route_id,{}).get("nodes",[]) if n["id"]==s.target_node),None)
        radius=node.get("arrival_radius",.15) if node else .15
        if result.snapped_start>1e-5 or result.snapped_end>radius+1e-8:
            self._blocked(s,"SNAP_REQUIRES_USER_REVIEW");return
        if s.edge and s.route_id and self.routes[s.route_id].get("strict",True) and s.node_id and not s.edge.get("portal_id"):
            a=next(n["position"] for n in self.routes[s.route_id]["nodes"] if n["id"]==s.node_id);b=s.goal;limit=self.routes[s.route_id].get("corridor_width",2)/2
            if any(w.surface_id==s.goal_surface and math.sqrt(point_seg2((w.position[0],w.position[2]),(a[0],a[2]),(b[0],b[2])))>limit+1e-7 for w in result.waypoints):
                self._blocked(s,"STRICT_CORRIDOR_EXCEEDED");return
        p=self._profile(s)
        if p.get("turn_radius",0)>0:
            pts=[w.position for w in result.waypoints]
            for a,b,c in zip(pts,pts[1:],pts[2:]):
                u=tuple(b[i]-a[i] for i in range(3));v=tuple(c[i]-b[i] for i in range(3));du=math.sqrt(sum(x*x for x in u));dv=math.sqrt(sum(x*x for x in v))
                if du>1e-8 and dv>1e-8:
                    angle=math.acos(max(-1,min(1,sum(x*y for x,y in zip(u,v))/(du*dv))))
                    if angle>1e-5 and min(du,dv)<p["turn_radius"]*math.tan(angle/2):
                        self._blocked(s,"TURN_RADIUS_RESTRICTION");return
        s.path=result.waypoints;s.path_revision=result.revision;s.cursor=0;s.last_progress=self.elapsed
        # Accepted smoothing only when exact validated curve, same surface,
        # starts/ends match endpoints, and clearance still valid.
        if s.edge and s.edge.get("curve") and s.goal_surface==s.surface_id:
            c=s.edge["curve"];prof=self.defs[s.id]["profile_id"]
            if math.dist(s.position,c[0])<1e-5 and math.dist(s.goal,c[-1])<1e-5 and all(self.nav.segment_valid(x,y,s.surface_id,prof) for x,y in zip(c,c[1:])):
                s.path=tuple(Waypoint(tuple(q),s.surface_id) for q in c)
        self.metrics["paths_ok"]+=1;self._state(s,"MOVING")
    def _blocked(self,s,reason):
        self._release(s);s.path=();s.cursor=0;s.velocity=0.;p=self._profile(s);fallback=self.defs[s.id].get("overrides",{}).get("fallback",p.get("fallback","retry"))
        s.disabled_reason=reason;s.path_revision=self.nav.state.revision;s.retries+=1;self.metrics["blocked"]+=1;self._log("blocked",s,reason=reason,policy=fallback,attempt=s.retries)
        if fallback=="disable":
            self._state(s,"INACTIVE",reason);return
        if fallback=="alternative" and s.route_id:
            s.failed_routes.add(s.route_id)
            s.intent=None;s.until=self.elapsed+p.get("retry_cooldown",2);s.wait_reason="alternative";self._state(s,"BLOCKED",reason);return
        if fallback=="return_safe" and not s.returning and s.goal_kind!="safe":
            s.returning=True;s.goal=s.safe_position;s.goal_surface=s.safe_surface;s.goal_kind="safe";s.goal_id=None;s.edge=None
            s.until=self.elapsed+p.get("retry_cooldown",2);s.wait_reason="retry";self._state(s,"BLOCKED",reason);return
        s.wait_reason="retry" if fallback=="retry" and s.retries<=p.get("max_retries",3) else "hold"
        s.until=self.elapsed+p.get("retry_cooldown",2);self._state(s,"BLOCKED",reason)
    def _after_node(self,s):
        r=self.routes[s.route_id];id,di,edge=next_node(r,s.node_id,s.direction,self.rng[s.id],self.context,self.keys);s.direction=di
        if id is None:
            s.journey_complete=True;self.metrics["route_completed"]+=1;self._log("route_complete",s,route_id=s.route_id);self._state(s,"IDLE","route complete")
            if s.intent and s.intent[0]=="default":
                s.completed_routes.add(s.route_id);intent,meta=self._intent(s)
                if intent[2]=="route":self._switch(s,intent,meta)
            return
        self._route_goal(s,id,edge)
    def _arrived(self,s):
        self.metrics["arrivals"]+=1;s.retries=0;s.disabled_reason="";s.safe_position=s.position;s.safe_surface=s.surface_id
        self._log("arrival",s,target_kind=s.goal_kind,target_id=s.goal_id)
        if s.goal_kind=="route":
            s.node_id=s.target_node;r=self.routes[s.route_id];n=next(n for n in r["nodes"] if n["id"]==s.node_id)
            self.metrics["route_nodes_arrived"]+=1;self._log("node_action",s,node_id=n["id"],action=n.get("action_enter","idle"))
            if n.get("interaction_id"):
                self._request_interaction(s,n["interaction_id"],"node_interaction");return
            wait=n.get("wait",0)+n.get("action_duration",0)
            if wait>0:s.until=self.elapsed+wait;s.wait_reason="node";self._state(s,"WAITING","node wait");s.animation=n.get("action_enter","idle")
            else:self._after_node(s)
        elif s.goal_kind=="interaction":self._request_interaction(s,s.goal_id,"interaction")
        elif s.goal_kind=="zone" and set(self.zone_sampler.by.get(s.goal_id,({},None))[0].get("tags",[]))&{"walk","wander","patrol","territory","fauna","paseo"}:
            s.until=self.elapsed+self.rng[s.id].uniform(.5,2.);s.wait_reason="zone_wander";self._state(s,"WAITING","wander pause")
        else:self._state(s,"IDLE","goal reached")
    def _request_interaction(self,s,id,reason):
        it=self.interactions.get(id);pool=self.interact_pools.get(id)
        if not it or not pool or not pool.enabled or it.get("orphaned") or s.surface_id!=it["surface_id"] or math.dist(s.position,it["position"])>it.get("radius",.5)+1e-7:
            self._blocked(s,"INTERACTION_NOT_AT_POINT");return
        status=pool.request(s.id,self.elapsed);s.reservation="interaction:"+id;s.wait_reason=reason
        if status=="GRANTED":s.until=self.elapsed+it.get("duration",2);self._state(s,"INTERACTING");s.animation=it.get("action","interact");self._log("interaction_start",s,interaction_id=id)
        elif status=="QUEUED":s.reservation_wait=self.elapsed;self._state(s,"WAITING","interaction capacity");self.metrics["interaction_queued"]+=1
        else:self._blocked(s,"INTERACTION_"+status)
    def _portal_step(self,s,w):
        l=self.links.get(w.portal_id);pool=self.portal_pools.get(w.portal_id)
        if not l or not pool:self._blocked(s,"PORTAL_MISSING");return
        if s.link_from is None:
            if not self.nav.allowed_link(l,self._profile(s)):
                self._blocked(s,"PORTAL_CLOSED");return
            status=pool.request(s.id,self.elapsed)
            if status=="QUEUED":s.reservation="portal:"+w.portal_id;s.wait_reason="portal";s.reservation_wait=self.elapsed;self._state(s,"WAITING","portal capacity");return
            if status!="GRANTED":self._blocked(s,"PORTAL_"+status);return
            s.reservation="portal:"+w.portal_id;s.link_from=s.position;s.link_at=self.elapsed
            travel=w.duration if w.duration>0 else math.dist(s.position,w.position)/self._profile(s)["max_speed"] if l.get("kind")!="teleport" else 0.
            s.link_end=self.elapsed+max(self.dt,travel);pool.active[s.id]=s.link_end+pool.ttl
            self._log("portal_enter",s,portal_id=w.portal_id,kind=l.get("kind","link"))
        if l.get("kind")!="teleport":
            f=min(1.,(self.elapsed-s.link_at+self.dt)/max(self.dt,s.link_end-s.link_at));s.position=tuple(a+(b-a)*f for a,b in zip(s.link_from,w.position))
        if self.elapsed+self.dt>=s.link_end-1e-8:
            s.position=w.position;s.surface_id=w.surface_id;s.cursor+=1;s.last_progress=self.elapsed;self._release(s);self.metrics["portals_crossed"]+=1
            self._log("portal_exit",s,portal_id=w.portal_id)
            if s.path_revision!=self.nav.state.revision:self._goal(s,s.goal,s.goal_surface,s.goal_kind,s.goal_id)
    def _move(self,s,spatial):
        if s.link_from is None and s.path_revision!=self.nav.state.revision:
            self.metrics["replans"]+=1;self._goal(s,s.goal,s.goal_surface,s.goal_kind,s.goal_id);return
        if s.cursor>=len(s.path):self._arrived(s);return
        w=s.path[s.cursor]
        if w.portal_id:self._portal_step(s,w);return
        if w.surface_id!=s.surface_id:self._blocked(s,"UNDECLARED_SURFACE_CHANGE");return
        x,y,z=s.position;dx=w.position[0]-x;dy=w.position[1]-y;dz=w.position[2]-z;dist=math.sqrt(dx*dx+dy*dy+dz*dz)
        if dist<1e-8:s.position=w.position;s.cursor+=1;return
        p=self._profile(s);ov=self.defs[s.id].get("overrides",{});speed=min(p["max_speed"],ov.get("max_speed",p["max_speed"]))
        if s.edge and s.edge.get("speed"):speed=min(speed,s.edge["speed"])
        if s.node_id and s.route_id:
            node=next((q for q in self.routes[s.route_id]["nodes"] if q["id"]==s.node_id),None)
            if node and node.get("speed"):speed=min(speed,node["speed"])
        # Bounded approximate one-direction yielding/speed separation; no
        # lateral steering outside the certified path, no ORCA claim.
        if p.get("avoidance",True) and spatial is not None:
            ahead=1.;rad=p["radius"]+self.max_radius;look=rad+min(speed*.5,2.)
            norm=max(1e-10,math.hypot(dx,dz));ux,uz=dx/norm,dz/norm
            for ds,id,q,other in spatial.neighbors(s.position,s.surface_id,look,self.neighbor_limit):
                if id==s.id or abs(q[1]-y)>p["height"]:continue
                rx=q[0]-x;rz=q[2]-z;forward=rx*ux+rz*uz
                if forward<=0 or abs(rx*uz-rz*ux)>rad:continue
                # Slow behind agents; if overlapping, deterministic priority/ID yield.
                other_rad,other_pri=other or (self.max_radius,0);gap=forward-(p["radius"]+other_rad)
                if gap<=0 and (self._priority(s),s.id)>(other_pri,id):continue
                ahead=min(ahead,max(0.,gap/max(.1,look-rad)))
            speed*=ahead
        dv=p["acceleration"]*self.dt;s.velocity=max(0.,min(speed,s.velocity+dv)) if s.velocity<=speed else max(speed,s.velocity-dv)
        step=min(dist,s.velocity*self.dt)
        if step>1e-8:
            s.position=(x+dx/dist*step,y+dy/dist*step,z+dz/dist*step);s.last_progress=self.elapsed
            self.metrics["distance_steps"]+=1
            if step>=dist-1e-8:s.position=w.position;s.cursor+=1
        elif self.elapsed-s.last_progress>=5.:self._blocked(s,"STUCK_NO_PROGRESS")
    def _waiting(self,s):
        if s.reservation:
            kind,id=s.reservation.split(":",1);pool=(self.interact_pools if kind=="interaction" else self.portal_pools)[id];status=pool.status(s.id,self.elapsed)
            if status=="GRANTED":
                if kind=="portal":self._state(s,"MOVING","portal slot ready")
                else:
                    s.until=self.elapsed+self.interactions[id].get("duration",2);self._state(s,"INTERACTING");s.animation=self.interactions[id].get("action","interact");self._log("interaction_start",s,interaction_id=id)
                self.metrics["reservation_wait_ticks"]+=round((self.elapsed-s.reservation_wait)/self.dt)
            elif status=="EXPIRED":self._blocked(s,"RESERVATION_TIMEOUT")
            return
        if self.elapsed+1e-8<s.until:return
        if s.wait_reason=="node":self._after_node(s)
        elif s.wait_reason=="queue":self._state(s,"PLANNING");self._enqueue(s)
        elif s.wait_reason=="zone_wander":
            q=self.zone_sampler.sample(s.goal_id,self.defs[s.id]["profile_id"],self.rng[s.id])
            if q:self._goal(s,q[1],q[0],"zone",s.goal_id)
            else:self._blocked(s,"ZONE_NO_TRANSITABLE_SAMPLE")
        else:self._state(s,"IDLE")
    def _interacting(self,s):
        if not s.reservation:self._blocked(s,"RESERVATION_LOST");return
        id=s.reservation.split(":",1)[1];pool=self.interact_pools[id]
        if pool.status(s.id,self.elapsed)!="GRANTED":self._blocked(s,"RESERVATION_TIMEOUT");return
        if self.elapsed+1e-8<s.until:return
        self._release(s);self.metrics["interactions_completed"]+=1;self._log("interaction_end",s,interaction_id=id)
        if s.wait_reason=="node_interaction":
            r=self.routes[s.route_id];n=next(n for n in r["nodes"] if n["id"]==s.node_id);wait=n.get("wait",0)+n.get("action_duration",0)
            if wait>0:s.until=self.elapsed+wait;s.wait_reason="node";self._state(s,"WAITING","node wait")
            else:self._after_node(s)
        else:self._state(s,"IDLE","interaction complete")
    def step(self,dt=None):
        if dt is not None:check(math.isclose(dt,self.dt,abs_tol=1e-10),"SIM_DT","Usar tick fijo")
        start=time.perf_counter();self.job.check();self.tick_index+=1;self.elapsed=self.tick_index*self.dt;self.game_seconds=round(self.game_seconds+self.dt*self.clock_rate,9)
        # Virtualized agents keep identity, position, state/agenda but no path
        # requests until interest resumes. No hidden movement.
        for aid in self.order:
            s=self.states[aid]
            far=self.interest_center is not None and self.interest_radius is not None and math.hypot(s.position[0]-self.interest_center[0],s.position[2]-self.interest_center[1])>self.interest_radius
            if far and not s.virtualized and s.state not in ("INACTIVE","DESPAWNING"):
                s.virtualized=True;self._release(s);s.path=();s.intent=None;self._state(s,"IDLE","virtualized")
            elif not far and s.virtualized:s.virtualized=False;s.intent=None;self.dirty_context=True
        self._refresh_intent()
        # A virtual agent may have had intent assigned during refresh; cancel
        # before it can get a query. Refresh uses active flag below.
        for pool in self.interact_pools.values():pool.tick(self.elapsed)
        for pool in self.portal_pools.values():pool.tick(self.elapsed)
        out=self.queue.step(self.job)
        for aid,result in out.items():
            s=self.states[aid]
            if s.state=="PLANNING" and not s.virtualized:self._path_result(s,result)
        spatial=SpatialHash(max(.25,2*self.max_radius+self.max_speed*.5))
        for aid in self.order:
            s=self.states[aid]
            if s.state not in ("INACTIVE","DESPAWNING") and not s.virtualized:spatial.add(aid,s.position,s.surface_id,(self._profile(s)["radius"],self._priority(s)))
        for k,aid in enumerate(self.order):
            if k%128==0:self.job.check()
            s=self.states[aid]
            if s.virtualized:continue
            if s.state=="MOVING":self._move(s,spatial)
            elif s.state=="WAITING":self._waiting(s)
            elif s.state=="INTERACTING":self._interacting(s)
            elif s.state=="BLOCKED" and self.elapsed>=s.until:
                if s.wait_reason=="hold" and self._profile(s).get("fallback")=="wait" and s.goal is not None and s.path_revision!=self.nav.state.revision:
                    self._state(s,"PLANNING");self._enqueue(s)
                elif s.wait_reason=="retry":self._state(s,"PLANNING");self._enqueue(s)
                elif s.wait_reason=="alternative":
                    it,meta=self._intent(s);self._switch(s,it,meta)
            elif s.state=="DESPAWNING":self._release(s);s.disabled_reason="DESPAWNED_BY_SCHEDULE";self._state(s,"INACTIVE","despawn complete")
            elif s.state=="SPAWNING" and not s.disabled_reason and s.intent is None:
                # on_schedule spawn remains waiting until agenda activates.
                pass
        self.timing.append(time.perf_counter()-start);return self
    def run(self,duration):
        count=round(num(duration,0,86400,"duration")/self.dt);check(count<=1_000_000,"SIM_LIMIT","Ticks exceden límite")
        try:
            for i in range(count):
                if i%16==0:self.job.step("simulate",i,count)
                self.step()
        except NDError as e:
            if e.code!="CANCELLED":raise
            self.cancelled=True;self.queue.clear()
            for s in self.states.values():self._release(s)
            self._log("simulation_cancelled")
        return self.report()
    def advance(self,real_dt,speed=None,max_catchup=5):
        if self.paused:return 0
        if speed is not None:check(speed in (1,2,5,10),"SIM_SPEED","Velocidad no soportada");self.speed=speed
        self.accumulator+=num(real_dt,0,5)*self.speed;n=min(max_catchup,int((self.accumulator+1e-12)/self.dt))
        for _ in range(n):self.step()
        self.accumulator-=n*self.dt
        if self.accumulator>=self.dt:self.metrics["catchup_dropped"]+=int(self.accumulator/self.dt);self.accumulator%=self.dt
        return n
    def snapshot(self):
        # In-memory replay snapshot, data and runtime states only, never pickle.
        return {"states":copy.deepcopy(self.states),"rng":{id:r.getstate() for id,r in self.rng.items()},"metrics":copy.deepcopy(self.metrics),"timeline":copy.deepcopy(self.timeline),
            "timeline_total":self.timeline_total,"tick_index":self.tick_index,"elapsed":self.elapsed,"game_seconds":self.game_seconds,"clock_rate":self.clock_rate,
            "speed":self.speed,"accumulator":self.accumulator,"paused":self.paused,"cancelled":self.cancelled,"context":copy.deepcopy(self.context),
            "last_intent_second":self.last_intent_second,"dirty_context":self.dirty_context,"nav_state":copy.deepcopy(self.nav.state),"pending":copy.deepcopy(self.queue.pending),
            "waiters":copy.deepcopy(self.queue.waiters),"queue_seq":self.queue.seq,"interactions":copy.deepcopy(self.interact_pools),"portals":copy.deepcopy(self.portal_pools),"events":copy.deepcopy(self.events)}
    def restore(self,snapshot):
        s=copy.deepcopy(snapshot)
        for k in ("states","metrics","timeline","timeline_total","tick_index","elapsed","game_seconds","clock_rate","speed","accumulator","paused","cancelled","context","last_intent_second","dirty_context"):setattr(self,k,s[k])
        for id,state in s["rng"].items():self.rng[id].setstate(state)
        self.nav.state=s["nav_state"];self.nav.effective=None;self.nav._refresh();self.nav.cache.clear();self.nav.local_cache.clear();self.nav.profile_regions.clear()
        self.queue.pending=s["pending"];self.queue.waiters=s["waiters"];self.queue.seq=s["queue_seq"];self.interact_pools=s["interactions"];self.portal_pools=s["portals"];self.events=s["events"]
    def report(self):
        states=Counter(s.state for s in self.states.values());virtual=sum(s.virtualized for s in self.states.values())
        active=sum(not s.virtualized and s.state not in ("INACTIVE","DESPAWNING") for s in self.states.values())
        manual=sum(not a.get("group_id") for a in self.defs.values());configured=manual
        groups_count=Counter(a.get("group_id") for a in self.defs.values())
        for id,g in self.groups.items():
            count=g.get("count",0)
            if count==0 and g.get("density",0):count=min(g.get("max_count",1000),math.floor(sum(self.zone_sampler.by[z][1].area for z in g.get("spawn_zone_ids",[]) if z in self.zone_sampler.by)*g["density"]))
            configured+=max(count,groups_count[id])
        return {"stage":"ND2","population_configured":configured,"population_unassigned":max(0,configured-len(self.states)),"tick":self.tick_index,"elapsed_s":self.elapsed,"game_seconds":int(self.game_seconds),"seed":self.seed,"dt":self.dt,"cancelled":self.cancelled,
          "configured":len(self.states),"active":active,"virtualized":virtual,"inactive":len(self.states)-active-virtual,"states":dict(states),"metrics":dict(self.metrics),
          "navigation":self.nav.diagnostics(),"pending_paths":len(self.queue.pending),"queue_rejected":self.queue.rejected,
          "interactions":{id:p.report() for id,p in self.interact_pools.items()},"portals":{id:p.report() for id,p in self.portal_pools.items()},
          "timeline_total":self.timeline_total,"timeline":list(self.timeline),"agents":[self.states[id].json() for id in self.order]}
