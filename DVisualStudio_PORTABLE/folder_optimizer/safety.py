"""Path and identity gates. POSIX uses anchored dir_fds, Windows guards ancestors."""
from __future__ import annotations
import os,stat,re,contextlib,sys,ctypes
from pathlib import Path,PurePosixPath
from .models import FOError,require
INSTALL=Path(__file__).resolve().parent.parent
REPARSE=0x400
RESERVED=re.compile(r"(?i)^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?$")
PROTECTED_DIRS={".git",".hg",".svn",".venv","venv","node_modules","__pycache__", "folder_optimizer", ".folder_optimizer", ".dvisual-folder-optimizer"}
PROTECTED_NAMES={"project.godot","export_presets.cfg","suite_manifest.json","project.json","editor.json","pyproject.toml","requirements.lock","package-lock.json","package.json","setup.cfg","setup.py","cargo.toml","cargo.lock","cmakelists.txt","id_rsa","id_ed25519","credentials","credentials.json","secrets.json","config.json","settings.json","desktop.ini"}
SECRET=re.compile(r"(?i)(^|[._ -])(secret[s]?|credential[s]?|password[s]?|passwd|token[s]?|api[_-]?key|private[_-]?key)([._ -]|$)")
def link(st):return stat.S_ISLNK(st.st_mode) or bool(getattr(st,"st_file_attributes",0)&REPARSE)
def kind(st):
    if link(st):return "reparse" if getattr(st,"st_file_attributes",0)&REPARSE else "symlink"
    if stat.S_ISREG(st.st_mode):return "file"
    if stat.S_ISDIR(st.st_mode):return "directory"
    return "special"
def identity(st):
    return dict(size=st.st_size,mtime=st.st_mtime_ns,device=st.st_dev,inode=st.st_ino,nlink=st.st_nlink,kind=kind(st))
def same(st,expected,*,nlink=None):
    return kind(st)==expected["kind"] and st.st_size==expected["size"] and st.st_mtime_ns==expected["mtime"] and st.st_dev==expected["device"] and (not expected["inode"] or st.st_ino==expected["inode"]) and st.st_nlink==(expected["nlink"] if nlink is None else nlink)
def mount_paths():
    paths=set()
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/self/mountinfo",encoding="utf-8") as f:
                for line in f:
                    v=line.split()[4]
                    v=re.sub(r"\\([0-7]{3})",lambda m:chr(int(m.group(1),8)),v)
                    paths.add(v)
        except (OSError,IndexError):pass
    return paths
def is_mount(p,known=None):
    return os.path.ismount(p) or str(p) in (mount_paths() if known is None else known)
def dir_identity(st):return dict(device=st.st_dev,inode=st.st_ino)
def same_dir(st,x):return kind(st)=="directory" and st.st_dev==x["device"] and st.st_ino==x["inode"]
def protected(rel):
    p=PurePosixPath(rel);parts=[x.casefold() for x in p.parts];n=parts[-1] if parts else ""
    if any(x in PROTECTED_DIRS or x==".godot" or x.startswith(".fo-stage-") or x.startswith(".fo-") for x in parts):return "directorio interno/protegido"
    if n in PROTECTED_NAMES or n==".env" or n.startswith(".env.") or n.endswith((".pem",".key",".pfx",".p12",".kdbx",".sqlite",".sqlite3",".db-wal",".db-shm",".blend",".psd",".kra",".aep",".uproject",".unity",".sln",".csproj",".godot",".tscn",".tres",".gd",".uid",".import")) or SECRET.search(n):return "configuración, clave o credencial protegida"
    if any(x in (".ssh",".aws",".azure",".gnupg") for x in parts):return "directorio sensible"
    return None
def safe_rel(value):
    require(isinstance(value,str) and bool(value),"PATH","Ruta relativa vacía")
    require(not value.startswith(("/", "\\")) and "\\" not in value and ":" not in value and not any(ord(x)<32 or ord(x)==127 or x in '<>"|?*' for x in value),"PATH","Ruta relativa no portable")
    parts=value.split("/")
    require(all(x not in ("",".","..") and not x.endswith(("."," ")) and not RESERVED.fullmatch(x) for x in parts),"PATH","Componente de ruta inseguro o reservado")
    return tuple(parts)
def absolute(path):
    raw=os.fspath(path);p=Path(raw)
    if not p.is_absolute():p=Path.cwd()/p
    require(".." not in p.parts,"PATH","No se admite .. en raíz")
    if os.name=="nt":
        require(not str(p).startswith(("\\\\","//")),"PATH","UNC/dispositivo no soportado en escritura FO1")
        require(all(":" not in x and not RESERVED.fullmatch(x) for x in p.parts[1:]),"PATH","ADS/dispositivo no permitido")
    return p
def ancestors(p):
    return list(reversed(p.parents))+[p]
def checked_dir(path,create=False):
    p=absolute(path)
    if create and os.name=="posix" and hasattr(os,"O_NOFOLLOW") and os.mkdir in os.supports_dir_fd:
        fd=os.open(p.anchor,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            for part in p.parts[1:]:
                try:n=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                except FileNotFoundError:
                    try:os.mkdir(part,mode=0o700,dir_fd=fd);os.fsync(fd)
                    except FileExistsError:pass
                    n=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                os.close(fd);fd=n
            ident=dir_identity(os.fstat(fd))
            for x in ancestors(p):require(kind(x.lstat())=="directory","PATH","Ancestro enlazado")
            require(dir_identity(p.lstat())==ident,"PATH","Directorio cambió")
        finally:os.close(fd)
        return p
    for x in ancestors(p):
        try:s=x.lstat()
        except FileNotFoundError:
            if not create:raise
            x.mkdir();s=x.lstat()
        require(kind(s)=="directory","PATH","Ancestro no es directorio real")
    return p
def overlaps(a,b):return a==b or a.is_relative_to(b) or b.is_relative_to(a)
def protected_root(p,allow_state=False):
    parts=[x.casefold() for x in Path(p).parts[1:]]
    dirs=PROTECTED_DIRS|{".godot",".ssh",".aws",".azure",".gnupg"}
    if allow_state:dirs=dirs-{"folder_optimizer",".folder_optimizer",".dvisual-folder-optimizer"}
    return any(x in dirs or x.startswith(".fo-stage-") or x in (".env",) for x in parts)
def guard_root_path(p,state=None,*,allow_state=False):
    p=absolute(p)
    require(p!=Path(p.anchor) and p!=Path.home() and not Path.home().is_relative_to(p),"CRITICAL_ROOT","Raíz de volumen/hogar demasiado amplia para escritura")
    require(not overlaps(p,INSTALL),"CRITICAL_ROOT","Instalación de Studio protegida")
    require(not protected_root(p,allow_state),"CRITICAL_ROOT","Raíz dentro de directorio protegido")
    if os.name=="nt":
        system=[Path(v) for k in ("SystemRoot","ProgramFiles","ProgramFiles(x86)","ProgramData") if (v:=os.environ.get(k))]
    else:
        system=[Path(x) for x in ("/etc","/usr","/bin","/sbin","/lib","/lib64","/boot","/proc","/sys","/dev","/run","/var/lib","/var/log","/opt")]
        require(p not in (Path("/tmp"),Path("/var/tmp")),"CRITICAL_ROOT","Carpeta temporal de sistema demasiado amplia")
    require(not any(overlaps(p,x) for x in system),"CRITICAL_ROOT","Directorio de sistema protegido")
    if state and not allow_state:require(not overlaps(p,state),"CRITICAL_ROOT","Datos internos/cuarentena protegidos")
    return p
def writable_root(p,state=None,*,allow_state=False):
    p=guard_root_path(p,state,allow_state=allow_state)
    return checked_dir(p)
def stat_root(p):return dir_identity(checked_dir(p).lstat())
def check_identity(st,expected,nlink=None):
    require(same(st,expected,nlink=nlink) and st.st_ino!=0,"CHANGED","Identidad, tamaño, mtime, enlaces o tipo cambiaron")
def inspect_chain(root,rel,*,create=False,root_id=None,record=None):
    """Planning/checking only. Reject reparse and mounted children; missing suffix allowed."""
    root=checked_dir(root);rid=dir_identity(root.lstat())
    if root_id:require(rid==root_id,"ROOT_CHANGED","Raíz cambió")
    parts=safe_rel(rel);cur=root
    for part in parts[:-1]:
        cur=cur/part
        try:st=cur.lstat()
        except FileNotFoundError:
            if create:cur.mkdir();st=cur.lstat()
            else:return root.joinpath(*parts)
        require(kind(st)=="directory" and st.st_dev==rid["device"] and not is_mount(cur),"PATH","Ancestro enlazado, montaje o no directorio")
    return root.joinpath(*parts)

POSIX=os.name=="posix" and hasattr(os,"O_NOFOLLOW") and os.open in os.supports_dir_fd and os.link in os.supports_dir_fd and os.unlink in os.supports_dir_fd

class Parent:
    """Keep parent directory anchored; revalidate its path before each mutation."""
    def __init__(self,root,relative,root_id,create=False):
        self.root=absolute(root);self.parts=safe_rel(relative);self.root_id=root_id;self.create=create;self.fd=None;self.stack=contextlib.ExitStack()
        self.path=self.root.joinpath(*self.parts[:-1]);self.name=self.parts[-1];self.created=[]
    def __enter__(self):
        try:
            # Hold even the root's absolute ancestors, not an untrusted resolved string.
            if POSIX:
                fd=os.open(self.root.anchor,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                self.stack.callback(os.close,fd)
                for part in self.root.parts[1:]:
                    fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);self.stack.callback(os.close,fd)
                require(same_dir(os.fstat(fd),self.root_id),"ROOT_CHANGED","Raíz cambió")
                for index,part in enumerate(self.parts[:-1]):
                    try:n=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                    except FileNotFoundError:
                        if not self.create:raise
                        require(not any(x.casefold()==part.casefold() for x in os.listdir(fd)),"COLLISION","Ancestro de destino con case collision")
                        try:os.mkdir(part,dir_fd=fd);self.created.append("/".join(self.parts[:index+1]))
                        except FileExistsError:pass
                        n=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.fsync(fd)
                    self.stack.callback(os.close,n);fd=n
                    require(os.fstat(fd).st_dev==self.root_id["device"],"PATH","Montaje no permitido")
                self.fd=fd;self.parent_identity=dir_identity(os.fstat(fd))
                self.recheck()
            elif os.name=="nt":
                for p in ancestors(self.root):self._guard_win(p)
                require(same_dir(self.root.lstat(),self.root_id),"ROOT_CHANGED","Raíz cambió")
                cur=self.root
                for index,part in enumerate(self.parts[:-1]):
                    cur=cur/part
                    if self.create:
                        require(not any(x.casefold()==part.casefold() and x!=part for x in os.listdir(cur.parent)),"COLLISION","Ancestro de destino con case collision")
                        try:cur.mkdir();self.created.append("/".join(self.parts[:index+1]))
                        except FileExistsError:pass
                    self._guard_win(cur)
                    require(cur.lstat().st_dev==self.root_id["device"] and not is_mount(cur),"PATH","Montaje no permitido")
                self.parent_identity=dir_identity(self.path.lstat())
            else:raise FOError("PLATFORM","Sin primitivas seguras para mutar")
            return self
        except BaseException:self.stack.close();raise
    def _guard_win(self,p):
        # Reject reparse (including junctions), hold directory handle without share-delete.
        from ctypes import wintypes as w
        k=ctypes.WinDLL("kernel32",use_last_error=True)
        open_=k.CreateFileW;open_.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE];open_.restype=w.HANDLE
        close=k.CloseHandle;close.argtypes=[w.HANDLE];close.restype=w.BOOL
        s=p.lstat();require(kind(s)=="directory","PATH","Ancestro reparse/no directorio")
        handle=open_(str(p),0x80,3,None,3,0x02200000,None)
        if handle==ctypes.c_void_p(-1).value:raise OSError(ctypes.get_last_error(),"No se pudo inmovilizar ancestro")
        self.stack.callback(close,handle)
        require(kind(p.lstat())=="directory" and dir_identity(p.lstat())==dir_identity(s),"PATH","Ancestro cambió")
    def __exit__(self,*args):self.stack.close()
    def recheck(self):
        p=inspect_chain(self.root,"/".join(self.parts),root_id=self.root_id)
        require(p.parent==self.path and same_dir(self.path.lstat(),self.parent_identity),"PATH","Ancestro cambió")
    def full(self,name=None):return self.path/(name or self.name)
    def lstat(self,name=None):
        n=name or self.name
        return os.stat(n,dir_fd=self.fd,follow_symlinks=False) if self.fd is not None else self.full(n).lstat()
    def exists(self,name=None):
        try:self.lstat(name);return True
        except FileNotFoundError:return False
    def open(self,name=None,flags=os.O_RDONLY,mode=0o600):
        self.recheck();n=name or self.name;flags|=getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)
        return os.open(n,flags,mode,dir_fd=self.fd) if self.fd is not None else os.open(self.full(n),flags,mode)
    def fsync(self):
        if self.fd is not None:os.fsync(self.fd)
    def unlink(self,name=None):
        self.recheck();n=name or self.name
        if self.fd is not None:os.unlink(n,dir_fd=self.fd)
        else:self.full(n).unlink()
        self.fsync()
    def names(self):return os.listdir(self.fd if self.fd is not None else self.path)
    def reserve_check(self,name=None):
        n=name or self.name;key=n.casefold()
        require(not any(x.casefold()==key for x in self.names()),"COLLISION","Destino ocupado (incluye casefold)")
    def publish(self,src,srcname=None,dstname=None):
        self.recheck();src.recheck();dstname=dstname or self.name;srcname=srcname or src.name
        self.reserve_check(dstname)
        if self.fd is not None:os.link(srcname,dstname,src_dir_fd=src.fd,dst_dir_fd=self.fd,follow_symlinks=False)
        else:os.link(src.full(srcname),self.full(dstname),follow_symlinks=False)
        self.fsync()
