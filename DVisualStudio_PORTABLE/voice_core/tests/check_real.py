"""Manual, real CPU smoke check after user prepares Spanish in Voice UI.
Run from suite root: py -3.11 -m voice_core.tests.check_real
Linux validation: python -m voice_core.tests.check_real --python /path/to/venv/bin/python --cache /path/to/models
No model download, no audio fixture, no project changes.
"""
import argparse,array,json,threading,wave
from pathlib import Path
from voice_core.backend.service import VoiceService
from voice_core.backend.models import available,cache,python_path

def main():
    p=argparse.ArgumentParser();p.add_argument('--python',type=Path,default=python_path());p.add_argument('--cache',type=Path,default=cache());args=p.parse_args()
    assert available('spanish',args.cache,True),'Modelo español no preparado o hash incorrecto'
    s=VoiceService(args.python,args.cache)
    try:
        cold=s.request('capabilities')
        print(cold)
        pid=s.proc.pid
        warm=s.request('capabilities')
        assert warm['runtime_seconds']==0 and s.proc.pid==pid
        for threads,text in enumerate(('Buenos días. El cielo sobre el Amazonas está despejado.','Una nueva aventura comienza al amanecer.'),1):
            r=s.request('generate',model='spanish',voice='lola',text=text,threads=threads,timeout=240)
            with wave.open(str(r['file'])) as w:
                samples=array.array('h');samples.frombytes(w.readframes(w.getnframes()))
                assert w.getnchannels()==1 and w.getsampwidth()==2 and w.getframerate()==r['rate'] and w.getnframes()==r['frames'] and max(map(abs,samples))>100 and .2<r['duration']<30
            assert r['model_loads']==1 and r['voice_loads']==1 and s.proc.pid==pid
            if threads==2:assert r['load_seconds']==0
            r.pop('file');r.pop('path');r.pop('request_id');print(json.dumps(r,ensure_ascii=False))
        stop=threading.Event();before=set(s.output.glob('*.wav'))
        def event(e):
            if e['event']=='chunk':stop.set()
        try:s.request('generate',model='spanish',voice='lola',text='Esta historia se desarrolla lentamente. '*20,stop=stop,event=event,timeout=120)
        except Exception as e:assert getattr(e,'code',None)=='CANCELLED';print('CANCELLED: no WAV parcial')
        else:raise AssertionError('No se canceló')
        assert set(s.output.glob('*.wav'))==before and not list(s.output.glob('*.part'))
    finally:s.close()
if __name__=='__main__':main()
