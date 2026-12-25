"""Explicit installer for the Windows CPython 3.11 x64 CPU environment."""
import json,os,platform,shutil,subprocess,sys,tempfile,urllib.request,venv
from pathlib import Path
from .models import ROOT,home,runtime,python_path,model_dir,model,valid,cache,bundled
from .protocol import VoiceError

WHEELS=json.loads((ROOT/'wheels-win311.json').read_text(encoding='utf8'))
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)

def wheels_dir():return home()/'voice'/'wheels'
def estimate(mid):
    a=[] if bundled() else WHEELS; b=model(mid)['files']; return {'wheel_bytes':sum(x['size'] for x in a),'model_bytes':sum(x['size'] for x in b),'remaining_wheels':sum(x['size'] for x in a if not valid(wheels_dir()/x['path'],x,False)),'remaining_model':sum(x['size'] for x in b if not valid(model_dir(mid)/x['path'],x,False))}

def python311():
    if bundled():return python_path()
    command=['py','-3.11-64'] if os.name=='nt' else [sys.executable]
    try:
        p=subprocess.run(command+['-c','import sys,struct; assert sys.version_info[:2]==(3,11) and struct.calcsize("P")==8; print(sys.executable)'],capture_output=True,text=True,timeout=15,creationflags=FLAGS)
        if p.returncode==0:return Path(p.stdout.strip())
    except (OSError,subprocess.TimeoutExpired):pass
    raise VoiceError('DEPENDENCY_MISSING','Instala CPython 3.11 x64 desde python.org (incluye Python Launcher)')

def diagnose(mid,probe=True):
    d=estimate(mid); d.update(cache=str(cache()),runtime=str(runtime()),platform=platform.platform(),cpu=os.cpu_count(),free_bytes=shutil.disk_usage(home() if home().exists() else Path.home()).free,model_ready=all(valid(model_dir(mid)/a['path'],a,False) for a in model(mid)['files']),runtime_present=python_path().is_file())
    try:d['python311']=str(python311())
    except VoiceError as e:d['python311']=str(e)
    if d['runtime_present'] and probe:
        try:
            p=subprocess.run([str(python_path()),'-I','-c','import sys,struct,torch,importlib.metadata as m; assert sys.version_info[:2]==(3,11) and struct.calcsize("P")==8 and torch.version.cuda is None and torch.__version__=="2.9.1+cpu" and m.version("pocket-tts")=="4.0.1"; print("Pocket TTS 4.0.1 / "+torch.__version__)'],capture_output=True,text=True,timeout=30,creationflags=FLAGS)
            d['runtime_check']=p.stdout.strip() if p.returncode==0 else 'Error de importación o versión; reparar'
        except (OSError,subprocess.TimeoutExpired):d['runtime_check']='No se pudo verificar; reparar'
    def disk_bytes(folder):
        total=0
        for p in folder.rglob('*') if folder.is_dir() else ():
            if p.is_file() and not p.is_symlink():
                try:total+=p.stat().st_size
                except OSError:pass
        return total
    d['runtime_actual_bytes']=disk_bytes(runtime())
    d['cached_model_bytes']=disk_bytes(model_dir(mid))
    return d

def transfer(a,folder,local,stop,progress):
    target=folder/a['path'];target.parent.mkdir(parents=True,exist_ok=True)
    if valid(target,a):return
    part=target.with_name(target.name+'.part');part.unlink(missing_ok=True)
    try:
        if stop.is_set():raise VoiceError('CANCELLED','Cancelado')
        if local:
            src=Path(local)/a['path']
            if not src.is_file():src=Path(local)/Path(a['path']).name
            if not src.is_file():raise VoiceError('MODEL_MISSING','Archivo local ausente: '+a['path'])
            stream=src.open('rb')
        else:
            req=urllib.request.Request(a['url'],headers={'User-Agent':'DVisualVoice/1.0'})
            stream=urllib.request.urlopen(req,timeout=25)
            if not stream.geturl().startswith('https://'):stream.close();raise VoiceError('IO_ERROR','Redirección insegura')
        count=0
        with stream,part.open('wb') as out:
            while True:
                if stop.is_set():raise VoiceError('CANCELLED','Cancelado')
                b=stream.read(256*1024)
                if not b:break
                count+=len(b)
                if count>a['size']:raise VoiceError('MODEL_INVALID','Tamaño inesperado: '+a['path'])
                out.write(b);progress(a['path'],count,a['size'])
        if not valid(part,a):raise VoiceError('MODEL_INVALID','Hash incorrecto: '+a['path'])
        os.replace(part,target)
    finally:part.unlink(missing_ok=True)

def prepare(mid,*,local_wheels=None,local_models=None,stop,progress,install=True,probe=True):
    home().mkdir(parents=True,exist_ok=True)
    if bundled():
        if not python_path().is_file():
            raise VoiceError('DEPENDENCY_MISSING','Motor incluido dañado. Abre Diagnóstico y reparación.')
        # The shared runtime is immutable; model preparation only transfers model data.
        install=False
    if install:
        if os.name!='nt':raise VoiceError('DEPENDENCY_MISSING','El lock de distribución es Windows x64; prueba Linux separada')
        py=python311()
    d=estimate(mid);need=d['model_bytes']+(d['wheel_bytes']*8 if install else 0)
    if shutil.disk_usage(home()).free<need:raise VoiceError('IO_ERROR','Espacio insuficiente (estimación conservadora)')
    if install:
        for a in WHEELS:transfer(a,wheels_dir(),local_wheels,stop,progress)
        if stop.is_set():raise VoiceError('CANCELLED','Cancelado')
        target=runtime()
        if not python_path().is_file():
            progress('Creando entorno aislado',0,0)
            subprocess.run([str(py),'-m','venv',str(target)],check=True,timeout=180,creationflags=FLAGS)
        progress('Instalando ruedas verificadas',0,0)
        log=home()/'voice'/'prepare.log';log.parent.mkdir(parents=True,exist_ok=True)
        env={k:v for k,v in os.environ.items() if not k.startswith(('PIP_','PYTHON'))}
        env.update(PIP_NO_INDEX='1',PIP_DISABLE_PIP_VERSION_CHECK='1',PYTHONNOUSERSITE='1')
        with log.open('w',encoding='utf8') as f:
            p=subprocess.Popen([str(python_path()),'-m','pip','install','--no-index','--find-links',str(wheels_dir()),'--require-hashes','--only-binary=:all:','--force-reinstall','-r',str(ROOT/'requirements-cpu.lock')],stdout=f,stderr=subprocess.STDOUT,env=env,creationflags=FLAGS)
            try:
                import time
                end=time.monotonic()+600
                while p.poll() is None:
                    if stop.wait(.2) or time.monotonic()>end:
                        p.terminate();p.wait(timeout=10);raise VoiceError('CANCELLED' if stop.is_set() else 'IO_ERROR','Instalación interrumpida; reparar entorno')
                if p.returncode:raise VoiceError('DEPENDENCY_MISSING','Pip falló; consulta '+str(log))
            finally:
                if p.poll() is None:p.kill();p.wait()
        if probe and not diagnose(mid).get('runtime_check','').startswith('Pocket TTS'):raise VoiceError('DEPENDENCY_MISSING','La prueba de importación falló')
    for a in model(mid)['files']:transfer(a,model_dir(mid),local_models,stop,progress)
    return diagnose(mid,probe=probe)
