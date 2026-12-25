"""FO2: narrow, journalled Godot resource relocation. No Godot process is invoked."""
from __future__ import annotations
import base64, difflib, hashlib, json, os, re, stat
from pathlib import Path, PurePosixPath
from contextlib import ExitStack,contextmanager
from .models import FOError, Cancelled, Progress, cancel_check, require, uid, digest, canonical, now
from .safety import Parent, safe_rel, checked_dir, writable_root, stat_root, check_identity, identity, kind, protected, is_mount
from .duplicates import read_fd, hash_fd, hash_record
from .executor import verify_file, inode_same, write_all, protect_metadata, free_space
from .references import graph, URI, MAX_FILE, MAX_TOTAL, TEXT, ancestor_projects
from .scanner import scan as scan_impl
from .planner import collision, remember_path
from .classifier import pbr_groups

# Only opaque, standalone image/audio formats. Models, shaders, scripts, scenes and
# unknown packages may embed dependencies; never relocate them via this adapter.
ASSETS={".png",".jpg",".jpeg",".webp",".bmp",".tga",".dds",".exr",".hdr",".wav",".ogg",".mp3",".flac"}
PARSED={".tscn",".tres",".gd",".gdshader",".gdshaderinc",".godot",".import",".uid",".cfg"}
MAX_STEPS=500
def sha(data):return hashlib.sha256(data).hexdigest()
def enc(data):return base64.b64encode(data).decode("ascii")
def dec(data):return base64.b64decode(data,validate=True)
def relative(path):return PurePosixPath(path)
def sealed(p):
    q=dict(p);v=q.pop("digest",None)
    require(p.get("schema_version")==1 and p.get("kind") in ("godot_move","godot_rollback") and v==digest(q),"PLAN_DIGEST","Plan de proyecto alterado")
    return p

def read_text(root,rid,rec,cancel):
    require(rec.size_bytes<=MAX_FILE,"PROJECT_LIMIT","Archivo textual supera 2 MiB")
    with Parent(root,rec.relative_path,rid) as par:
        fd=read_fd(par,rec.identity)
        try:
            data=bytearray()
            while True:
                cancel_check(cancel);part=os.read(fd,65536)
                if not part:break
                data.extend(part);require(len(data)<=MAX_FILE,"PROJECT_LIMIT","Texto demasiado grande")
            check_identity(os.fstat(fd),rec.identity);check_identity(par.lstat(),rec.identity)
            return bytes(data)
        finally:os.close(fd)

def decode_text(raw):
    bom=raw.startswith(b"\xef\xbb\xbf");s=raw.decode("utf-8-sig")
    require("\x00" not in s,"GODOT","Texto con NUL o codificación no admitida")
    return s,bom
def encode_text(text,bom):return (b"\xef\xbb\xbf" if bom else b"")+text.encode("utf-8")

def replacements(raw,rel,moves):
    """Exact token spans; no substitution of arbitrary substrings, URLs, UID or user://."""
    s,bom=decode_text(raw);ext=relative(rel).suffix.lower();patches=[]
    # Reject escaped/unsupported quoting of any res/uid token, even if it doesn't match a move.
    recognized=[]
    for m in URI.finditer(s):
        scheme=m.group("k1") or m.group("k2");value=m.group("v1") if m.group("k1") else m.group("v2")
        recognized.append((m.start()+1,m.end()-1))
        if scheme!="res":continue
        safe_rel(value)
        if value not in moves:continue
        begin=s.rfind("\n",0,m.start())+1;end=s.find("\n",m.end());line=s[begin:end if end!=-1 else len(s)]
        prefix=s[begin:m.start()].lstrip();after=s[m.end():end if end!=-1 else len(s)]
        # A comment is never an executable reference. Conservative: reject rather than edit.
        require(not prefix.startswith(("#",";","//")) or ext in (".gdshader",".gdshaderinc") and prefix.startswith("#include"),"GODOT",f"Literal en comentario/posición no comprobada: {rel}")
        if ext==".gd":
            allowed=bool(re.search(r"\b(?:load|preload|ResourceLoader\.load)\s*\(\s*$",prefix,re.I) and re.match(r"\s*\)",after))
        elif ext in (".gdshader",".gdshaderinc"):allowed=bool(re.fullmatch(r'#include\s*',prefix))
        elif ext in (".tscn",".tres"):
            allowed=(prefix.startswith("[ext_resource") and bool(re.search(r'\bpath\s*=\s*$',prefix))) or bool(re.match(r"^[\w./-]+\s*=\s*$",prefix))
        elif ext in (".godot",".cfg"):allowed=bool(re.match(r"^[\w./-]+\s*=\s*(?:PackedStringArray\([^)]*)?$",prefix))
        elif ext==".import":allowed=bool(re.fullmatch(r"source_file\s*=\s*",prefix))
        else:allowed=False
        require(allowed,"GODOT",f"Referencia textual fuera del subconjunto seguro: {rel}: {value}")
        start=m.start()+1;stop=m.end()-1;patches.append([start,stop,"res://"+value,"res://"+moves[value]])
    # Any bare URI not recognized by quoted-literal parser is uncertain (the .uid sidecar is exempt).
    if ext!=".uid":
        for hit in re.finditer(r'\b(?:res|uid)://',s):
            require(any(a<=hit.start()<b for a,b in recognized),"GODOT",f"URI no literal: {rel}")
    if ext in (".gd",".gdshader",".gdshaderinc"):
        require(not re.search(r'(?i)\b(?:DirAccess|FileAccess|ConfigFile|JSON\.parse|load_threaded_request|load_threaded_get|ResourceLoader\.exists|get_setting)\b',s),"GODOT",f"Acceso dinámico: {rel}")
        require(not re.search(r'(?i)["\']res:?["\']\s*[+%]|["\']res://[^"\']*["\']\s*[+%]',s),"GODOT",f"Ruta dinámica: {rel}")
    after=apply_spans(s,patches)
    return patches, encode_text(after,bom), "".join(difflib.unified_diff(s.splitlines(keepends=True),after.splitlines(keepends=True),fromfile=rel,tofile=moves.get(rel,rel),n=3))

def apply_spans(s,patches):
    for a,b,old,new in reversed(patches):
        require(s[a:b]==old,"CHANGED","El literal ya no coincide")
        s=s[:a]+new+s[b:]
    return s

def inventory(s):
    return {r.relative_path:r.identity for r in s.records if r.kind=="file" and not r.relative_path.startswith(".godot/") and not relative(r.relative_path).name.startswith(".fo-")}

@contextmanager
def project_lock(root,rid):
    root=checked_dir(root);require(stat_root(root)==rid,"ROOT_CHANGED","Raíz cambió")
    if os.name=="posix":
        import fcntl
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|getattr(os,"O_NOFOLLOW",0))
        try:
            st=os.fstat(fd);require(st.st_dev==rid["device"] and st.st_ino==rid["inode"],"ROOT_CHANGED","Raíz cambió")
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as e:raise FOError("BUSY","Otro Folder Optimizer usa este proyecto") from e
            yield
        finally:os.close(fd)
    elif os.name=="nt":
        import ctypes
        from ctypes import wintypes as w
        k=ctypes.WinDLL("kernel32",use_last_error=True);create=k.CreateMutexW;create.argtypes=[w.LPVOID,w.BOOL,w.LPCWSTR];create.restype=w.HANDLE
        wait=k.WaitForSingleObject;wait.argtypes=[w.HANDLE,w.DWORD];wait.restype=w.DWORD
        release=k.ReleaseMutex;release.argtypes=[w.HANDLE];release.restype=w.BOOL
        close=k.CloseHandle;close.argtypes=[w.HANDLE];close.restype=w.BOOL
        h=create(None,False,"Local\\DVisualFO2-"+digest(rid))
        require(h,"BUSY","No se pudo crear mutex de proyecto");owned=False
        try:
            result=wait(h,0);require(result in (0,0x80),"BUSY","Otro Folder Optimizer usa este proyecto")
            owned=True;yield
        finally:
            if owned:release(h)
            close(h)
    else:raise FOError("PLATFORM","No existe lock de proyecto seguro")

class ProjectService:
    def __init__(self,journal,hook=None):
        self.j=journal;self.hook=hook or (lambda *_:None)
        with self.j.connect() as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS fo2_projects(id TEXT PRIMARY KEY, plan TEXT NOT NULL, state TEXT NOT NULL, started_ns INTEGER, finished_ns INTEGER, error TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS fo2_project_steps(run_id TEXT NOT NULL REFERENCES fo2_projects(id), idx INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY(run_id,idx));
            CREATE TABLE IF NOT EXISTS fo2_project_events(id INTEGER PRIMARY KEY,run_id TEXT NOT NULL REFERENCES fo2_projects(id),idx INTEGER,phase TEXT NOT NULL,timestamp INTEGER NOT NULL,detail TEXT NOT NULL);
            """)
    def _save(self,p):
        p["digest"]=digest(p)
        with self.j.connect() as db:db.execute("INSERT INTO fo2_projects(id,plan,state) VALUES(?,?,'PLANNED')",(p["id"],canonical(p)))
        return p
    def _get(self,id):
        with self.j.connect() as db:r=db.execute("SELECT plan,state,error FROM fo2_projects WHERE id=?",(id,)).fetchone()
        require(r,"PROJECT","Plan Godot desconocido");return sealed(json.loads(r[0])),r[1],r[2]
    def _status(self,id,state,error=""):
        with self.j.connect() as db:
            db.execute("UPDATE fo2_projects SET state=?,error=?,started_ns=coalesce(started_ns,?),finished_ns=? WHERE id=?",(state,error,now(),now() if state not in ("RUNNING","ROLLING_BACK") else None,id))
            db.execute("INSERT INTO fo2_project_events(run_id,idx,phase,timestamp,detail) VALUES(?,NULL,?,?,?)",(id,state,now(),error))
    def _step(self,id,n,d,phase,**changes):
        d.update(changes);d["phase"]=phase
        with self.j.connect() as db:
            db.execute("INSERT INTO fo2_project_steps VALUES(?,?,?) ON CONFLICT(run_id,idx) DO UPDATE SET data=excluded.data",(id,n,canonical(d)))
            db.execute("INSERT INTO fo2_project_events(run_id,idx,phase,timestamp,detail) VALUES(?,?,?,?,?)",(id,n,phase,now(),""))
    def _steps(self,id):
        with self.j.connect() as db:return {n:json.loads(s) for n,s in db.execute("SELECT idx,data FROM fo2_project_steps WHERE run_id=? ORDER BY idx",(id,))}
    def _step_data(self,id,n):
        with self.j.connect() as db:r=db.execute("SELECT data FROM fo2_project_steps WHERE run_id=? AND idx=?",(id,n)).fetchone()
        require(r,"JOURNAL","Paso de proyecto desconocido");return json.loads(r[0])
    def history(self):
        with self.j.connect() as db:return [dict(run_id=x[0],state=x[1],started_ns=x[2],finished_ns=x[3],error=x[4]) for x in db.execute("SELECT id,state,started_ns,finished_ns,error FROM fo2_projects WHERE state!='PLANNED' ORDER BY started_ns DESC")]
    def report(self,id):
        p,state,error=self._get(id)
        steps=self._steps(id)
        # Keep exact backups private to the journal, never export their complete contents.
        return dict(run_id=id,state=state,error=error,plan=p,steps=[dict(index=n,phase=d["phase"],source=p["items"][n]["source"],destination=p["items"][n]["destination"],error=d.get("error","")) for n,d in steps.items()])
    def _no_pending(self,root,skip=None):
        for h in self.history():
            if h["run_id"]!=skip and h["state"] in ("RUNNING","ROLLING_BACK","RECOVERY_REQUIRED","COMMITTED_CLEANUP"):
                q,_,_=self._get(h["run_id"]);require(q["root"]!=str(root),"RECOVERY","Proyecto con transacción pendiente: recupera primero")
    def _root(self,root,rid):
        root=writable_root(root,self.j.root);require(stat_root(root)==rid and ancestor_projects(root)==[root],"GODOT","Selecciona la raíz completa y exclusiva de un proyecto")
        return root
    def _fresh(self,root,cancel,emit=None):
        return scan_impl(root,{"exclusions":[".fo-project-*","*/.fo-project-*"]},cancel,emit,self.j.root)
    def _graph(self,s,cancel,owned_links=()):
        require(s.complete,"GODOT","Escaneo incompleto")
        g=graph(s,cancel,Progress())
        require(g["projects"]==["."],"GODOT","Raíz incompleta o proyecto anidado")
        require(not g["risks"],"GODOT","Incertidumbre: "+("; ".join(x["path"]+": "+x["reason"] for x in g["risks"][:5])))
        require(not [x for x in g["missing"] if not (x["kind"]=="res" and (x["target"] or "").startswith(".godot/imported/"))],"GODOT","Referencias no resueltas")
        for r in s.records:
            rel=r.relative_path
            if rel.startswith(".godot/") or relative(rel).name.startswith(".fo-"):continue
            if r.kind!="file":
                # Known protected dirs are not inspected; links, mounts and special files block.
                require(r.kind=="directory" and not set(r.flags)&{"mount"},"GODOT","Elemento no comprobable: "+rel)
                continue
            require(r.extension in ASSETS|PARSED or rel in (".gitignore",".gitattributes",".editorconfig"),"GODOT","Formato fuera del subconjunto seguro: "+rel)
            require(not set(r.flags)&{"mount","identity_unavailable"} and ("hardlink" not in r.flags or rel in owned_links),"GODOT","Identidad no segura dentro del proyecto: "+rel)
            if r.extension in PARSED:
                require(not rel.startswith(("addons/",".git/")) and (not protected(rel) or r.extension in {".tscn",".tres",".gd",".gdshader",".gdshaderinc",".godot",".import",".uid"} or rel=="export_presets.cfg"),"GODOT","Archivo sensible o plugin no cubierto: "+rel)
        return g
    def build(self,snapshot,moves,*,cancel=None,emit=None):
        s=self.j.snapshot(snapshot if isinstance(snapshot,str) else snapshot.id)
        root=self._root(s.root,s.root_identity);self._no_pending(root)
        require(not s.options.get("exclusions") and not s.options.get("allow_mounts"),"GODOT","Escanea la raíz completa sin exclusiones ni montajes")
        require(isinstance(moves,dict) and moves and len(moves)<=MAX_STEPS,"GODOT","Selecciona explícitamente recursos y destinos")
        recs={r.relative_path:r for r in s.records if r.kind=="file"}
        g=self._graph(s,cancel);expanded=dict(moves);used=set();spellings={}
        for source,dest in moves.items():
            require(isinstance(source,str) and isinstance(dest,str),"GODOT","Rutas no válidas");safe_rel(source);safe_rel(dest)
            r=recs.get(source);require(r and r.extension in ASSETS and not protected(source) and not source.startswith("addons/"),"GODOT","Solo recursos autónomos admitidos; escenas/scripts/modelos protegidos")
            require(relative(dest).suffix.casefold()==r.extension and not protected(dest) and not dest.startswith("addons/"),"GODOT","Destino protegido o cambio de tipo")
            for side in g["sidecars"].get(source,[]):expanded[side]=dest+side[len(source):]
        for group in pbr_groups(s.records):
            members={x["path"] for x in group["members"]}
            if members&set(moves):require(members<=set(moves),"PBR","Mueve el conjunto PBR entero")
        require(len(expanded)<=MAX_STEPS,"PROJECT_LIMIT","Demasiados pasos")
        for src,dst in expanded.items():
            require(src in recs and src!=dst and not collision(root,dst,used),"COLLISION","Destino ocupado: "+dst)
            remember_path(dst,spellings,used);used.add(dst.casefold())
            with Parent(root,dst,s.root_identity) as par:par.reserve_check()  # Existing destination parents only.
        items=[];total=0;prog=Progress(emit)
        for rel,r in sorted(recs.items()):
            cancel_check(cancel)
            if rel.startswith(".godot/"):continue
            spans=[];diff="";before=None;after=None
            if r.extension in PARSED:
                raw=read_text(root,s.root_identity,r,cancel);total+=len(raw);require(total<=MAX_TOTAL,"PROJECT_LIMIT","Proyecto supera presupuesto textual")
                spans,after,diff=replacements(raw,rel,expanded)
                if spans:before=sha(raw)
            if rel not in expanded and not spans:continue
            require(r.attributes.get("nlink")==1,"HARDLINK","No se modifica archivo con enlaces")
            require(len(items)<MAX_STEPS,"PROJECT_LIMIT","Demasiados pasos")
            if before is None:before=hash_record(root,s.root_identity,r,cancel)
            items.append(dict(source=rel,destination=expanded.get(rel,rel),identity=r.identity,sha_before=before,sha_after=sha(after) if spans else before,patches=spans,diff=diff,bytes=r.size_bytes))
            prog.send("project_plan",len(items),None)
        require(items,"GODOT","Sin operaciones")
        # Expected resolved edges, excluding engine-generated import cache paths.
        edges=[dict(source=expanded.get(e["source"],e["source"]),kind=e["kind"],target=expanded.get(e["target"],e["target"]),reference=expanded.get(e["reference"],e["reference"])) for e in g["edges"] if e["resolved"] and not (e["target"] or "").startswith(".godot/")]
        p=dict(schema_version=1,kind="godot_move",id=uid(),root=str(root),root_identity=s.root_identity,snapshot_id=s.id,inventory=inventory(s),items=items,moves=expanded,expected_edges=edges,expected_uids={k:expanded.get(v,v) for k,v in g["uid_index"].items()},warnings=["Cierra Godot/editor y otros procesos. Respaldos exactos de texto en diario local; no hay atomicidad multiarchivo.","Solo referencias literales comprobadas; .godot/imported se deja para regeneración por Godot."])
        return self._save(p)
    def validate(self,p,cancel=None):
        p=sealed(p);root=self._root(p["root"],p["root_identity"]);self._no_pending(root,p["id"])
        s=self._fresh(root,cancel);require(s.complete and inventory(s)==p["inventory"],"CHANGED","Proyecto cambió desde el plan; vuelve a analizar")
        self._graph(s,cancel)
        for i in p["items"]:
            cancel_check(cancel)
            with Parent(root,i["source"],p["root_identity"]) as par:
                check_identity(par.lstat(),i["identity"]);verify_file(par,par.name,i["sha_before"],i["identity"],cancel)
            if i["source"]!=i["destination"]:
                require(not collision(root,i["destination"],set()),"COLLISION","Destino ocupado: "+i["destination"])
                with Parent(root,i["destination"],p["root_identity"]) as par:par.reserve_check()
        return True
    def _finalcheck(self,p,cancel=None):
        s=self._fresh(p["root"],cancel);g=self._graph(s,cancel,{i["destination"] for i in p["items"]})
        actual={(e["source"],e["kind"],e["target"],e["reference"]) for e in g["edges"] if e["resolved"]}
        require(all((e["source"],e["kind"],e["target"],e["reference"]) in actual for e in p["expected_edges"]),"GODOT","Validación posterior: falta referencia")
        require(g["uid_index"]==p["expected_uids"],"GODOT","Validación posterior: cambió índice UID")
    def _windows_security(self,path):
        # Fail closed if streams/security descriptor/attributes cannot be read.
        import ctypes
        from ctypes import wintypes as w
        k=ctypes.WinDLL("kernel32",use_last_error=True);a=ctypes.WinDLL("advapi32",use_last_error=True)
        class Stream(ctypes.Structure):
            _fields_=[("size",ctypes.c_longlong),("name",w.WCHAR*296)]
        first=k.FindFirstStreamW;first.argtypes=[w.LPCWSTR,ctypes.c_int,ctypes.POINTER(Stream),w.DWORD];first.restype=w.HANDLE
        nxt=k.FindNextStreamW;nxt.argtypes=[w.HANDLE,ctypes.POINTER(Stream)];nxt.restype=w.BOOL
        close=k.FindClose;close.argtypes=[w.HANDLE];close.restype=w.BOOL
        st=Stream();h=first(str(path),0,ctypes.byref(st),0)
        require(h!=ctypes.c_void_p(-1).value,"METADATA","No se pueden comprobar ADS")
        try:
            require(st.name=="::$DATA","METADATA","Flujo adicional no soportado")
            require(not nxt(h,ctypes.byref(st)) and ctypes.get_last_error()==38,"METADATA","ADS adicional o enumeración incompleta")
        finally:close(h)
        get=a.GetFileSecurityW;get.argtypes=[w.LPCWSTR,w.DWORD,w.LPVOID,w.DWORD,ctypes.POINTER(w.DWORD)];get.restype=w.BOOL
        n=w.DWORD();get(str(path),7,None,0,ctypes.byref(n));require(0<n.value<=65536,"METADATA","Descriptor de seguridad no legible")
        b=ctypes.create_string_buffer(n.value);require(get(str(path),7,b,n,ctypes.byref(n)),"METADATA","ACL no legible")
        attrs=getattr(path.lstat(),"st_file_attributes",0)
        require(not attrs&(1|0x200|0x400|0x800|0x1000|0x4000),"METADATA","Atributos Windows especiales no preservables")
        return b.raw
    def _metadata(self,fd,stagefd,src,dst,name,security):
        st=os.fstat(fd)
        if os.name=="nt":
            require(self._windows_security(dst.full(name))==security,"METADATA","ACL/propietario no equivalentes")
            os.utime(dst.full(name),ns=(st.st_atime_ns,st.st_mtime_ns),follow_symlinks=False)
            return
        protect_metadata(fd,{},True)
        os.fchmod(stagefd,stat.S_IMODE(st.st_mode))
        os.utime(stagefd,ns=(st.st_atime_ns,st.st_mtime_ns))
        t=os.fstat(stagefd)
        require(t.st_uid==st.st_uid and t.st_gid==st.st_gid and stat.S_IMODE(t.st_mode)==stat.S_IMODE(st.st_mode) and not os.listxattr(stagefd),"METADATA","Metadatos no equivalentes")
    def _prepare(self,p,n,i,cancel):
        rid=p["root_identity"];root=p["root"];run=p["id"];d=dict(old=".fo-project-"+run+"-"+str(n)+".old",stage=".fo-project-"+run+"-"+str(n)+".new",stage_id=None,backup=None)
        self._step(run,n,d,"INTENT")
        with Parent(root,i["source"],rid) as src, Parent(root,i["destination"],rid) as dst:
            fd=read_fd(src,i["identity"])
            try:
                require(hash_fd(fd,cancel)==i["sha_before"],"HASH","Fuente cambió")
                patch=bool(i.get("patches") or i.get("replacement"))
                if patch:
                    security=self._windows_security(src.full()) if os.name=="nt" else None
                    if os.name!="nt":protect_metadata(fd,{},True)
                    os.lseek(fd,0,0);raw=bytearray()
                    while True:
                        cancel_check(cancel);b=os.read(fd,65536)
                        if not b:break
                        raw.extend(b);require(len(raw)<=MAX_FILE,"PROJECT_LIMIT","Texto demasiado grande")
                    raw=bytes(raw);require(sha(raw)==i["sha_before"],"HASH","Texto cambió")
                    if i.get("replacement"):
                        original=self._step_data(i["replacement"]["run"],i["replacement"]["idx"])["backup"];require(original,"PROJECT","Respaldo exacto no existe");data=dec(original)
                    else:
                        s,bom=decode_text(raw);data=encode_text(apply_spans(s,i["patches"]),bom)
                    require(sha(data)==i["sha_after"],"HASH","Diff no coincide")
                    free_space(dst.path,len(data));self._step(run,n,d,"BACKUP_RECORDED",backup=enc(raw))
                    dst.reserve_check(d["stage"]);stage=dst.open(d["stage"],os.O_WRONLY|os.O_CREAT|os.O_EXCL)
                    try:
                        ident=identity(os.fstat(stage));self._step(run,n,d,"STAGE_CREATED",stage_id=ident)
                        write_all(stage,data);self._metadata(fd,stage,src,dst,d["stage"],security);os.fsync(stage)
                    finally:os.close(stage)
                    vid=verify_file(dst,d["stage"],i["sha_after"],ident,cancel);self._step(run,n,d,"STAGED",stage_id=vid);dst.fsync()
                check_identity(os.fstat(fd),i["identity"]);check_identity(src.lstat(),i["identity"])
            finally:os.close(fd)
            src.publish(src,dstname=d["old"]);verify_file(src,d["old"],i["sha_before"],i["identity"],cancel)
            self._step(run,n,d,"PREPARED")
        self.hook("prepared",run,n)
    def _apply(self,p,n,i,d):
        root=p["root"];rid=p["root_identity"];run=p["id"]
        with Parent(root,i["source"],rid) as src,Parent(root,i["destination"],rid) as dst:
            check_identity(src.lstat(),i["identity"],2);verify_file(src,d["old"],i["sha_before"],i["identity"])
            edited=d["stage_id"] is not None;origin=dst if edited else src;name=d["stage"] if edited else d["old"];ident=d["stage_id"] if edited else i["identity"]
            verify_file(origin,name,i["sha_after"],ident)
            self._step(run,n,d,"PUBLISH_INTENT")
            if i["source"]==i["destination"]:
                src.unlink();self.hook("after_source_unlink",run,n)
            dst.publish(origin,name);self.hook("after_publish",run,n)
            di=verify_file(dst,dst.name,i["sha_after"],ident)
            self._step(run,n,d,"PUBLISHED",published_id=di)
            if i["source"]!=i["destination"]:
                check_identity(src.lstat(),i["identity"],3 if not edited else 2)
                verify_file(src,src.name,i["sha_before"],i["identity"]);src.unlink();self.hook("after_source_unlink",run,n)
            self._step(run,n,d,"APPLIED")
        self.hook("applied",run,n)
    def _known(self,par,name,ident,hashval=None):
        if not par.exists(name):return False
        require(ident and inode_same(par.lstat(name),ident),"RECOVERY","Archivo ajeno o identidad cambiada: "+str(par.full(name)))
        if hashval:verify_file(par,name,hashval,ident)
        return True
    def _clean(self,p,n,i,d,committed=False):
        root=p["root"];rid=p["root_identity"]
        with Parent(root,i["source"],rid) as src,Parent(root,i["destination"],rid) as dst:
            if committed:
                verify_file(dst,dst.name,i["sha_after"],d.get("published_id") or d.get("stage_id") or i["identity"])
            if self._known(src,d["old"],i["identity"],i["sha_before"]):src.unlink(d["old"])
            if self._known(dst,d["stage"],d.get("stage_id"),i["sha_after"] if d.get("phase") not in ("STAGE_CREATED","INTENT","BACKUP_RECORDED") else None):dst.unlink(d["stage"])
    def _rollback_one(self,p,n,i,d):
        root=p["root"];rid=p["root_identity"]
        with Parent(root,i["source"],rid) as src,Parent(root,i["destination"],rid) as dst:
            old=self._known(src,d["old"],i["identity"],i["sha_before"])
            original=src.exists() and inode_same(src.lstat(),i["identity"])
            if original:verify_file(src,src.name,i["sha_before"],i["identity"])
            edited_id=d.get("stage_id");target_id=edited_id or i["identity"]
            target=False
            if dst.exists() and not (i["source"]==i["destination"] and original):
                target=self._known(dst,dst.name,target_id,i["sha_after"])
            if not original:
                require(old,"RECOVERY","Falta respaldo original verificado")
                if i["source"]==i["destination"] and target:dst.unlink();target=False
                require(not src.exists(),"RECOVERY","Ruta original ocupada por archivo posterior")
                src.publish(src,d["old"]);verify_file(src,src.name,i["sha_before"],i["identity"])
            if target:dst.unlink()
            # Source has been verified, so only our exact hidden files may be cleaned.
            self._clean(p,n,i,d)
        self._step(p["id"],n,d,"ROLLED_BACK")
    def _rollback(self,p,reason):
        run=p["id"];self._status(run,"ROLLING_BACK",reason);errors=[]
        for n,d in reversed(list(self._steps(run).items())):
            if d["phase"]=="ROLLED_BACK":continue
            try:self._rollback_one(p,n,p["items"][n],d)
            except Exception as e:
                errors.append(str(e));self._step(run,n,d,d["phase"],error=str(e))
        self._status(run,"RECOVERY_REQUIRED" if errors else "ROLLED_BACK",reason+("; "+"; ".join(errors) if errors else ""))
    def _cleanup_committed(self,p):
        run=p["id"];errors=[]
        for n,d in self._steps(run).items():
            if d["phase"]=="COMMITTED":continue
            try:
                self._clean(p,n,p["items"][n],d,True)
                i=p["items"][n]
                with Parent(p["root"],i["destination"],p["root_identity"]) as dst:final=verify_file(dst,dst.name,i["sha_after"],d.get("published_id") or i["identity"])
                require(final["nlink"]==1,"HARDLINK","Enlaces externos inesperados")
                self._step(run,n,d,"COMMITTED",final_identity=final)
            except Exception as e:errors.append(str(e));self._step(run,n,d,d["phase"],error=str(e))
        self._status(run,"COMMITTED_CLEANUP" if errors else "COMMITTED","; ".join(errors))
        if not errors and p.get("rollback_of"):self._status(p["rollback_of"],"REVERTED","Revertido por "+run)
    def execute(self,id,plan_digest,*,affirmative=False,project_closed=False,cancel=None,emit=None):
        require(affirmative is True and project_closed is True,"CONFIRM","Confirma plan y cierre del editor Godot")
        with self.j.writer():
            p,state,_=self._get(id);require(state=="PLANNED" and p["digest"]==plan_digest,"CONFIRM","Plan alterado o ya ejecutado")
            with project_lock(p["root"],p["root_identity"]):
                self.validate(p,cancel)
                self._status(id,"RUNNING");prog=Progress(emit)
                try:
                    for n,i in enumerate(p["items"]):cancel_check(cancel);self._prepare(p,n,i,cancel);prog.send("project_stage",n+1,len(p["items"]))
                    for n,i in enumerate(p["items"]):cancel_check(cancel);self._apply(p,n,i,self._step_data(id,n));prog.send("project_apply",n+1,len(p["items"]))
                    self._finalcheck(p,cancel)
                    self._status(id,"COMMITTED_CLEANUP")
                except Exception as e:self._rollback(p,str(e))
                else:self._cleanup_committed(p)
                result=self.report(id);prog.send("project",len(p["items"]),len(p["items"]),message=result["state"],terminal=True);return result
    def recover(self,*,project_closed=False):
        with self.j.writer():
            pending=[h for h in self.history() if h["state"] in ("RUNNING","ROLLING_BACK","RECOVERY_REQUIRED","COMMITTED_CLEANUP")]
            require(not pending or project_closed is True,"CONFIRM","Cierra Godot y confirma antes de reconciliar proyectos")
            for h in pending:
                p,state,_=self._get(h["run_id"])
                try:
                    with project_lock(p["root"],p["root_identity"]):
                        if state=="COMMITTED_CLEANUP":self._cleanup_committed(p)
                        else:self._rollback(p,"Recuperación de transacción interrumpida")
                except (OSError,FOError) as e:
                    self._status(p["id"],"COMMITTED_CLEANUP" if state=="COMMITTED_CLEANUP" else "RECOVERY_REQUIRED","Intervención requerida: "+str(e))
        return self.history()
    def rollback_plan(self,id,cancel=None):
        p,state,_=self._get(id);require(state=="COMMITTED","PROJECT","Solo ejecución confirmada y limpia")
        root=self._root(p["root"],p["root_identity"]);s=self._fresh(root,cancel);g=self._graph(s,cancel)
        rs={r.relative_path:r for r in s.records};steps=self._steps(id);items=[];reverse={v:k for k,v in p["moves"].items()}
        for n,i in enumerate(p["items"]):
            cancel_check(cancel);a=i["destination"];b=i["source"];r=rs.get(a);d=steps[n]
            require(r and r.identity==d.get("final_identity"),"CHANGED","No se revierte: archivo posterior cambiado "+a)
            require(hash_record(root,s.root_identity,r,cancel)==i["sha_after"],"CHANGED","No se revierte: contenido posterior cambiado "+a)
            if a!=b:require(not collision(root,b,set()),"COLLISION","Ruta original ocupada "+b)
            diff="";replacement=None
            if d.get("backup"):
                raw=read_text(root,s.root_identity,r,cancel);old=dec(d["backup"]);require(sha(old)==i["sha_before"],"HASH","Respaldo alterado")
                diff="".join(difflib.unified_diff(decode_text(raw)[0].splitlines(keepends=True),decode_text(old)[0].splitlines(keepends=True),fromfile=a,tofile=b))
                replacement=dict(run=id,idx=n)
            items.append(dict(source=a,destination=b,identity=r.identity,sha_before=i["sha_after"],sha_after=i["sha_before"],patches=[],replacement=replacement,diff=diff,bytes=r.size_bytes))
        edges=[dict(source=reverse.get(e["source"],e["source"]),kind=e["kind"],target=reverse.get(e["target"],e["target"]),reference=reverse.get(e["reference"],e["reference"])) for e in g["edges"] if e["resolved"] and not (e["target"] or "").startswith(".godot/")]
        # A later unrelated reference to a moved resource is not silently edited.
        covered={x["source"] for x in items if x.get("replacement")}
        require(not any(e["kind"]=="res" and e["target"] in reverse and e["source"] not in covered for e in g["edges"] if e["resolved"]),"CHANGED","Referencias nuevas: requiere plan manual")
        return self._save(dict(schema_version=1,kind="godot_rollback",id=uid(),root=str(root),root_identity=s.root_identity,snapshot_id=s.id,inventory=inventory(s),items=items,moves=reverse,expected_edges=edges,expected_uids={k:reverse.get(v,v) for k,v in g["uid_index"].items()},warnings=["Reversión explícita; no modifica archivos cambiados posteriormente."],rollback_of=id))
