"""Optional local Blender conversion, no shell/autoexec or installation."""
from pathlib import Path
import os,subprocess,shutil,time
from ..core.errors import check,NDError
from .mesh import gltf
def convert(sources,doc,options,job):
    check(options.get("trusted_conversion") is True,"CONVERSION_CONSENT","Convierta solo fuentes de confianza mediante --options con trusted_conversion:true; Blender opcional")
    exe=options.get("blender") or shutil.which("blender");check(exe and Path(exe).is_file(),"CONVERTER_MISSING","Blender local no disponible")
    exe=str(Path(exe).resolve());src=sources.get(sources.main)
    check(src.suffix.lower() in (".blend",".fbx",".dae",".stl",".ply"),"CONVERTER_FORMAT","Formato no soportado por este adaptador; exporte GLB/OBJ (3DS requiere importador externo)")
    dst=Path(sources.tmp.name)/"neutral.glb";log=Path(sources.tmp.name)/"convert.log"
    env={k:v for k,v in os.environ.items() if k in ("PATH","SystemRoot","WINDIR","HOME","USERPROFILE","TEMP","TMP","TMPDIR","LANG","LD_LIBRARY_PATH")}
    timeout=float(options.get("timeout",120));check(1<=timeout<=600,"CONVERTER_TIMEOUT","Timeout inválido")
    try:ver=subprocess.run([exe,"--version"],capture_output=True,text=True,timeout=10,env=env,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).stdout.splitlines()[0]
    except (OSError,subprocess.SubprocessError,IndexError) as exc:raise NDError("CONVERTER_VERSION","No se pudo verificar Blender") from exc
    with open(log,"wb") as f:
        p=subprocess.Popen([exe,"--background","--factory-startup","--disable-autoexec","--python-exit-code","9","--python",str(Path(__file__).with_name("convert_worker.py")),"--",str(src),str(dst)],
                cwd=sources.tmp.name,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,shell=False,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        started=time.monotonic()
        try:
            while p.poll() is None:
                job.check();check(time.monotonic()-started<timeout,"CONVERTER_TIMEOUT","Conversión excedió plazo")
                check(log.stat().st_size<=4*1024**2,"CONVERTER_LOG_LIMIT","Log demasiado grande")
                if dst.exists():check(dst.stat().st_size<=doc.limits.expanded_bytes,"CONVERTER_LIMIT","Salida excesiva")
                time.sleep(.1)
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=2)
                except subprocess.TimeoutExpired:p.kill();p.wait()
    check(p.returncode==0 and dst.is_file(),"CONVERTER_FAILED","Blender no convirtió la fuente",stderr=log.read_bytes()[-2000:].decode(errors="replace"))
    # Snapshot derived GLB in same private staging; original fingerprint still includes original only.
    old=sources.main;new="__converted__.glb";target=sources.stage/new;shutil.copyfile(dst,target)
    from ..core.safeio import digest_file
    sources.records[new]={"name":new,"sha256":digest_file(target),"bytes":target.stat().st_size,"derived":True}
    sources.main=new
    try:gltf(sources,doc,{k:v for k,v in options.items() if k not in ("trusted_conversion","blender","timeout")},job)
    finally:sources.main=old
    doc.data["converter"]={"version":ver,"source_format":src.suffix,"mode":"explicit local conversion; no OS sandbox"}
    doc.warn("CONVERSION_LIMIT","GLB derivado: malla visual, sin scripts, materiales ni animaciones; no sandbox OS. Dependencias externas de formatos complejos no garantizadas.")
