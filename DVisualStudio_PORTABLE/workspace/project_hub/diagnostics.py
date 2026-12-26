"""Bounded scoped diagnostic probes; no implicit runtime initialization or downloads."""
from __future__ import annotations
import hashlib,os,shutil,subprocess,sys,tempfile,time,struct
from pathlib import Path
from .storage import *
_CACHE={}
TTL=120
def _stamp(p):
    try:s=Path(p).stat();return [str(p),s.st_size,s.st_mtime_ns]
    except OSError:return [str(p),None,None]
def result(probe,status,code,summary,action,env,detail="",scope="studio"):
    return dict(schema="dv.diagnostic/v1",probe_id=probe,scope=scope,severity="info" if status=="READY" else "warning" if status in ("WARNING","UNKNOWN","NOT_RUN") else "error",status=status,issue_code=code,summary=summary,next_action=action,technical_detail=detail,timestamp=utc(),evidence=env,environment_fingerprint=hashlib.sha256(encode(env)).hexdigest())
def _run(args,cwd,env,cancel,timeout=45):
    start=time.monotonic()
    with tempfile.TemporaryFile() as out:
        p=subprocess.Popen(args,cwd=cwd,env=env,stdout=out,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            while p.poll() is None:
                require(not cancel or not cancel(),"CANCELLED","Diagnóstico cancelado")
                require(time.monotonic()-start<timeout,"TIMEOUT","La comprobación excedió el tiempo límite")
                time.sleep(.1)
            out.seek(0);return p.returncode,out.read(8192).decode("utf8","replace")
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(2)
                except subprocess.TimeoutExpired:p.kill();p.wait()
def inspect(scope,manager,deep=False,cancel=None,progress=lambda *_:None):
    root=manager.ROOT
    if scope=="suite":
        from bundled_runtime import active,entries
        data=read(root/"SUITE_MANIFEST.json");require(isinstance(data,dict),"INVALID_SCHEMA","Manifest de instalación inválido")
        for key,val in data.items():relative(key);require(type(val) is str and HASH.fullmatch(val),"INVALID_SCHEMA","Hash manifest inválido")
        if not deep:return [result("suite","READY","MANIFEST_READABLE","Inventario de instalación legible.","Verificar integridad para comprobar bytes.",{"entries":len(data)},scope="install")]
        linux_bundle=active() and sys.platform.startswith("linux")
        if active() and not linux_bundle:data.update(entries())
        missing=[];altered=[]
        for i,(name,h) in enumerate(data.items(),1):
            require(not cancel or not cancel(),"CANCELLED","Diagnóstico cancelado")
            p=local(root.joinpath(*relative(name).parts))
            if not p.is_file():missing.append(name)
            elif fingerprint(p,cancel)["sha256"]!=h:altered.append(name)
            progress(i,len(data))
        if linux_bundle:
            from bundled_runtime import verify
            altered.extend(verify(cancel))
        return [result("suite.integrity","BLOCKED" if missing or altered else "READY","FILES_CHANGED" if missing or altered else "VERIFIED","Archivos ausentes o alterados." if missing or altered else "Integridad verificada.","Extrae de nuevo el ZIP íntegro." if missing or altered else "Ninguna acción.",{"entries":len(data),"missing":len(missing),"altered":len(altered)},", ".join(missing+altered)[:1500],scope="install")]
    if scope=="python":
        info={"version":sys.version.split()[0],"bits":struct.calcsize("P")*8,"engine":"Qt" if manager.QT_ACTIVE else "Clásico"}
        ok=sys.version_info[:2]==(3,11) and info["bits"]==64
        return [result("python","READY" if ok else "BLOCKED","PYTHON_OK" if ok else "PYTHON_VERSION","Entorno de ejecución "+info["version"]+" x"+str(info["bits"])+". "+info["engine"],"Ninguna acción." if ok else "Usa Python 3.11 x64 con Tk; conserva otras versiones.",info,scope="install")]
    require(scope in manager.SPECS,"INVALID_REQUEST","Selecciona un ámbito")
    folder,_,probe,_=manager.SPECS[scope]
    candidates=manager.candidates(scope)
    env={"candidates":[_stamp(p) for p in candidates],"lock":_stamp(manager.lock_for(scope)),"manifest":_stamp(root/"SUITE_MANIFEST.json")}
    cachekey=hashlib.sha256(encode(env)).hexdigest()
    if not deep and (scope,cachekey) in _CACHE:
        ts,rows=_CACHE[(scope,cachekey)]
        if time.monotonic()-ts<TTL:return rows
    ver="sys.version_info >= (3,11)" if scope=="npc" else "sys.version_info[:2]==(3,11)"
    args="import sys,struct,tkinter;assert "+ver+" and struct.calcsize('P')==8;"+probe
    found=None;issues=[]
    for i,p in enumerate(candidates,1):
        require(not cancel or not cancel(),"CANCELLED","Diagnóstico cancelado")
        if Path(p).is_file():
            try:
                code,detail=_run([str(p),"-c",args],root/folder,manager.env_for(folder),cancel)
                if code==0:found=p;break
                issues.append("Intérprete presente; prueba falló (código "+str(code)+")")
            except HubError as e:
                if e.code=="CANCELLED":raise
                issues.append(e.code)
            except OSError:issues.append("IO_ERROR")
        progress(i,len(candidates))
    rows=[result(scope+".environment","READY" if found else "BLOCKED","ENV_READY" if found else "ENV_MISSING_OR_INCOMPATIBLE","Entorno compatible." if found else "No se encontró un entorno compatible.","Abrir estudio." if found else "Revisar Python y preparar dependencias del estudio si corresponde.",env,"; ".join(issues))]
    if scope=="voice":
        from voice_core.backend.models import python_path,available
        runtime=python_path().is_file();models=[m for m in ("spanish","english","spanish_24l") if available(m)]
        rows.append(result("voice.models","READY" if runtime and models else "WARNING","VOICE_CACHE_PRESENT" if runtime and models else "VOICE_CACHE_MISSING","Runtime y modelos presentes: "+(", ".join(models) or "ninguno"),"Abrir Voice → Preparar motor si falta; no se ha cargado PyTorch.",{"runtime_present":runtime,"models":models}))
    elif scope in ("character","motion","animation","facial","optimization"):
        detected=shutil.which("blender")
        rows.append(result(scope+".blender","WARNING" if not detected else "UNKNOWN","BLENDER_PATH","Blender en PATH." if detected else "Blender no encontrado en PATH.","Configura el ejecutable en el módulo; no se ha lanzado ni validado su versión.",{"path_present":bool(detected)}))
        if scope in ("motion","facial"):rows.append(result(scope+".ffmpeg","READY" if shutil.which("ffmpeg") else "WARNING","FFMPEG_PATH","FFmpeg "+("detectado" if shutil.which("ffmpeg") else "no detectado"),"Verifica ruta de FFmpeg para importar audio/vídeo.",{"ffprobe":bool(shutil.which("ffprobe"))}))
    if len(_CACHE)>=32:_CACHE.clear()
    _CACHE[(scope,cachekey)]=(time.monotonic(),rows)
    return rows
def repair_intent(scope,manager,consent=False,online=False):
    require(scope in ("character","motion","animation","facial","optimization"),"UNSUPPORTED","Este estudio no admite reparación de paquetes mediante Desktop.")
    require(consent,"CANCELLED","Se requiere confirmación de reparación")
    offline=(manager.ROOT/"wheelhouse").is_dir()
    require(offline or online,"OFFLINE_UNAVAILABLE","No hay wheelhouse; autoriza descarga por separado.")
    _CACHE.clear()
    return {"studio":scope,"offline":offline,"online_consent":bool(online),"lock":str(manager.lock_for(scope))}
