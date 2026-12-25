"""ND2 command registration, project transactions and data-only import/export."""
from __future__ import annotations
import copy,json
from pathlib import Path
from ..core.errors import check,NDError
from ..core.safeio import canonical,load_json_bytes,read_json_file,atomic_write
from ..core.storage import Project
from .models import init,COLLECTIONS,validate_behavior
from .commands import CommandHistory
from .routes import RouteEditor,route_report,export_routes,import_routes,search_routes,find
from .population import generate
from .schedules import conflicts
from .simulation import Simulation
from ..navigation.planner import NavigationProvider
from ..navigation.types import PathRequest
def register(sub):
    b=sub.add_parser("behavior",help="Datos ND2 y transacciones");bt=b.add_subparsers(dest="behavior_cmd",required=True)
    a=bt.add_parser("apply");a.add_argument("project");a.add_argument("bundle");a.add_argument("--upsert",action="store_true")
    a=bt.add_parser("export");a.add_argument("project");a.add_argument("output")
    r=sub.add_parser("route");rt=r.add_subparsers(dest="route_cmd",required=True)
    a=rt.add_parser("validate");a.add_argument("project");a.add_argument("--route-id");a.add_argument("--profile",required=True);a.add_argument("--context")
    a=rt.add_parser("import");a.add_argument("project");a.add_argument("source");a.add_argument("--format",choices=("json","csv"));a.add_argument("--preserve-ids",action="store_true")
    a=rt.add_parser("export");a.add_argument("project");a.add_argument("output");a.add_argument("--format",choices=("json","csv"));a.add_argument("--route-id",action="append")
    a=rt.add_parser("edit");a.add_argument("project");a.add_argument("commands",help="Lista JSON de operaciones explícitas")
    a=rt.add_parser("list");a.add_argument("project");a.add_argument("--query",default="");a.add_argument("--tag",action="append",default=[]);a.add_argument("--level");a.add_argument("--state");a.add_argument("--sort",choices=("manual","name","usage","status","length"),default="manual")
    p=sub.add_parser("population");pt=p.add_subparsers(dest="population_cmd",required=True)
    a=pt.add_parser("generate");a.add_argument("project");a.add_argument("--group-id");a.add_argument("--seed",type=int);a.add_argument("--dry-run",action="store_true");a.add_argument("--output")
    a=sub.add_parser("navigate");a.add_argument("project");a.add_argument("--start",nargs=3,type=float,required=True);a.add_argument("--end",nargs=3,type=float,required=True);a.add_argument("--start-surface",required=True);a.add_argument("--end-surface",required=True);a.add_argument("--profile",required=True);a.add_argument("--snap",type=float,default=.5);a.add_argument("--portal");a.add_argument("--no-partial",action="store_true");a.add_argument("--context")
    a=sub.add_parser("simulate");a.add_argument("project");a.add_argument("--seed",type=int,default=0);a.add_argument("--duration",type=float,required=True);a.add_argument("--dt",type=float,default=.1)
    a.add_argument("--queries-per-tick",type=int,default=16);a.add_argument("--clock-rate",type=float,default=1.);a.add_argument("--start-time",type=int,default=0);a.add_argument("--context");a.add_argument("--events",help="Lista JSON de cambios en ticks")
    a.add_argument("--interest",type=float,nargs=3,metavar=("X","Z","RADIUS"));a.add_argument("--output")
def write_new(path,data,job):
    p=Path(path);check(not p.exists(),"OUTPUT_EXISTS","Destino nuevo requerido");job.check();atomic_write(p,data)
def bundle(doc):
    return {"schema":"dvbehavior","schema_version":1,"units":doc.data["units"],"condition_keys":copy.deepcopy(doc.data.get("condition_keys",{})),
            **{k:copy.deepcopy(doc.data.get(k,[])) for k in COLLECTIONS if k!="portals"},"portals":[copy.deepcopy(x) for x in doc.data["portals"] if not x.get("needs_surface_assignment") or x.get("from_surface")]}
def apply_bundle(doc,d,upsert=False):
    check(isinstance(d,dict) and d.get("schema")=="dvbehavior" and d.get("schema_version")==1 and d.get("units")==doc.data["units"],"BEHAVIOR_FORMAT","Bundle/unidades incompatibles")
    init(doc);unknown=set(d)-set(COLLECTIONS)-{"schema","schema_version","units","condition_keys"}
    check(not unknown,"BEHAVIOR_FORMAT","Campos de bundle desconocidos")
    h=CommandHistory(doc);old=doc.data["condition_keys"]
    try:
        keys=dict(old)
        for k,v in d.get("condition_keys",{}).items():
            check(k not in keys or keys[k]==v or upsert,"BEHAVIOR_CONFLICT","Clave de condición existente")
            keys[k]=v
        doc.data["condition_keys"]=keys
        def op(data):
            for k in COLLECTIONS:
                if k not in d:continue
                incoming=d[k];check(isinstance(incoming,list),"BEHAVIOR_FORMAT","Colección inválida")
                rows={r["id"]:r for r in data[k]}
                for row in incoming:
                    rid=row["id"];check(rid not in rows or upsert,"BEHAVIOR_CONFLICT","ID existente; use --upsert explícito",id=rid)
                    rows[rid]=copy.deepcopy(row)
                data[k]=list(rows.values())
        h.transact("bundle ND2",op)
        if old!=keys and h.report()["undo"]==0:doc.data["behavior_revision"]+=1
    except BaseException:doc.data["condition_keys"]=old;raise
    return {k:len(doc.data[k]) for k in COLLECTIONS}
def project_diagnostics(doc):
    diagnostics=validate_behavior(doc);d=doc.data
    return {"behavior_version":d.get("behavior_version"),"behavior_revision":d.get("behavior_revision",0),"counts":{k:len(d.get(k,[])) for k in COLLECTIONS},
            "diagnostics":diagnostics,"schedule_conflicts":[{"schedule_id":s["id"],"conflicts":conflicts(s)} for s in d["schedules"] if conflicts(s)],
            "units":d["units"],"unresolved_portals":[p["id"] for p in d["portals"] if not p.get("from_surface") or p.get("orphaned")]}
def run(args,lim,job):
    p=Project(args.project,lim);token=p.token();doc=p.load();cmd=args.cmd
    if cmd=="behavior":
        if args.behavior_cmd=="export":write_new(args.output,canonical(bundle(doc)),job);return {"output":args.output}
        counts=apply_bundle(doc,read_json_file(Path(args.bundle),lim),args.upsert);return {"revision":p.save(doc,token,job),"counts":counts}
    if cmd=="route":
        sub=args.route_cmd
        if sub=="list":return {"routes":search_routes(doc,args.query,args.tag,args.level,args.state,args.sort)}
        if sub=="import":
            source=Path(args.source);check(source.is_file() and source.stat().st_size<=min(lim.input_bytes,32*1024**2),"ROUTE_LIMIT","Archivo ruta excede presupuesto")
            fmt=args.format or ("csv" if source.suffix.lower()==".csv" else "json");ids=import_routes(doc,source.read_bytes(),fmt,args.preserve_ids);return {"revision":p.save(doc,token,job),"route_ids":ids}
        if sub=="export":
            fmt=args.format or ("csv" if args.output.lower().endswith(".csv") else "json");write_new(args.output,export_routes(doc,fmt,args.route_id),job);return {"output":args.output,"format":fmt,"note":"JSON preserva ramas y metadatos; CSV lista básica"}
        if sub=="validate":
            nav=NavigationProvider(doc,job)
            if args.context:nav.update(read_json_file(Path(args.context),lim))
            rows=[find(doc.data,args.route_id)] if args.route_id else doc.data["routes"];result=[route_report(doc,r,args.profile,nav,job) for r in rows]
            return {"routes":result,"valid":all(r["valid"] for r in result) and bool(result),"navigation":nav.diagnostics()}
        if sub=="edit":
            commands=read_json_file(Path(args.commands),lim);check(isinstance(commands,list) and len(commands)<=256,"COMMAND","Lista de operaciones inválida")
            edit=RouteEditor(doc);results=[];nav=None
            methods={"metadata":edit.metadata,"insert":edit.insert,"remove_nodes":edit.remove_nodes,"reorder":edit.reorder,"reverse":edit.reverse,"duplicate":edit.duplicate,
                     "patch_nodes":edit.patch_nodes,"transform":edit.transform,"split":edit.split,"merge":edit.merge,"delete":edit.delete,"resample":edit.resample,"add":edit.add}
            for c in commands:
                job.check();op=c["op"];kw=dict(c.get("args",{}))
                if op in ("undo","redo"):result=getattr(edit.history,op)()
                elif op in ("snap","simplify","smooth","freehand"):
                    if nav is None:nav=NavigationProvider(doc,job)
                    result=getattr(edit,op)(provider=nav,**kw)
                else:
                    check(op in methods,"COMMAND","Operación de ruta desconocida",op=op);result=methods[op](**kw)
                results.append(result)
            return {"revision":p.save(doc,token,job),"results":results,"history":edit.history.report()}
    if cmd=="navigate":
        nav=NavigationProvider(doc,job)
        if args.context:nav.update(read_json_file(Path(args.context),lim))
        r=PathRequest(tuple(args.start),tuple(args.end),args.start_surface,args.end_surface,args.profile,nav.state.revision,args.snap,not args.no_partial,args.portal)
        return nav.query(r,job).to_json()
    if cmd=="population":
        nav=NavigationProvider(doc,job);result=generate(doc,nav,args.group_id,args.seed,job,not args.dry_run)
        if not args.dry_run:result["revision"]=p.save(doc,token,job)
        if args.output:write_new(args.output,canonical(result),job)
        return result
    if cmd=="simulate":
        check(1<=args.queries_per_tick<=128,"SIM_LIMIT","Presupuesto por tick de 1–128")
        sim=Simulation(doc,args.seed,args.dt,queries_per_tick=args.queries_per_tick,interest_center=args.interest[:2] if args.interest else None,interest_radius=args.interest[2] if args.interest else None,job=job)
        sim.set_clock_rate(args.clock_rate)
        if args.context:sim.set_context(read_json_file(Path(args.context),lim))
        if args.start_time:sim.skip_time(args.start_time)
        if args.events:
            events=read_json_file(Path(args.events),lim);check(isinstance(events,list) and len(events)<=4096,"EVENT_LIMIT","Demasiados eventos")
            data={}
            for e in events:data.setdefault(int(e["tick"]),[]).append(e)
            from .models import num
            ticks=round(num(args.duration,0,86400)/sim.dt);check(ticks<=1_000_000,"SIM_LIMIT","Ticks excesivos")
            for i in range(ticks):
                if i%16==0:job.step("simulate",i,ticks)
                for e in data.get(i,[]):
                    if "context" in e:sim.set_context(e["context"])
                    if "portal" in e:sim.set_portal(e["portal"],e["enabled"])
                    if "zone" in e:sim.set_zone(e["zone"],e["enabled"])
                    if "event_id" in e:sim.emit(e["event_id"],e["instance_id"],e.get("payload"))
                sim.step()
            result=sim.report()
        else:result=sim.run(args.duration)
        job.check()
        if args.output:write_new(args.output,canonical(result),job);return {"output":args.output,**{k:v for k,v in result.items() if k not in ("agents","timeline")}}
        return result
    raise NDError("COMMAND","Comando ND2 no soportado")
