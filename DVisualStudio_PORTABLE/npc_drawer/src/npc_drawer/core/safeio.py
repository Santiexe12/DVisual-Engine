"""Local-only source snapshots, checked archives/XML/data and atomic fs operations."""
from __future__ import annotations
from pathlib import Path,PurePosixPath,PureWindowsPath
import hashlib, json, math, os, re, shutil, stat, tempfile, unicodedata, zipfile, urllib.parse, xml.etree.ElementTree as ET
import numpy as np
from .errors import NDError,check,diag,Limits,Job

def safe_name(s):
    check(isinstance(s,str) and 0<len(s)<=1024 and "\\" not in s and not any(ord(c)<32 for c in s),
          "UNSAFE_PATH","Ruta inválida")
    check(s==unicodedata.normalize("NFC",s),"UNSAFE_PATH","Nombre Unicode no canónico")
    p=PurePosixPath(s);w=PureWindowsPath(s)
    check(not p.is_absolute() and not w.drive and not w.root and not ":" in s and
          all(x not in ("",".","..") and not x.endswith((" ",".")) and not PureWindowsPath(x).is_reserved() for x in s.split("/")),
          "UNSAFE_PATH","Ruta absoluta/traversal/reservada",path=s)
    return p

def linklike(p):
    st=p.lstat()
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st,"st_file_attributes",0)&0x400)

def inside(root,rel,exist=True):
    q=safe_name(rel);root=Path(root)
    p=root
    for part in q.parts:
        p=p/part
        if p.exists() or p.is_symlink():
            check(not linklike(p),"UNSAFE_PATH","Enlace/junction no permitido",path=rel)
        elif exist:raise NDError("MISSING_SOURCE","Referencia local ausente",path=rel)
    check(p.resolve().is_relative_to(root.resolve()),"UNSAFE_PATH","Escape de raíz")
    return p

def digest_file(path,job=None):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        while b:=f.read(1024*1024):
            if job:job.check()
            h.update(b)
    return h.hexdigest()

def canonical(data):
    try:return json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
    except (ValueError,TypeError,OverflowError) as ex:raise NDError("BAD_JSON","Datos JSON no serializables/finitos") from ex

def unique_pairs(pairs):
    out={}
    for k,v in pairs:
        check(k not in out,"BAD_JSON","Clave duplicada",key=k);out[k]=v
    return out

def depth_check(x,limits):
    stack=[(x,0)];n=0
    while stack:
        v,d=stack.pop();n+=1
        check(d<=limits.hierarchy and n<=max(limits.cells*8,limits.nodes*16),"DATA_LIMIT","Estructura demasiado profunda/grande")
        if isinstance(v,dict):stack.extend((a,d+1) for a in v.values())
        elif isinstance(v,list):stack.extend((a,d+1) for a in v)
        elif type(v)==float:check(math.isfinite(v),"BAD_NUMBER","Número no finito")
        elif type(v)==int:check(abs(v)<=2**63-1,"BAD_NUMBER","Entero fuera de rango")

def load_json_bytes(raw,limits):
    check(len(raw)<=min(limits.expanded_bytes,96*1024**2),"DATA_LIMIT","JSON demasiado grande")
    # JSON object lists can cost many times input; conservative guard before parsing.
    limits.mem(len(raw)*5+1024*1024,"JSON")
    try:
        d=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique_pairs,
            parse_constant=lambda x: (_ for _ in ()).throw(NDError("BAD_NUMBER","Número JSON no finito")))
        depth_check(d,limits);return d
    except (UnicodeError,json.JSONDecodeError,RecursionError,OverflowError) as exc:raise NDError("BAD_JSON","JSON inválido") from exc

def read_json_file(path,limits):
    p=Path(path);n=p.stat().st_size
    check(n<=min(limits.expanded_bytes,96*1024**2),"DATA_LIMIT","JSON demasiado grande")
    limits.mem(n*5+1024*1024,"JSON")
    return load_json_bytes(p.read_bytes(),limits)

def load_xml(raw,limits):
    check(len(raw)<=min(limits.expanded_bytes,32*1024**2),"DATA_LIMIT","XML demasiado grande")
    limits.mem(len(raw)*9+1024*1024,"XML")
    try:s=raw.decode("utf-8-sig")
    except UnicodeError as exc:raise NDError("BAD_XML","Solo XML UTF-8 local") from exc
    check("\x00" not in s and not re.search(r"<!\s*(DOCTYPE|ENTITY)",s,re.I),"XML_UNSAFE","DTD/entidades XML prohibidas")
    try:root=ET.fromstring(s)
    except ET.ParseError as exc:raise NDError("BAD_XML","XML malformado") from exc
    n=0;stack=[(root,0)]
    while stack:
        e,d=stack.pop();n+=1;check(d<=limits.hierarchy and n<=limits.nodes,"DATA_LIMIT","XML excede profundidad/nodos")
        stack.extend((c,d+1) for c in e)
    return root

def atomic_write(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".write-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        if os.name!="nt":
            d=os.open(path.parent,os.O_RDONLY)
            try:os.fsync(d)
            finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def zip_extract(path,dest,limits,job):
    try:
        with zipfile.ZipFile(path) as z:
            entries=z.infolist();check(len(entries)<=limits.files,"ARCHIVE_LIMIT","Demasiadas entradas ZIP")
            names=set();files=set();dirs=set();prefixes={};total=0
            for info in entries:
                raw=info.filename.rstrip("/");p=safe_name(raw);key=p.as_posix().casefold()
                check(key not in names,"ARCHIVE_PATH","Entradas duplicadas o colisión case-insensitive",path=raw)
                names.add(key)
                for ancestor in [p,*p.parents]:
                    name=ancestor.as_posix()
                    if name==".":continue
                    fold=name.casefold();check(prefixes.setdefault(fold,name)==name,"ARCHIVE_PATH","Directorios ambiguos por mayúsculas",path=raw)
                mode=(info.external_attr>>16)&0o170000
                check(mode in (0,stat.S_IFREG,stat.S_IFDIR) and not (info.external_attr&0x400) and not info.flag_bits&1,
                      "ARCHIVE_PATH","Enlace/archivo especial/cifrado prohibido")
                if info.is_dir():dirs.add(key)
                else:files.add(key)
                total+=info.file_size
                check(total<=limits.expanded_bytes and info.file_size<=limits.expanded_bytes and
                    (not info.file_size or info.file_size/max(1,info.compress_size)<=limits.compression_ratio),
                    "ARCHIVE_LIMIT","ZIP excede presupuesto o ratio")
            for key in names:
                check(not any(str(p) in files for p in PurePosixPath(key).parents if str(p)!="."),"ARCHIVE_PATH","Archivo coincide con directorio")
            for i,info in enumerate(entries):
                job.step("extract",i,len(entries));p=inside(dest,info.filename.rstrip("/"),False)
                if info.is_dir():p.mkdir(parents=True,exist_ok=True);continue
                p.parent.mkdir(parents=True,exist_ok=True)
                n=0
                with z.open(info) as src,open(p,"xb") as f:
                    while block:=src.read(1024*1024):
                        job.check();n+=len(block);check(n<=info.file_size,"ARCHIVE_LIMIT","Tamaño ZIP inconsistente");f.write(block)
                check(n==info.file_size,"ARCHIVE_CORRUPT","Archivo ZIP truncado")
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError) as exc:raise NDError("ARCHIVE_CORRUPT","ZIP inválido/no soportado") from exc

class Sources:
    """Snapshot only files actually consumed; external references must stay within selected root."""
    def __init__(self,path,limits,job,member=None):
        self.limits=limits;self.job=job;self.tmp=tempfile.TemporaryDirectory(prefix="dv-npc-source-")
        self.stage=Path(self.tmp.name)/"source";self.stage.mkdir();self.records={};self.case={};self.prefixes={};self.total=0;self.warnings=[]
        try:
            p=Path(os.path.abspath(path));check(p.is_file() and not linklike(p),"MISSING_SOURCE","Seleccione archivo local regular")
            check(p.stat().st_size<=limits.input_bytes,"INPUT_LIMIT","Entrada supera presupuesto; aumente límite conscientemente")
            if p.stat().st_size>=256*1024**2:self.warnings.append(diag("LARGE_INPUT","Archivo de al menos 256 MiB"))
            if p.suffix.lower()==".zip":
                check(member is not None,"ARCHIVE_MEMBER","Seleccione miembro principal de ZIP mediante --member")
                unpack=Path(self.tmp.name)/"unpack";unpack.mkdir();zip_extract(p,unpack,limits,job)
                self.root=unpack;self.main=safe_name(member).as_posix()
            else:
                self.root=p.parent;self.main=safe_name(p.name).as_posix()
            self.get(self.main)
        except BaseException:self.close();raise
    def resolve(self,owner,uri):
        check(isinstance(uri,str) and len(uri)<=1024,"UNSAFE_PATH","URI inválida")
        try:uri=urllib.parse.unquote(uri,errors="strict")
        except UnicodeError as exc:raise NDError("UNSAFE_PATH","Escape URI inválido") from exc
        check(not urllib.parse.urlsplit(uri).scheme and not uri.startswith("//") and "?" not in uri and "#" not in uri,"REMOTE_URI","URI externa/remota prohibida",uri=uri)
        rel=safe_name(uri).as_posix()
        parent=PurePosixPath(owner).parent
        return (parent/PurePosixPath(rel)).as_posix()
    def get(self,rel):
        rel=safe_name(rel).as_posix()
        if rel in self.records:return self.stage/rel
        key=rel.casefold();check(key not in self.case,"UNSAFE_PATH","Colisión case-insensitive")
        for ancestor in [PurePosixPath(rel),*PurePosixPath(rel).parents]:
            name=ancestor.as_posix()
            if name==".":continue
            check(self.prefixes.setdefault(name.casefold(),name)==name,"UNSAFE_PATH","Directorios ambiguos por mayúsculas")
        p=inside(self.root,rel)
        check(p.is_file(),"MISSING_SOURCE","Referencia debe ser archivo")
        st=p.stat();size=st.st_size;check(len(self.records)<self.limits.files and self.total+size<=self.limits.input_bytes,
                                    "INPUT_LIMIT","Total de archivos excede presupuesto")
        dst=self.stage/rel;dst.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256();n=0
        with open(p,"rb") as f,open(dst,"xb") as out:
            while b:=f.read(1024*1024):
                self.job.check();n+=len(b);check(n<=size,"SOURCE_CHANGED","Fuente cambió durante lectura");h.update(b);out.write(b)
        now=p.stat();check(n==size and now.st_mtime_ns==st.st_mtime_ns and now.st_size==size,"SOURCE_CHANGED","Fuente cambió durante lectura")
        self.total+=n;self.case[key]=rel;self.records[rel]={"name":rel,"sha256":h.hexdigest(),"bytes":n}
        return dst
    def ref(self,owner,uri):return self.get(self.resolve(owner,uri))
    def bytes(self,rel):
        p=self.get(rel);self.limits.mem(p.stat().st_size*2,"lectura local");return p.read_bytes()
    def json(self,rel):return load_json_bytes(self.bytes(rel),self.limits)
    def xml(self,rel):return load_xml(self.bytes(rel),self.limits)
    def fingerprint(self,options,version):
        return hashlib.sha256(canonical({"files":sorted(self.records.values(),key=lambda r:r["name"]), "options":options,"importer":version})).hexdigest()
    def close(self):self.tmp.cleanup()

def load_array(path,limits):
    # Read header independently before mmap; object/structured dtypes and wild sizes prohibited.
    try:
        with open(path,"rb") as f:
            ver=np.lib.format.read_magic(f)
            check(ver in ((1,0),(2,0)),"ARRAY_FORMAT","Versión NPY no permitida")
            read=np.lib.format.read_array_header_1_0 if ver==(1,0) else np.lib.format.read_array_header_2_0
            shape,fortran,dtype=read(f,max_header_size=8192);offset=f.tell()
        check(not fortran and dtype.kind in "fiub" and dtype.itemsize<=8 and len(shape)<=3 and all(0<=x<=max(limits.vertices,limits.triangles,limits.cells) for x in shape),"ARRAY_FORMAT","Array inválido")
        size=math.prod(shape)*dtype.itemsize
        check(size<=limits.expanded_bytes and offset+size==Path(path).stat().st_size,"ARRAY_FORMAT","Longitud NPY incoherente")
        return np.load(path,mmap_mode="r",allow_pickle=False,max_header_size=8192)
    except (ValueError,OSError,EOFError) as exc:
        if isinstance(exc,NDError):raise
        raise NDError("ARRAY_FORMAT","NPY inválido") from exc
