"""One adapter for the pinned Pocket TTS 4.0.1 API. No network or cloning."""
import collections,gc,json,time,wave,os,tempfile,sys,faulthandler
from contextlib import contextmanager
from importlib.metadata import version,PackageNotFoundError
from pathlib import Path
from .models import CATALOG,model,model_dir,available,fingerprint
from .protocol import VoiceError,segments,MAX_SECONDS

@contextmanager
def trace_stall():
    faulthandler.dump_traceback_later(15,repeat=True,file=sys.stderr)
    try:yield
    finally:faulthandler.cancel_dump_traceback_later()


class Pocket:
    def __init__(self,cache,threads=2):
        self.cache=Path(cache);self.threads=max(1,min(4,int(threads)));self.model=None;self.loaded=None;self.states=collections.OrderedDict();self.loads=0;self.voice_loads=0;self.runtime_ready=False
    def release(self):
        self.states.clear();self.model=None;self.loaded=None;gc.collect()
    def initialize(self,event,threads=None):
        if threads is not None:
            if type(threads) is not int or not 1<=threads<=4:
                raise VoiceError('INVALID_REQUEST','Hilos CPU: selecciona de 1 a 4')
        else:threads=self.threads
        if self.runtime_ready and threads==self.threads:return 0.0
        start=time.perf_counter()
        try:
            if not self.runtime_ready:
                # Read wheel metadata without starting the heavyweight native library.
                if version('pocket-tts')!='4.0.1' or not version('torch').startswith('2.9.1'):
                    raise VoiceError('DEPENDENCY_MISSING','Requiere Pocket TTS 4.0.1 y Torch 2.9.1 CPU')
                event("phase",phase="TORCH",message="Iniciando PyTorch CPU · primera carga")
                print(f'PyTorch import start: Python {sys.version.split()[0]}, platform {sys.platform}, executable {sys.executable}',file=sys.stderr,flush=True)
                if os.name=='nt':
                    # Add the interpreter's actual base/runtime DLL paths. Never add Qt or
                    # another studio's dependencies to the Voice worker DLL search path.
                    system=Path(os.environ.get('SystemRoot',r'C:\Windows'))
                    dirs=[Path(sys.executable).parent,Path(sys.prefix),Path(sys.prefix)/'DLLs',Path(sys.prefix)/'Library/bin',
                          Path(sys.base_prefix),Path(sys.base_prefix)/'DLLs',Path(sys.base_prefix)/'Library/bin',
                          system/'System32',system]
                    os.environ['PATH']=os.pathsep.join(str(p) for p in dict.fromkeys(dirs) if p.is_dir())
                with trace_stall():
                    import torch
                print(f'PyTorch import completed in {time.perf_counter()-start:.2f} s',file=sys.stderr,flush=True)
                if not torch.__version__.startswith('2.9.1') or torch.version.cuda is not None:
                    raise VoiceError('DEPENDENCY_MISSING','Requiere Torch 2.9.1 CPU')
                event("phase",phase="THREADS",message="Configurando los hilos de CPU")
                with trace_stall():
                    torch.set_num_threads(threads)
                    try:torch.set_num_interop_threads(1)
                    except RuntimeError as exc:
                        print(f'CPU interop threads already configured: {exc}',file=sys.stderr,flush=True)
                event("phase",phase="RUNTIME",message="Iniciando Pocket TTS")
                with trace_stall():
                    import pocket_tts
            else:
                import torch
                event("phase",phase="THREADS",message="Configurando los hilos de CPU")
                with trace_stall():torch.set_num_threads(threads)
            self.threads=threads
            self.runtime_ready=True
        except (ImportError,PackageNotFoundError,OSError) as e:
            raise VoiceError('DEPENDENCY_MISSING','No se pudo iniciar el motor Voice CPU. Revisa el registro y Diagnóstico: '+str(e)[:300]) from e
        return time.perf_counter()-start

    def load(self,mid,event,threads=None):
        if self.loaded==mid:
            self.initialize(event,threads)
            return 0.0
        event("phase",phase="VERIFYING",message="Verificando los archivos del modelo")
        if not available(mid,self.cache):raise VoiceError('MODEL_MISSING','Prepara el modelo y sus voces en el diagnóstico')
        if not available(mid,self.cache,True):raise VoiceError('MODEL_INVALID','Archivos dañados: reparar modelo')
        if self.model is not None:self.release()
        start=time.perf_counter()
        self.initialize(event,threads)
        import torch
        import pocket_tts
        folder=model_dir(mid,self.cache).resolve()
        # Respect upstream's no-clone fallback: gated HF path fails in empty offline cache, verified public fallback.
        source=Path(pocket_tts.__file__).parent/'config'/f'{mid}.yaml'
        config=source.read_text(encoding='utf8').splitlines()
        seen=set()
        for i,line in enumerate(config):
            key=line.lstrip().split(':',1)[0]
            paths={'weights_path_without_voice_cloning':folder/'model.safetensors','tokenizer_path':folder/'tokenizer.json'}
            if key in paths and 'hf://' in line:
                config[i]=line[:len(line)-len(line.lstrip())]+key+': '+json.dumps(paths[key].as_posix(),ensure_ascii=False);seen.add(key)
        if seen!=set(paths) or sum('hf://' in line for line in config if not line.lstrip().startswith('#'))!=1 or not any(line.startswith('weights_path: hf://kyutai/pocket-tts/') for line in config):
            raise VoiceError('MODEL_INVALID','Configuración upstream inesperada')
        event("phase",phase="WEIGHTS",message="Cargando pesos del modelo en memoria")
        with tempfile.TemporaryDirectory(prefix='dvvoice-config-') as d:
            p=Path(d)/'model.yaml';p.write_text('\n'.join(config)+'\n',encoding='utf8')
            with trace_stall(),torch.no_grad():self.model=pocket_tts.TTSModel.load_model(config=p)
        if self.model.has_voice_cloning:
            self.release();raise VoiceError('MODEL_INVALID','La variante pública debe impedir clonación')
        self.loaded=mid;self.loads+=1
        return time.perf_counter()-start
    def state(self,mid,voice):
        key=fingerprint(mid,voice)
        if key in self.states:
            self.states.move_to_end(key);return self.states[key]
        import torch
        p=model_dir(mid,self.cache)/'embeddings'/f'{voice}.safetensors'
        with torch.no_grad():state=self.model.get_state_for_audio_prompt(p.resolve())
        self.voice_loads+=1;self.states[key]=state
        while len(self.states)>3:self.states.popitem(last=False)
        return state
    def generate(self,mid,voice,text,path,stop,event,max_seconds=MAX_SECONDS,threads=None):
        start=time.perf_counter()
        elapsed=self.load(mid,event,threads)
        if stop.is_set():raise VoiceError('CANCELLED','Cancelado')
        import torch
        import numpy as np
        event("phase",phase="VOICE",message="Preparando la voz seleccionada")
        state=self.state(mid,voice);rate=int(self.model.sample_rate)
        if not 8000<=rate<=192000:raise VoiceError('AUDIO_INVALID','Frecuencia inválida')
        count=0;peak=0.;last=0.;inference=time.perf_counter()
        event('phase',phase='RUNNING',message='Sintetizando localmente',load_seconds=elapsed)
        temp=path.with_suffix('.part')
        try:
            with wave.open(str(temp),'wb') as writer:
                writer.setnchannels(1);writer.setsampwidth(2);writer.setframerate(rate)
                with torch.no_grad():
                    for segment in segments(text):
                        stream=self.model.generate_audio_stream(state,segment,copy_state=True,stop=stop)
                        try:
                            for chunk in stream:
                                if stop.is_set():continue  # drain upstream threads before reporting cancellation
                                arr=chunk.detach().to('cpu',dtype=torch.float32).numpy()
                                if arr.ndim!=1 or not np.isfinite(arr).all():raise VoiceError('AUDIO_INVALID','Señal no finita o no mono')
                                count+=len(arr)
                                if count>rate*max_seconds:raise VoiceError('LIMIT_EXCEEDED','Duración máxima alcanzada')
                                peak=max(peak,float(np.max(np.abs(arr),initial=0)))
                                pcm=np.rint(np.clip(arr,-1,1)*32767).astype('<i2')
                                writer.writeframesraw(pcm.tobytes())
                                if time.monotonic()-last>.2:
                                    event('chunk',frames=count,seconds=count/rate);last=time.monotonic()
                        except Exception:
                            stop.set()
                            try:
                                for _ in stream:pass
                            except Exception:pass
                            raise
                        finally:stream.close()
            if stop.is_set():raise VoiceError('CANCELLED','Cancelado')
            if count==0 or peak<1e-5:raise VoiceError('AUDIO_INVALID','El motor produjo señal vacía o silenciosa')
            os.replace(temp,path)
        finally:temp.unlink(missing_ok=True)
        compute=time.perf_counter()-inference
        return dict(rate=rate,frames=count,duration=count/rate,peak=peak,load_seconds=elapsed,compute_seconds=compute,rtf=compute/(count/rate),total_seconds=time.perf_counter()-start,model_loads=self.loads,voice_loads=self.voice_loads)
