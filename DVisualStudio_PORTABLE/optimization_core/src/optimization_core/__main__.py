"""CLI en español. JSON a stdout; progreso/errores a stderr."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
from .core import Project
from .profiles import PROFILES
from .util import read,write
from .errors import OptimizationError

def progress(phase,value):
    print(f"[{value*100:5.1f}%] {phase}",file=sys.stderr,flush=True)
def main(argv=None):
    ap=argparse.ArgumentParser(prog="optimization_core",description="D’Visual Optimization O1 — diagnóstico, plan, optimización y exportación local.")
    ap.add_argument("--project",default="optimization_project",help="Carpeta del proyecto")
    ap.add_argument("--blender",default="",help="Ejecutable Blender existente (4.2+)")
    sp=ap.add_subparsers(dest="command",required=True)
    sp.add_parser("init",help="Crear proyecto vacío")
    sp.add_parser("profiles",help="Mostrar perfiles orientativos")
    a=sp.add_parser("inspect",help="Copiar fuente e inspeccionar");a.add_argument("source");a.add_argument("--out",required=True);a.add_argument("--force",action="store_true")
    a=sp.add_parser("plan",help="Plan sin ejecutar Blender");a.add_argument("report");a.add_argument("--profile",choices=PROFILES,default="mobile_balanced");a.add_argument("--overrides",help="JSON de opciones");a.add_argument("--out",required=True)
    a=sp.add_parser("optimize",help="Procesar plan, validar y guardar resultado");a.add_argument("report");a.add_argument("plan");a.add_argument("--out",help="JSON del resultado (opcional)");a.add_argument("--force",action="store_true")
    a=sp.add_parser("validate",help="Verificar resultado publicado y hashes");a.add_argument("result_id");a.add_argument("--thresholds",help="JSON tolerancias adicionales")
    a=sp.add_parser("export",help="Exportar resultado a carpeta nueva");a.add_argument("result_id");a.add_argument("destination");a.add_argument("--format",choices=["glb","fbx","obj","blend"])
    a=sp.add_parser("status",help="Estado del proyecto")
    ns=ap.parse_args(argv)
    try:
        if ns.command=="profiles":data=PROFILES
        elif ns.command=="init":data=Project.create(ns.project).snapshot()
        else:
            p=Project(ns.project)
            if ns.command=="inspect":data=p.inspect(ns.source,{"blender":ns.blender,"force":ns.force},progress);write(ns.out,data)
            elif ns.command=="plan":data=p.plan(read(ns.report),ns.profile,read(ns.overrides) if ns.overrides else None);write(ns.out,data)
            elif ns.command=="optimize":
                data=p.optimize(read(ns.report),read(ns.plan),options={"blender":ns.blender,"force":ns.force},progress=progress)
                if ns.out:write(ns.out,data)
                data=dict(id=data["id"],state=data["state"],validation=data["validation"],levels=[dict(lod=l["lod"],triangles=l["after"]["triangles"],budget=l["budget"],reduction_pct=l["reduction_pct"]) for l in data["levels"]])
            elif ns.command=="validate":data=p.validate(p.get_result(ns.result_id),thresholds=read(ns.thresholds) if ns.thresholds else None)
            elif ns.command=="export":data=p.export(p.get_result(ns.result_id),ns.format,destination=ns.destination,progress=progress)
            else:data=p.snapshot()
        print(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False))
        if ns.command=="validate" and not data["valid"]:return 5
        return 0
    except KeyboardInterrupt:
        print(json.dumps(OptimizationError("CANCELLED","Cancelado; no se publica una salida incompleta").as_dict(),ensure_ascii=False),file=sys.stderr);return 4
    except Exception as e:
        err=e if isinstance(e,OptimizationError) else OptimizationError("IO_OR_INPUT_ERROR",str(e))
        print(json.dumps(err.as_dict(),ensure_ascii=False),file=sys.stderr);return 4 if err.code=="CANCELLED" else 1
if __name__=="__main__":raise SystemExit(main())
