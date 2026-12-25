"""Typed diagnostics, cooperative cancellation and explicit resource budgets."""
from __future__ import annotations
from dataclasses import dataclass,asdict
import threading, math

class NDError(ValueError):
    def __init__(self,code,message,**details):
        super().__init__(message);self.code=code;self.message=message;self.details=details
    def as_dict(self):return {"code":self.code,"message":self.message,"details":self.details}

def check(ok,code,message,**details):
    if not ok:raise NDError(code,message,**details)

def diag(code,message,severity="warning",**details):
    return {"code":code,"message":message,"severity":severity,"details":details}

@dataclass(frozen=True)
class Limits:
    input_bytes:int=256*1024**2
    expanded_bytes:int=512*1024**2
    memory_bytes:int=512*1024**2
    image_pixels:int=32_000_000
    max_dimension:int=16384
    vertices:int=2_000_000
    triangles:int=2_000_000
    files:int=2048
    hierarchy:int=64
    nodes:int=100_000
    cells:int=4_000_000
    compression_ratio:float=200.
    cache_bytes:int=128*1024**2
    def __post_init__(self):
        for k,v in asdict(self).items():
            check((type(v) in (int,float) if k=="compression_ratio" else type(v)==int) and math.isfinite(v) and v>0,"BAD_LIMIT","Presupuesto inválido",field=k)
    def mem(self,n,context):
        check(n<=self.memory_bytes,"MEMORY_BUDGET","Estimación supera presupuesto; reduzca resolución/geometría o autorice límite mayor",estimated_bytes=int(n),context=context,budget=self.memory_bytes)
    def image(self,w,h,channels=4,extra=0):
        check(type(w)==int and type(h)==int and 0<w<=self.max_dimension and 0<h<=self.max_dimension and w*h<=self.image_pixels,
              "IMAGE_LIMIT","Dimensiones/píxeles excesivos",width=w,height=h)
        self.mem(w*h*channels+extra,"decodificación de imagen")

class Job:
    def __init__(self,progress=None,cancel=None):
        self.event=threading.Event();self.progress=progress or (lambda phase,n,total:None);self.external=cancel
    def cancel(self):self.event.set()
    def check(self):
        if self.event.is_set() or (self.external and self.external()):
            raise NDError("CANCELLED","Operación cancelada; no se publica revisión")
    def step(self,stage,done,total):
        self.check();self.progress(stage,done,total);self.check()
