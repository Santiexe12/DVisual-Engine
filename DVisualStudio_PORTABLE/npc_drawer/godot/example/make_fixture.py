"""Produce a small real neutral export using the existing warehouse fixture."""
from pathlib import Path
import sys,json
from npc_drawer.core.storage import Project
from npc_drawer.behavior.models import route,node,agent,schedule,entry,portal
from npc_drawer.exporters.package import export_bundle
from tempfile import TemporaryDirectory
root=Path(__file__).resolve().parents[2];out=Path(sys.argv[1])
with TemporaryDirectory() as tmp:
    p=Project.unpack(root/"fixtures/nd2/warehouse.dvworld.zip",Path(tmp)/"map.dvworld");doc=p.load()
    ids=json.loads((root/"fixtures/nd2/ids.json").read_text());sid=ids["lower"];pid=ids["small"]
    r=route("Recta", [node([2.5,0,5.5],sid,wait=.25),node([4.5,0,5.5],sid,wait=.25)],profile_ids=[pid])
    r2=route("Turno", [node([4.5,0,5.5],sid),node([6.5,0,5.5],sid)],profile_ids=[pid])
    link=portal("Puerta de prueba",sid,sid,[4.5,0,5.5],[6.5,0,5.5],kind="door",require_capability="door",duration=.1)
    r2["segments"][0]["portal_id"]=link["id"]
    sc=schedule("Horario",[entry(100,200,"route",r2["id"])])
    a=agent("Placeholder",pid,sid,[2.5,0,5.5],route_ids=[r["id"],r2["id"]],schedule_id=sc["id"])
    doc.data["routes"]=[r,r2];doc.data["agents"]=[a];doc.data["schedules"]=[sc];doc.data["portals"]=[link]
    doc.data["population_groups"]=[];doc.data["events"]=[];doc.data["zones"]=[];doc.data["interactions"]=[]
    export_bundle(doc,out,production=True,accept_warnings=True)
    (out.parent/"fixture_ids.json").write_text(json.dumps({"agent":a["id"],"route":r["id"],"route2":r2["id"],"portal":link["id"]}))
