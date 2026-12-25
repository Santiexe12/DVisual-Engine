"""Single ND1 benchmark session; synthetic 2048² raster and 100,000 triangles."""
from pathlib import Path
import sys,tempfile,time,platform,threading,json,os,statistics,gc
import numpy as np
from PIL import Image
import PIL
from npc_drawer.core.errors import Job
from npc_drawer.importers.registry import import_map
from npc_drawer.core.storage import Project
from npc_drawer.spatial.preview import PreviewRenderer,TileCache
from npc_drawer.spatial.index import SpatialIndex
try:
    import psutil
except ImportError:psutil=None
def rss():
    return psutil.Process().memory_info().rss if psutil else None
def ms(a):return round(a*1000,3)
def quant(x):
    return {"samples":len(x),"p50_ms":ms(float(np.quantile(x,.50))),"p95_ms":ms(float(np.quantile(x,.95)))} if x else None
def run_case(src,dest,size,opt):
    gc.collect();baseline=rss();peak=[baseline];stop=threading.Event();phases={}
    def poll():
        while not stop.wait(.015):peak[0]=max(peak[0],rss())
    monitor=threading.Thread(target=poll,daemon=True) if psutil else None
    if monitor:monitor.start()
    def progress(s,n,t):phases[s]=n
    job=Job(progress)
    def measure(fn):
        start=time.perf_counter();x=fn();return x,time.perf_counter()-start
    try:
        d,imp=measure(lambda:import_map(src,opt,job=job))
        p=Project(dest);_,save=measure(lambda:p.save(d,job=job));d.close()
        d,load=measure(p.load)
        c=TileCache(d.limits.cache_bytes,dest/"cache");r,build=measure(lambda:PreviewRenderer(d,c,job))
        tiles=[];last=[None]
        def tile_progress(s,n,t):
            if s=="preview_tiles":
                now=time.perf_counter()
                if last[0] is not None:tiles.append(now-last[0])
                last[0]=now
        job.progress=tile_progress
        before=time.perf_counter();(im,meta),cold=measure(lambda:r.render(size,size))
        tiles.append(time.perf_counter()-last[0]);job.progress=lambda *a:None
        warm=[]
        for _ in range(5):
            (img,m),duration=measure(lambda:r.render(size,size));assert img.tobytes()==im.tobytes();warm.append(duration)
        queries=[]
        if d.data["surfaces"]:
            for x,z in [(i+.25,i%199+.25) for i in range(100)]:
                before=time.perf_counter();hits=r.index.query_height(x,z);queries.append(time.perf_counter()-before);assert len(hits)==1
        report={"source":src.name,"bytes":src.stat().st_size,"dimensions":list(d.data["bounds"]),"triangles":sum(l.get("triangle_count",0) for l in d.data["layers"]),
            "layers":len(d.data["layers"]),"surfaces":len(d.data["surfaces"]),"import_ms":ms(imp),"save_ms":ms(save),"reload_validate_ms":ms(load),
            "index_ms":ms(build),"preview_size":[size,size],"cold_preview_ms":ms(cold),"cold_tiles":quant(tiles),"warm_viewport":quant(warm),
            "height_queries":quant(queries),"cache_hits":m["cache_hits"],"cache_misses":m["cache_misses"],"cache_bytes":m["cache_bytes"],"phases":phases}
    finally:
        if monitor:stop.set();monitor.join();peak[0]=max(peak[0],rss())
    report["baseline_rss_mib"]=round(baseline/2**20,2) if baseline else None
    report["peak_rss_mib"]=round(peak[0]/2**20,2) if peak[0] else None
    report["extra_rss_mib"]=round((peak[0]-baseline)/2**20,2) if baseline else None
    return report
def main():
    with tempfile.TemporaryDirectory(prefix="nd1-bench-") as tmp:
        root=Path(tmp)
        a=np.arange(2048,dtype=np.uint16);x,y=np.meshgrid(a,a);arr=np.stack((x%256,y%256,(x+y)%256),2).astype(np.uint8)
        Image.fromarray(arr).save(root/"raster.png");del x,y,arr,a
        with (root/"grid.obj").open("w") as f:
            f.write("o sector\n")
            for z in range(201):
                for x in range(251):f.write(f"v {x} 0 {z}\n")
            for z in range(200):
                for x in range(250):
                    a=z*251+x+1;b=a+251;f.write(f"f {a} {b} {b+1}\nf {a} {b+1} {a+1}\n")
        r=run_case(root/"raster.png",root/"raster.dvworld",1024,{"scale":.25,"units":"meter"});print("raster",r,flush=True)
        m=run_case(root/"grid.obj",root/"grid.dvworld",512,{"units":"meter"});print("mesh",m,flush=True)
        cpu=platform.processor()
        if Path("/proc/cpuinfo").is_file():cpu=next((x.split(":",1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name")),cpu)
        report={"status":"executed","platform":platform.platform(),"cpu":cpu,"logical_cpus":os.cpu_count(),"python":platform.python_version(),"numpy":np.__version__,
            "pillow":PIL.__version__,"rss_measurement":"sampled process RSS (15 ms), per-case delta; no subprocess" if psutil else "unavailable",
            "raster_size":[2048,2048],"mesh_triangles":100000,"cases":[r,m]}
        if len(sys.argv)>1:Path(sys.argv[1]).write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
if __name__=="__main__":main()
