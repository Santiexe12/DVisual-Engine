"""Atomic new export folder with selected current takes and sample offsets."""
import csv,os,shutil,tempfile,wave
from pathlib import Path
from .backend.protocol import VoiceError
from .backend.models import file_digest
from .project import safe,atomic_json
from .audio import inspect

def export(project,dest,ids=None,concat=False,silence_ms=250):
    dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():raise VoiceError('EXPORT_CONFLICT','La carpeta de exportación ya existe')
    selected=set(ids) if ids is not None else None
    lines=[x for x in project.lines if selected is None or x['id'] in selected]
    if not lines:raise VoiceError('INVALID_REQUEST','No hay líneas seleccionadas')
    if not 0<=silence_ms<=5000:raise VoiceError('INVALID_REQUEST','Pausa entre 0 y 5000 ms')
    records=[];stage=Path(tempfile.mkdtemp(prefix='.dvvoice-export-',dir=dest.parent))
    try:
        for i,l in enumerate(lines,1):
            t=project.current_take(l)
            if not t:raise VoiceError('AUDIO_INVALID','Hay líneas sin toma actual; genera primero')
            p=safe(project.root,t['path']);meta=inspect(p)
            if file_digest(p)!=t['sha256']:raise VoiceError('AUDIO_INVALID','Hash de toma incorrecto')
            name=f'scene_001_line_{i:03d}_{l["id"]}.wav';shutil.copyfile(p,stage/name)
            v=project.voice(l['speaker_id'])
            records.append(dict(line_id=l['id'],take_id=t['id'],speaker=v['label'],speaker_id=v['id'],text=l['text'],language=l['language'],model_id=v['model_id'],voice=v['source_ref'],revision=t['revision'],path=name,sha256=t['sha256'],synthetic=True,**meta))
        combined=None
        if concat:
            rates={x['rate'] for x in records}
            if len(rates)!=1:raise VoiceError('AUDIO_INVALID','Concatenación requiere frecuencias iguales; exporta individuales')
            rate=rates.pop();gap=round(rate*silence_ms/1000);offset=0
            with wave.open(str(stage/'dialogue.wav'),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
                for i,r in enumerate(records):
                    if i:
                        remaining=gap
                        while remaining:
                            n=min(remaining,8192);w.writeframesraw(b'\0'*(2*n));remaining-=n
                        offset+=gap
                    r['start_frame']=offset;r['start_seconds']=offset/rate
                    with wave.open(str(stage/r['path']),'rb') as src:
                        while True:
                            b=src.readframes(8192)
                            if not b:break
                            w.writeframesraw(b)
                    offset+=r['frames'];r['end_frame']=offset;r['end_seconds']=offset/rate
            combined=dict(path='dialogue.wav',rate=rate,frames=offset,duration=offset/rate,gap_ms=silence_ms,sha256=file_digest(stage/'dialogue.wav'))
        manifest=dict(schema=1,project_id=project.data['project_id'],synthetic=True,lines=records,combined=combined)
        atomic_json(stage/'manifest.json',manifest)
        fields=['line_id','take_id','speaker','text','language','duration','rate','path']
        if concat:fields+=['start_seconds','end_seconds']
        with (stage/'dialogue.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
            # Prevent spreadsheet formula execution on exported text fields, retain exact text in JSON.
            for r in records:w.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for k,v in r.items()})
        if dest.exists():raise VoiceError('EXPORT_CONFLICT','La carpeta ya existe')
        stage.rename(dest);return manifest
    finally:
        if stage.exists():shutil.rmtree(stage)

def dialogue_csv(project,path):
    path=Path(path)
    if path.exists():raise VoiceError('EXPORT_CONFLICT','El CSV ya existe')
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(('speaker','text','language','line_id'))
        for l in project.lines:
            v=project.voice(l['speaker_id'])
            w.writerow(tuple("'"+x if x.startswith(('=','+','-','@','\t','\r')) else x for x in (v['label'],l['text'],l['language'],l['id'])))
