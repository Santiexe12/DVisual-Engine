"""Editable routes, inverse references, geometry tools and navigation validation."""
from __future__ import annotations
import copy,csv,io,json,math,random
import numpy as np
from ..core.errors import check,NDError,Job
from ..core.safeio import canonical,load_json_bytes
from ..core.models import uid
from .models import route,node,segment,reindex,rebuild_segments,ROUTE_TYPES,num,position,init,validate_behavior
from .conditions import evaluate
from .geometry import point_seg2,resample
from .commands import CommandHistory
from ..navigation.types import PathRequest,Status
def index_routes(d):
    out={r["id"]:[] for r in d["routes"]}
    for k in ("agents","population_groups","zones","schedules","events","templates"):
        for r in d.get(k,[]):
            ids=list(r.get("route_ids",[]))
            if r.get("route_id"):ids.append(r["route_id"])
            if r.get("overrides",{}).get("route_id"):ids.append(r["overrides"]["route_id"])
            for e in [r,*r.get("entries",[])]:
                if e.get("target_type")=="route":ids.append(e.get("target_id"))
            for q in set(ids):
                if q in out:out[q].append((k,r["id"]))
    return out
def find(d,id):
    r=next((r for r in d["routes"] if r["id"]==id),None);check(r is not None,"ROUTE_MISSING","Ruta no existe",id=id);return r
def remap_route_refs(d,old,new,expand=None):
    for k in ("agents","population_groups","zones","schedules","events","templates"):
        for r in d.get(k,[]):
            if old in r.get("route_ids",[]):
                out=[]
                for q in r["route_ids"]:out.extend([new,*([expand] if expand else [])] if q==old else [q])
                r["route_ids"]=list(dict.fromkeys(out))
            if r.get("route_id")==old:r["route_id"]=new
            if r.get("overrides",{}).get("route_id")==old:r["overrides"]["route_id"]=new
            for e in [r,*r.get("entries",[])]:
                if e.get("target_type")=="route" and e.get("target_id")==old:e["target_id"]=new
def clone_route(r):
    x=copy.deepcopy(r);x["id"]=uid();x["revision"]=0;x["status"]="draft";x["locked"]=False;mapping={}
    for n in x["nodes"]:old=n["id"];n["id"]=uid();mapping[old]=n["id"]
    for s in x.get("segments",[]):s["id"]=uid();s["from"]=mapping[s["from"]];s["to"]=mapping[s["to"]]
    return x
def protected(n):
    return bool(n.get("protected") or n.get("wait",0)>0 or n.get("action_duration",0)>0 or n.get("action_enter","idle")!="idle" or n.get("action_exit","walk")!="walk" or n.get("interaction_id") or n.get("condition") or n.get("handles") or n.get("speed") or n.get("restrictions"))
def rdp(nodes,tol,keep=()):
    if len(nodes)<=2:return list(nodes)
    points=[np.asarray(n["position"],float) for n in nodes];protected_idx={0,len(nodes)-1,*keep}
    for i,n in enumerate(nodes):
        if protected(n) or (i and n["surface_id"]!=nodes[i-1]["surface_id"]):protected_idx.add(i);protected_idx.add(max(i-1,0))
    breaks=sorted(protected_idx);stack=list(zip(breaks,breaks[1:]));chosen=set(breaks)
    while stack:
        a,b=stack.pop()
        if b-a<2:continue
        ab=points[b]-points[a];den=float(ab@ab);mx=-1;idx=None
        for i in range(a+1,b):
            t=np.clip(float((points[i]-points[a])@ab)/den,0,1) if den else 0.
            dist=float(np.linalg.norm(points[i]-(points[a]+t*ab)))
            if dist>mx:mx=dist;idx=i
        if mx>tol:chosen.add(idx);stack.extend(((a,idx),(idx,b)))
    return [nodes[i] for i in sorted(chosen)]
def catmull(points,tol=.25):
    """Centripetal Catmull-Rom, sub-step cap; original control points retained."""
    if len(points)<3:return resample(points,tol)
    P=[np.array(p,dtype=float) for p in points];out=[P[0].tolist()]
    for i in range(len(P)-1):
        a=P[i-1] if i else 2*P[0]-P[1];b=P[i];c=P[i+1];d=P[i+2] if i+2<len(P) else 2*P[-1]-P[-2]
        t0=0.;t1=t0+max(1e-8,np.linalg.norm(a-b))**.5;t2=t1+max(1e-8,np.linalg.norm(b-c))**.5;t3=t2+max(1e-8,np.linalg.norm(c-d))**.5
        n=max(2,math.ceil(math.dist(b,c)/tol));check(len(out)+n<=100000,"ROUTE_LIMIT","Curva excesiva")
        for t in np.linspace(t1,t2,n+1)[1:]:
            A=(t1-t)/(t1-t0)*a+(t-t0)/(t1-t0)*b;B=(t2-t)/(t2-t1)*b+(t-t1)/(t2-t1)*c;C=(t3-t)/(t3-t2)*c+(t-t2)/(t3-t2)*d
            D=(t2-t)/(t2-t0)*A+(t-t0)/(t2-t0)*B;E=(t3-t)/(t3-t1)*B+(t-t1)/(t3-t1)*C
            out.append(((t2-t)/(t2-t1)*D+(t-t1)/(t2-t1)*E).tolist())
    return out

class RouteEditor:
    def __init__(self,doc,history=None):self.doc=doc;self.history=history or CommandHistory(doc)
    def add(self,r):
        def op(d):d["routes"].append(copy.deepcopy(r));return r["id"]
        return self.history.transact("crear ruta",op)
    def edit(self,id,label,func):
        def op(d):
            r=find(d,id);check(not r.get("locked"),"ROUTE_LOCKED","Ruta bloqueada")
            result=func(r,d);r["revision"]=r.get("revision",0)+1;r["status"]="draft";reindex(r);return result
        return self.history.transact(label,op)
    def metadata(self,id,changes):
        permitted={"name","description","folder","tags","color","icon","priority","profile_ids","order_key","strict","corridor_width","locked","favorite","archived","type","level_id","layer_id"}
        check(set(changes)<=permitted,"ROUTE_EDIT","Campo no editable")
        def op(r,d):
            r.update(copy.deepcopy(changes))
            if "type" in changes:rebuild_segments(r)
        if changes=={"locked":False}:
            return self.history.transact("desbloquear ruta",lambda d:find(d,id).update(locked=False))
        return self.edit(id,"metadatos",op)
    def insert(self,id,index,n):
        def op(r,d):
            check(0<=index<=len(r["nodes"]),"ROUTE_ORDER","Índice inválido")
            if 0<index<len(r["nodes"]):
                a,b=r["nodes"][index-1]["id"],r["nodes"][index]["id"];edge=next((s for s in r["segments"] if (s["from"],s["to"])==(a,b)),None)
                check(not edge or not edge.get("portal_id"),"ROUTE_PORTAL","No dividir enlace explícito sin reasignación")
            r["nodes"].insert(index,copy.deepcopy(n));rebuild_segments(r)
        return self.edit(id,"insertar nodo",op)
    def remove_nodes(self,id,node_ids,confirm=False):
        ids=set(node_ids)
        def op(r,d):
            check(ids<={n["id"] for n in r["nodes"]},"ROUTE_REFERENCE","Nodo ausente")
            check(confirm or not any(protected(n) for n in r["nodes"] if n["id"] in ids),"ROUTE_CONFIRM","Eliminar nodo protegido requiere confirmación")
            # References to a specific deleted node must be explicitly corrected,
            # not silently redirected to a neighbor.
            check(not any(a.get("overrides",{}).get("start_node_id") in ids for a in d["agents"]),"ROUTE_REFERENCE","Nodo usado por override")
            r["nodes"]=[n for n in r["nodes"] if n["id"] not in ids];rebuild_segments(r)
        return self.edit(id,"eliminar nodos",op)
    def reorder(self,id,node_ids):
        def op(r,d):
            lookup={n["id"]:n for n in r["nodes"]};check(len(node_ids)==len(lookup) and set(node_ids)==set(lookup),"ROUTE_ORDER","Reordenación debe ser permutación")
            r["nodes"]=[lookup[q] for q in node_ids];rebuild_segments(r)
        return self.edit(id,"reordenar",op)
    def reverse(self,id):
        def op(r,d):
            r["nodes"].reverse()
            for s in r["segments"]:
                s["from"],s["to"]=s["to"],s["from"]
                if s.get("curve"):s["curve"].reverse()
            for n in r["nodes"]:
                n["action_enter"],n["action_exit"]=n.get("action_exit","walk"),n.get("action_enter","idle")
                if n.get("handles"):n["handles"].reverse()
            rebuild_segments(r)
        return self.edit(id,"invertir",op)
    def duplicate(self,id,name=None):
        r=clone_route(find(self.doc.data,id));r["name"]=name or r["name"]+" (copia)";return self.add(r)
    def patch_nodes(self,id,ids,changes):
        permitted={"position","surface_id","arrival_radius","wait","orientation","speed","action_enter","action_exit","action_duration","protected","handles","restrictions","interaction_id","condition"}
        check(set(changes)<=permitted,"ROUTE_EDIT","Campo de nodo no editable");ids=set(ids)
        def op(r,d):
            check(ids<={n["id"] for n in r["nodes"]},"ROUTE_REFERENCE","Nodo ausente")
            for n in r["nodes"]:
                if n["id"] in ids:n.update(copy.deepcopy(changes))
        return self.edit(id,"edición múltiple",op)
    def transform(self,id,ids,translate=(0,0,0),rotation=0.,scale=1.,pivot=None):
        ids=set(ids);tx=np.array(position(translate));angle=math.radians(num(rotation,-36000,36000));sc=num(scale,1e-6,1e6)
        def op(r,d):
            chosen=[n for n in r["nodes"] if n["id"] in ids];check(len(chosen)==len(ids) and chosen,"ROUTE_REFERENCE","Selección inválida")
            origin=np.array(position(pivot) if pivot else np.mean([n["position"] for n in chosen],axis=0))
            m=np.array([[math.cos(angle),0,-math.sin(angle)],[0,1,0],[math.sin(angle),0,math.cos(angle)]])
            for n in chosen:
                n["position"]=(origin+m@(np.array(n["position"])-origin)*sc+tx).tolist()
                if n.get("handles"):n["handles"]=[(m@np.array(h)*sc).tolist() for h in n["handles"]]
        return self.edit(id,"transformar selección",op)
    def split(self,id,index,policy=None):
        def op(d):
            r=find(d,id);check(not r.get("locked") and 0<index<len(r["nodes"])-1,"ROUTE_SPLIT","División inválida")
            check(r["type"] not in ("branched","weighted_patrol"),"ROUTE_SPLIT","Ramas requieren edición explícita")
            refs=index_routes(d)[id]
            check(not refs or policy in ("keep_first","expand_lists"),"ROUTE_CONFIRM","Ruta compartida; seleccione política",references=refs)
            # First route owns original cut node. Second gets new anchor ID;
            # do not duplicate the stop/action at seam.
            new=copy.deepcopy(r);new["id"]=uid();new["name"]=r["name"]+" (parte 2)";new["type"]="linear";new["status"]="draft";new["revision"]=0
            anchor=node(r["nodes"][index]["position"],r["nodes"][index]["surface_id"]);new["nodes"]=[anchor,*r["nodes"][index+1:]]
            oldid=r["nodes"][index]["id"];new["segments"]=[copy.deepcopy(s) for s in r["segments"] if s["from"] in {n["id"] for n in r["nodes"][index:]} and s["to"] in {n["id"] for n in r["nodes"][index+1:]}]
            for s in new["segments"]:
                if s["from"]==oldid:s["from"]=anchor["id"]
            r["nodes"]=r["nodes"][:index+1];r["type"]="linear";r["revision"]+=1;r["status"]="draft";rebuild_segments(r);rebuild_segments(new);d["routes"].append(new)
            moved={n["id"] for n in new["nodes"][1:]}
            check(not any(a.get("overrides",{}).get("start_node_id") in moved and policy!="expand_lists" for a in d["agents"]),"ROUTE_REFERENCE","Override de nodo desplazado; use expand_lists")
            if policy=="expand_lists":remap_route_refs(d,id,id,expand=new["id"])
            return new["id"]
        return self.history.transact("dividir ruta",op)
    def merge(self,first,second,confirm=False):
        check(first!=second,"ROUTE_MERGE","Rutas iguales")
        def op(d):
            a,b=find(d,first),find(d,second)
            check(not a.get("locked") and not b.get("locked") and a["type"] in ("linear","stops","origin_destination") and b["type"] in ("linear","stops","origin_destination"),"ROUTE_MERGE","Solo rutas lineales desbloqueadas")
            refs=index_routes(d)[second];check(confirm or not refs,"ROUTE_CONFIRM","Ruta compartida requiere confirmación",references=refs)
            a["nodes"]+=b["nodes"];a["segments"]+=b["segments"];a["revision"]+=1;a["status"]="draft"
            # Duplicate coincident control points retained to preserve actions.
            rebuild_segments(a);remap_route_refs(d,second,first);d["routes"].remove(b);return first
        return self.history.transact("unir rutas",op)
    def delete(self,id,archive=True):
        def op(d):
            r=find(d,id);check(not r.get("locked"),"ROUTE_LOCKED","Ruta bloqueada")
            refs=index_routes(d)[id]
            if archive:r["archived"]=True;r["status"]="archived";r["revision"]+=1
            else:check(not refs,"ROUTE_REFERENCE","Ruta referenciada: archivar o reasignar",references=refs);d["routes"].remove(r)
        return self.history.transact("archivar/eliminar",op)
    def snap(self,id,ids,provider,profile_id,tolerance=.5):
        def op(r,d):
            matched=[]
            for n in r["nodes"]:
                if n["id"] not in ids:continue
                q=provider.snap(n["position"],n["surface_id"],profile_id,tolerance)
                check(q is not None,"ROUTE_SNAP","Sin superficie dentro de tolerancia",node_id=n["id"])
                n["position"]=list(q[2]);matched.append({"node_id":n["id"],"distance":q[0]})
            check(len(matched)==len(set(ids)),"ROUTE_REFERENCE","Nodo ausente");return matched
        return self.edit(id,"ajustar a superficie",op)
    def simplify(self,id,tolerance,provider=None,profile_id=None):
        tol=num(tolerance,0,1000)
        def op(r,d):
            check(r["type"] not in ("branched","weighted_patrol"),"ROUTE_EDIT","Simplificación de ramas requiere elección explícita")
            keep={n["id"] for a in d["agents"] for n in r["nodes"] if a.get("overrides",{}).get("start_node_id")==n["id"]}
            # Preserve endpoints of conditional, portal and specially configured segments.
            for s in r.get("segments",[]):
                if s.get("portal_id") or s.get("condition") or s.get("speed") or s.get("width") or s.get("cost",1)!=1 or s.get("curve"):keep.update((s["from"],s["to"]))
            old=r["nodes"];new=rdp(old,tol,[i for i,n in enumerate(old) if n["id"] in keep])
            if provider:
                for a,b in zip(new,new[1:]):
                    if a["surface_id"]!=b["surface_id"] or not provider.segment_valid(a["position"],b["position"],a["surface_id"],profile_id):
                        return {"changed":False,"reason":"SIMPLIFICATION_CROSSES_OBSTACLE"}
            r["nodes"]=new;rebuild_segments(r);return {"changed":len(old)!=len(new),"removed":len(old)-len(new)}
        return self.edit(id,"simplificar",op)
    def freehand(self,name,points,surface_id,distance=.25,tolerance=.1,provider=None,profile_id=None):
        check(2<=len(points)<=100000,"ROUTE_LIMIT","Trazo inválido");sampled=resample([position(p) for p in points],distance);nodes=[node(p,surface_id) for p in sampled]
        ns=rdp(nodes,tolerance)
        if provider and any(not provider.segment_valid(a["position"],b["position"],surface_id,profile_id) for a,b in zip(ns,ns[1:])):ns=nodes
        r=route(name,ns,original_stroke=[position(p) for p in points],sampled_stroke=sampled,profile_ids=[profile_id] if profile_id else [])
        return self.add(r)
    def smooth(self,id,provider,profile_id,distance=.25):
        def op(r,d):
            ns=r["nodes"]
            if len(ns)<3 or len({n["surface_id"] for n in ns})!=1:return {"accepted":False,"reason":"MIXED_SURFACE_OR_SHORT"}
            curve=catmull([n["position"] for n in ns],distance);sid=ns[0]["surface_id"]
            if not all(provider.segment_valid(a,b,sid,profile_id) for a,b in zip(curve,curve[1:])):
                return {"accepted":False,"reason":"CURVE_COLLIDES_KEEP_POLYLINE"}
            # Per segment sampling, preserve every editable knot and action.
            start=0;updates=[]
            for i,s in enumerate(r["segments"]):
                if i>=len(ns)-1:break
                end=next((j for j in range(start+1,len(curve)) if math.dist(curve[j],ns[i+1]["position"])<1e-7),None)
                if end is None:return {"accepted":False,"reason":"CURVE_KNOT_MISMATCH"}
                updates.append((s,curve[start:end+1]));start=end
            for s,c in updates:s["curve"]=c
            return {"accepted":True,"samples":len(curve)}
        return self.edit(id,"suavizar",op)
    def resample(self,id,distance):
        def op(r,d):
            check(not any(s.get("portal_id") or s.get("condition") or s.get("curve") or s.get("width") or s.get("speed") or s.get("cost",1)!=1 for s in r["segments"]),"ROUTE_CONFIRM","Remuestreo de segmentos especiales requiere edición explícita")
            old=r["nodes"];ns=[]
            for a,b in zip(old,old[1:]):
                ns.append(a)
                if a["surface_id"]==b["surface_id"]:
                    ns.extend(node(p,a["surface_id"]) for p in resample([a["position"],b["position"]],distance)[1:-1])
            if old:ns.append(old[-1])
            r["nodes"]=ns;rebuild_segments(r)
        return self.edit(id,"remuestrear",op)

def route_report(doc,r,profile_id,provider,job=None):
    job=job or Job();p=provider.profiles.get(profile_id);errors=[];warnings=[];segments=[];geo=nav=up=duration=route_cost=0.;refs=index_routes(doc.data).get(r["id"],[])
    ns=r.get("nodes",[]);lookup={n["id"]:n for n in ns}
    if len(ns)<2:errors.append("ROUTE_TOO_SHORT")
    if r.get("archived") or r.get("status") in ("disabled","archived"):errors.append("ROUTE_DISABLED")
    if not p or (r.get("profile_ids") and profile_id not in r["profile_ids"]):errors.append("PROFILE_NOT_ALLOWED")
    if not provider.metric:warnings.append("MAP_UNCALIBRATED_NO_METRIC_OR_CERTIFICATION")
    if r.get("type")=="boat" and p and p["mode"]!="boat":errors.append("BOAT_PROFILE_REQUIRED")
    if r.get("type")=="vehicle" and p and p["mode"]!="vehicle":errors.append("VEHICLE_PROFILE_REQUIRED")
    if p and p["mode"]=="air":warnings.append("AIR_LIMITED_XYZ_INTENT_NO_VOLUME_CERTIFICATION")
    for n in ns:
        if n.get("orphaned") or n.get("needs_review"):errors.append("NODE_NEEDS_REVIEW")
        if p:duration+=n.get("wait",0)+n.get("action_duration",0)
    ss=r.get("segments",[])
    if ns and not ss:errors.append("MISSING_SEGMENTS")
    if p:
        for i,s in enumerate(ss):
            job.step("route_validate",i,len(ss));a=lookup[s["from"]];b=lookup[s["to"]];x,y=a["position"],b["position"];g=math.dist(x,y);geo+=g;up+=max(0,y[1]-x[1])
            if g<1e-8:warnings.append("OVERLAPPING_NODES")
            if s.get("width") and s["width"]<2*p["radius"]:errors.append("SEGMENT_TOO_NARROW")
            if not provider.metric:continue
            request=PathRequest(tuple(x),tuple(y),a["surface_id"],b["surface_id"],profile_id,provider.state.revision,.5,True,s.get("portal_id"))
            result=provider.query(request,job);data=result.to_json();data["segment_id"]=s["id"]
            if result.status!=Status.OK:errors.append("SEGMENT_"+result.status.value)
            else:
                nav+=result.length;route_cost+=result.cost*s.get("cost",1);speed=min(p["max_speed"],s.get("speed") or p["max_speed"],a.get("speed") or p["max_speed"])
                for w1,w2 in zip(result.waypoints,result.waypoints[1:]):
                    if w2.portal_id and w2.duration>0:duration+=w2.duration
                    elif w2.portal_id and next((l.get("kind") for l in provider.links if l["id"]==w2.portal_id),None)=="teleport":pass
                    else:duration+=math.dist(w1.position,w2.position)/speed
                if result.snapped_start>1e-5 or result.snapped_end>1e-5:warnings.append("NODE_SNAP_REQUIRED")
                if r.get("strict",True) and not s.get("portal_id") and a["surface_id"]==b["surface_id"]:
                    maxd=max((math.sqrt(point_seg2((w.position[0],w.position[2]),(x[0],x[2]),(y[0],y[2]))) for w in result.waypoints),default=0.)
                    if maxd>r.get("corridor_width",2)/2+1e-7:errors.append("STRICT_CORRIDOR_EXCEEDED")
                if s.get("curve"):
                    if a["surface_id"]!=b["surface_id"] or not all(provider.segment_valid(c,d,a["surface_id"],profile_id) for c,d in zip(s["curve"],s["curve"][1:])):warnings.append("CURVE_REJECTED_POLYLINE_USED")
                if p.get("turn_radius",0)>0:
                    pts=[w.position for w in result.waypoints]
                    for x1,x2,x3 in zip(pts,pts[1:],pts[2:]):
                        u=np.array(x2)-x1;v=np.array(x3)-x2;du=np.linalg.norm(u);dv=np.linalg.norm(v)
                        if du>1e-8 and dv>1e-8:
                            angle=math.acos(float(np.clip(u@v/(du*dv),-1,1)))
                            if angle>1e-5 and min(du,dv)<p["turn_radius"]*math.tan(angle/2):errors.append("TURN_RADIUS_RESTRICTION")
                warnings.extend(result.diagnostics)
            segments.append(data)
    if r.get("type") in ("loop","weighted_patrol") and ns and not any(s["from"]==ns[-1]["id"] and s["to"]==ns[0]["id"] for s in ss):errors.append("LOOP_NOT_CLOSED")
    if r.get("type")=="pingpong":
        for s in ss:
            a,b=lookup[s["to"]],lookup[s["from"]]
            if p and provider.metric and provider.query(PathRequest(tuple(a["position"]),tuple(b["position"]),a["surface_id"],b["surface_id"],profile_id,provider.state.revision,allow_partial=False,required_portal=s.get("portal_id")),job).status!=Status.OK:errors.append("RETURN_UNREACHABLE")
    valid=not errors and provider.metric and p and p["mode"]!="air"
    return {"route_id":r["id"],"status":"validated_with_warnings" if valid and warnings else "validated" if valid else "draft" if not provider.metric else "invalid",
            "valid":bool(valid),"physical_certification":False,"metric":provider.metric,"length_world":geo,"length_m":geo if provider.metric else None,
            "navigated_m":nav if provider.metric and not errors else None,"route_cost":route_cost if provider.metric and not errors else None,"climb_m":up if provider.metric else None,"duration_s":duration if valid else None,
            "errors":sorted(set(errors)),"warnings":sorted(set(warnings)),"segments":segments,"references":refs,"usage":len(refs)}

def next_node(r,current,direction,rng,context,keys):
    ns=r["nodes"];ids=[n["id"] for n in ns];i=ids.index(current);kind=r.get("type","linear")
    if kind in ("branched","weighted_patrol"):
        opts=sorted([s for s in r["segments"] if s["from"]==current and evaluate(s.get("condition"),context,keys) is True and s.get("weight",1)>0],key=lambda s:s["id"])
        if not opts:return None,direction,None
        if kind=="branched":chosen=opts[0]
        else:chosen=rng.choices(opts,weights=[s.get("weight",1) for s in opts],k=1)[0]
        return chosen["to"],direction,chosen
    if kind=="wander":
        opts=[n["id"] for n in ns if n["id"]!=current]
        return (rng.choice(opts),direction,None) if opts else (None,direction,None)
    j=i+direction
    if not 0<=j<len(ids):
        if kind=="pingpong":direction=-direction;j=i+direction
        elif kind=="loop":j=0
        else:return None,direction,None
    if not 0<=j<len(ids):return None,direction,None
    dest=ids[j];edge=next((s for s in r["segments"] if (s["from"],s["to"])==(current,dest) or (s.get("bidirectional") and (s["to"],s["from"])==(current,dest))),None)
    if edge and evaluate(edge.get("condition"),context,keys) is not True:return None,direction,None
    return dest,direction,edge

def search_routes(doc,query="",tags=(),level=None,status=None,sort="manual"):
    ref=index_routes(doc.data);rows=[r for r in doc.data["routes"] if query.casefold() in (r["name"]+" "+r.get("description","")+" "+" ".join(r.get("tags",[]))).casefold() and set(tags)<=set(r.get("tags",[])) and (level is None or r.get("level_id")==level) and (status is None or r.get("status")==status)]
    keys={"manual":lambda r:(r.get("order_key",0),r["id"]),"name":lambda r:(r["name"].casefold(),r["id"]),"usage":lambda r:(-len(ref[r["id"]]),r["id"]),"status":lambda r:(r.get("status","draft"),r["id"]),"length":lambda r:(sum(math.dist(a["position"],b["position"]) for a,b in zip(r["nodes"],r["nodes"][1:])),r["id"])}
    check(sort in keys,"ROUTE_SORT","Orden no soportado");return [{"route":r,"usage":len(ref[r["id"]])} for r in sorted(rows,key=keys[sort])]
def export_routes(doc,format="json",ids=None):
    rows=[r for r in doc.data["routes"] if ids is None or r["id"] in ids]
    if format=="json":return canonical({"schema":"dvroute","schema_version":1,"units":doc.data["units"],"routes":rows})
    # CSV human-editable basic list; JSON preserves every metadata/branch/action field.
    out=io.StringIO();w=csv.writer(out);w.writerow(["route_id","route_name","route_type","node_id","index","x","y","z","surface_id","wait","action_enter","action_exit","action_duration","speed","arrival_radius"])
    for r in rows:
        for i,n in enumerate(r.get("nodes",[])):w.writerow([r["id"],r["name"],r["type"],n["id"],i,*n["position"],n["surface_id"],n.get("wait",0),n.get("action_enter","idle"),n.get("action_exit","walk"),n.get("action_duration",0),n.get("speed") or "",n.get("arrival_radius",.15)])
    return out.getvalue().encode("utf-8")
def import_routes(doc,raw,format="json",preserve_ids=False):
    init(doc)
    if format=="json":
        d=load_json_bytes(raw,doc.limits);check(d.get("schema")=="dvroute" and d.get("schema_version")==1 and d.get("units")==doc.data["units"],"ROUTE_FORMAT","Formato/unidades incompatibles")
        rs=d["routes"]
        if not preserve_ids:rs=[clone_route(r) for r in rs]
    else:
        items=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))));check(len(items)<=doc.limits.nodes,"ROUTE_LIMIT","CSV excesivo")
        groups={}
        for item in items:
            k=item.get("route_id") or item["route_name"];groups.setdefault(k,[]).append(item)
        rs=[]
        for k,ls in groups.items():
            ls.sort(key=lambda q:int(q["index"]));check([int(q["index"]) for q in ls]==list(range(len(ls))),"ROUTE_ORDER","CSV índices no consecutivos")
            ns=[node([float(q[a]) for a in "xyz"],q["surface_id"],wait=float(q.get("wait") or 0),action_enter=q.get("action_enter","idle"),action_exit=q.get("action_exit","walk"),action_duration=float(q.get("action_duration") or 0),speed=float(q["speed"]) if q.get("speed") else None,arrival_radius=float(q.get("arrival_radius") or .15)) for q in ls]
            if preserve_ids:
                for n,q in zip(ns,ls):n["id"]=q["node_id"]
            r=route(ls[0]["route_name"],ns,ls[0].get("route_type") or "linear")
            if preserve_ids:r["id"]=k
            rs.append(r)
    h=CommandHistory(doc)
    h.transact("importar rutas",lambda d:d["routes"].extend(copy.deepcopy(rs)))
    return [r["id"] for r in rs]
