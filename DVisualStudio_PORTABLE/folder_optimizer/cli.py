"""Spanish CLI. Plans are previews, only execute with exact digest + explicit yes."""
from __future__ import annotations
import argparse,json,sys,signal,threading,os
from pathlib import Path
from .models import *
from .service import FolderOptimizer
from .classifier import parse_rules
from .safety import absolute,overlaps
from .journal import DEFAULT
EXIT={"success":0,"partial":2,"blocked":3,"failure":4}
def parser():
    p=argparse.ArgumentParser(prog="folder_optimizer",description="D’Visual Folder Optimizer FO1 · local, reversible por defecto")
    p.add_argument("--state-dir",help="Diario fuera de la raíz examinada");p.add_argument("--json",action="store_true",help="Salida JSON, progreso a stderr");p.add_argument("--quiet",action="store_true")
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("scan",help="Escaneo de metadatos, sin hashes");a.add_argument("root");a.add_argument("--allow-mounts",action="store_true");a.add_argument("--exclude",action="append",default=[]);a.add_argument("--category-map",help="JSON extensión → categoría")
    a=sub.add_parser("extensions");a.add_argument("snapshot")
    def filters(a):
        a.add_argument("--extensions",help="Ej: .tmp,bak,.tar.gz, <dotfile>, <sin-extension>");a.add_argument("--category");a.add_argument("--min-bytes",type=int);a.add_argument("--max-bytes",type=int);a.add_argument("--since-ns",type=int);a.add_argument("--before-ns",type=int);a.add_argument("--folder");a.add_argument("--name")
    a=sub.add_parser("list");a.add_argument("snapshot");filters(a);a.add_argument("--offset",type=int,default=0);a.add_argument("--limit",type=int,default=200)
    for command in ("analyze","duplicates"):
        a=sub.add_parser(command);a.add_argument("snapshot");a.add_argument("--prefer-folder",action="append",default=[]);a.add_argument("--no-duplicates",action="store_true")
    a=sub.add_parser("plan",help="Vista previa únicamente, nunca muta fuente");a.add_argument("snapshot");a.add_argument("action",choices=["analyze","copy","move","organize_extension","organize_category","quarantine","delete","trash"]);filters(a)
    a.add_argument("--id",action="append",default=[]);a.add_argument("--all",action="store_true");a.add_argument("--destination");a.add_argument("--collision",choices=["skip","rename","keep_both"],default="skip");a.add_argument("--flat",action="store_true");a.add_argument("--rules");a.add_argument("--analysis-id");a.add_argument("--all-duplicates",action="store_true");a.add_argument("--clean-empty",action="store_true");a.add_argument("--dry-run",action="store_true",default=True)
    a=sub.add_parser("validate");a.add_argument("plan")
    a=sub.add_parser("execute");a.add_argument("plan");a.add_argument("--yes",action="store_true");a.add_argument("--digest");a.add_argument("--permanent-confirm");a.add_argument("--dry-run",action="store_true")
    for name in ("restore","purge"):
        a=sub.add_parser(name,help="Crea plan; usar execute con digest para aplicar");a.add_argument("run");a.add_argument("--item",action="append",required=True);a.add_argument("--collision",choices=["skip","rename","keep_both"],default="skip");a.add_argument("--dry-run",action="store_true",default=True)
    sub.add_parser("history");sub.add_parser("recover")
    a=sub.add_parser("reconcile");a.add_argument("run");a.add_argument("item");a.add_argument("choice",choices=["keep_both","finish_move"]);a.add_argument("--confirm",required=True)
    a=sub.add_parser("report");a.add_argument("run");a.add_argument("--output");a.add_argument("--format",choices=["json","csv"],default="json");a.add_argument("--items",action="store_true")
    a=sub.add_parser("validate-rules");a.add_argument("file")
    a=sub.add_parser("project-plan",help="Plan FO2 de traslado de recursos Godot, sin cambios");a.add_argument("snapshot");a.add_argument("--move",nargs=2,action="append",required=True,metavar=("ORIGEN","DESTINO"))
    a=sub.add_parser("project-execute");a.add_argument("plan");a.add_argument("--digest",required=True);a.add_argument("--yes",action="store_true");a.add_argument("--project-closed",action="store_true")
    a=sub.add_parser("project-rollback",help="Previsualiza reversión condicionada");a.add_argument("run")
    sub.add_parser("project-history");a=sub.add_parser("project-recover");a.add_argument("--project-closed",action="store_true")
    a=sub.add_parser("project-report");a.add_argument("run")
    return p

def get_filters(a):return {k:getattr(a,k) for k in ("extensions","category","min_bytes","max_bytes","since_ns","before_ns","folder","name") if getattr(a,k,None) is not None}
def load_json(path):
    p=Path(path);require(p.is_file() and not p.is_symlink() and p.stat().st_size<=2*1024*1024,"SCHEMA","JSON local no válido o demasiado grande")
    return json.loads(p.read_text(encoding="utf-8"))
def main(argv=None):
    a=parser().parse_args(argv);cancel=threading.Event()
    def interrupt(*_):cancel.set()
    previous=signal.signal(signal.SIGINT,interrupt) if threading.current_thread() is threading.main_thread() else None
    def emit(e):
        if not a.quiet:print(f"{e.phase} {e.processed}/{e.total or '?'} {e.bytes} B {e.message}",file=sys.stderr,flush=True)
    def output(x,code=0):
        d=as_data(x)
        print(json.dumps(d,ensure_ascii=False,indent=2,default=as_data));return code
    try:
        if a.command=="validate-rules":return output([as_data(x) for x in parse_rules(load_json(a.file))])
        if a.command=="scan":require(not overlaps(absolute(a.root),absolute(a.state_dir or DEFAULT())),"STATE","state_dir debe estar fuera de raíz")
        s=FolderOptimizer(a.state_dir,auto_recover=a.command!="recover")
        cmd=a.command
        if cmd=="scan":
            x=s.scan(a.root,dict(allow_mounts=a.allow_mounts,exclusions=a.exclude,category_overrides=load_json(a.category_map) if a.category_map else {}),cancel,emit)
            d=as_data(x);d.pop("records");return output(d,0 if x.complete else 2)
        if cmd=="extensions":return output(s.journal.snapshot(a.snapshot,False).total["extensions"])
        if cmd=="list":
            require(0<=a.offset and 1<=a.limit<=500,"PAGE","Límite 1–500");rows=s.select(a.snapshot,get_filters(a));return output(dict(total=len(rows),logical_bytes=sum(r.size_bytes for r in rows if r.kind=="file"),offset=a.offset,records=[as_data(r) for r in rows[a.offset:a.offset+a.limit]]))
        if cmd in ("analyze","duplicates"):
            x=s.analyze(a.snapshot,dict(duplicates=not a.no_duplicates,prefer_folders=a.prefer_folder),cancel,emit);return output(x,0 if x.complete else 2)
        if cmd=="plan":
            f=get_filters(a);require(a.id or a.all or f or a.all_duplicates,"SELECTION","Selecciona IDs, filtros, --all o --all-duplicates explícitos")
            if a.all_duplicates:
                require(a.analysis_id,"DUPLICATE","Falta --analysis-id")
                analysis=s.journal.analysis(a.analysis_id);ids=[v for group in analysis.duplicates for v in group["members"][1:]]
            elif a.id:ids=a.id
            else:ids=[r.record_id for r in s.select(a.snapshot,f) if r.kind=="file"]
            policy=dict(collision=a.collision,keep_structure=not a.flat,clean_empty=a.clean_empty)
            if a.destination:policy["destination"]=a.destination
            if a.analysis_id:policy.update(analysis_id=a.analysis_id,duplicate_only=a.all_duplicates)
            if a.rules:policy["rules"]=load_json(a.rules)
            p=s.build_plan(a.snapshot,ids,a.action,policy);v=s.validate_plan(p)
            return output(dict(plan=p.data(),validation=as_data(v),permanent_phrase=s.confirmation_phrase(p) if a.action=="delete" else None),0 if v.valid and not v.blocked else 2 if v.valid else 3)
        if cmd=="validate":
            v=s.validate_plan(a.plan);return output(v,0 if v.valid and not v.blocked else 2 if v.valid else 3)
        if cmd=="execute":
            if a.dry_run:return output(s.validate_plan(a.plan))
            t=s.confirm(a.plan,a.digest,affirmative=a.yes,permanent_confirmation=a.permanent_confirm)
            r=s.execute(a.plan,t,cancel,emit);return output(r,0 if r.state=="COMMITTED" else 2 if r.state=="PARTIAL" else 4)
        if cmd in ("restore","purge"):
            p=s.restore_plan(a.run,a.item,a.collision) if cmd=="restore" else s.purge_plan(a.run,a.item)
            v=s.validate_plan(p);return output(dict(plan=p.data(),validation=as_data(v),permanent_phrase=s.confirmation_phrase(p) if cmd=="purge" else None),0 if v.valid and not v.blocked else 2 if v.valid else 3)
        if cmd=="project-plan":
            require(len(dict(a.move))==len(a.move),"SELECTION","Origen duplicado")
            p=s.project.build(a.snapshot,dict(a.move),cancel=cancel,emit=emit);s.project.validate(p,cancel);return output(p)
        if cmd=="project-execute":
            r=s.project.execute(a.plan,a.digest,affirmative=a.yes,project_closed=a.project_closed,cancel=cancel,emit=emit);return output(r,0 if r["state"]=="COMMITTED" else 2 if r["state"] in ("ROLLED_BACK","RECOVERY_REQUIRED","COMMITTED_CLEANUP") else 4)
        if cmd=="project-rollback":return output(s.project.rollback_plan(a.run,cancel))
        if cmd=="project-history":return output(s.project.history())
        if cmd=="project-recover":
            r=s.project.recover(project_closed=a.project_closed);return output(r,2 if any(x["state"] in ("RECOVERY_REQUIRED","COMMITTED_CLEANUP") for x in r) else 0)
        if cmd=="project-report":return output(s.project.report(a.run))
        if cmd=="history":return output(s.history())
        if cmd=="recover":
            r=s.recover_pending();return output(r,2 if r.pending else 0)
        if cmd=="reconcile":
            r=s.reconcile(a.run,a.item,a.choice,a.confirm,cancel);return output(r,0 if r.state=="COMMITTED" else 2)
        if cmd=="report":
            r=s.operations(a.run) if a.items else s.run_report(a.run)
            if a.output:s.export_report(r,a.output,a.format)
            return output(r)
    except Cancelled as e:return output(dict(error=e.code,message=str(e)),2)
    except (FOError,ValueError,TypeError,KeyError,OSError) as e:return output(dict(error=getattr(e,"code",type(e).__name__),message=str(e)),3)
    except Exception as e:return output(dict(error=type(e).__name__,message=str(e)),4)
    finally:
        if previous is not None:signal.signal(signal.SIGINT,previous)
if __name__=="__main__":raise SystemExit(main())
