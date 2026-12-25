# SPDX-License-Identifier: GPL-3.0-or-later
"""Único punto de entrada de Blender. Sin imports de otros workers en el host."""
import sys,json,traceback
sys.dont_write_bytecode=True  # do not write caches into sibling modules
from pathlib import Path
request=Path(sys.argv[sys.argv.index("--")+1])
req=json.loads(request.read_text(encoding="utf-8"))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
# Only this isolated Blender instance sees Character's generic worker imports.
sys.path.insert(0,str(Path(req["suite"])/"character_core"/"src"/"character_core"/"workers"))
reply=Path(req["reply"])
try:
    import importlib.util
    # Avoid collision with generic Character package name "workers"; explicit namespace.
    import types
    module=types.ModuleType("_dvisual_opt_worker");module.__path__=[str(Path(__file__).resolve().parent)]
    sys.modules[module.__name__]=module
    from _dvisual_opt_worker import pipeline
    if req["op"]=="inspect":data=pipeline.inspect(req)
    elif req["op"]=="optimize":data=pipeline.process(req)
    elif req["op"]=="preview":
        from _dvisual_opt_worker import preview_worker
        data=preview_worker.preview(req)
    else:raise ValueError("Operación inválida")
    result=dict(ok=True,data=data)
except BaseException as e:
    traceback.print_exc()
    result=dict(ok=False,error=dict(code=getattr(e,"code","WORKER_ERROR"),message=str(e),context=getattr(e,"context",{}),
      suggestion="Consulta el log; conserva el original y ajusta las opciones o usa un formato compatible."))
try:reply.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False),encoding="utf-8")
except Exception:
    traceback.print_exc();raise
