"""Local session and job receipts, with owner leases independent of PID reuse."""
from __future__ import annotations
import os
from pathlib import Path
from .storage import *
from .registry import NATIVE_POINTER,STUDIOS,native_stamp

SESSION_STATES={"open","closed","interrupted","unknown","dismissed"}
JOB_STATES={"pending","running","succeeded","failed","cancelled","interrupted","needs_review"}
def validate_session(d):
    keys(d,("schema","revision","session_id","project_id","studio","native","owner","opened_utc","updated_utc","saved","state","error","child_pid"))
    require(d["schema"]=="dv.session/v1" and d["studio"] in STUDIOS and d["state"] in SESSION_STATES,"INVALID_SCHEMA","Sesión inválida")
    integer(d["revision"]);identifier(d["session_id"]);identifier(d["project_id"]);identifier(d["owner"]);local(d["native"])
    require(d["child_pid"] is None or type(d["child_pid"]) is int,"INVALID_SCHEMA","Proceso hijo inválido")
    require(d["saved"] is None or isinstance(d["saved"],dict),"INVALID_SCHEMA","Revisión guardada inválida")
def validate_job(d):
    keys(d,("schema","revision","job_id","project_id","session_id","native_job_id","operation","sources","destination","state","created_utc","updated_utc","progress","result","error","cancel_requested"))
    require(d["schema"]=="dv.job/v1" and d["state"] in JOB_STATES,"INVALID_SCHEMA","Trabajo inválido")
    identifier(d["job_id"]);identifier(d["project_id"]);integer(d["revision"])
    if d["session_id"] is not None:identifier(d["session_id"])
    string(d["operation"],80);require(type(d["sources"]) is list and type(d["cancel_requested"]) is bool,"INVALID_SCHEMA","Fuentes inválidas")
    require(d["progress"] is None or type(d["progress"]) is dict,"INVALID_SCHEMA","Progreso inválido")

class Ledger:
    def __init__(self,reg):self.reg=reg;self.root=reg.root/".dvisual";self.pid=reg.open_project()["project_id"]
    def doc(self,domain,key):
        require(domain in ("sessions","jobs"),"INVALID_SCHEMA","Dominio no válido")
        return Document(self.root/domain/(identifier(key)+".json"),validate_session if domain=="sessions" else validate_job)
    def list(self,domain):
        folder=self.root/domain
        if not folder.exists():return []
        out=[]
        for p in sorted(local(folder).glob("*.json"))[:MAX_RECORDS]:
            try:
                d=self.doc(domain,p.stem).load()
                if d["project_id"]==self.pid:out.append(d)
            except (HubError,OSError):continue
        return sorted(out,key=lambda x:x["updated_utc"],reverse=True)
    def create(self,domain,key,d):
        folder=self.root/domain;folder.mkdir(parents=True,exist_ok=True)
        with lock(folder/"index.lock"):
            require(sum(1 for _ in folder.glob("*.json"))<MAX_RECORDS,"LIMIT_EXCEEDED","Límite de registros; archiva metadatos terminales en forma explícita.")
            return self.doc(domain,key).create(d)
    def start_job(self,operation,sources,destination,session=None):
        now=utc();key=identifier()
        return self.create("jobs",key,dict(schema="dv.job/v1",revision=0,job_id=key,project_id=self.pid,session_id=session,native_job_id=None,operation=operation,sources=sources,destination=destination,state="pending",created_utc=now,updated_utc=now,progress=None,result=None,error=None,cancel_requested=False))
    def job(self,j,state,**fields):
        require(set(fields)<={"native_job_id","progress","result","error","cancel_requested"},"INVALID_SCHEMA","Campos de trabajo desconocidos")
        def mutate(d):
            require(d["state"] in {"pending","running"} and (state in JOB_STATES-{"pending"}),"REVISION_CONFLICT","Trabajo terminal o transición inválida")
            d.update(state=state,**fields)
        return self.doc("jobs",j["job_id"]).change(j["revision"],mutate)
    def owner_path(self,key,domain="sessions"):return self.root/domain/(identifier(key)+".owner")
    def interrupted(self):
        rows=[]
        for s in self.list("sessions"):
            if s["state"] in ("open","unknown"):
                try:
                    with lock(self.owner_path(s["session_id"]),timeout=0):
                        state="unknown" if _process_may_exist(s["child_pid"]) else "interrupted"
                        if state!=s["state"]:s=self.doc("sessions",s["session_id"]).change(s["revision"],lambda d:d.update(state=state))
                except (OSError,HubError):continue
            if s["state"] in {"interrupted","unknown"}:rows.append(s)
        return rows
    def dismiss(self,s):
        return self.doc("sessions",s["session_id"]).change(s["revision"],lambda d:d.update(state="dismissed"))
    def abandoned_jobs(self):
        rows=[]
        for j in self.list("jobs"):
            if j["state"] not in ("running","pending"):continue
            try:
                with lock(self.owner_path(j["job_id"],"jobs"),timeout=0):
                    rows.append(self.job(j,"needs_review" if j["state"]=="running" else "interrupted",error={"code":"INTERRUPTED","message":"Revisar recibo; no repetir automáticamente"}))
            except (OSError,HubError):continue
        return rows

def _process_may_exist(pid):
    if pid is None:return False
    if os.name=="nt":
        import ctypes
        k=ctypes.WinDLL("kernel32",use_last_error=True)
        k.OpenProcess.restype=ctypes.c_void_p
        h=k.OpenProcess(0x1000,False,pid)
        if not h:return ctypes.get_last_error()!=87
        code=ctypes.c_ulong()
        k.GetExitCodeProcess.argtypes=(ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong))
        k.CloseHandle.argtypes=(ctypes.c_void_p,)
        try:return not k.GetExitCodeProcess(h,ctypes.byref(code)) or code.value==259
        finally:k.CloseHandle(h)
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
    except PermissionError:return True

def current_checkpoint(studio,path):
    """Receipt of the existing native pointer; never an independent save."""
    name=NATIVE_POINTER[studio]
    if not name:return None
    p=local(Path(path)/name)
    f=fingerprint(p)
    return {"pointer":name,"sha256":f["sha256"],"bytes":f["bytes"]}

class NativeSession:
    def __init__(self,reg,studio,path):
        self.ledger=Ledger(reg);self.path=local(path);self.studio=studio;self.key=identifier()
        now=utc();self.lease=lock(self.ledger.owner_path(self.key),timeout=0);self.lease.__enter__()
        try:
            self.row=self.ledger.create("sessions",self.key,dict(schema="dv.session/v1",revision=0,session_id=self.key,project_id=self.ledger.pid,studio=studio,native=str(self.path),owner=identifier(),opened_utc=now,updated_utc=now,saved=current_checkpoint(studio,self.path),state="open",error=None,child_pid=None))
        except BaseException:self.lease.__exit__(None,None,None);raise
    def attach_child(self,pid):
        self.row=self.ledger.doc("sessions",self.key).change(self.row["revision"],lambda d:d.update(child_pid=pid))
    def checkpoint(self):
        name=NATIVE_POINTER[self.studio]
        if name:
            st=local(self.path/name).stat();signature=(st.st_size,st.st_mtime_ns,st.st_ino)
            if getattr(self,"signature",None)==signature:return self.row
        else:signature=None
        saved=current_checkpoint(self.studio,self.path)
        self.signature=signature
        if saved!=self.row["saved"]:
            self.row=self.ledger.doc("sessions",self.key).change(self.row["revision"],lambda d:d.update(saved=saved))
        return self.row
    def close(self,normal=True):
        try:
            self.checkpoint()
            self.row=self.ledger.doc("sessions",self.key).change(self.row["revision"],lambda d:d.update(state="closed" if normal else "interrupted"))
        finally:self.lease.__exit__(None,None,None)


def settings(reg):
    path=reg.root/".dvisual"/"recovery-settings.json"
    if not path.is_file():return {"schema":"dv.recovery-settings/v1","autosave":True,"interval_s":60}
    d=read(path);require(d.get("schema")=="dv.recovery-settings/v1" and type(d.get("autosave")) is bool,"INVALID_SCHEMA","Ajuste de recuperación inválido");integer(d["interval_s"],30,600);return d

def set_settings(reg,enabled,interval=60):
    require(type(enabled) is bool,"INVALID_SCHEMA","Ajuste inválido");integer(interval,30,600)
    with lock(reg.root/".dvisual"/"recovery-settings.lock"):
        atomic(reg.root/".dvisual"/"recovery-settings.json",{"schema":"dv.recovery-settings/v1","autosave":enabled,"interval_s":interval})
