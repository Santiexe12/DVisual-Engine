import hashlib,json,os,sys
from pathlib import Path
from .protocol import VoiceError
ROOT=Path(__file__).resolve().parents[1]
CATALOG=json.loads((ROOT/'models.json').read_text(encoding='utf8'))

def home():
    return Path(os.environ.get('LOCALAPPDATA',Path.home()))/'DVisualDesktop'
def cache():
    return home()/'voice'/'models'
def bundled():
    from bundled_runtime import active
    return active()
def runtime():
    if bundled():
        from bundled_runtime import RUNTIME
        return RUNTIME
    return home()/'envs'/'voice'
def python_path():
    if bundled():
        from bundled_runtime import python
        return python()
    return runtime()/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
def model(mid):
    if mid not in CATALOG:raise VoiceError('MODEL_INVALID','Modelo no incluido en catálogo')
    return CATALOG[mid]
def model_dir(mid,base=None):
    model(mid);return (Path(base) if base is not None else cache())/mid
def file_digest(path,algorithm='sha256'):
    path=Path(path);h=hashlib.sha1() if algorithm=='git-sha1' else hashlib.sha256()
    if algorithm=='git-sha1':h.update(f'blob {path.stat().st_size}\0'.encode())
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def valid(path,artifact,deep=True):
    try:return path.is_file() and not path.is_symlink() and path.stat().st_size==artifact['size'] and (not deep or file_digest(path,artifact['algorithm'])==artifact['hash'])
    except OSError:return False
def available(mid,base=None,deep=False):
    folder=model_dir(mid,base)
    return all(valid(folder/a['path'],a,deep) for a in model(mid)['files'])
def fingerprint(mid,voice):
    m=model(mid)
    if voice not in m['voices']:raise VoiceError('INVALID_VOICE','La voz no pertenece al modelo')
    return hashlib.sha256('|'.join(a['hash'] for a in m['files'] if a['path'] in ('model.safetensors','tokenizer.json',f'embeddings/{voice}.safetensors')).encode()).hexdigest()
