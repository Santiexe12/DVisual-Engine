"""Persistent worker lifecycle. Only this service owns temporary output."""
import os,sys,subprocess,threading,queue,time,tempfile
from pathlib import Path
from .protocol import VoiceError,uid,encode,decode,MAX_MESSAGE
from .models import python_path,cache,home

LOAD_PHASE_TIMEOUT = 120
COLD_RUNTIME_TIMEOUT = 300

class VoiceService:
    def __init__(self,python=None,model_cache=None,threads=2):
        self.python=Path(python or python_path());self.cache=Path(model_cache or cache());self.threads=threads
        self.log=home()/'voice'/'worker-startup.log'
        self.temp=tempfile.TemporaryDirectory(prefix='dvvoice-job-');self.output=Path(self.temp.name);self.proc=None;self.events=None;self.busy=threading.Lock();self.send_lock=threading.Lock()
    def start(self):
        if self.proc is not None and self.proc.poll() is None:return
        if not self.python.is_file():raise VoiceError('DEPENDENCY_MISSING','Motor no instalado; usa Preparar motor')
        root=Path(__file__).resolve().parents[2];env=dict(os.environ,PYTHONPATH=str(root),PYTHONNOUSERSITE='1',PYTHONUTF8='1',HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',OMP_NUM_THREADS=str(self.threads),MKL_NUM_THREADS=str(self.threads))
        for key in ('HF_TOKEN','HUGGING_FACE_HUB_TOKEN','PYTHONHOME'):env.pop(key,None)
        self.events=queue.Queue(maxsize=128)
        self.log.parent.mkdir(parents=True,exist_ok=True)
        with self.log.open('wb') as diagnostics:
            self.proc=subprocess.Popen([str(self.python),'-u','-m','voice_core.backend.worker',str(self.cache),str(self.output),str(self.threads)],cwd=root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=diagnostics,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        p=self.proc;q=self.events
        def reader():
            try:
                while True:
                    b=p.stdout.readline(MAX_MESSAGE+1)
                    if not b:break
                    q.put(decode(b),timeout=5)
            except Exception:pass
            finally:
                try:q.put(None,timeout=1)
                except queue.Full:pass
        threading.Thread(target=reader,daemon=True).start()
    def send(self,d):
        with self.send_lock:self.proc.stdin.write(encode(d));self.proc.stdin.flush()
    def request(self,op,stop=None,event=lambda e:None,timeout=900,**args):
        if not self.busy.acquire(False):raise VoiceError('LIMIT_EXCEEDED','Hay una operación activa')
        try:
            self.start();rid=uid();self.send(dict(request_id=rid,op=op,**args));deadline=time.monotonic()+timeout;cancel_at=None
            load_deadline=time.monotonic()+30;load_message="Inicio del proceso";phase_budget=30
            while True:
                now=time.monotonic()
                if stop is not None and stop.is_set() and cancel_at is None:
                    self.send(dict(request_id=uid(),op='cancel',target=rid));cancel_at=now
                load_expired=load_deadline is not None and now>load_deadline
                if now>deadline or (load_expired and cancel_at is None) or (cancel_at is not None and now-cancel_at>12):
                    self.kill();(self.output/(rid+'.wav')).unlink(missing_ok=True);(self.output/(rid+'.part')).unlink(missing_ok=True)
                    if cancel_at is not None:raise VoiceError('CANCELLED','Operación cancelada')
                    if load_expired:raise VoiceError('MODEL_LOAD_TIMEOUT',f'No terminó en {phase_budget} s: {load_message}. Registro: {self.log}')
                    raise VoiceError('IO_ERROR','Se agotó el tiempo de generación')
                try:d=self.events.get(timeout=.15)
                except queue.Empty:
                    if self.proc.poll() is not None:raise VoiceError('IO_ERROR',f'Worker finalizó inesperadamente. Registro: {self.log}')
                    continue
                if d is None:raise VoiceError('IO_ERROR',f'Se perdió la conexión con el worker. Registro: {self.log}')
                if d.get('request_id')!=rid:continue
                event(d);kind=d.get('event')
                if kind=='phase':
                    if d.get('phase')=='RUNNING':load_deadline=None
                    else:
                        load_message=d.get('message','Preparando el modelo')
                        phase_budget=COLD_RUNTIME_TIMEOUT if d.get('phase')=='TORCH' else LOAD_PHASE_TIMEOUT
                        load_deadline=time.monotonic()+phase_budget
                if kind=='finished':
                    if op=='generate':
                        if d.get('path')!=rid+'.wav':raise VoiceError('IO_ERROR','Ruta de respuesta inválida')
                        p=self.output/d['path']
                        if cancel_at is not None or (stop is not None and stop.is_set()):p.unlink(missing_ok=True);raise VoiceError('CANCELLED','Cancelado')
                        d['file']=p
                    return d
                if kind in ('failed','cancelled') and cancel_at is not None:raise VoiceError('CANCELLED','Cancelado; worker finalizó la operación')
                if kind in ('failed','cancelled'):raise VoiceError(d.get('code','IO_ERROR'),d.get('message','Error de motor'))
        finally:self.busy.release()
    def kill(self):
        p=self.proc
        if p is not None:
            if p.poll() is None:p.terminate()
            try:p.wait(timeout=3)
            except subprocess.TimeoutExpired:p.kill();p.wait()
            for f in (p.stdin,p.stdout):
                try:f.close()
                except OSError:pass
        self.proc=None
    def close(self):
        self.kill();self.temp.cleanup()
