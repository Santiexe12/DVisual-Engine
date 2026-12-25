"""Streaming hashes and exact comparison; no automatic removal decisions."""
from collections import defaultdict
import os,hashlib
from pathlib import Path
from .models import *
from .safety import Parent, check_identity, identity
BLOCK=1024*1024
def hash_fd(fd,cancel=None):
    h=hashlib.sha256();os.lseek(fd,0,0)
    while True:
        cancel_check(cancel);b=os.read(fd,BLOCK)
        if not b:break
        h.update(b)
    return h.hexdigest()
def compare_fd(a,b,cancel=None):
    os.lseek(a,0,0);os.lseek(b,0,0)
    while True:
        cancel_check(cancel);x=os.read(a,BLOCK);y=os.read(b,BLOCK)
        if x!=y:return False
        if not x:return True
def read_fd(parent,expected,*,nlink=None):
    check_identity(parent.lstat(),expected,nlink)
    fd=parent.open()
    try:check_identity(os.fstat(fd),expected,nlink);return fd
    except BaseException:os.close(fd);raise
def hash_record(root,rid,r,cancel):
    with Parent(root,r.relative_path,rid) as p:
        fd=read_fd(p,r.identity)
        try:
            h=hash_fd(fd,cancel);check_identity(os.fstat(fd),r.identity);check_identity(p.lstat(),r.identity);return h
        finally:os.close(fd)
def identical(root,rid,a,b,cancel):
    with Parent(root,a.relative_path,rid) as p,Parent(root,b.relative_path,rid) as q:
        fa=read_fd(p,a.identity);fb=None
        try:
            fb=read_fd(q,b.identity);ok=compare_fd(fa,fb,cancel)
            check_identity(os.fstat(fa),a.identity);check_identity(os.fstat(fb),b.identity)
            check_identity(p.lstat(),a.identity);check_identity(q.lstat(),b.identity);return ok
        finally:
            os.close(fa)
            if fb is not None:os.close(fb)
def find_duplicates(snapshot,options,cancel,progress):
    groups=defaultdict(list);errors=[];out=[]
    # Exclude hardlinks from savings and automatic candidates, including external links.
    for r in snapshot.records:
        if r.kind=="file" and not (set(r.flags)&{"protected","hardlink","mount","identity_unavailable"}):groups[r.size_bytes].append(r)
    n=sum(len(v) for v in groups.values() if len(v)>1);done=0
    prefs=options.get("prefer_folders",[])
    require(isinstance(prefs,list) and all(isinstance(x,str) for x in prefs),"OPTIONS","Preferencias inválidas")
    def rank(r):
        parts=Path(r.relative_path).parts
        k=next((i for i,p in enumerate(prefs) if tuple(Path(p).parts)==parts[:len(Path(p).parts)]),len(prefs))
        return k,r.mtime_ns,r.relative_path.casefold(),r.relative_path
    for size,rs in groups.items():
        if len(rs)<2:continue
        by=defaultdict(list)
        for r in rs:
            cancel_check(cancel)
            try:by[hash_record(snapshot.root,snapshot.root_identity,r,cancel)].append(r)
            except Cancelled:raise
            except (OSError,FOError) as e:errors.append(dict(path=r.relative_path,error=str(e)))
            done+=1;progress.send("hash",done,n)
        for sha,rows in by.items():
            if len(rows)<2:continue
            rows.sort(key=rank);keeper=rows[0];matches=[]
            for r in rows[1:]:
                try:
                    if identical(snapshot.root,snapshot.root_identity,keeper,r,cancel):matches.append(r)
                    else:errors.append(dict(path=r.relative_path,error="Diferencia byte a byte"))
                except Cancelled:raise
                except (OSError,FOError) as e:errors.append(dict(path=r.relative_path,error=str(e)))
            if matches:out.append(dict(id=uid(),sha256=sha,bytes_each=size,keeper=keeper.record_id,keeper_path=keeper.relative_path,keeper_reason="Preferencia de carpeta, fecha más antigua, nombre estable",members=[keeper.record_id]+[r.record_id for r in matches],paths=[keeper.relative_path]+[r.relative_path for r in matches],logical_candidate_bytes=size*len(matches),physical_savings=None))
    return out,errors
