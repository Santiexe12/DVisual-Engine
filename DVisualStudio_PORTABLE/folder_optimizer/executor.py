"""No-clobber transaction engine. Never deletes a source before verified publication."""
from __future__ import annotations
import os,stat,hashlib,shutil,errno
from pathlib import Path
from .models import *
from .safety import *
from .duplicates import hash_fd,compare_fd,read_fd,BLOCK
from .planner import validate,MUTATING
def inode_same(s,ident):
    return kind(s)=="file" and s.st_dev==ident["device"] and s.st_ino==ident["inode"] and s.st_ino!=0
def same_device(a,b):return a==b
def free_space(path,n):
    require(shutil.disk_usage(path).free>=n+16*1024*1024,"SPACE","Espacio insuficiente (incluye margen de 16 MiB)")
def protect_metadata(fd,source,destructive):
    if not destructive:return
    require(os.name=="posix","METADATA","Movimiento entre volúmenes Windows no certificado; usa copiar")
    s=os.fstat(fd)
    require(not (s.st_mode&(stat.S_ISUID|stat.S_ISGID|stat.S_ISVTX)),"METADATA","Modo especial: copia no destructiva")
    if hasattr(s,"st_blocks"):require(s.st_blocks*512>=s.st_size,"METADATA","Archivo sparse/comprimido: copia no destructiva")
    require(hasattr(os,"listxattr"),"METADATA","No se pueden verificar xattrs")
    require(not os.listxattr(fd),"METADATA","ACL/xattrs presentes: copia no destructiva")
def write_all(fd,b):
    mv=memoryview(b)
    while mv:
        n=os.write(fd,mv);require(n>0,"COPY","Escritura incompleta");mv=mv[n:]
def copy_blocks(src,dst,cancel,progress):
    os.lseek(src,0,0);h=hashlib.sha256();total=0
    while True:
        cancel_check(cancel);b=os.read(src,BLOCK)
        if not b:break
        write_all(dst,b);h.update(b);total+=len(b);progress(total)
    return h.hexdigest(),total
def verify_file(par,name,sha,ident=None,cancel=None):
    st=par.lstat(name);require(kind(st)=="file" and (not ident or inode_same(st,ident)),"IDENTITY","Archivo publicado no corresponde")
    fd=par.open(name)
    try:
        initial=identity(os.fstat(fd));require(inode_same(st,initial),"IDENTITY","Archivo cambió al abrir")
        actual=hash_fd(fd,cancel);check_identity(os.fstat(fd),initial);check_identity(par.lstat(name),initial)
        require(actual==sha,"HASH","Contenido no coincide");return initial
    finally:os.close(fd)
def result_report(journal,run,pid,state=None):
    ops=journal.operations(run);counts={x:0 for x in ("COMMITTED","RESTORED","PURGED","SKIPPED","FAILED","RECOVERY_REQUIRED","PLANNED","INTENT_RECORDED","STAGED","VERIFIED")}
    errors=[];total=0
    for _,i,s,d in ops:
        counts[s]=counts.get(s,0)+1
        if s in ("COMMITTED","RESTORED","PURGED"):total+=d["item"]["bytes"]
        elif s in ("SKIPPED","FAILED","RECOVERY_REQUIRED"):errors.append(dict(item_id=i,path=d["item"]["source"],state=s,error=d.get("error","")))
    pend=counts["RECOVERY_REQUIRED"]+counts["INTENT_RECORDED"]+counts["STAGED"]+counts["VERIFIED"]
    applied=counts["COMMITTED"]+counts["RESTORED"]+counts["PURGED"];skipped=counts["SKIPPED"]+counts["PLANNED"];failed=counts["FAILED"]
    state=state or ("RECOVERY_REQUIRED" if pend else "PARTIAL" if skipped or failed else "COMMITTED")
    return RunReport(SCHEMA,run,pid,state,len(ops),applied,skipped,failed,pend,total,None,errors,"journal.sqlite3")
class Executor:
    def __init__(self,journal,hook=None):self.j=journal;self.hook=hook or (lambda *args:None)
    def point(self,name,run,item):self.hook(name,run,item)
    def execute(self,p,token,cancel,emit):
        progress=Progress(emit)
        with self.j.writer():
            # Confirmed plan is immutable; preflight failures become safe per-item skips.
            validation=validate(p,self.j);pre={x["item_id"]:x["error"] for x in validation.blocked}
            run=self.j.begin(p,token,p.id)
            done=0
            for i in p.items:
                try:
                    cancel_check(cancel)
                    if i.id in pre:
                        self.j.update(run,i.id,"SKIPPED",error=pre[i.id])
                    elif i.action=="analyze":
                        self.j.update(run,i.id,"COMMITTED",method="analysis_only")
                    else:self.item(run,p,i,cancel,progress)
                except Cancelled:
                    state,d=self.j.operation(run,i.id)
                    if state=="PLANNED":self.j.update(run,i.id,"SKIPPED",error="Cancelado antes de intención")
                    break
                done+=1;progress.send("execute",done,len(p.items),message=i.source)
            for _,id,state,d in self.j.operations(run):
                if state=="PLANNED":self.j.update(run,id,"SKIPPED",error="No iniciado (cancelación)")
            rr=result_report(self.j,run,p.id);self.j.finish(run,rr.state)
            progress.send("execute",done,len(p.items),rr.bytes_logical,rr.state,terminal=True)
            return rr
    def item(self,run,p,i,cancel,progress):
        j=self.j;published=False;src=None;dest=None;fd=None;stagefd=None;tmp=None;tmpid=None
        destructive=i.action in MUTATING
        try:
            with contextlib.ExitStack() as stack:
                src=stack.enter_context(Parent(p.root,i.source,p.root_identity));require(not is_mount(src.full()),"PATH","Archivo montado");fd=read_fd(src,i.identity);src_handle=[fd]
                def close_src():
                    if src_handle[0] is not None:os.close(src_handle[0]);src_handle[0]=None
                stack.callback(close_src)
                if destructive and i.action not in ("restore","purge"):require(not __import__("folder_optimizer.references",fromlist=["ancestor_projects"]).ancestor_projects(src.path),"GODOT","Proyecto protegido")
                if i.action in ("restore","purge"):
                    status,parent=j.operation(i.preconditions["parent_run"],i.preconditions["parent_item"])
                    require(status=="COMMITTED" and parent.get("sha256")==i.preconditions.get("expected_sha"),"RESTORE","Movimiento previo cambió")
                # Hash keeper byte-for-byte, and ensure it has not been selected or changed.
                keeper=i.preconditions.get("keeper")
                if keeper:
                    kp=stack.enter_context(Parent(p.root,keeper["path"],p.root_identity));kf=read_fd(kp,keeper["identity"]);stack.callback(os.close,kf)
                    require(compare_fd(fd,kf,cancel),"DUPLICATE","Ejemplar conservado difiere")
                    check_identity(os.fstat(kf),keeper["identity"]);check_identity(kp.lstat(),keeper["identity"])
                if i.action in ("delete","purge"):
                    sha=hash_fd(fd,cancel);check_identity(os.fstat(fd),i.identity);check_identity(src.lstat(),i.identity)
                    require(not i.preconditions.get("expected_sha") or sha==i.preconditions["expected_sha"],"HASH","El archivo no coincide con la copia certificada")
                    j.update(run,i.id,"INTENT_RECORDED",method="delete",sha256=sha);self.point("after_intent",run,i.id)
                    cancel_check(cancel);j.update(run,i.id,"VERIFIED")
                    self.point("before_unlink",run,i.id);check_identity(src.lstat(),i.identity)
                    if keeper:require(compare_fd(fd,kf,cancel),"DUPLICATE","Conservado cambió");check_identity(kp.lstat(),keeper["identity"])
                    if os.name=="nt":close_src()
                    src.unlink();self.point("after_unlink",run,i.id)
                    j.update(run,i.id,"COMMITTED")
                    if i.action=="purge":j.update(i.preconditions["parent_run"],i.preconditions["parent_item"],"PURGED",error="Purgado irreversiblemente")
                    return
                # Record intent before creating any destination directories.
                j.update(run,i.id,"INTENT_RECORDED",method="pending");self.point("after_intent",run,i.id);cancel_check(cancel)
                dest=stack.enter_context(Parent(p.destination,i.destination,p.destination_identity,create=True));dest.reserve_check()
                j.update(run,i.id,"INTENT_RECORDED",created_dirs=dest.created)
                if p.destination!=str(j.quarantine):
                    require(not __import__("folder_optimizer.references",fromlist=["ancestor_projects"]).ancestor_projects(dest.path),"GODOT","Destino en proyecto")
                same_volume=same_device(i.identity["device"],p.destination_identity["device"])
                if destructive and same_volume:
                    sha=hash_fd(fd,cancel);check_identity(os.fstat(fd),i.identity);check_identity(src.lstat(),i.identity)
                    require(not i.preconditions.get("expected_sha") or sha==i.preconditions["expected_sha"],"HASH","Copia a restaurar cambió")
                    j.update(run,i.id,"STAGED",method="link_move",sha256=sha);j.update(run,i.id,"VERIFIED");cancel_check(cancel)
                    self.point("before_publish",run,i.id);check_identity(src.lstat(),i.identity)
                    dest.publish(src);published=True;self.point("after_publish",run,i.id)
                    di=verify_file(dest,dest.name,sha,i.identity)
                    require(di["nlink"]==2,"HARDLINK","Cantidad de hardlinks inesperada tras publicación")
                    j.update(run,i.id,"VERIFIED",dest_identity=di)
                    self.point("before_unlink",run,i.id)
                    check_identity(src.lstat(),i.identity,nlink=2);check_identity(os.fstat(fd),i.identity,nlink=2)
                    if keeper:require(compare_fd(fd,kf),"DUPLICATE","Conservado cambió");check_identity(kp.lstat(),keeper["identity"])
                    if os.name=="nt":close_src()
                    src.unlink();self.point("after_unlink",run,i.id)
                    di=verify_file(dest,dest.name,sha,i.identity)
                    require(di["nlink"]==1,"HARDLINK","La copia tiene hardlinks externos")
                    self.point("before_commit",run,i.id);j.update(run,i.id,"COMMITTED",dest_identity=di)
                else:
                    protect_metadata(fd,i.identity,destructive);free_space(dest.path,i.bytes)
                    tmp=".fo-stage-"+run+"-"+i.id
                    # Intent includes exact temporary name; cleanup only after recording inode.
                    j.update(run,i.id,"INTENT_RECORDED",method="copy_move" if destructive else "copy",temp=tmp)
                    stagefd=dest.open(tmp,os.O_RDWR|os.O_CREAT|os.O_EXCL);stage_handle=[stagefd]
                    def close_stage():
                        if stage_handle[0] is not None:os.close(stage_handle[0]);stage_handle[0]=None
                    stack.callback(close_stage)
                    tmpid=identity(os.fstat(stagefd));j.update(run,i.id,"STAGED",temp_identity=tmpid)
                    self.point("after_stage",run,i.id)
                    initial=os.fstat(fd);sha,amount=copy_blocks(fd,stagefd,cancel,lambda b:progress.send("copy",0,None,b,i.source))
                    require(amount==i.bytes,"COPY","Tamaño de origen cambió")
                    check_identity(os.fstat(fd),i.identity);check_identity(src.lstat(),i.identity)
                    require(not i.preconditions.get("expected_sha") or sha==i.preconditions["expected_sha"],"HASH","Copia certificada cambió")
                    if hasattr(os,"fchmod"):os.fchmod(stagefd,stat.S_IMODE(initial.st_mode)&0o777)
                    try:os.utime(stagefd,ns=(initial.st_atime_ns,initial.st_mtime_ns))
                    except (OSError,TypeError,ValueError):
                        if os.name=="nt":
                            require(inode_same(dest.lstat(tmp),tmpid),"TEMP","Temporal cambió")
                            os.utime(dest.full(tmp),ns=(initial.st_atime_ns,initial.st_mtime_ns),follow_symlinks=False)
                        elif destructive:raise
                    os.fsync(stagefd)
                    finalstat=os.fstat(stagefd)
                    if destructive:
                        require(finalstat.st_mtime_ns==initial.st_mtime_ns and finalstat.st_uid==initial.st_uid and finalstat.st_gid==initial.st_gid and stat.S_IMODE(finalstat.st_mode)==stat.S_IMODE(initial.st_mode),"METADATA","Metadatos no preservables; usa copia")
                        require(not os.listxattr(stagefd),"METADATA","Destino con ACL/xattrs no equivalentes")
                    self.point("before_verify",run,i.id);require(hash_fd(stagefd,cancel)==sha and os.fstat(stagefd).st_size==amount,"HASH","Copia temporal no verificada")
                    tmpid=identity(os.fstat(stagefd));j.update(run,i.id,"VERIFIED",sha256=sha,temp_identity=tmpid)
                    cancel_check(cancel);self.point("before_publish",run,i.id);check_identity(dest.lstat(tmp),tmpid)
                    # Windows open descriptor sharing can prevent unlink; close stage before publication.
                    if os.name=="nt":close_stage()
                    dest.publish(dest,tmp);published=True;self.point("after_publish",run,i.id)
                    di=verify_file(dest,dest.name,sha,tmpid)
                    j.update(run,i.id,"VERIFIED",dest_identity=di)
                    # Stage is a hardlink to final; unlink only if it is exactly our inode.
                    require(inode_same(dest.lstat(tmp),tmpid),"TEMP","Temporal cambió");dest.unlink(tmp);tmp=None
                    if destructive:
                        self.point("before_unlink",run,i.id);check_identity(src.lstat(),i.identity)
                        require(hash_fd(fd)==sha,"HASH","Origen cambió desde copia");check_identity(os.fstat(fd),i.identity);check_identity(src.lstat(),i.identity)
                        if keeper:require(compare_fd(fd,kf),"DUPLICATE","Conservado cambió");check_identity(kp.lstat(),keeper["identity"])
                        if os.name=="nt":close_src()
                        src.unlink();self.point("after_unlink",run,i.id)
                    di=verify_file(dest,dest.name,sha,tmpid);require(di["nlink"]==1,"HARDLINK","Archivo publicado con enlaces inesperados")
                    self.point("before_commit",run,i.id);j.update(run,i.id,"COMMITTED",dest_identity=di,temp=None)
                if i.action=="restore":j.update(i.preconditions["parent_run"],i.preconditions["parent_item"],"RESTORED",restored_by=run)
            if p.policy.get("clean_empty") and i.action in ("move","organize_extension","organize_category","quarantine"):self.clean_empty(run,p,i)
        except Cancelled as e:
            self.failure(run,i,e,published);raise
        except (OSError,FOError,ValueError,TypeError,OverflowError) as e:self.failure(run,i,e,published)
    def clean_empty(self,run,p,i):
        parts=safe_rel(i.source)[:-1];removed=[]
        for n in range(len(parts),0,-1):
            rel="/".join(parts[:n])
            if protected(rel):break
            try:
                with Parent(p.root,rel,p.root_identity) as par:
                    s=par.lstat()
                    if kind(s)!="directory" or s.st_dev!=p.root_identity["device"] or is_mount(par.full()):break
                    par.recheck()
                    self.j.update(run,i.id,"COMMITTED",removed_dirs=removed,cleanup_intent=rel)
                    if par.fd is not None:os.rmdir(par.name,dir_fd=par.fd)
                    else:par.full().rmdir()
                    par.fsync();removed.append(rel)
                    self.j.update(run,i.id,"COMMITTED",removed_dirs=removed,cleanup_intent=None)
            except (OSError,FOError):break
    def failure(self,run,i,e,published):
        state,d=self.j.operation(run,i.id)
        if state in TERMINAL:return
        # When publication could have occurred, do not erase anything; reconcile explicitly.
        if published or d.get("dest_identity"):
            self.j.update(run,i.id,"RECOVERY_REQUIRED",error=str(e));return
        # A failure raised by fsync after link/unlink might precede the local flag.
        possible=False
        if d["dest_root"] and i.destination:
            try:
                with Parent(d["dest_root"],i.destination,d["dest_root_id"]) as dest:
                    possible=dest.exists()
                    if not possible and d.get("temp") and d.get("temp_identity") and dest.exists(d["temp"]):
                        if inode_same(dest.lstat(d["temp"]),d["temp_identity"]):dest.unlink(d["temp"])
                        else:possible=True
            except FileNotFoundError:pass
            except Exception:possible=True
        if d.get("method")=="delete" and state=="VERIFIED":possible=True
        self.j.update(run,i.id,"RECOVERY_REQUIRED" if possible else "SKIPPED" if isinstance(e,(Cancelled,FOError)) else "FAILED",error=str(e))
