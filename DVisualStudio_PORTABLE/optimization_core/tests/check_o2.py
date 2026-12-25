"""Single O2 critical route. Requires generated O1 fixtures, Blender 4.2+, NumPy.
UI smoke uses an already processed project; never repeats expensive jobs."""
from pathlib import Path
import argparse,time,shutil,tempfile,json,os,sys,threading
from optimization_core.studio import Studio,Jobs,scan
from optimization_core import preview
from optimization_core.util import sha,read,verify
from optimization_core import runner
import numpy as np

def run(base,fixtures,metrics):
    base.mkdir(parents=True,exist_ok=True)
    folder=base/"Entrada {árbol}";folder.mkdir();sub=folder/"Subcarpeta";sub.mkdir()
    bad=folder/"A roto.glb";bad.write_bytes(b"invalid model")
    good=sub/"Estático {A} á.glb";shutil.copyfile(fixtures/good.name,good)
    if os.name!="nt":(folder/"enlace.glb").symlink_to(good)
    original=sha(good)
    s=Studio(base/"Proyecto {O2} é",True);s.blender=os.environ.get("DVISUAL_BLENDER","")
    opt=dict(ratio=.45,max_texture=64,lods=[.5,.25],samples=400)
    assets=s.add_folder(folder,True,"mobile_light",opt);assert len(assets)==2
    assert [a["relative"] for a in assets]==["A roto.glb","Subcarpeta/"+good.name]
    b,a=assets
    def tick(*x):print("PROGRESS",x,flush=True)
    def timed(name,fn):
        start=time.monotonic();r=fn();metrics[name]=round(time.monotonic()-start,3);return r
    no=lambda:False
    # Inspect & change plan, no subprocess just to change target.
    r=timed("inspect_cold_s",lambda:s.inspect(a,tick,no));assert r["totals"]["triangles"]>0
    timed("inspect_warm_s",lambda:s.inspect(a,tick,no))
    p=s.plan(a);assert p["requested_triangles"]==round(r["totals"]["mesh_object_triangles"]*.45)
    start=time.monotonic();s.set_options(a,"mobile_light",{**opt,"ratio":.5});assert s.plan(a)["requested_triangles"]!=p["requested_triangles"];s.set_options(a,"mobile_light",opt);metrics["replan_two_changes_s"]=round(time.monotonic()-start,5)
    summary=timed("batch_process_s",lambda:s.run([b["id"],a["id"]],"process",tick,no))
    assert b["state"]=="failed" and a["state"]=="ready" and s.retry_ids()==[b["id"]],summary
    result=s.result(a);assert s.current(a,result) and s.project.validate(result)["valid"]
    levels=[l["after"]["triangles"] for l in result["levels"]];assert levels[0]<r["totals"]["triangles"] and levels==sorted(levels,reverse=True)
    metrics["mobile"]={"triangles":levels,"source_triangles":r["totals"]["triangles"],"process_s":result["elapsed_s"],"bytes":sum(x["bytes"] for x in result["files"]),"budget":result["validation"]["budget_met"],"quality":result["validation"]["valid"],"textures":[[i["width"],i["height"]] for i in result["levels"][0]["images"]]}
    srcpair=timed("preview_original_cold_s",lambda:preview.fetch(s.project,r,blender=s.blender,progress=tick))
    m,ar=preview.load(srcpair);assert sum(g["vertices"]//3 for g in m["frames"][0])==r["totals"]["triangles"] and any(g["material"]["texture"] for g in m["frames"][0])
    # LOD1 visual cache is actual output file, not source geometry.
    pair=timed("preview_lod1_cold_s",lambda:preview.fetch(s.project,r,result=result,lod=1,blender=s.blender,progress=tick))
    m2,ar2=preview.load(pair);assert sum(g["vertices"]//3 for g in m2["frames"][0])==levels[1]
    assert timed("preview_lod1_warm_s",lambda:preview.fetch(s.project,r,result=result,lod=1,blender=s.blender))==pair
    # Export through batch package, validate manifest and independently inspect exported LOD1.
    out=base/"Salida {juego} ñ"
    exports=timed("export_s",lambda:s.export([a["id"]],out,"glb",True,tick,no));assert exports[0]["status"]=="exported",exports
    exported=out/exports[0]["path"];man=read(exported/"manifest.json");verify(exported,man["files"])
    exp_path=result["levels"][1]["exports"][0]["path"]
    imported=timed("export_reimport_s",lambda:s.project.inspect(exported/exp_path,{"blender":s.blender}))
    assert imported["totals"]["triangles"]==levels[1] and sha(good)==original
    # Reopen saved state before less aggressive PC profile; old result remains on disk.
    s=Studio(s.root);a=s.assets[a["id"]];b=s.assets[b["id"]];assert s.current(a) and s.retry_ids()==[b["id"]]
    old_id=a["result"];s.set_options(a,"pc_high",dict(ratio=.85,lods=[],samples=400));assert not s.current(a)
    summary=s.run([a["id"]],"process",tick,no);assert summary[0][1]=="ready",summary
    pc=s.result(a);assert pc["levels"][0]["after"]["triangles"]>levels[0] and s.project.get_result(old_id)["id"]==old_id
    metrics["pc"]={"triangles":pc["levels"][0]["after"]["triangles"],"process_s":pc["elapsed_s"],"bytes":sum(x["bytes"] for x in pc["files"]),"budget":pc["validation"]["budget_met"],"quality":pc["validation"]["valid"],"textures":[[i["width"],i["height"]] for i in pc["levels"][0]["images"]]}
    # Animate/morph original vs actual derivative at same 9 normalized clip times.
    anim=s.add(fixtures/"Humanoide {clip} é.glb",profile="pc_balanced",overrides=dict(lods=[],ratio=.6,samples=300))
    summary=s.run([anim["id"]],"process",tick,no);assert summary[0][1]=="ready",summary
    rr=s.report(anim);rs=s.result(anim);clip=rr["clips"][0]["name"];morph=next(k["name"] for m in rr["meshes"] for k in m["morphs"])
    def compare_state(name,opts):
        a0=preview.load(preview.fetch(s.project,rr,blender=s.blender,**opts))
        b0=preview.load(preview.fetch(s.project,rr,result=rs,blender=s.blender,**opts))
        assert a0[0]["fractions"]==b0[0]["fractions"]
        for data in (a0,b0):
            meta,arrays=data
            assert len(meta["frames"])==(2 if "morph" in opts else 9)
            # At least one corresponding evaluated group changes visibly across poses.
            g0=meta["frames"][0];g1=meta["frames"][-1]
            diffs=[float(np.max(np.abs(arrays[g["key"]+"_v"]-arrays[h["key"]+"_v"]))) for g,h in zip(g0,g1) if g["vertices"]==h["vertices"]]
            if not max(diffs,default=0)>1e-5:
                gm=meta["frames"][len(meta["frames"])//2]
                diffs=[float(np.max(np.abs(arrays[g["key"]+"_v"]-arrays[h["key"]+"_v"]))) for g,h in zip(g0,gm) if g["vertices"]==h["vertices"]]
            assert max(diffs,default=0)>1e-5,(name,meta)
        metrics[name]={"frames":len(a0[0]["frames"]),"fractions":a0[0]["fractions"],"clip":clip,"morph":morph}
    timed("clip_preview_both_s",lambda:compare_state("clip",dict(clip=clip)))
    timed("morph_preview_both_s",lambda:compare_state("morph",dict(morph=morph)))
    metrics["animated"]={"triangles":rs["levels"][0]["after"]["triangles"],"process_s":rs["elapsed_s"],"validation":rs["validation"]}
    # Cancel running Blender via progress, not a fake worker. Existing results remain.
    cancel_asset=s.add(fixtures/"sphere.obj")
    event=threading.Event();started=[]
    def cancelling(k,phase,v,overall):
        if phase=="import":started.append(True);event.set()
    summary=s.run([cancel_asset["id"]],"inspect",cancelling,event.is_set)
    assert started and summary[0][1]=="cancelled" and not cancel_asset["result"],summary
    assert s.project.validate(pc)["valid"] and sha(good)==original
    metrics["cancelled"]=True;metrics["failed_batch_isolated"]=True;metrics["retry_only_failed"]=True
    existing={k:v["result"] for k,v in s.assets.items() if v.get("result")}
    shutil.copyfile(good,bad)
    retry=s.run(s.retry_ids(),"retry",tick,no);assert retry[0][0]==b["id"] and retry[0][1]=="ready"
    assert all(s.assets[k]["result"]==rid for k,rid in existing.items())
    batch=read(out/"batch_manifest.json");assert sha(out/batch["guide"]["path"])==batch["guide"]["sha256"]
    metrics["retry_repaired"]=True;metrics["game_guide_hash"]=True
    metrics["blender"]=runner.blender(s.blender)[1]
    metrics["project"]=str(s.root)
    return s

def ui(path,screenshot=None):
    import tkinter as tk
    from optimization_core.editor.app import App
    root=tk.Tk();app=App(root,path);root.update()
    a=next(x for x in app.s.assets.values() if x["state"]=="ready" and "Estático" in x["relative"])
    # Use already verified mobile result to test real LOD selection and cached preview.
    snap=app.s.project.snapshot()
    mobile=next(app.s.project.get_result(i) for i in snap["results"].values() if app.s.project.get_result(i)["profile"]=="mobile_light" and app.s.project.get_result(i)["source"]["content_hash"]==app.s.report(a)["source"]["content_hash"])
    a.update(result=mobile["id"],profile=mobile["profile"],overrides=mobile["plan"]["overrides"]);app.s.save()
    app.assets.selection_set(a["id"]);app.assets.focus(a["id"]);app.selection();app.load_controls()
    app.lod.set("LOD1");app.preview_choice();app.request_preview()
    deadline=time.monotonic()+50
    while time.monotonic()<deadline and not app.views:
        root.update();time.sleep(.05)
    assert "Original" in app.views and "Resultado" in app.views,app.preview_errors
    app.side.set("Resultado");app.schedule_render();root.update();time.sleep(.1);root.update()
    assert app.renderer and app.photo and app.photo.width()>100
    assert app.stats.item(app.stats.get_children()[0],"values")[1]=="1.054"
    assert app.renderer.string(0x1F01)
    # Compare the same camera and same frame; toggle modes, part and reset.
    center=app.camera.center.copy();distance=app.camera.distance;app.side.set("Original");app.schedule_render()
    app.wire.set(True);app.shading.set("Arcilla");root.update();time.sleep(.1);root.update()
    assert np.array_equal(app.camera.center,center) and app.camera.distance==distance
    app.wire.set(False);app.shading.set("Textura");app.side.set("Resultado");app.schedule_render();root.update();time.sleep(.1);root.update()
    if screenshot:
        from PIL import ImageGrab
        root.update_idletasks();x,y=root.winfo_rootx(),root.winfo_rooty()
        ImageGrab.grab(bbox=(x,y,x+root.winfo_width(),y+root.winfo_height())).save(screenshot)
    print("UI verified:",app.renderer.version,app.renderer.device,app.photo.width(),app.photo.height(),flush=True)
    anim=next(x for x in app.s.assets.values() if x["state"]=="ready" and "Humanoide" in x["relative"])
    app.assets.selection_set(anim["id"]);app.assets.focus(anim["id"]);app.selection()
    app.clip.set("Performance");app.clip_choice();app.request_preview()
    deadline=time.monotonic()+35
    while time.monotonic()<deadline and (app.jobs.busy or not app.views):
        root.update();time.sleep(.05)
    root.update();time.sleep(.1);root.update()
    assert "Original" in app.views and "Resultado" in app.views and len(app.views["Resultado"][0]["frames"])==9
    app.side.set("Resultado");app.time_var.set(.5);app.seek(.5);root.update();time.sleep(.1);root.update()
    assert "50 %" in app.tlabel.cget("text")
    if screenshot:
        from PIL import ImageGrab
        x,y=root.winfo_rootx(),root.winfo_rooty()
        ImageGrab.grab(bbox=(x,y,x+root.winfo_width(),y+root.winfo_height())).save(str(Path(screenshot).with_name("o2-clip-ui.png")))
    print("UI animated view verified",flush=True)
    app.close()
    for _ in range(20):
        try:root.update();time.sleep(.02)
        except tk.TclError:break

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--fixtures");ap.add_argument("--work",required=True);ap.add_argument("--metrics");ap.add_argument("--ui",action="store_true");ap.add_argument("--screenshot");args=ap.parse_args()
    if args.ui:ui(args.work,args.screenshot)
    else:
        metrics={};s=run(Path(args.work),Path(args.fixtures),metrics);print(json.dumps(metrics,ensure_ascii=False,indent=2),flush=True)
        if args.metrics:Path(args.metrics).write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding="utf-8")
