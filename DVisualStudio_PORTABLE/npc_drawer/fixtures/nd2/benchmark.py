"""ND2 benchmark once per session: 100/500/1000 actual complete preview agents."""
from pathlib import Path
import sys,time,json,platform,os,threading,gc,copy,uuid
import numpy as np
from fixture import build
from npc_drawer.core.models import MapDocument
from npc_drawer.behavior.models import node,route,agent
from npc_drawer.behavior.simulation import Simulation
try:import psutil
except ImportError:psutil=None
def rss():return psutil.Process().memory_info().rss if psutil else None
def stable(name):return str(uuid.uuid5(uuid.NAMESPACE_URL,"urn:dvisual:nd2-bench:"+name))
def sample(d0,ids,n):
    gc.collect();baseline=rss();peak=[baseline];stop=threading.Event()
    def monitor():
        while not stop.wait(.015):peak[0]=max(peak[0],rss())
    t=threading.Thread(target=monitor,daemon=True) if psutil else None
    if t:t.start()
    try:
        start=time.perf_counter()
        d=MapDocument(copy.deepcopy(d0.data),dict(d0.payloads),d0.limits);sid=ids["bench"];p=ids["walker"]
        # 20 lanes, 50 independent spawn positions per lane, shared route per
        # lane. Agents actually request paths and update locomotion; no LOD.
        d.data["routes"]=[];d.data["agents"]=[];d.data["events"]=[];d.data["population_groups"]=[];d.data["schedules"]=[]
        for lane in range((n+49)//50):
            z=31.5+lane*1.8;r=route("Carril "+str(lane),[node([74.5,0,z],sid),node([95.5,0,z],sid)],"loop",profile_ids=[p],corridor_width=3.,id=stable("r"+str(lane)))
            d.data["routes"].append(r)
            for col in range(min(50,n-lane*50)):
                a=agent(f"A{lane}-{col}",p,sid,[2.5+col*1.25,0,z],route_ids=[r["id"]],id=stable(f"a{lane}-{col}"));d.data["agents"].append(a)
        # No stale references from unused fixture zones/events.
        d.data["zones"]=[];d.data["interactions"]=[]
        d.validate()
        sim=Simulation(d,seed=2026,dt=.1,queries_per_tick=16,max_pending=1024);prep=time.perf_counter()-start
        initial={a.id:a.position for a in sim.states.values()};start=time.perf_counter();r=sim.run(10.0);elapsed=time.perf_counter()-start
        moved=sum(a.position!=initial[a.id] for a in sim.states.values());arr=np.array(sim.timing)*1000
        data={"configured":r["configured"],"active_at_end":r["active"],"virtualized":r["virtualized"],"inactive":r["inactive"],"moved":moved,"states":r["states"],
              "preparation_ms":round(prep*1000,3),"ticks":r["tick"],"simulated_seconds":r["elapsed_s"],"wall_seconds":round(elapsed,4),"ticks_per_second":round(r["tick"]/elapsed,2),
              "tick_p50_ms":round(float(np.quantile(arr,.5)),3),"tick_p95_ms":round(float(np.quantile(arr,.95)),3),"tick_max_ms":round(float(arr.max()),3),
              "path_metrics":r["metrics"],"navigation":r["navigation"],"pending_paths":r["pending_paths"],"queue_rejected":r["queue_rejected"],"timeline_stored":len(r["timeline"]),"timeline_total":r["timeline_total"]}
    finally:
        if t:stop.set();t.join();peak[0]=max(peak[0],rss())
    data.update(baseline_rss_mib=round(baseline/2**20,2) if baseline else None,peak_rss_mib=round(peak[0]/2**20,2) if peak[0] else None,extra_rss_mib=round((peak[0]-baseline)/2**20,2) if baseline else None)
    return data
def main():
    d,ids=build();cases=[]
    for n in (100,500,1000):
        result=sample(d,ids,n);cases.append(result);print(json.dumps(result,ensure_ascii=False),flush=True)
    d.close()
    cpu=platform.processor()
    if Path("/proc/cpuinfo").is_file():cpu=next((s.split(":",1)[1].strip() for s in Path("/proc/cpuinfo").read_text().splitlines() if s.startswith("model name")),cpu)
    report={"stage":"ND2","status":"executed","platform":platform.platform(),"python":platform.python_version(),"numpy":np.__version__,"cpu":cpu,"logical_cpus":os.cpu_count(),
            "rss_measurement":"process RSS every 15ms" if psutil else "unavailable","fixture":"synthetic 100m x 40m explicit grid, 1m cells, 20 lanes; max 16 new queries per tick; all agents complete, no virtualization",
            "cases":cases}
    Path(sys.argv[1] if len(sys.argv)>1 else "benchmark-nd2.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
