"""Versioned public contracts. No filesystem mutations."""
from __future__ import annotations
from dataclasses import dataclass,asdict,field,fields
from enum import Enum
import hashlib,json,uuid,time
from typing import Any

SCHEMA=1
class FOError(Exception):
    def __init__(self,code,message):
        super().__init__(message);self.code=code
class Cancelled(FOError):
    def __init__(self):super().__init__("CANCELLED","Operación cancelada")
def require(ok,code,msg):
    if not ok:raise FOError(code,msg)
def uid():return uuid.uuid4().hex
def now():return time.time_ns()
def canonical(data):return json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def digest(data):return hashlib.sha256(canonical(data).encode("utf-8")).hexdigest()
def cancel_check(cancel):
    if cancel is not None and (cancel.is_set() if hasattr(cancel,"is_set") else cancel()):raise Cancelled()
def as_data(x):return asdict(x) if hasattr(x,"__dataclass_fields__") else x
def strict(cls,data):
    require(isinstance(data,dict) and set(data)=={f.name for f in fields(cls)},"SCHEMA",f"Campos inválidos: {cls.__name__}")
    if "schema_version" in data:require(type(data["schema_version"]) is int and data["schema_version"]==SCHEMA,"SCHEMA","Versión no soportada")
    return cls(**data)

class Action(str,Enum):
    ANALYZE="analyze";COPY="copy";MOVE="move";EXTENSION="organize_extension";CATEGORY="organize_category";QUARANTINE="quarantine";TRASH="trash";DELETE="delete";PURGE="purge";RESTORE="restore"
class State(str,Enum):
    PLANNED="PLANNED";INTENT="INTENT_RECORDED";STAGED="STAGED";VERIFIED="VERIFIED";COMMITTED="COMMITTED";SKIPPED="SKIPPED";FAILED="FAILED";RECOVERY="RECOVERY_REQUIRED";RESTORED="RESTORED";PURGED="PURGED"
TERMINAL={State.COMMITTED.value,State.SKIPPED.value,State.FAILED.value,State.RESTORED.value,State.PURGED.value}

@dataclass(frozen=True)
class FileRecord:
    record_id:str;root_id:str;relative_path:str;size_bytes:int;mtime_ns:int;device:int;inode_or_file_id:int;kind:str;extension:str;category:str;attributes:dict;flags:list[str];hardlink_id:str|None;read_state:str
    @property
    def identity(self):return dict(size=self.size_bytes,mtime=self.mtime_ns,device=self.device,inode=self.inode_or_file_id,nlink=self.attributes.get("nlink",0),kind=self.kind)
@dataclass
class Snapshot:
    schema_version:int;id:str;root_id:str;root:str;volume:int;root_identity:dict;started_ns:int;finished_ns:int;options:dict;total:dict;errors:list[dict];complete:bool;records:list[FileRecord];warnings:list[str]
@dataclass
class Analysis:
    schema_version:int;snapshot_id:str;id:str;duplicates:list[dict];pbr_candidates:list[dict];godot:dict;warnings:list[str];errors:list[dict];complete:bool
@dataclass(frozen=True)
class Rule:
    id:str;priority:int;enabled:bool;predicates:dict;destination:str;exclusions:list[str]
@dataclass
class PlanItem:
    id:str;record_id:str;source:str;destination:str|None;action:str;reason:str;identity:dict;bytes:int;references:list[str];risk:str;preconditions:dict;collision_policy:str;blocked:str|None
@dataclass
class Plan:
    schema_version:int;id:str;snapshot_id:str;root:str;root_identity:dict;destination:str|None;destination_identity:dict|None;items:list[PlanItem];policy:dict;estimates:dict;warnings:list[str];blocks:list[str];digest:str=""
    def data(self):return asdict(self)
    def seal(self):
        d=self.data();d.pop("digest");self.digest=digest(d);return self
    def check(self):
        d=self.data();v=d.pop("digest")
        require(type(self.schema_version)is int and self.schema_version==SCHEMA and isinstance(v,str) and v==digest(d),"PLAN_DIGEST","El plan fue modificado")
        require(isinstance(self.id,str) and len(self.id)==32 and all(c in "0123456789abcdef" for c in self.id) and isinstance(self.root,str) and isinstance(self.items,list) and bool(self.items),"SCHEMA","Plan inválido")
        require(len({i.id for i in self.items})==len(self.items),"SCHEMA","Items duplicados")
        for i in self.items:
            require(isinstance(i.id,str) and len(i.id)==32 and all(c in "0123456789abcdef" for c in i.id) and i.action in {a.value for a in Action} and isinstance(i.source,str) and isinstance(i.preconditions,dict) and type(i.bytes)is int and i.bytes>=0,"SCHEMA","Item inválido")
            require(isinstance(i.identity,dict) and set(i.identity)=={"size","mtime","device","inode","nlink","kind"} and all(type(i.identity[k]) is int for k in ("size","mtime","device","inode","nlink")),"SCHEMA","Identidad inválida")
        return self
    @classmethod
    def parse(cls,d):
        obj=strict(cls,d);require(isinstance(obj.items,list),"SCHEMA","Items inválidos")
        obj.items=[strict(PlanItem,x) for x in obj.items];return obj.check()
@dataclass
class ValidationReport:
    schema_version:int;plan_id:str;digest:str;valid:bool;eligible:int;blocked:list[dict];warnings:list[str]
@dataclass
class RunReport:
    schema_version:int;run_id:str;plan_id:str;state:str;requested:int;applied:int;skipped:int;failed:int;recovery_required:int;bytes_logical:int;bytes_freed_estimated:int|None;errors:list[dict];journal:str
@dataclass
class RecoveryReport:
    schema_version:int;reconciled:int;pending:list[dict];errors:list[dict]
@dataclass
class ProgressEvent:
    phase:str;processed:int;total:int|None;bytes:int;message:str;severity:str;timestamp:int
class Progress:
    def __init__(self,emit=None):self.emit=emit or (lambda e:None);self.last=0.
    def send(self,phase,n=0,total=None,bytes=0,message="",severity="info",terminal=False):
        t=time.monotonic()
        if terminal or t-self.last>=.125:
            self.last=t;self.emit(ProgressEvent(phase,n,total,bytes,message,severity,now()))
