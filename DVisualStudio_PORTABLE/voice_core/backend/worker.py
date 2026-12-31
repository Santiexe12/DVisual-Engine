"""JSONL worker; stdin reader permits cancellation during streaming."""
import os,sys,threading,queue,traceback,contextlib
from pathlib import Path
from .protocol import VoiceError,decode,encode,check_id,MAX_MESSAGE,MAX_SECONDS,segments

def main():
    if len(sys.argv)!=4: return 2
    os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1',TRANSFORMERS_OFFLINE='1',DO_NOT_TRACK='1')
    # Inference is strictly local; network attempts fail even if upstream changes.
    import socket
    def no_network(*a,**k):raise OSError('Voice worker: network disabled')
    socket.create_connection=no_network
    socket.socket.connect=no_network
    socket.socket.connect_ex=no_network
    from .pocket import Pocket
    cache=Path(sys.argv[1]).resolve();output=Path(sys.argv[2]).resolve()
    if not output.is_dir():return 2
    os.environ.update(HF_HOME=str(output/'hf-offline'),HF_HUB_CACHE=str(output/'hf-offline'/'hub'),HF_TOKEN_PATH=str(output/'hf-offline'/'no-token'))
    protocol=sys.stdout.buffer;sys.stdout=sys.stderr
    lock=threading.Lock();jobs=queue.Queue(maxsize=1);stops={};closing=threading.Event()
    def send(r,kind,**kw):
        if kind=='phase':print(f"Voice phase: {kw.get('phase')}",file=sys.stderr,flush=True)
        with lock:protocol.write(encode(dict(request_id=r,event=kind,**kw)));protocol.flush()
    def read():
        try:
            while not closing.is_set():
                b=sys.stdin.buffer.readline(MAX_MESSAGE+1)
                if not b:break
                try:
                    d=decode(b);r=check_id(d.get('request_id'));op=d.get('op')
                    if op=='cancel':
                        target=d.get('target');stop=stops.get(target)
                        if stop:stop.set()
                        send(r,'finished',ack=bool(stop));continue
                    if op=='close':
                        closing.set()
                        for s in list(stops.values()):s.set()
                        send(r,'finished');break
                    if r in stops or len(stops)>=1:raise VoiceError('LIMIT_EXCEEDED','Worker ocupado')
                    stop=threading.Event();stops[r]=stop
                    try:jobs.put_nowait((r,d,stop))
                    except queue.Full:stops.pop(r,None);raise VoiceError('LIMIT_EXCEEDED','Cola llena')
                except Exception as e:
                    send(d.get('request_id','') if 'd' in locals() else '', 'failed',code=getattr(e,'code','INVALID_REQUEST'),message=str(e)[:500])
        finally:
            closing.set()
            for s in list(stops.values()):s.set()
    threading.Thread(target=read,daemon=True).start()
    engine=Pocket(cache,int(sys.argv[3]))
    try:
        while not closing.is_set() or not jobs.empty():
            try:r,d,stop=jobs.get(timeout=.15)
            except queue.Empty:continue
            final='finished';result={};dest=output/(r+'.wav')
            try:
                send(r,'started')
                op=d.get('op')
                if op=='capabilities':
                    elapsed=engine.initialize(lambda e,**kw:send(r,e,**kw),d.get('threads'))
                    import importlib.metadata as md,torch
                    result=dict(pocket=md.version('pocket-tts'),torch=torch.__version__,cpu_only=torch.version.cuda is None,threads=engine.threads,runtime_seconds=elapsed)
                elif op=='generate':
                    mid=d.get('model');voice=d.get('voice');text=d.get('text')
                    list(segments(text))
                    limit=d.get('max_seconds',MAX_SECONDS)
                    if not isinstance(limit,(float,int)) or not 0<limit<=MAX_SECONDS:raise VoiceError('LIMIT_EXCEEDED','Duración no válida')
                    result=engine.generate(mid,voice,text,dest,stop,lambda e,**kw:send(r,e,**kw),limit,d.get('threads'))
                    if stop.is_set():raise VoiceError('CANCELLED','Cancelado')
                    result['path']=dest.name
                else:raise VoiceError('INVALID_REQUEST','Operación desconocida')
            except Exception as e:
                dest.unlink(missing_ok=True)
                final='cancelled' if getattr(e,'code','')=='CANCELLED' else 'failed'
                result=dict(code='CANCELLED' if final=='cancelled' else getattr(e,'code','IO_ERROR'),message=str(e)[:800])
                if final=='failed':traceback.print_exc(file=sys.stderr)
            finally:stops.pop(r,None);send(r,final,**result)
    finally:engine.release()
    return 0
if __name__=='__main__':raise SystemExit(main())
