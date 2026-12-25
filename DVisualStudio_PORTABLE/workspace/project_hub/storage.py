"""Bounded JSON, local path policy, OS-owned cross-process locks and atomic files."""
from __future__ import annotations
import contextlib
import hashlib
import json
import math
import os
import re
import stat
import tempfile
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

MAX_JSON = 8 * 1024 * 1024
MAX_RECORDS = 2048
MAX_MEMBERS = 256
MAX_STRING = 4096
BLOCK = 1024 * 1024
RESERVED = re.compile(r"(?i)^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?$")
HASH = re.compile(r"^[0-9a-f]{64}$")

class HubError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

def require(condition, code, message):
    if not condition:
        raise HubError(code, message)

def utc():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")

def identifier(value=None):
    if value is None:
        return str(uuid.uuid4())
    try:
        require(isinstance(value, str) and str(uuid.UUID(value)) == value,
                "INVALID_SCHEMA", "Identificador UUID inválido")
    except (ValueError, TypeError, AttributeError) as exc:
        raise HubError("INVALID_SCHEMA", "Identificador UUID inválido") from exc
    return value

def string(value, limit=MAX_STRING, nullable=False):
    if nullable and value is None:
        return
    require(isinstance(value, str) and 0 < len(value) <= limit and not any(ord(c)<32 for c in value),
            "INVALID_SCHEMA", "Cadena inválida")

def integer(value, low=0, high=2**63-1):
    require(type(value) is int and low <= value <= high, "INVALID_SCHEMA", "Entero fuera de rango")

def keys(data, expected):
    require(type(data) is dict and set(data) == set(expected), "INVALID_SCHEMA", "Campos del contrato inválidos")

def _pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "INVALID_SCHEMA", "Clave JSON duplicada")
        result[key] = value
    return result

def _tree(value, depth=0):
    require(depth <= 20, "INVALID_SCHEMA", "JSON demasiado profundo")
    if type(value) is dict:
        require(len(value) <= MAX_RECORDS, "INVALID_SCHEMA", "Demasiados campos")
        for key, child in value.items():
            string(key)
            _tree(child, depth+1)
    elif type(value) is list:
        require(len(value) <= MAX_RECORDS, "INVALID_SCHEMA", "Demasiados registros")
        for child in value:
            _tree(child, depth+1)
    elif type(value) is str:
        require(len(value) <= MAX_STRING, "INVALID_SCHEMA", "Cadena demasiado larga")
    elif type(value) is float:
        require(math.isfinite(value), "INVALID_SCHEMA", "Número no finito")
    elif type(value) is int:
        require(abs(value)<2**63, "INVALID_SCHEMA", "Número fuera de rango")
    else:
        require(value is None or type(value) is bool, "INVALID_SCHEMA", "Tipo JSON inválido")

def decode(raw):
    require(len(raw) <= MAX_JSON, "INVALID_SCHEMA", "Metadatos demasiado grandes")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Número no finito")))
        _tree(data)
        return data
    except (RecursionError, UnicodeError, ValueError) as exc:
        if isinstance(exc, HubError):
            raise
        raise HubError("INVALID_SCHEMA", "JSON inválido") from exc

def encode(data):
    _tree(data)
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",",":")).encode("utf-8")
    require(len(raw) <= MAX_JSON, "INVALID_SCHEMA", "Metadatos demasiado grandes")
    return raw

def read(path):
    path = local(path)
    try:
        with path.open("rb") as f:
            return decode(f.read(MAX_JSON+1))
    except FileNotFoundError as exc:
        raise HubError("MISSING_RESOURCE", "Metadatos ausentes") from exc

def component(part):
    require(part not in ("", ".", "..") and len(part)<=255 and not part.endswith((".", " "))
            and not RESERVED.fullmatch(part) and not any(ord(c)<32 or c in '<>:"|?*\\/' for c in part),
            "UNSAFE_PATH", "Componente de ruta no permitido")
    require(unicodedata.normalize("NFC",part)==part, "UNSAFE_PATH", "Nombre Unicode ambiguo")

def relative(value):
    string(value)
    require(not value.startswith("/") and "\\" not in value, "UNSAFE_PATH", "Ruta relativa inválida")
    parts=value.split("/")
    for part in parts:
        component(part)
    return PurePosixPath(value)

def local(path):
    raw=os.fspath(path)
    require(isinstance(raw,str) and len(raw)<=MAX_STRING and not raw.startswith(("//","\\\\")),
            "UNSAFE_PATH", "Ruta de red o dispositivo no permitida")
    p=Path(raw)
    require(p.is_absolute(), "UNSAFE_PATH", "Selecciona una ruta local absoluta")
    require(not any(x in (".","..") for x in re.split(r"[/\\]",raw)), "UNSAFE_PATH", "Ruta con navegación relativa")
    for part in p.parts[1:]:
        component(part)
    # Reject links/reparse points before resolution, including in ancestors.
    for candidate in reversed((p,*p.parents)):
        try:
            info=candidate.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info,"st_file_attributes",0)&0x400,
                "UNSAFE_PATH", "No se permiten enlaces ni puntos de reanálisis")
    return p

def location(root,path,external=False):
    root=local(root);p=local(path)
    if p==root:
        return {"scope":"root","path":""}
    if p.is_relative_to(root):
        return {"scope":"relative","path":p.relative_to(root).as_posix()}
    require(external,"UNSAFE_PATH","Confirma la referencia externa")
    return {"scope":"external","path":str(p)}

def resolve(root,loc):
    keys(loc,("scope","path"))
    if loc["scope"]=="root":
        require(loc["path"]=="","INVALID_SCHEMA","Raíz inválida")
        return local(root)
    if loc["scope"]=="relative":
        return local(Path(root).joinpath(*relative(loc["path"]).parts))
    require(loc["scope"]=="external","INVALID_SCHEMA","Tipo de ruta inválido")
    return local(loc["path"])

def fingerprint(path, cancel=None):
    p=local(path)
    try:
        before=p.stat()
        require(stat.S_ISREG(before.st_mode),"INVALID_FORMAT","Se requiere un archivo regular")
        h=hashlib.sha256();count=0
        with p.open("rb") as f:
            require(os.path.samestat(before,os.fstat(f.fileno())),"REVISION_CONFLICT","Archivo sustituido")
            for block in iter(lambda:f.read(BLOCK),b""):
                require(not cancel or not cancel(),"CANCELLED","Operación cancelada")
                count+=len(block);h.update(block)
            closed=os.fstat(f.fileno())
        after=local(p).stat()
        def signature(x):return x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns,x.st_ctime_ns
        require(signature(before)==signature(closed)==signature(after) and count==before.st_size,
                "REVISION_CONFLICT","Archivo modificado mientras se verificaba")
        return {"bytes":count,"sha256":h.hexdigest()}
    except FileNotFoundError as exc:
        raise HubError("MISSING_RESOURCE","Archivo ausente") from exc

@contextlib.contextmanager
def lock(path, timeout=2.0):
    path=local(path);path.parent.mkdir(parents=True,exist_ok=True)
    end=time.monotonic()+timeout
    with path.open("a+b") as f:
        if os.name=="nt":
            import msvcrt
            if not f.tell():
                f.write(b"\0");f.flush()
            def acquire():f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            def release():f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            def acquire():fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            def release():fcntl.flock(f.fileno(),fcntl.LOCK_UN)
        while True:
            try:acquire();break
            except OSError as exc:
                if time.monotonic()>=end:raise HubError("LOCK_BUSY","Otro proceso está escribiendo") from exc
                time.sleep(.04)
        try:yield
        finally:release()

def sync_dir(path):
    if os.name!="nt":
        fd=os.open(path,os.O_RDONLY|getattr(os,"O_DIRECTORY",0))
        try:os.fsync(fd)
        finally:os.close(fd)

def atomic(path,data,validator=lambda x:None):
    path=local(path);path.parent.mkdir(parents=True,exist_ok=True)
    raw=encode(data);validator(decode(raw))
    fd,name=tempfile.mkstemp(prefix=".dv-",suffix=".tmp",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
        for attempt in range(4):
            try:os.replace(name,local(path));break
            except PermissionError as exc:
                if attempt==3:raise HubError("IO_ERROR","Archivo ocupado; vuelve a intentar") from exc
                time.sleep(.05*(attempt+1))
        sync_dir(path.parent)
    finally:Path(name).unlink(missing_ok=True)

def home():
    return local(Path(os.environ.get("LOCALAPPDATA",Path.home())).absolute()/"DVisualDesktop")

class Document:
    """CAS for a validated, versioned metadata record."""
    def __init__(self,path,validator):
        self.path=local(path);self.validator=validator
    def load(self):
        data=read(self.path);self.validator(data);return data
    def create(self,data):
        with lock(self.path.with_suffix(".lock")):
            require(not self.path.exists(),"REVISION_CONFLICT","Los metadatos ya existen")
            atomic(self.path,data,self.validator)
        return data
    def change(self,revision,mutator):
        with lock(self.path.with_suffix(".lock")):
            data=self.load()
            require(data["revision"]==revision,"REVISION_CONFLICT","Actualiza la revisión antes de escribir")
            mutator(data);data["revision"]+=1;data["updated_utc"]=utc()
            atomic(self.path,data,self.validator)
        return data
