"""Publish structure of ND2 behavior and route data. Runtime also checks references/geometry/limits."""
import json
from pathlib import Path
D=Path(__file__).parent
U={"type":"string","format":"uuid"};S={"type":"string"};N={"type":"number"};P={"type":"number","exclusiveMinimum":0};F={"type":"number","minimum":0};I={"type":"integer"};C={"type":"integer","minimum":0};B={"type":"boolean"};O={"type":"object"};null={"type":"null"}
def opt(v):return {"anyOf":[v,null]}
def array(v,min=None,max=None):
    x={"type":"array","items":v}
    if min is not None:x["minItems"]=min
    if max is not None:x["maxItems"]=max
    return x
def obj(props,required=()):
    return {"type":"object","properties":props,"required":list(required)}
def entity(props,required=()):return obj({"id":U,"name":S,**props},("id","name",*required))
def en(*vals):return {"enum":list(vals)}
XYZ=array(N,3,3);XZ=array(N,2,2);IDs=array(U);tags=array(S)
condition={"anyOf":[B,null,{"type":"object"}]}
Node=obj({"id":U,"position":XYZ,"surface_id":U,"route_node_index":C,"wait":F,"arrival_radius":F,"orientation":opt(N),"speed":opt(P),"action_enter":S,"action_exit":S,"action_duration":F,"interaction_id":opt(U),"orphaned":B,"handles":opt(array(XYZ,2,2)),"protected":B,"condition":condition},("id","position","surface_id"))
Segment=obj({"id":U,"from":U,"to":U,"type":S,"cost":F,"width":opt(P),"speed":opt(P),"weight":F,"condition":condition,"curve":array(XYZ),"portal_id":opt(U),"bidirectional":B},("id","from","to"))
Route=entity({"type":en("linear","pingpong","loop","stops","weighted_patrol","branched","origin_destination","wander","corridor","vehicle","boat","portal","cinematic"),
    "description":S,"folder":S,"tags":tags,"color":S,"status":en("draft","validated","warning","disabled","archived"),"profile_ids":IDs,"revision":C,"nodes":array(Node),"segments":array(Segment),"strict":B,"corridor_width":P,"level_id":opt(U),"layer_id":opt(U),"order_key":N,"locked":B,"favorite":B,"archived":B},("nodes","segments","type"))
profile=entity({"mode":en("pedestrian","animal","vehicle","boat","air","other"),"radius":P,"height":P,"max_slope_deg":{"type":"number","minimum":0,"exclusiveMaximum":90},
    "step_height":F,"max_speed":P,"acceleration":P,"turn_radius":F,"area_tags":tags,"area_costs":{"type":"object","additionalProperties":F},"capabilities":tags,"priority":I,
    "avoidance":B,"fallback":en("wait","retry","alternative","return_safe","disable"),"max_retries":C,"retry_cooldown":P},("mode","radius","height","max_slope_deg","step_height","max_speed","acceleration"))
ring=array(XZ,3,512);poly=obj({"outer":ring,"holes":array(ring)},("outer",))
geometry={"oneOf":[obj({"type":{"const":"polygon"},"outer":ring,"holes":array(ring)},("type","outer")),
    obj({"type":{"const":"multipolygon"},"polygons":array(poly,1,64)},("type","polygons")),
    obj({"type":{"const":"corridor"},"points":array(XZ,2),"width":P},("type","points","width")),
    obj({"type":{"const":"point"},"point":XZ,"radius":P},("type","point","radius")),
    obj({"type":{"const":"mask"},"origin":XZ,"cell_size":P,"tiles":{"type":"array"}},("type","origin","cell_size","tiles"))]}
zone=entity({"surface_id":U,"geometry":geometry,"tags":tags,"capacity":C,"density":F,"weight":F,"priority":I,"excluded":B,"profile_ids":IDs,"schedule_id":opt(U),"condition":condition,"rules":O},("surface_id","geometry"))
group=entity({"profile_id":U,"count":C,"max_count":C,"density":F,"seed":I,"spawn_zone_ids":IDs,"home_zone_ids":IDs,"work_zone_ids":IDs,"route_ids":IDs,"schedule_id":opt(U),"roles":tags,"min_spacing":F,"persistent":B},("profile_id","count","spawn_zone_ids"))
agent=entity({"profile_id":U,"position":XYZ,"surface_id":U,"group_id":opt(U),"route_ids":IDs,"home_id":opt(U),"work_id":opt(U),"schedule_id":opt(U),"interaction_id":opt(U),"animation_map":O,"asset_ref":{},"overrides":O,"enabled":B,"orphaned":B},("profile_id","position","surface_id"))
entry=obj({"id":U,"start":{"type":"integer","minimum":0,"maximum":86399},"end":{"type":"integer","minimum":0,"maximum":86400},"days":array({"type":"integer","minimum":0,"maximum":6},0,7),
 "target_type":en("route","zone","interaction","idle"),"target_id":opt(U),"priority":I,"condition":condition,"late_tolerance":C,"recurrence":en("weekly","once"),"week":C},("id","start","end","target_type"))
schedule=entity({"entries":array(entry),"fallback":S},("entries",))
interaction=entity({"position":XYZ,"surface_id":U,"capacity":{"type":"integer","minimum":1},"radius":P,"duration":F,"ttl":P,"cooldown":F,"condition":condition,"enabled":B,"action":S},("position","surface_id","capacity"))
portal=entity({"start":XYZ,"end":XYZ,"from_surface":U,"to_surface":U,"kind":en("link","door","stairs","elevator","boarding","tunnel","teleport","jump"),"cost":F,"duration":F,"capacity":{"type":"integer","minimum":1},"min_width":P,"max_height":opt(P),"enabled":B,"bidirectional":B,"condition":condition,"profile_ids":IDs},("start","end","from_surface","to_surface"))
event=entity({"condition":condition,"end_condition":condition,"duration":F,"priority":I,"target_type":en("route","zone","interaction","idle"),"target_id":opt(U),"agent_ids":IDs,"group_ids":IDs,"resume":S})
cell={"type":"array","minItems":3,"maxItems":5,"prefixItems":[I,I,N,opt(N),S]}
grid=entity({"surface_id":U,"origin":XZ,"cell_size":P,"cells":array(cell),"neighbors":en(4,8),"source":S},("surface_id","origin","cell_size","cells"))
props={"schema":{"const":"dvbehavior"},"schema_version":{"const":1},"units":en("meter","map_unit"),"condition_keys":O}
for k,v in {"routes":Route,"profiles":profile,"zones":zone,"population_groups":group,"agents":agent,"schedules":schedule,"interactions":interaction,"portals":portal,"events":event,"nav_grids":grid,"templates":entity({})}.items():props[k]=array(v)
def schema(title,id,body):return {"$schema":"https://json-schema.org/draft/2020-12/schema","$id":"urn:dvisual:"+id+":1","title":title,**body}
for name,data in [
 ("dvbehavior",schema("ND2 behavior data v1","dvbehavior",obj(props,("schema","schema_version","units")))),
 ("dvroute",schema("Editable route interchange v1","dvroute",obj({"schema":{"const":"dvroute"},"schema_version":{"const":1},"units":en("meter","map_unit"),"routes":array(Route)},("schema","schema_version","units","routes")))),
 ("dvpopulation-template",schema("ND2 population template","dvpopulation-template",obj({"schema":{"const":"dvpopulation-template"},"schema_version":{"const":1},"name":S,"kind":S,"parameters":O,"dependencies":tags},("schema","schema_version","name","kind","parameters","dependencies"))))]:
    (D/(name+".schema.json")).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
