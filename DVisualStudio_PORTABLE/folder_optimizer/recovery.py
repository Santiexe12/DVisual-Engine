"""Conservative reconciliation. Never resolves ambiguous data by deleting it."""
from pathlib import Path
from contextlib import ExitStack
import os
from .models import *
from .safety import Parent,check_identity,kind,writable_root,stat_root,protected
from .duplicates import hash_fd,read_fd,compare_fd
from .executor import verify_file,inode_same,result_report

def open_parent(stack,root,rel,ident):
    try:return stack.enter_context(Parent(root,rel,ident))
    except FileNotFoundError:return None
def inspect_op(stack,j,run,i,d):
    pid,_,_=j.run_info(run);p=j.plan(pid);item=d["item"]
    match=next((x for x in p.items if x.id==i),None)
    require(match and as_data(match)==item and d["source_root"]==p.root and d["dest_root"]==p.destination and d["source_root_id"]==p.root_identity and d["dest_root_id"]==p.destination_identity,"RECOVERY","Diario no coincide con plan")
    require(not d.get("temp") or d["temp"]==".fo-stage-"+run+"-"+i,"RECOVERY","Nombre temporal no propio")
    writable_root(p.root,j.root,allow_state=p.root==str(j.quarantine))
    if p.destination:writable_root(p.destination,j.root,allow_state=p.destination==str(j.quarantine))
    src=open_parent(stack,d["source_root"],item["source"],d["source_root_id"])
    dst=open_parent(stack,d["dest_root"],item["destination"],d["dest_root_id"]) if d["dest_root"] and item["destination"] else None
    s=src.lstat() if src and src.exists() else None
    t=dst.lstat() if dst and dst.exists() else None
    temp=dst.lstat(d["temp"]) if dst and d.get("temp") and dst.exists(d["temp"]) else None
    return src,dst,s,t,temp
def source_valid(src,s,d):
    if not s:return False
    i=d["item"];nlink=2 if d.get("method")=="link_move" and s.st_nlink==2 else i["identity"]["nlink"]
    try:
        check_identity(s,i["identity"],nlink)
        if d.get("sha256"):
            verify_file(src,src.name,d["sha256"],i["identity"])
        return True
    except (FOError,OSError):return False
def dest_valid(dst,t,d):
    if not t or not d.get("sha256"):return False
    ident=d.get("dest_identity") or (d["item"]["identity"] if d.get("method")=="link_move" else d.get("temp_identity"))
    if not ident or not inode_same(t,ident):return False
    try:verify_file(dst,dst.name,d["sha256"],ident);return True
    except (FOError,OSError):return False
def clean_temp(dst,temp,d):
    if temp:
        require(d.get("temp_identity") and inode_same(temp,d["temp_identity"]),"RECOVERY","Temporal no identificado")
        dst.unlink(d["temp"])
def finish_linked(j,run,i,d):
    if d["item"]["action"] in ("restore","purge") and d.get("parent_run"):
        j.update(d["parent_run"],d["parent_item"],"PURGED" if d["item"]["action"]=="purge" else "RESTORED",restored_by=run)
def recover(j):
    pending=[];errors=[];n=0;runs=set()
    with j.writer():
        for run,i,state,d in j.operations(pending=True):
            runs.add(run)
            try:
                if state=="PLANNED":
                    j.update(run,i,"SKIPPED",error="Interrumpido antes de intención");n+=1;continue
                with ExitStack() as stack:
                    src,dst,s,t,temp=inspect_op(stack,j,run,i,d)
                    good_src=source_valid(src,s,d);good_dst=dest_valid(dst,t,d)
                    if good_dst and not s and d.get("method") in ("link_move","copy_move"):
                        clean_temp(dst,temp,d)
                        di=verify_file(dst,dst.name,d["sha256"],d.get("dest_identity") or (d["item"]["identity"] if d["method"]=="link_move" else d["temp_identity"]))
                        require(di["nlink"]==1,"RECOVERY","Destino con enlaces adicionales")
                        j.update(run,i,"COMMITTED",dest_identity=di,temp=None,error="Recuperado: solo destino válido");finish_linked(j,run,i,d);n+=1
                    elif good_src and good_dst and d.get("method")=="copy":
                        clean_temp(dst,temp,d);di=verify_file(dst,dst.name,d["sha256"])
                        require(di["nlink"]==1,"RECOVERY","Destino con enlaces adicionales")
                        j.update(run,i,"COMMITTED",dest_identity=di,temp=None,error="Recuperado: copia publicada");n+=1
                    elif good_src and not t:
                        clean_temp(dst,temp,d)
                        j.update(run,i,"SKIPPED",temp=None,error="Recuperado: origen conservado, sin publicación");n+=1
                    else:
                        msg="Ambigüedad: ambas copias válidas; decide conservar ambas o finalizar movimiento." if good_src and good_dst else "Falta archivo o identidad/contenido discrepante; intervención manual"
                        j.update(run,i,"RECOVERY_REQUIRED",error=msg)
                        pending.append(dict(run_id=run,item_id=i,path=d["item"]["source"],reason=msg,choices=["keep_both","finish_move"] if good_src and good_dst and d.get("method") in ("link_move","copy_move") else []))
            except Exception as e:
                msg=str(e);j.update(run,i,"RECOVERY_REQUIRED",error=msg);pending.append(dict(run_id=run,item_id=i,path=d["item"]["source"],reason=msg,choices=[]));errors.append(dict(run_id=run,item_id=i,error=msg))
        # Crash after child commit but before ancestor's history marker.
        for run,i,state,d in j.operations():
            if state=="COMMITTED" and d.get("parent_run") and d["item"]["action"] in ("restore","purge"):
                old,_=j.operation(d["parent_run"],d["parent_item"])
                if old=="COMMITTED":finish_linked(j,run,i,d)
        for run in runs:
            pid,_,_=j.run_info(run);j.finish(run,result_report(j,run,pid).state)
    return RecoveryReport(SCHEMA,n,pending,errors)

def resolve(j,run,item,choice,confirm,cancel=None):
    require(choice in ("keep_both","finish_move") and confirm==f"{choice}:{run}:{item}","CONFIRM","Confirmación explícita de reconciliación requerida")
    with j.writer(),ExitStack() as stack:
        state,d=j.operation(run,item)
        require(state=="RECOVERY_REQUIRED" and d.get("method") in ("link_move","copy_move"),"RECOVERY","Operación no resoluble automáticamente")
        require(not protected(d["item"]["source"]) or d["source_root"]==str(j.quarantine),"PROTECTED","Ruta protegida")
        writable_root(d["source_root"],j.root,allow_state=d["source_root"]==str(j.quarantine))
        writable_root(d["dest_root"],j.root,allow_state=d["dest_root"]==str(j.quarantine))
        src,dst,s,t,temp=inspect_op(stack,j,run,item,d);cancel_check(cancel)
        require(source_valid(src,s,d) and dest_valid(dst,t,d),"RECOVERY","Ambas copias deben seguir válidas")
        if choice=="keep_both":
            clean_temp(dst,temp,d)
            j.update(run,item,"SKIPPED",temp=None,error="Usuario conserva ambas entradas; si mismo volumen pueden compartir inode")
        else:
            from .references import ancestor_projects
            require(not ancestor_projects(src.path) and not ancestor_projects(dst.path),"GODOT","Proyecto Godot protegido")
            keeper=d["item"]["preconditions"].get("keeper")
            if keeper:
                kp=stack.enter_context(Parent(d["source_root"],keeper["path"],d["source_root_id"]));require(verify_file(kp,kp.name,d["sha256"],keeper["identity"]),"DUPLICATE","Conservado no verificable")
            clean_temp(dst,temp,d)
            require(source_valid(src,src.lstat(),d) and dest_valid(dst,dst.lstat(),d),"RECOVERY","Identidad cambió")
            src.unlink();di=verify_file(dst,dst.name,d["sha256"]);require(di["nlink"]==1,"RECOVERY","Enlace inesperado")
            j.update(run,item,"COMMITTED",dest_identity=di,temp=None,error="Usuario finalizó movimiento");finish_linked(j,run,item,d)
        pid,_,_=j.run_info(run);rr=result_report(j,run,pid);j.finish(run,rr.state);return rr
