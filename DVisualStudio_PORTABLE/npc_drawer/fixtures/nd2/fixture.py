"""Original synthetic map: wall/gap, two floors, disconnected island, concave navmesh."""
from pathlib import Path
import json,copy
from npc_drawer.importers.registry import import_map
from npc_drawer.behavior.models import *
ROOT=Path(__file__).parent
def rectangle(key,x,z,w,h,y):
    return {"key":key,"name":key,"role":"navigation","vertices":[[x,y,z],[x,y,z+h],[x+w,y,z+h],[x+w,y,z]],"polygons":[[0,1,2,3]],"level":key}
def make_source():
    d={"schema":"dvmap","schema_version":1,"units":"meter","coordinate_system":{"handedness":"right","up":"Y"},"layers":[rectangle("lower",0,0,20,12,0),rectangle("bridge",6,4,8,4,3),rectangle("island",24,0,4,4,0),rectangle("bench",0,30,100,40,0)]}
    # Tiled navmesh: 8 x 6 plan, missing wall x=3 from z=0..3;
    # gap around its upper end without connecting any overlapping level.
    v=[];idx={};f=[]
    def vert(p):
        if p not in idx:idx[p]=len(v);v.append(list(p))
        return idx[p]
    for z in range(6):
        for x in range(8):
            if x==3 and z<4:continue
            a,b,c,e=[vert(q) for q in ((32+x,0,z),(32+x,0,z+1),(33+x,0,z+1),(33+x,0,z))]
            f.extend([[a,b,c],[a,c,e]])
    d["layers"].append({"key":"mesh_l","name":"mesh_l","role":"navigation","vertices":v,"triangles":f})
    (ROOT/"warehouse.dvmap").write_text(json.dumps(d,separators=(",",":")),encoding="utf8")
def rect_geom(x,z,w,h):return {"type":"polygon","outer":[[x,z],[x+w,z],[x+w,z+h],[x,z+h]]}
def build(doc=None):
    doc=doc or import_map(ROOT/"warehouse.dvmap")
    d=init(doc);ids={}
    for l in d["layers"]:
        if l.get("role")=="navigation":
            assert len(l["surface_ids"])==1, (l["name"],len(l["surface_ids"]))
            ids[l["name"]]=l["surface_ids"][0]
    small=profile("Peatón radio 0.25",radius=.25,max_speed=3.,acceleration=8.,avoidance=False)
    large=profile("Radio 0.6",radius=.6,max_speed=2.,acceleration=5.,avoidance=False)
    walker=profile("Preview con separación",radius=.22,max_speed=3.,acceleration=8.,avoidance=True)
    d["profiles"]=[small,large,walker];ids.update(small=small["id"],large=large["id"],walker=walker["id"])
    g1=grid("Ocupación pared",ids["lower"],[0,0],1,[[x,z,0,3,"land"] for z in range(12) for x in range(20) if x!=9 or z==5])
    g2=grid("Puente Y=3",ids["bridge"],[6,4],1,[[x,z,3,6,"land"] for z in range(4) for x in range(8)])
    g3=grid("Isla",ids["island"],[24,0],1,[[x,z,0,3,"land"] for z in range(4) for x in range(4)])
    g4=grid("Benchmark",ids["bench"],[0,30],1,[[x,z,0,3,"land"] for z in range(40) for x in range(100)])
    d["nav_grids"]=[g1,g2,g3,g4]
    door=portal("Escalera controlada",ids["lower"],ids["bridge"],[6.5,0,5.5],[6.5,3,5.5],kind="stairs",require_capability="stairs",min_width=1.2,duration=1.,capacity=2)
    d["portals"]=[door];ids["door"]=door["id"]
    hazard=zone("Prohibición dinámica",ids["lower"],rect_geom(8.9,5,1.2,1),tags=["forbidden"],excluded=True,condition={"key":"alarm","op":"eq","value":True})
    spawn=zone("Aparición",ids["lower"],rect_geom(1,1,6,3),capacity=30,tags=["spawn"])
    home=zone("Vivienda",ids["lower"],rect_geom(1,7,4,3),capacity=2,tags=["home"])
    work=zone("Trabajo",ids["lower"],rect_geom(13,7,5,3),capacity=1,tags=["work"])
    shelter=zone("Refugio",ids["lower"],rect_geom(1,5,3,2),capacity=10,tags=["shelter"])
    d["zones"]=[hazard,spawn,home,work,shelter];ids.update(hazard=hazard["id"],spawn=spawn["id"],home=home["id"],work=work["id"],shelter=shelter["id"])
    bench=interaction("Banco un cupo",ids["lower"],[3.5,0,6.5],capacity=1,duration=.6,ttl=4.,radius=.6,action="sit")
    d["interactions"]=[bench];ids["seat"]=bench["id"]
    r=route("Patrulla compartida",[node([2.5,0,5.5],ids["lower"],wait=.2),node([6.5,0,5.5],ids["lower"]),node([15.5,0,5.5],ids["lower"],wait=.3)],"loop",profile_ids=[small["id"],walker["id"]],corridor_width=2.)
    rr=route("Subir puente",[node([6.5,0,5.5],ids["lower"]),node([6.5,3,5.5],ids["bridge"]),node([12.5,3,5.5],ids["bridge"])],"linear",profile_ids=[small["id"]])
    rr["segments"][0]["portal_id"]=door["id"];d["routes"]=[r,rr];ids.update(route=r["id"],bridge_route=rr["id"])
    sc=schedule("Turno nocturno",[entry(23*3600,2*3600,"route",r["id"],days=[0],priority=2),entry(1*3600,3*3600,"interaction",bench["id"],days=[1],priority=4)])
    d["schedules"]=[sc];ids["schedule"]=sc["id"]
    pop=group("Población de prueba",small["id"],count=4,max_count=10,seed=42,spawn_zone_ids=[spawn["id"]],home_zone_ids=[home["id"]],work_zone_ids=[work["id"]],route_ids=[r["id"]],min_spacing=.55)
    d["population_groups"]=[pop];ids["group"]=pop["id"]
    a=agent("A",small["id"],ids["lower"],[2.5,0,5.5],route_ids=[r["id"]]);b=agent("B",small["id"],ids["lower"],[3.5,0,5.5],route_ids=[r["id"]])
    d["agents"]=[a,b];ids.update(a=a["id"],b=b["id"])
    ev=base("Alarma",condition={"key":"alarm","op":"eq","value":True},target_type="zone",target_id=shelter["id"],priority=10,duration=0,resume="resume",agent_ids=[a["id"]],group_ids=[])
    d["events"]=[ev];ids["event"]=ev["id"];doc.validate();return doc,ids
if __name__=="__main__":make_source()
