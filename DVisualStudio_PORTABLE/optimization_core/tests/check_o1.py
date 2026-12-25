"""Una pasada focal de O1. Genera fixtures temporalmente si no se indica --fixtures."""
import argparse,os,sys,subprocess,tempfile,time,json,threading,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from optimization_core import Project, OptimizationError
from optimization_core.runner import blender
from optimization_core.util import inventory,verify,read,write,sha,lock
from optimization_core.sources import dependencies

def run(fixture,work,exe):
    fixture=Path(fixture);work=Path(work);before=inventory(fixture)
    p=Project.create(work/"Proyecto {O1} á")
    metrics={}
    options={"blender":exe}
    def progress(phase,fraction):print(f"{phase}: {fraction:.2f}",flush=True)
    def process(file,overrides,profile="mobile_light"):
        print("CASE",file,flush=True)
        t=time.monotonic();r=p.inspect(fixture/file,options,progress=progress)
        pl=p.plan(r,profile,overrides)
        result=p.optimize(r,pl,options=options,progress=progress)
        assert p.validate(result)["valid"]
        entry=dict(id=result["id"],source=r["totals"],source_seconds=r["elapsed_s"],processing_seconds=result["elapsed_s"],
             total_elapsed_s=round(time.monotonic()-t,3),levels=[dict(lod=l["lod"],triangles=l["after"]["triangles"],
             target=l["target_triangles"],budget=l["budget"],reduction_pct=l["reduction_pct"],texture_ops=l["texture_operations"],
             orm=l["orm"],weights=[x["weight_loss"] for x in l["objects"]],quality=[x["quality"] for x in l["objects"]],
             exports=[dict(format=e["format"],bytes=e["bytes"],motion=e["motion"],contract=e["contract"],gltf=e.get("gltf")) for e in l["exports"]])
             for l in result["levels"]])
        metrics[file]=entry
        print("PASS",file,[(l["lod"],l["triangles"],l["budget"]) for l in entry["levels"]],flush=True)
        return r,pl,result
    r,pl,static=process("Estático {A} á.glb",dict(ratio=.45,max_texture=64,lods=[.5,.25],samples=400))
    tris=[l["after"]["triangles"] for l in static["levels"]]
    assert static["levels"][0]["reduction_pct"]>=40 and tris==sorted(tris,reverse=True)
    assert r["totals"]["unique_meshes"]<r["totals"]["meshes"]
    assert all(l["quality_valid"] and all(e["valid"] for e in l["exports"]) for l in static["levels"])
    for l in static["levels"]:
        assert all(max(t["to_size"])<=64 for t in l["texture_operations"])
        assert any(t.get("coverage") and abs(t["coverage"]["source"]-t["coverage"]["result"])<=.07 for t in l["texture_operations"])
    start=time.monotonic();assert p.optimize(r,pl,options=options)["id"]==static["id"];metrics["cache_result_s"]=time.monotonic()-start
    start=time.monotonic();assert p.inspect(fixture/"Estático {A} á.glb",options)["report_hash"]==r["report_hash"];metrics["cache_inspect_s"]=time.monotonic()-start
    # Export filtered package to new Unicode/braces location, verify manifests and reopen.
    destination=work/"Exportación {juego} é"
    manifest=p.export(static,"glb",destination=destination);verify(destination,manifest["files"])
    assert all((destination/f).is_file() for l in read(destination/"lod_manifest.json")["levels"] for f in l["files"])
    assert Project(p.root).validate(p.get_result(static["id"]))["valid"]
    metrics["export_bytes"]=manifest["package_bytes"]
    _,_,rig=process("Humanoide {clip} é.glb",dict(ratio=.45,lods=[.5],samples=300))
    assert len(rig["source_contract"]["clips"])==1
    assert len(rig["source_contract"]["rigs"][0]["bones"])==2
    assert "Smile" in [x["name"] for xs in rig["source_contract"]["morphs"].values() for x in xs]
    assert all(l["after"]["morph_count"]==1 and l["after"]["skinned_meshes"]==1 for l in rig["levels"])
    assert not rig["levels"][0]["budget"]["triangles_met"] and rig["validation"]["valid"]
    _,_,skin=process("skin_only.blend",dict(ratio=.55,lods=[],samples=300,formats=["glb","fbx"],protect_edges=False))
    assert skin["levels"][0]["after"]["triangles"]<skin["levels"][0]["before"]["triangles"]
    assert skin["levels"][0]["mesh_metrics"][0]["skin"]["max_influences"]<=4
    assert skin["levels"][0]["objects"][0]["weight_loss"]["affected_vertices"]>0
    # Separate RGB maps, actual packing on three channels and GLB export.
    _,_,orm=process("separate_maps.blend",dict(ratio=.6,lods=[],max_texture=64,samples=250))
    assert any(o["status"]=="combinado" for o in orm["levels"][0]["orm"]),orm["levels"][0]["orm"]
    _,_,external=process("externo/Panel á.gltf",dict(ratio=.55,lods=[],samples=250))
    _,_,fbx=process("sphere.fbx",dict(lods=[],ratio=.65,samples=200,formats=["fbx"]))
    _,_,obj=process("sphere.obj",dict(lods=[],ratio=.65,samples=200,formats=["obj"]))
    rr,_,procedural=process("procedural.blend",dict(ratio=.55,lods=[],max_texture=64,samples=250,formats=["blend"]))
    assert any(x["incompatible_nodes"] for x in procedural["levels"][0]["materials"])
    prior=len(p.snapshot()["results"])
    try:p.optimize(rr,p.plan(rr,"mobile_light",dict(lods=[],formats=["glb"])),options=options)
    except OptimizationError as e:assert e.code=="UNSUPPORTED_MATERIAL"
    else:raise AssertionError("grafo incompatible no bloqueado")
    assert len(p.snapshot()["results"])==prior
    # Real cancellation while Blender is processing; no partial result published.
    token=threading.Event()
    def cancel_progress(phase,f):
        if phase.startswith("LOD0"):token.set()
    try:p.optimize(r,p.plan(r,"mobile_light",dict(ratio=.4,lods=[],samples=300)),options=options,progress=cancel_progress,cancelled=token.is_set)
    except OptimizationError as e:assert e.code=="CANCELLED",e.as_dict()
    else:raise AssertionError("worker no cancelado")
    assert len(p.snapshot()["results"])==prior
    assert any(read(j/"job.json")["state"]=="cancelled" for j in (p.root/"jobs").iterdir())
    # Guardas de traversal glTF, bloqueo de escritores, corrupción de artefacto.
    invalid=work/"invalid.gltf";write(invalid,{"asset":{"version":"2.0"},"buffers":[{"uri":"../escape.bin","byteLength":2}]})
    try:dependencies(invalid)
    except OptimizationError as e:assert e.code=="UNSAFE_PATH"
    else:raise AssertionError("traversal no bloqueado")
    try:
        with lock(p.root/".optimization.lock"):
            p.inspect(fixture/"sphere.obj",options)
    except OptimizationError as e:assert e.code=="PROJECT_BUSY"
    else:raise AssertionError("bloqueo no actuó")
    asset=p.root/"results"/static["id"]/static["levels"][0]["exports"][0]["path"]
    original=asset.read_bytes()
    try:
        asset.write_bytes(original+b"x")
        try:p.validate(static)
        except OptimizationError as e:assert e.code=="HASH_MISMATCH"
        else:raise AssertionError("hash inválido no detectado")
    finally:asset.write_bytes(original)
    verify(fixture,before);metrics["source_hashes_unchanged"]=True;metrics["cancelled_no_commit"]=True
    metrics["project_reopened"]=True;metrics["lock_traversal_corruption_blocked"]=True
    return metrics
def main():
    a=argparse.ArgumentParser();a.add_argument("--blender",default="");a.add_argument("--fixtures");a.add_argument("--work");a.add_argument("--metrics");args=a.parse_args()
    exe,version=blender(args.blender)
    with tempfile.TemporaryDirectory(prefix="DVisual_opt_tests_") as t:
        temp=Path(t);fixtures=Path(args.fixtures) if args.fixtures else temp/"fixtures";work=Path(args.work) if args.work else temp/"work"
        work.mkdir(parents=True,exist_ok=True)
        if not args.fixtures:
            subprocess.run([exe,"-b","-t","2","--factory-startup","--disable-autoexec","--python-exit-code","9","--python",str(Path(__file__).with_name("make_fixtures.py")),"--",str(fixtures)],check=True)
        metrics=run(fixtures,work,exe);metrics["blender_version"]=version
        if args.metrics:write(args.metrics,metrics)
        print("O1 ACCEPTANCE PASS",json.dumps({k:v for k,v in metrics.items() if not isinstance(v,dict)},ensure_ascii=False))
if __name__=="__main__":main()
