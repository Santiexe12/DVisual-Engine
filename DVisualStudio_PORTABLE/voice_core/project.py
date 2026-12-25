"""Versioned directory project, stable IDs and immutable takes."""
import csv,copy,datetime,hashlib,json,os,re,shutil,tempfile,uuid
from pathlib import Path,PurePosixPath
from .backend.protocol import VoiceError,uid,check_id,segments
from .backend.models import model,fingerprint,file_digest
from .audio import inspect,peak_normalize

def atomic_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.dv-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)
def safe(root,rel):
    if not isinstance(rel,str) or '\\' in rel:raise VoiceError('IO_ERROR','Ruta no válida')
    p=PurePosixPath(rel)
    if p.is_absolute() or not p.parts or any(x in ('.','..') or re.search(r'[<>:"|?*\x00-\x1f]',x) or x.endswith(('.', ' ')) or x.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))} for x in p.parts):raise VoiceError('IO_ERROR','Ruta insegura')
    root=Path(root).resolve();current=root
    for x in p.parts:
        current=current/x
        if current.is_symlink():raise VoiceError('IO_ERROR','No se aceptan enlaces simbólicos')
    if not current.resolve().is_relative_to(root):raise VoiceError('IO_ERROR','Ruta fuera del proyecto')
    return current

def digest(d):return hashlib.sha256(json.dumps(d,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()

class Project:
    def __init__(self,root=None):
        self.temp=tempfile.TemporaryDirectory(prefix='dvvoice-draft-') if root is None else None
        self.root=Path(self.temp.name if self.temp else root).resolve()
        self.data=dict(schema=1,project_id=uid(),voices=[],lines=[])
    @property
    def voices(self):return self.data['voices']
    @property
    def lines(self):return self.data['lines']
    def voice(self,id):return next(v for v in self.voices if v['id']==id)
    def line(self,id):return next(l for l in self.lines if l['id']==id)
    def add_voice(self,label,mid,preset):
        label=label.strip()
        if not label or len(label)>100:raise VoiceError('INVALID_VOICE','Nombre de voz inválido')
        fingerprint(mid,preset)
        v=dict(id=uid(),label=label,kind='preset',language=model(mid)['language'],model_id=mid,source_ref=preset);self.voices.append(v);return v
    def add_line(self,speaker,text,settings=None,id=None):
        v=self.voice(speaker)
        if text.strip():list(segments(text))
        l=dict(id=id or uid(),speaker_id=speaker,text=text,language=v['language'],settings=settings or {'speed':1.0,'normalize':False},status='pending',takes=[])
        check_id(l['id'])
        if any(x['id']==l['id'] for x in self.lines):raise VoiceError('INVALID_REQUEST','UUID duplicado')
        self.lines.append(l);return l
    def edit(self,id,speaker,text,normalize=False):
        l=self.line(id);v=self.voice(speaker)
        if text.strip():list(segments(text))
        l.update(speaker_id=speaker,text=text,language=v['language'],settings={'speed':1.,'normalize':bool(normalize)})
        self.status(l);return l
    def revision(self,l):
        v=self.voice(l['speaker_id'])
        return digest(dict(text=l['text'],settings=l['settings'],model=v['model_id'],voice=fingerprint(v['model_id'],v['source_ref'])))
    def status(self,l):
        rev=self.revision(l);good=False
        for t in l['takes']:
            t['status']='ready' if t['revision']==rev and safe(self.root,t['path']).is_file() else 'obsolete';good|=t['status']=='ready'
        l['status']='ready' if good else ('obsolete' if l['takes'] else 'pending')
        return l['status']
    def current_take(self,l):
        self.status(l);return next((t for t in reversed(l['takes']) if t['status']=='ready'),None)
    def commit(self,id,rev,result):
        l=self.line(id)
        if self.revision(l)!=rev:raise VoiceError('INVALID_REQUEST','La línea cambió durante la generación')
        source=Path(result['file']);meta=inspect(source);take=uid();rel=f'audio/{id}/{take}.wav';dest=safe(self.root,rel);dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=dest.with_suffix('.part');processed=None
        try:
            shutil.copyfile(source,tmp);os.replace(tmp,dest)
            original=rel
            if l['settings'].get('normalize'):
                rel=f'audio/{id}/{take}_peak.wav';processed=safe(self.root,rel);pt=processed.with_suffix('.part')
                try:peak_normalize(dest,pt);os.replace(pt,processed)
                finally:pt.unlink(missing_ok=True)
            final=safe(self.root,rel)
            t=dict(id=take,revision=rev,path=rel,original=original,sha256=file_digest(final),original_sha256=file_digest(dest),created=now(),synthetic=True,status='ready',**meta)
            v=self.voice(l['speaker_id']);m=model(v['model_id'])
            t['source']={'model_id':v['model_id'],'preset':v['source_ref'],'model_revision':m['files'][0]['revision'],'state_hash':fingerprint(v['model_id'],v['source_ref']),'text_hash':digest(l['text']),'settings':copy.deepcopy(l['settings']),'language':l['language']}
            t['metrics']={k:result[k] for k in ('load_seconds','compute_seconds','rtf','model_loads','voice_loads') if k in result}
            l['takes'].append(t);self.status(l);self.save();return t
        except Exception:
            if l['takes'] and l['takes'][-1]['id']==take:l['takes'].pop();self.status(l)
            dest.unlink(missing_ok=True)
            if processed:processed.unlink(missing_ok=True)
            raise
        finally:tmp.unlink(missing_ok=True)
    def enable_save_guard(self):
        self._expected_disk_hash=file_digest(safe(self.root,"project.json"))
    def save(self):
        if hasattr(self,"_expected_disk_hash"):
            path=safe(self.root,"project.json")
            if not path.is_file() or file_digest(path)!=self._expected_disk_hash:raise VoiceError("REVISION_CONFLICT","El proyecto cambió fuera de Voice; vuelve a abrir antes de guardar.")
        for l in self.lines:self.status(l)
        atomic_json(safe(self.root,'project.json'),self.data)
        if hasattr(self,'_expected_disk_hash'):self._expected_disk_hash=file_digest(safe(self.root,'project.json'))
    def save_as(self,dest):
        dest=Path(dest)
        if dest.suffix.lower()!='.dvvoice':dest=dest.with_name(dest.name+'.dvvoice')
        if dest.exists():raise VoiceError('EXPORT_CONFLICT','La carpeta ya existe')
        dest.parent.mkdir(parents=True,exist_ok=True);self.save()
        stage=Path(tempfile.mkdtemp(prefix='.dvvoice-save-',dir=dest.parent))
        try:
            for l in self.lines:
                for t in l['takes']:
                    for rel in {t['path'],t['original']}:
                        p=safe(stage,rel);p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(safe(self.root,rel),p)
            atomic_json(stage/'project.json',self.data)
            if dest.exists():raise VoiceError('EXPORT_CONFLICT','La carpeta ya existe')
            stage.rename(dest)
        finally:
            if stage.exists():shutil.rmtree(stage)
        if self.temp:self.temp.cleanup();self.temp=None
        self.root=dest.resolve();return self.root
    @classmethod
    def open(cls,root):
        p=cls(root);f=safe(p.root,'project.json')
        if f.stat().st_size>16*1024*1024:raise VoiceError('LIMIT_EXCEEDED','Proyecto demasiado grande')
        d=json.loads(f.read_text(encoding='utf8'))
        if d.get('schema')!=1:raise VoiceError('INVALID_REQUEST','Esquema no soportado')
        check_id(d['project_id']);p.data=d;ids=set()
        for v in p.voices:
            check_id(v['id'])
            if v['id'] in ids or v['kind']!='preset' or v['language']!=model(v['model_id'])['language']:raise VoiceError('INVALID_VOICE','Registro no válido')
            fingerprint(v['model_id'],v['source_ref']);ids.add(v['id'])
        for l in p.lines:
            check_id(l['id'])
            if l['id'] in ids or l['language']!=p.voice(l['speaker_id'])['language']:raise VoiceError('INVALID_REQUEST','Línea inválida')
            ids.add(l['id'])
            if l['text'].strip():list(segments(l['text']))
            for t in l['takes']:
                check_id(t['id'])
                if t['id'] in ids:raise VoiceError('INVALID_REQUEST','Toma duplicada')
                ids.add(t['id'])
                for field,h in [('path','sha256'),('original','original_sha256')]:
                    a=safe(p.root,t[field]);inspect(a)
                    if file_digest(a)!=t[h]:raise VoiceError('AUDIO_INVALID','Hash de toma incorrecto')
            p.status(l)
        return p
    def duplicate(self,id):
        l=self.line(id);return self.add_line(l['speaker_id'],l['text'],copy.deepcopy(l['settings']))
    def remove_voice(self,id):
        if any(l['speaker_id']==id for l in self.lines):raise VoiceError('INVALID_VOICE','La voz se utiliza en líneas: reasigna antes de eliminar')
        self.voices[:]=[v for v in self.voices if v['id']!=id]
    def close(self):
        if self.temp:self.temp.cleanup()

def csv_preview(path):
    if Path(path).stat().st_size>4*1024*1024:raise VoiceError('LIMIT_EXCEEDED','CSV demasiado grande')
    with open(path,encoding='utf-8-sig',newline='') as f:
        sample=f.read(4096);f.seek(0)
        try:dialect=csv.Sniffer().sniff(sample,delimiters=',;\t')
        except csv.Error:dialect=csv.excel
        r=csv.DictReader(f,dialect=dialect)
        if not r.fieldnames or len(set(r.fieldnames))!=len(r.fieldnames) or not {'speaker','text','language'}<=set(r.fieldnames):raise VoiceError('INVALID_REQUEST','CSV requiere speaker,text,language')
        rows=[];ids=set()
        for row in r:
            if len(rows)>=200:raise VoiceError('LIMIT_EXCEEDED','CSV: máximo 200 líneas')
            if None in row or not row['speaker'] or len(row['speaker'].strip())>100 or not row['speaker'].strip() or not row['text'] or row['language'] not in ('spanish','english'):raise VoiceError('INVALID_REQUEST','Fila inválida')
            list(segments(row['text']))
            id=row.get('line_id') or uid();check_id(id)
            if id in ids:raise VoiceError('INVALID_REQUEST','UUID duplicado en CSV')
            ids.add(id);rows.append(dict(id=id,speaker=row['speaker'],text=row['text'],language=row['language']))
        return rows
