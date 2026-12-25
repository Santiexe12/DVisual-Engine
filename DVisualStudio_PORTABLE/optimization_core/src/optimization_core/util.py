from __future__ import annotations
import hashlib, json, os, tempfile, time, math, shutil
from pathlib import Path, PurePosixPath
from contextlib import contextmanager
from .errors import OptimizationError, require

def sha(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def digest(value):return hashlib.sha256(canonical(value)).hexdigest()
def read(path):
    try:
        with open(path,encoding="utf-8-sig") as f:return json.load(f,parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (OSError,ValueError) as e:raise OptimizationError("JSON_INVALID",f"No se puede leer {Path(path).name}: {e}") from e
def write(path,value):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".opt-",dir=p.parent)
    try:
        with os.fdopen(fd,"wb") as f:f.write(canonical(value)+b"\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def safe(root,rel):
    root=Path(root).resolve();s=str(rel);q=PurePosixPath(s)
    require(bool(s) and not q.is_absolute() and ".." not in q.parts and "\\" not in s and ":" not in s and "\x00" not in s,
            "UNSAFE_PATH","Ruta relativa no permitida",path=s)
    p=root
    for part in q.parts:
        p=p/part
        require(not p.is_symlink(),"UNSAFE_PATH","No se siguen enlaces simbólicos",path=s)
    require(p.resolve().is_relative_to(root) and p.resolve()!=root,"UNSAFE_PATH","Ruta fuera de la raíz",path=s)
    return p
def inventory(root):
    root=Path(root);items=[]
    for p in sorted(root.rglob("*")):
        require(not p.is_symlink(),"UNSAFE_PATH","Enlace simbólico no permitido")
        if p.is_file():
            rel=p.relative_to(root).as_posix();safe(root,rel)
            items.append(dict(path=rel,sha256=sha(p),bytes=p.stat().st_size))
    return items
def verify(root,items):
    seen=set()
    for row in items:
        path=row["path"];require(path not in seen,"INVALID_MANIFEST","Ruta duplicada",path=path);seen.add(path)
        p=safe(root,path);require(p.is_file() and p.stat().st_size==row["bytes"] and sha(p)==row["sha256"],"HASH_MISMATCH","Archivo no coincide",path=path)
def copy_file(source,destination,cancelled=lambda:False):
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    with open(source,"rb") as src,open(destination,"wb") as dst:
        while True:
            checkpoint(cancelled);data=src.read(1024*1024)
            if not data:break
            dst.write(data)
def checkpoint(cancelled):
    if cancelled():raise OptimizationError("CANCELLED","Trabajo cancelado; no se publicó ningún resultado nuevo.")
@contextmanager
def lock(path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    # OS advisory lock releases on death. Never unlink the lock inode.
    f=open(path,"a+b")
    try:
        f.seek(0,2)
        if f.tell()==0:f.write(b"0");f.flush()
        f.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:raise OptimizationError("PROJECT_BUSY","Otro proceso está escribiendo en este proyecto.") from e
        yield
    finally:f.close()
def record_files(root,exclude=()):
    return [r for r in inventory(root) if r["path"] not in exclude]
def finite_number(v,lo,hi):
    return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi
