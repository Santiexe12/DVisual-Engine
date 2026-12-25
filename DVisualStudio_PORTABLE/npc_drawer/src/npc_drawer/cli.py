"""ND1 headless CLI; progress on stderr, one JSON result on stdout."""
from __future__ import annotations
import argparse,json,os,sys,traceback
from pathlib import Path
from dataclasses import fields
from .core.errors import NDError,Limits,Job,check
from .core.storage import Project,reconcile
from .core.safeio import load_json_bytes,canonical,atomic_write,read_json_file
from .importers.registry import import_map,probe
from .spatial.index import SpatialIndex
from .exporters.neutral import export_neutral_map
from .core.models import MapDocument
def parser():
    p=argparse.ArgumentParser(prog="dvisual-npc",description="NPC Drawer ND2: motor espacial, rutas y simulación local")
    p.add_argument("--limits",help="JSON de presupuestos explícitos");p.add_argument("--progress",action="store_true")
    sub=p.add_subparsers(dest="cmd",required=True)
    def imp(cmd):
        a=sub.add_parser(cmd);a.add_argument("source");a.add_argument("project");a.add_argument("--options",help="Archivo JSON opciones");a.add_argument("--member",help="Miembro principal ZIP");return a
    imp("import");a=imp("reimport");a.add_argument("--accept-changes",action="store_true")
    a=sub.add_parser("inspect");a.add_argument("source");a.add_argument("--options");a.add_argument("--member")
    a=sub.add_parser("validate");a.add_argument("project")
    a=sub.add_parser("preview");a.add_argument("project");a.add_argument("output");a.add_argument("--width",type=int,default=1024);a.add_argument("--height",type=int,default=768);a.add_argument("--bounds",type=float,nargs=4);a.add_argument("--height-range",type=float,nargs=2);a.add_argument("--surface",action="append",default=[]);a.add_argument("--level",action="append",default=[]);a.add_argument("--collision",action="store_true");a.add_argument("--navigation",action="store_true");a.add_argument("--contrast",type=float,default=1.);a.add_argument("--zoom-level",type=int,help="Pirámide 2^nivel píxeles/unidad, centrada en bounds")
    a=sub.add_parser("query-height");a.add_argument("project");a.add_argument("x",type=float);a.add_argument("z",type=float);a.add_argument("--surface");a.add_argument("--level")
    a=sub.add_parser("export-neutral-map");a.add_argument("project");a.add_argument("destination")
    a=sub.add_parser("export-bundle");a.add_argument("project");a.add_argument("destination");a.add_argument("--select",action="append");a.add_argument("--production",action="store_true");a.add_argument("--accept-warnings",action="store_true");a.add_argument("--previous")
    a=sub.add_parser("portable");a.add_argument("project");a.add_argument("output")
    a=sub.add_parser("unpack");a.add_argument("zip");a.add_argument("project")
    a=sub.add_parser("restore");a.add_argument("project");a.add_argument("revision",type=int)
    a=sub.add_parser("recover");a.add_argument("project");a.add_argument("--revision",type=int)
    a=sub.add_parser("mask-color");a.add_argument("project");a.add_argument("layer");a.add_argument("rgb",nargs=3,type=int);a.add_argument("tolerance",type=float);a.add_argument("--seed",nargs=2,type=int)
    a=sub.add_parser("manual-polygon");a.add_argument("project");a.add_argument("points",help="JSON [[x,z],...]");a.add_argument("kind",choices=["walkable","obstacle"]);a.add_argument("--height",type=float,default=0)
    a=sub.add_parser("diagnostics");a.add_argument("--project")
    from .behavior.cli import register
    register(sub)
    return p
def read_opts(p,lim):
    if not p:return {}
    path=Path(p);check(path.is_file() and path.stat().st_size<=1024*1024,"OPTIONS","Archivo opciones inválido")
    d=load_json_bytes(path.read_bytes(),lim);return d
def run(args):
    lim=Limits(**read_opts(args.limits,Limits()));job=Job(lambda s,n,t:print(f"{s}: {n}/{t}",file=sys.stderr) if args.progress else None)
    cmd=args.cmd
    if cmd in ("behavior","route","navigate","population","simulate"):
        from .behavior.cli import run as nd2_run
        return nd2_run(args,lim,job)
    if cmd=="diagnostics":
        import importlib.metadata as md,shutil,platform
        versions={}
        for n in ("numpy","Pillow","jsonschema"):
            try:versions[n]=md.version(n)
            except md.PackageNotFoundError:versions[n]=None
        report={"stage":"ND2","platform":platform.platform(),"python":platform.python_version(),"packages":versions,"blender":shutil.which("blender"),"godot":shutil.which("godot") or shutil.which("godot4"),"local_only":True}
        if args.project:
            from .behavior.cli import project_diagnostics
            report["project"]=project_diagnostics(Project(args.project,lim).load())
        return report
    if cmd=="unpack":return {"project":str(Project.unpack(args.zip,args.project,lim,job).root)}
    if cmd=="inspect" and not Path(args.source).is_dir():
        options=read_opts(args.options,lim)
        # Parse only on explicit import. Probe reports potential not verified data.
        if not options and str(args.source).lower().endswith(".json"):
            d=read_json_file(Path(args.source),lim);check(isinstance(d,dict),"FORMAT_AMBIGUOUS","JSON desconocido");options={"format":"dvmap" if d.get("schema")=="dvmap" else "tiled"} if d.get("schema")=="dvmap" or ("orientation" in d and "layers" in d) else {}
        return {"probe":probe(args.source,options,args.member).to_json(),"verified":False}
    if cmd=="inspect":
        p=Project(args.source,lim);d=p.load();return d.summary()|{"layer_records":d.data["layers"],"surface_records":d.data["surfaces"],"levels":d.data["levels"]}
    p=Project(args.project,lim)
    if cmd in ("import","reimport"):
        token=p.token();check((cmd=="reimport")==bool(token),"PROJECT_EXISTS","Use import para nuevo, reimport para proyecto existente")
        old=p.load() if token else None;opts=read_opts(args.options,lim)
        if old is not None and args.options is None:opts=old.data["import_options"]
        d=import_map(args.source,opts,limits=lim,job=job,member=args.member)
        try:
            diff=reconcile(old,d,args.accept_changes) if old else None
            rev=p.save(d,token,job);return d.summary()|{"revision":rev,"project":str(p.root),"diff":diff}
        finally:d.close()
    if cmd=="recover":
        if args.revision is not None:p.recover_revision(args.revision,p.token())
        return {"snapshots":p.recover()}
    token=p.token();doc=p.load()
    if cmd=="export-bundle":
        from .exporters.package import export_bundle
        return export_bundle(doc,args.destination,args.select,args.production,args.accept_warnings,args.previous,job)
    if cmd=="validate":return {"ok":True,"diagnostics":doc.validate(),"summary":doc.summary()}
    if cmd=="query-height":return {"hits":SpatialIndex(doc,job).query_height(args.x,args.z,surface_id=args.surface,level_id=args.level)}
    if cmd=="preview":
        from .spatial.preview import PreviewRenderer,TileCache
        output=Path(args.output);check(output.suffix.lower()==".png" and not output.exists(),"OUTPUT_EXISTS","PNG nuevo requerido")
        cache=TileCache(lim.cache_bytes,p.root/"cache")
        im,meta=PreviewRenderer(doc,cache,job).render(args.width,args.height,bounds=args.bounds,height_range=args.height_range,surface_ids=args.surface,level_ids=args.level,
            show_collision=args.collision,show_navigation=args.navigation,contrast=args.contrast,zoom_level=args.zoom_level)
        from io import BytesIO
        b=BytesIO();im.save(b,"PNG");job.check();atomic_write(output,b.getvalue());return meta|{"output":str(output),"width":im.width,"height":im.height}
    if cmd=="export-neutral-map":return export_neutral_map(doc,args.destination,job)
    if cmd=="portable":p.portable(args.output,job);return {"output":args.output}
    if cmd=="restore":return {"revision":p.restore(args.revision,token,job)}
    if cmd=="mask-color":
        from .spatial.masks import color_mask
        l=color_mask(doc,args.layer,args.rgb,args.tolerance,job,args.seed);return {"revision":p.save(doc,token,job),"layer":l}
    if cmd=="manual-polygon":
        from .spatial.masks import manual_polygon
        l=manual_polygon(doc,read_opts(args.points,lim),args.kind,job,args.height);return {"revision":p.save(doc,token,job),"layer":l}
    raise NDError("COMMAND","Comando no soportado")
def main(argv=None):
    actual=list(sys.argv[1:] if argv is None else argv)
    if actual and actual[0]=="editor":
        from .ui import main as editor
        return editor(actual[1:])
    try:
        result=run(parser().parse_args(argv));print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False));return 0
    except NDError as exc:print(json.dumps({"ok":False,**exc.as_dict()},ensure_ascii=False),file=sys.stderr);return 2
    except KeyboardInterrupt: print('{"ok":false,"code":"CANCELLED"}',file=sys.stderr);return 130
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError) as exc:
        print(json.dumps({"ok":False,"code":"INVALID_INPUT","message":str(exc)},ensure_ascii=False),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
