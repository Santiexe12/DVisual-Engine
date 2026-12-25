"""CLI JSON, stdout solo resultados; progreso opcional stderr; Ctrl+C cancela."""
import argparse
import json
import signal
import sys
from pathlib import Path

from ..errors import MocapError
from .project import AnimationProject
from .data import save_npz

METHODS=("snapshot","import_take","import_rigged_animation","inspect_target","propose_mapping","set_mapping","create_clip","edit_clip",
         "duplicate","transform","split","join","set_prop","replace_prop_mesh","add_marker","add_operation","add_contact",
         "reset_operation","undo","redo","library_list","evaluate","export")

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("command",choices=("create",*METHODS))
    parser.add_argument("--json",default="{}",help="Argumentos keyword JSON o @archivo.json (archivo explícitamente aprobado)")
    parser.add_argument("--progress",action="store_true")
    args=parser.parse_args(argv)
    cancelled=False
    def stop(*_):
        nonlocal cancelled
        cancelled=True
    signal.signal(signal.SIGINT,stop)
    try:
        raw=Path(args.json[1:]).read_text(encoding="utf-8") if args.json.startswith("@") else args.json
        kw=json.loads(raw)
        if not isinstance(kw,dict):raise ValueError("Se espera objeto JSON")
        if args.command=="create":
            result=AnimationProject.create(args.project,**kw).snapshot()
        else:
            project=AnimationProject(args.project)
            if args.command in ("inspect_target","evaluate","export","import_rigged_animation"):
                kw["cancelled"]=lambda:cancelled
                kw["progress"]=lambda stage,fraction: print(json.dumps({"stage":stage,"fraction":fraction}),file=sys.stderr,flush=True) if args.progress else None
            if args.command=="evaluate":
                output=kw.pop("output",None)
                pose,result=project.evaluate(**kw)
                if output:
                    p=Path(output).resolve()
                    if p.is_relative_to(project.root/"assets") or p.is_relative_to(project.root/"cache"):raise ValueError("Salida en assets/cache")
                    save_npz(p,pose);result["output"]=str(p)
            else:
                result=getattr(project,args.command)(**kw)
        print(json.dumps({"ok":True,"result":result},ensure_ascii=False,allow_nan=False))
        return 0
    except MocapError as e:
        print(json.dumps({"ok":False,"error":e.to_dict()},ensure_ascii=False));return 4 if e.code=="CANCELLED" else 1
    except (ValueError,TypeError,KeyError,OSError) as e:
        print(json.dumps({"ok":False,"error":{"code":"ANIMATION_INVALID","message":str(e),"stage":"animation","recoverable":True,"context":{}}},ensure_ascii=False));return 1

if __name__=="__main__":sys.exit(main())
