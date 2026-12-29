"""Install verified upstream artifacts into a NEW private runtime, never system Python."""
from __future__ import annotations
import argparse, hashlib, importlib.metadata, json, os, shutil, subprocess, sys, tarfile, tempfile, time, urllib.request, zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from dvisual_i18n import message
HOSTS={'github.com','files.pythonhosted.org','download.pytorch.org','download-r2.pytorch.org'}
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def valid(p,item):
    return p.is_file() and p.stat().st_size==item['size'] and digest(p)==item['sha256']
def file_name(item):
    n=item.get('filename',item.get('name'))
    if not n or n!=Path(n).name or '\\' in n or ':' in n:raise ValueError('Invalid artifact name')
    return n
def fetch(item,folder,cache=None,progress=lambda s:None):
    name=file_name(item); dest=folder/name
    if cache is not None:
        source=cache/name
        if not valid(source,item):raise ValueError('Caché local incompleta o dañada: '+name)
        # Do not copy large verified input files unnecessarily in developer mode.
        return source
    url=item['url'];u=urlparse(url)
    if u.scheme!='https' or u.hostname not in HOSTS or u.username or u.password:raise ValueError('Origen no permitido: '+url)
    for attempt in range(3):
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'DVisualEngine/0.31.0 dependency installer'})
            with urllib.request.urlopen(req,timeout=45) as response,dest.open('wb') as out:
                if urlparse(response.geturl()).scheme!='https':raise ValueError('Redirección insegura')
                got=0;last=0;start=time.monotonic();h=hashlib.sha256()
                while data:=response.read(1024*1024):
                    got+=len(data)
                    if got>item['size'] or time.monotonic()-start>1800:raise ValueError('Descarga superó el límite')
                    h.update(data);out.write(data)
                    if got-last>4*1024*1024 or got==item['size']:
                        last=got;progress(f'{name}: {got//1048576}/{item["size"]//1048576} MiB')
            if got!=item['size'] or h.hexdigest()!=item['sha256']:raise ValueError('SHA-256 o tamaño incorrecto: '+name)
            return dest
        except (OSError,ValueError) as e:
            dest.unlink(missing_ok=True)
            if attempt==2:raise RuntimeError('No se pudo verificar '+name) from e
            time.sleep(2**attempt)

def extract_ffmpeg(archive,folder,runtime,windows):
    # Only exact, verified archives; additionally reject unsafe archive paths.
    if windows:
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                p=PurePosixPath(entry.filename)
                if p.is_absolute() or '..' in p.parts or '\\' in entry.filename or ':' in entry.filename or (entry.external_attr>>16)&0o170000==0o120000:
                    raise ValueError('Ruta ZIP insegura')
            z.extractall(folder)
    else:
        with tarfile.open(archive) as t:t.extractall(folder,filter='data')
    dirs=list(folder.iterdir())
    if len(dirs)!=1 or not (dirs[0]/'bin').is_dir():raise ValueError('Estructura FFmpeg inesperada')
    ff=dirs[0];media=runtime/'media'
    if media.exists():raise ValueError('El runtime ya contiene FFmpeg')
    media.mkdir()
    shutil.move(str(ff/'bin'),str(media/'bin'))
    if (ff/'lib').is_dir() and not windows:shutil.move(str(ff/'lib'),str(media/'lib'))
    shutil.copy2(ff/'LICENSE.txt',media/'LICENSE.txt')
    exe=media/'bin'/('ffmpeg.exe' if windows else 'ffmpeg')
    # Existing runtime convention (both OS): media/bin; preserve all executable DLLs.
    result=subprocess.check_output([str(exe),'-version'],timeout=30,creationflags=0x08000000 if windows else 0)
    (media/'BUILD_CONFIGURATION.txt').write_bytes(result)

def publish_status(status, text):
    """Status is advisory. Windows readers/AV may briefly deny rename.
    Keep the actual installation and its integrity checks independent of UI updates.
    """
    temp = status.with_suffix('.tmp')
    try:
        for delay in (0.02, 0.05, 0.1, 0.2, None):
            try:
                temp.write_text(text, encoding='utf8')
                os.replace(temp, status)
                return True
            except OSError:
                if delay is None:
                    return False
                time.sleep(delay)
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass

def prepare(lock,root=ROOT,cache=None,status=None):
    runtime=root/'runtime';win=sys.platform=='win32'
    if lock['platform']!=('win32' if win else 'linux') or sys.version.split()[0]!=lock['python']:raise ValueError('Intérprete o plataforma no coincidente')
    if not Path(sys.executable).resolve().is_relative_to(runtime.resolve()):raise ValueError('Se necesita el intérprete privado en staging')
    def progress(s):
        s=message(s)
        print(s,flush=True)
        if status:
            publish_status(status, s)
    flags=0x08000000 if win else 0
    with tempfile.TemporaryDirectory(prefix='dv-upstream-',dir=root) as tmp:
        tmp=Path(tmp);wheelhouse=tmp/'wheels';wheelhouse.mkdir()
        wheel_paths=[]
        for i,item in enumerate(lock['wheels'],1):
            progress(f'Biblioteca {i}/{len(lock["wheels"])}: {item["name"]}')
            wheel_paths.append(fetch(item,wheelhouse,cache,progress))
        # Explicit local wheel paths and hashes; pip cannot request network or resolve different versions.
        req=tmp/'requirements.txt'
        req.write_text(''.join(f'{p.resolve().as_uri()} --hash=sha256:{item["sha256"]}\n' for p,item in zip(wheel_paths,lock['wheels'])),encoding='utf8')
        progress('Instalando bibliotecas verificadas. Puede tardar unos minutos.')
        base=[sys.executable,'-I','-B','-m','pip','--disable-pip-version-check']
        subprocess.run(base+['install','--no-index','--require-hashes','--no-deps','--no-compile','-r',str(req)],check=True,timeout=900,creationflags=flags)
        subprocess.run(base+['check'],check=True,timeout=120,creationflags=flags)
        # The new subprocess has fresh importlib.metadata paths after pip installation.
        expected={w['name']:w['version'] for w in lock['wheels']}
        code='import importlib.metadata as m,json; d=json.loads('+repr(json.dumps(expected))+'); assert all(m.version(k)==v for k,v in d.items())'
        subprocess.run([sys.executable,'-I','-B','-c',code],check=True,timeout=90,creationflags=flags)
        progress('Descargando y verificando FFmpeg.')
        ff=fetch(lock['native'][1],tmp,cache,progress)
        extract_ffmpeg(ff,tmp/'ffmpeg',runtime,win)
    # Remove generated scripts whose shebang points to a staging path; app calls Python directly.
    if not win:
        for p in (runtime/'bin').iterdir():
            if p.is_file() and not p.is_symlink():
                with p.open('rb') as f:line=f.readline(4096)
                if line.startswith(b'#!') and os.fsencode(root) in line:p.unlink()
    (runtime/'BUNDLE.json').write_text(json.dumps(lock,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    progress('Inventariando entorno privado.')
    count=0
    with (root/'RUNTIME_SHA256.txt').open('w',encoding='utf8',newline='\n') as out:
        for p in sorted(runtime.rglob('*')):
            if p.is_file():
                if not p.resolve().is_relative_to(runtime.resolve()):raise ValueError('Enlace fuera del runtime')
                out.write(f'{digest(p)}  {p.relative_to(root).as_posix()}\n');count+=1
    if count<100:raise ValueError('Runtime incompleto')
    progress(f'Entorno privado preparado: {count} archivos.')
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--cache',type=Path,help='SOLO desarrollo: caché verificada');ap.add_argument('--status',type=Path)
    a=ap.parse_args()
    lock=json.loads((ROOT/'desktop'/('online-windows.json' if sys.platform=='win32' else 'online-linux.json')).read_text(encoding='utf8'))
    prepare(lock,cache=a.cache,status=a.status)
