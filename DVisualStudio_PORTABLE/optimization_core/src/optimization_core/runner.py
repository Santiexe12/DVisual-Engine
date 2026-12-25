"""Blender headless. Descubrimiento adaptado del núcleo Motion, sin cambiarlo."""
from __future__ import annotations
import importlib.util,importlib,os,sys,subprocess,shutil,tempfile,time,signal
from pathlib import Path
from .errors import OptimizationError,require
from .util import read,write,checkpoint,lock
MODULE=Path(__file__).resolve().parents[2]
SUITE=MODULE.parent
WORKER=Path(__file__).resolve().parent/"workers"/"worker.py"

def adapter():
    path=SUITE/"multicam_mocap_core"/"src"/"mocap_core"
    name="_dvisual_opt_motion"
    old=sys.dont_write_bytecode;sys.dont_write_bytecode=True
    try:
        if name not in sys.modules:
            require((path/"__init__.py").is_file(),"BASE_MISSING","Aplica el overlay a Alpha 0.4, falta Motion")
            spec=importlib.util.spec_from_file_location(name,path/"__init__.py",submodule_search_locations=[str(path)])
            mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod)
        return importlib.import_module(name+".export.blender_runner")
    finally:sys.dont_write_bytecode=old

def blender(configured=""):
    try:return adapter().require(configured)
    except OptimizationError:raise
    except Exception as e:raise OptimizationError(getattr(e,"code","BLENDER_MISSING"),getattr(e,"message",str(e)),
          suggestion="Indica --blender con el ejecutable existente (Blender 4.2+). No se instalará nada.") from e

def safe_temp():
    # Prefer safe staging: output paths never contain user braces.
    candidates=[os.environ.get("DVISUAL_OPT_TMP"),tempfile.gettempdir(),os.environ.get("PUBLIC"),"/tmp" if os.name!="nt" else os.environ.get("SystemDrive","C:")+"\\Users\\Public"]
    for c in candidates:
        if c and not any(x in c for x in "{}"):
            try:return tempfile.TemporaryDirectory(prefix="dvisual_opt_",dir=c)
            except OSError:pass
    raise OptimizationError("TEMP_UNAVAILABLE","No hay carpeta temporal escribible sin llaves",suggestion="Configura DVISUAL_OPT_TMP con una carpeta local válida.")
def stop(p):
    if p.poll() is not None:return
    if os.name=="nt":
        subprocess.run(["taskkill","/PID",str(p.pid),"/T","/F"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    else:
        try:os.killpg(p.pid,signal.SIGTERM)
        except ProcessLookupError:return
    try:p.wait(5)
    except subprocess.TimeoutExpired:
        if os.name!="nt":
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
        else:p.kill()
        p.wait()
def execute(exe,request,folder,log,progress=lambda phase,value:None,cancelled=lambda:False,timeout=1800):
    with lock(Path.home()/"DVisual"/"optimization-worker.lock"):
        return _execute(exe,request,folder,log,progress,cancelled,timeout)

def _execute(exe,request,folder,log,progress=lambda phase,value:None,cancelled=lambda:False,timeout=1800):
    checkpoint(cancelled);folder=Path(folder);req=folder/"request.json";out=folder/"reply.json"
    req.unlink(missing_ok=True);out.unlink(missing_ok=True)
    write(req,{**request,"reply":str(out),"suite":str(SUITE)})
    cmd=[exe,"--background","--threads","2","--factory-startup","--disable-autoexec","--python-exit-code","9","--python",str(WORKER),"--",str(req)]
    env={k:v for k,v in os.environ.items() if not k.startswith(("PYTHON","BLENDER_USER"))}
    env.update(PYTHONUTF8="1",PYTHONIOENCODING="utf-8")
    log=Path(log);log.parent.mkdir(parents=True,exist_ok=True)
    flags={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {"start_new_session":True}
    with open(log,"ab") as stream:
        stream.write(b"\n=== Optimization Blender ===\n");stream.flush()
        offset=stream.tell()
        try:p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,env=env,**flags)
        except OSError as e:raise OptimizationError("BLENDER_START",str(e)) from e
        deadline=time.monotonic()+timeout
        try:
            with open(log,"rb") as reader:
                reader.seek(offset)
                def report():
                    while True:
                        pos=reader.tell();line=reader.readline()
                        if not line or not line.endswith(b"\n"):reader.seek(pos);break
                        if line.startswith(b"@@OPT@@"):
                            try:
                                import json
                                msg=json.loads(line[7:]);progress(msg["phase"],msg["value"])
                            except (ValueError,KeyError):pass
                while p.poll() is None:
                    checkpoint(cancelled)
                    if time.monotonic()>deadline:raise OptimizationError("TIMEOUT","Blender excedió el límite de trabajo")
                    time.sleep(.05);report()
                report();checkpoint(cancelled)
        finally:stop(p)
    if not out.is_file():raise OptimizationError("BLENDER_FAILED",f"Blender terminó sin respuesta ({p.returncode})",{"log":log.name})
    reply=read(out)
    if not reply.get("ok"):
        error=reply["error"];raise OptimizationError(error["code"],error["message"],{**error.get("context",{}),"log":log.name},error.get("suggestion","Consulta el log."))
    require(p.returncode==0,"BLENDER_FAILED","Blender terminó con error",code_exit=p.returncode)
    return reply["data"]
