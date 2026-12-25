from __future__ import annotations
from dataclasses import dataclass,field,asdict
from enum import Enum
from collections import OrderedDict
import math
from ..core.errors import check
from ..behavior.models import position,num
class Status(str,Enum):
    OK="OK";PARTIAL="PARTIAL";UNREACHABLE="UNREACHABLE";INVALID="INVALID";STALE="STALE";CANCELLED="CANCELLED"
@dataclass(frozen=True)
class PathRequest:
    start:tuple
    end:tuple
    start_surface:str
    end_surface:str
    profile_id:str
    revision:int
    snap_tolerance:float=.5
    allow_partial:bool=True
    required_portal:str|None=None
    def __post_init__(self):
        object.__setattr__(self,"start",tuple(position(self.start)));object.__setattr__(self,"end",tuple(position(self.end)))
        num(self.snap_tolerance,0,10,"snap")
        check(type(self.revision) is int and self.revision>=0,"NAV_REVISION","Revisión inválida")
@dataclass(frozen=True)
class Waypoint:
    position:tuple
    surface_id:str
    portal_id:str|None=None
    duration:float=0.
@dataclass(frozen=True)
class PathResult:
    status:Status
    revision:int
    waypoints:tuple=()
    corridor:tuple=()
    cost:float=0.
    length:float=0.
    reason:str=""
    diagnostics:tuple=()
    snapped_start:float=0.
    snapped_end:float=0.
    def to_json(self):
        d=asdict(self);d["status"]=self.status.value;return d
@dataclass
class LocalPath:
    status:Status
    points:list
    corridor:list
    cost:float=0.
    reason:str=""
    diagnostics:tuple=()
def length(points):return sum(math.dist(a,b) for a,b in zip(points,points[1:]))
class LRU:
    def __init__(self,max_entries=512,max_points=200000):
        self.items=OrderedDict();self.max_entries=max_entries;self.max_points=max_points;self.size=0;self.hits=0;self.misses=0
    def get(self,key):
        if key not in self.items:self.misses+=1;return None
        self.hits+=1;v,n=self.items.pop(key);self.items[key]=(v,n);return v
    def put(self,key,value,points=1):
        if key in self.items:self.size-=self.items.pop(key)[1]
        if points>self.max_points:return
        self.items[key]=(value,points);self.size+=points
        while len(self.items)>self.max_entries or self.size>self.max_points:self.size-=self.items.popitem(last=False)[1][1]
    def clear(self):self.items.clear();self.size=0
