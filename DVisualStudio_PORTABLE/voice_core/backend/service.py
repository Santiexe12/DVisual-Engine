"""Persistent, bounded worker lifecycle. Only this service owns temporary output."""
import os,subprocess,threading,queue,time,tempfile
from pathlib import Path
from .protocol import VoiceError,uid,encode,decode,MAX_MESSAGE
from .models import python_path,cache,home

STARTUP_TIMEOUT = 20
COLD_RUNTIME_TIMEOUT = 60
LOAD_PHASE_TIMEOUT = 90
INFERENCE_IDLE_TIMEOUT = 60
CANCEL_GRACE = 3


def worker_environment(root,python,threads):
    # Remove inherited Python/Qt/DLL settings from other studios before spawning.
    blocked={'PYTHONHOME','PYTHONPATH','PYTHONSTARTUP','PYTHONUSERBASE','PYTHONINSPECT',
             'QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','TCL_LIBRARY','TK_LIBRARY',
             'HF_TOKEN','HUGGING_FACE_HUB_TOKEN','NVTOOLSEXT_PATH'}
    env={k:v for k,v in os.environ.items() if k.upper() not in blocked}
    env.update(PYTHONPATH=str(root),PYTHONNOUSERSITE='1',PYTHONUTF8='1',
               PYTHONUNBUFFERED='1',HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',
               OMP_NUM_THREADS=str(threads),MKL_NUM_THREADS=str(threads))
    if os.name=='nt':
        system=Path(os.environ.get('SystemRoot',r'C:\Windows'))
        prefix=python.parent.parent if python.parent.name.lower()=='scripts' else python.parent
        dirs=(python.parent,prefix,prefix/'DLLs',prefix/'Library'/'bin',system/'System32',system)
        env['PATH']=os.pathsep.join(str(p) for p in dict.fromkeys(dirs) if p.is_dir())
    return env


class VoiceService:
    def __init__(self,python=None,model_cache=None,threads=2):
        self.python=Path(python or python_path());self.cache=Path(model_cache or cache());self.threads=threads
        self.log=home()/'voice'/'worker-startup.log'
        self.temp=tempfile.TemporaryDirectory(prefix='dvvoice-job-');self.output=Path(self.temp.name)
        self.proc=None;self.events=None;self.commands=None;self.busy=threading.Lock()

    def start(self):
        if self.proc is not None and self.proc.poll() is None:return
        if self.proc is not None:self.kill()
        if not self.python.is_file():raise VoiceError('DEPENDENCY_MISSING','Motor no instalado; usa Preparar motor')
        root=Path(__file__).resolve().parents[2];env=worker_environment(root,self.python,self.threads)
        self.events=queue.Queue(maxsize=128);self.commands=queue.Queue(maxsize=4)
        self.log.parent.mkdir(parents=True,exist_ok=True)
        if self.log.is_file():
            try:self.log.replace(self.log.with_name('worker-startup.previous.log'))
            except OSError:pass
        with self.log.open('wb') as diagnostics:
            self.proc=subprocess.Popen([str(self.python),'-u','-m','voice_core.backend.worker',str(self.cache),str(self.output),str(self.threads)],cwd=root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=diagnostics,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        p=self.proc;q=self.events;commands=self.commands
        def reader():
            try:
                while True:
                    b=p.stdout.readline(MAX_MESSAGE+1)
                    if not b:break
                    q.put(decode(b),timeout=1)
            except Exception:pass
            finally:
                p.stdout.close()
                try:q.put(None,timeout=.5)
                except queue.Full:pass
        def writer():
            # A blocked pipe must never block the supervisor or its cancellation timer.
            try:
                while p.poll() is None:
                    try:body=commands.get(timeout=.15)
                    except queue.Empty:continue
                    if body is None:break
                    p.stdin.write(body);p.stdin.flush()
            except (OSError,ValueError):
                try:q.put_nowait(None)
                except queue.Full:pass
            finally:
                try:p.stdin.close()
                except OSError:pass
        threading.Thread(target=reader,daemon=True).start()
        threading.Thread(target=writer,daemon=True).start()

    def send(self,d):
        if self.proc is None or self.proc.poll() is not None:
            raise VoiceError('IO_ERROR',f'El motor se cerró. Registro: {self.log}')
        try:self.commands.put_nowait(encode(d))
        except queue.Full:raise VoiceError('IO_ERROR','El motor no recibe instrucciones')

    def request(self,op,stop=None,event=lambda e:None,timeout=900,**args):
        if not self.busy.acquire(False):raise VoiceError('LIMIT_EXCEEDED','Hay una operación activa')
        rid=uid();terminal=False
        def cleanup():
            for suffix in ('.wav','.part'):(self.output/(rid+suffix)).unlink(missing_ok=True)
        def phase_event(phase,message,budget):
            event(dict(request_id=rid,event='phase',phase=phase,message=message,budget_seconds=budget,deadline_monotonic=time.monotonic()+budget))
        try:
            if stop is not None and stop.is_set():
                terminal=True;raise VoiceError('CANCELLED','Cancelado')
            deadline=time.monotonic()+timeout;cancel_at=None;phase='STARTUP';phase_budget=STARTUP_TIMEOUT
            load_message='Iniciando proceso de voz'
            phase_event(phase,load_message,phase_budget)
            self.start();self.send(dict(request_id=rid,op=op,**args))
            load_deadline=time.monotonic()+phase_budget;last_frames=0
            while True:
                now=time.monotonic()
                if stop is not None and stop.is_set() and cancel_at is None:
                    # Native imports and model loading cannot respond to cooperative cancellation.
                    if phase!='RUNNING':
                        raise VoiceError('CANCELLED','Carga del motor cancelada')
                    cancel_at=now
                    try:self.send(dict(request_id=uid(),op='cancel',target=rid))
                    except VoiceError:raise VoiceError('CANCELLED','Cancelado')
                if cancel_at is not None and now-cancel_at>=CANCEL_GRACE:
                    raise VoiceError('CANCELLED','Cancelado; motor detenido')
                if cancel_at is None and now>=load_deadline:
                    if phase=='RUNNING':
                        raise VoiceError('GENERATION_TIMEOUT',f'Sin audio nuevo durante {phase_budget:g} s. Reduce el texto o revisa Diagnóstico. Registro: {self.log}')
                    raise VoiceError('MODEL_LOAD_TIMEOUT',f'{load_message}: sin respuesta tras {phase_budget:g} s. Revisa Diagnóstico y el registro: {self.log}')
                if now>=deadline:
                    raise VoiceError('CANCELLED' if cancel_at is not None else 'GENERATION_TIMEOUT','Cancelado' if cancel_at is not None else 'Se agotó el tiempo de la operación')
                try:d=self.events.get(timeout=.1)
                except queue.Empty:
                    if self.proc.poll() is not None:raise VoiceError('IO_ERROR',f'Worker finalizó inesperadamente. Registro: {self.log}')
                    continue
                if d is None:raise VoiceError('IO_ERROR',f'Se perdió la conexión con el worker. Registro: {self.log}')
                if d.get('request_id')!=rid:continue
                kind=d.get('event')
                if kind=='phase':
                    new_phase=d.get('phase')
                    if new_phase!=phase:
                        phase=new_phase;load_message=d.get('message','Preparando el modelo')
                        phase_budget=(COLD_RUNTIME_TIMEOUT if phase=='TORCH' else
                                      INFERENCE_IDLE_TIMEOUT if phase=='RUNNING' else LOAD_PHASE_TIMEOUT)
                        load_deadline=time.monotonic()+phase_budget
                        event(dict(d,budget_seconds=phase_budget,deadline_monotonic=load_deadline))
                    # Duplicate phase messages cannot postpone an expired watchdog.
                elif kind=='chunk' and phase=='RUNNING':
                    frames=d.get('frames',0)
                    if isinstance(frames,int) and frames>last_frames:
                        last_frames=frames;load_deadline=time.monotonic()+phase_budget
                        event(dict(d,budget_seconds=phase_budget,deadline_monotonic=load_deadline))
                else:event(d)
                if kind=='finished':
                    if op=='generate':
                        if d.get('path')!=rid+'.wav':raise VoiceError('IO_ERROR','Ruta de respuesta inválida')
                        if cancel_at is not None or (stop is not None and stop.is_set()):
                            terminal=True;raise VoiceError('CANCELLED','Cancelado')
                        d['file']=self.output/d['path']
                    elif stop is not None and stop.is_set():
                        terminal=True;raise VoiceError('CANCELLED','Cancelado')
                    terminal=True;return d
                if kind in ('failed','cancelled'):
                    terminal=d.get('code') not in ('DEPENDENCY_MISSING','IO_ERROR')
                    if cancel_at is not None or (stop is not None and stop.is_set()):
                        raise VoiceError('CANCELLED','Cancelado')
                    raise VoiceError(d.get('code','IO_ERROR'),d.get('message','Error de motor'))
        except BaseException:
            if not terminal:self.kill()
            cleanup()
            raise
        finally:self.busy.release()

    def kill(self):
        p=self.proc;commands=self.commands
        self.proc=None;self.commands=None
        if p is None:return
        if commands is not None:
            try:commands.put_nowait(None)
            except queue.Full:pass
        if p.poll() is None:
            try:p.terminate()
            except OSError:pass
        try:p.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            try:p.kill()
            except OSError:pass
            try:p.wait(timeout=1.5)
            except subprocess.TimeoutExpired:pass
        # Each I/O thread closes its own pipe; never contend with a blocked read/write.
    def close(self):
        self.kill();self.temp.cleanup()
