"""Generate the documented v1 JSON Schemas. Cross-reference/hash validation is Python-side."""
from pathlib import Path
import copy,json
D=Path(__file__).parent
def arr(items,min=None,max=None):
    d={"type":"array","items":items}
    if min is not None:d["minItems"]=min
    if max is not None:d["maxItems"]=max
    return d
def obj(props,required=None):
    return {"type":"object","properties":props,"required":list(props) if required is None else required}
num={"type":"number"};string={"type":"string"};boolean={"type":"boolean"};uint={"type":"integer","minimum":0}
uuid={"type":"string","format":"uuid"};sha={"type":"string","pattern":"^[0-9a-f]{64}$"}
xyz=arr(num,3,3);bounds=arr(xyz,2,2);matrix=arr(arr(num,4,4),4,4)
status={"enum":["REAL","ESTIMATED","MANUAL","UNAVAILABLE"]}
units={"enum":["meter","map_unit"]}
layer=obj({"id":uuid,"name":string,"source_key":string,"kind":{"enum":["raster","vector","tilelayer","objectgroup","imagelayer","mesh","mask"]},"order_key":num,
           "source":string,"confidence":status,"visible":boolean,"locked":boolean,"opacity":{"type":"number","minimum":0,"maximum":1},
           "level_id":{"anyOf":[uuid,{"type":"null"}]}})
surface=obj({"id":uuid,"name":string,"source_key":string,"layer_id":uuid,"level_id":uuid,"bounds":bounds,
             "geometry_hash":sha,"triangle_count":{"type":"integer","minimum":1},"revision":uint,"source":string,"confidence":status,
             "walkability":{"enum":["unknown","suggested","confirmed","blocked"]}})
transform=obj({"world_from_source":matrix,"source_from_world":matrix,"units":units,"source_axes":string,"convention":string,
               "handedness":{"enum":["preserved","mirrored"]},"method":string,"residuals":arr({"type":"number","minimum":0})})
payload=obj({"path":string,"sha256":sha,"bytes":uint,"kind":{"enum":["npy","binary"]}})
diag=obj({"severity":string,"code":string,"message":string,"details":{"type":"object"}})
props={"schema":{"const":"dvworld"},"schema_version":{"const":1},"project_id":uuid,"revision":uint,
       "source_fingerprint":sha,"coordinate_system":{"const":{"handedness":"right","up":"Y","plane":"XZ"}},
       "units":units,"transform":transform,"bounds":bounds,"importer":string,"import_options":{"type":"object"},
       "capabilities":obj({k:status for k in ("image","geometry","heights","collision","navigation","layers","units","objects","materials","metadata")}),
       "source_files":arr(obj({"name":string,"sha256":sha,"bytes":uint},["name","sha256","bytes"])),
       "layers":arr(layer),"surfaces":arr(surface),"levels":arr(obj({"id":uuid,"name":string,"source_key":string,"source":string,"height_range":arr(num,2,2)})),
       "payloads":{"type":"object","additionalProperties":payload},"diagnostics":arr(diag)}
for key in ("routes","zones","profiles","agents","schedules","interactions","portals","events"):props[key]=arr(obj({"id":uuid},["id"]))
base={"$schema":"https://json-schema.org/draft/2020-12/schema","$id":"urn:dvisual:dvworld:1","title":"DVisual dvworld revision v1",**obj(props)}
# Additive ND2 extension of dvworld v1; old ND1 files need no migration.
base["properties"].update(behavior_version={"const":1},behavior_revision=uint,
    condition_keys={"type":"object"},population_groups=arr(obj({"id":uuid},["id"])),nav_grids=arr(obj({"id":uuid},["id"])),templates=arr(obj({"id":uuid},["id"])))
nav=copy.deepcopy(base);nav["$id"]="urn:dvisual:dvnav:1";nav["title"]="DVisual dvnav spatial v1";nav["properties"]["schema"]={"const":"dvnav"}
nav["properties"].update(stage={"enum":["ND1_spatial_only","ND2_behavior_preview"]},certification={"enum":["geometry_only_not_pathfinding","preview_not_game_physics"]});nav["required"]+=["stage","certification"]
mesh=obj({"key":string,"name":string,"role":{"enum":["visual","collision","navigation"]},"vertices":arr(xyz,3),
          "triangles":arr(arr(uint,3,3),1),"polygons":arr(arr(uint,3),1),"areas":arr(uint),"metadata":{"type":"object"},"tags":arr(string),"level":string},
         ["key","vertices","role"])
mesh["anyOf"]=[{"required":["triangles"]},{"required":["polygons"]}]
dvmap={"$schema":base["$schema"],"$id":"urn:dvisual:dvmap:1","title":"Data-only source from trusted engine",**obj({"schema":{"const":"dvmap"},"schema_version":{"const":1},"coordinate_system":obj({"up":{"enum":["Y","Z"]},"handedness":{"enum":["left","right"]}}),"units":units,"layers":arr(mesh,1),"links":arr(obj({"start":xyz,"end":xyz,"name":string,"bidirectional":boolean,"enabled":boolean},["start","end"]))},["schema","schema_version","coordinate_system","units","layers"])}
ref=obj({"revision":{"type":"integer","minimum":1},"path":string,"sha256":sha})
pointer={"$schema":base["$schema"],"$id":"urn:dvisual:dvworld-pointer:1","title":"DVisual project pointer v1",**obj({"schema":{"const":"dvworld-pointer"},"schema_version":{"const":1},"project_id":uuid,"revision":{"type":"integer","minimum":1},"current":ref,"revisions":arr(ref,1)})}
for name,d in [("dvworld",base),("dvnav",nav),("dvmap",dvmap),("dvworld-pointer",pointer)]:
    (D/(name+".schema.json")).write_text(json.dumps(d,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
