"""UI-independent selection, debounce-compatible filtering and cancellable job pump."""
from __future__ import annotations
import queue,threading,time
from dataclasses import dataclass
from ..classifier import normalize_extensions,matches,parse_rules
from ..models import FOError,require,cancel_check
@dataclass
class View:
    records:list
    logical:int
class Index:
    def __init__(self,snapshot):
        self.snapshot=snapshot
        self.records=sorted(snapshot.records,key=lambda r:(r.relative_path.casefold(),r.relative_path))
        self.ext={}
        for r in self.records:
            self.ext.setdefault(r.extension,[]).append(r)
    def filter(self,filters,cancel=None):
        f=dict(filters)
        if "extensions" in f:
            f["extensions"]=normalize_extensions(f["extensions"]);require(f["extensions"],"FILTER","Extensiones vacías")
        ex=f.get("extensions");candidates=self.records
        if ex and all(x.startswith(".") and x.count(".")==1 for x in ex):
            candidates=sorted((r for x in ex for r in self.ext.get(x,[])),key=lambda r:(r.relative_path.casefold(),r.relative_path))
        rows=[];size=0
        for r in candidates:
            cancel_check(cancel)
            if matches(r,f):rows.append(r);size+=r.size_bytes if r.kind=="file" else 0
        return View(rows,size)
class Selection:
    def __init__(self):
        self.rows=[];self.ids=set();self.generation=0
    def view(self,rows):
        self.rows=rows;self.ids.clear();self.generation+=1
    def choose(self,ids,page):
        visible={r.record_id for r in page if r.kind=="file"}
        self.ids.difference_update(visible);self.ids.update(set(ids)&visible);self.generation+=1
    def all(self,rows=None):
        self.ids.update(r.record_id for r in (self.rows if rows is None else rows) if r.kind=="file");self.generation+=1
    def clear(self):
        self.ids.clear();self.generation+=1
    def selected(self):return [r for r in self.rows if r.record_id in self.ids and r.kind=="file"]
class Worker:
    """One daemon worker at a time; every message consumed by Tk's main thread."""
    def __init__(self):self.queue=queue.Queue();self.thread=None;self.cancel=threading.Event();self.serial=0;self._active=False
    @property
    def busy(self):return self._active
    def start(self,fn):
        require(not self.busy,"BUSY","Otra operación está en curso")
        self._active=True;self.serial+=1;serial=self.serial;self.cancel=threading.Event();event=self.cancel
        def emit(e):self.queue.put((serial,"progress",e))
        def run():
            try:value=fn(event,emit);kind="result"
            except Exception as e:kind="error";value=str(e)
            except BaseException as e:kind="error";value="Interrupción: "+str(e)
            self._active=False;self.queue.put((serial,kind,value))
        self.thread=threading.Thread(target=run,name="FolderOptimizer",daemon=True);self.thread.start();return serial
    def stop(self):self.cancel.set()
    def drain(self,callback,seconds=.012,limit=40):
        deadline=time.monotonic()+seconds;n=0
        while n<limit and time.monotonic()<deadline:
            try:serial,kind,value=self.queue.get_nowait()
            except queue.Empty:break
            if serial==self.serial:callback(kind,value)
            n+=1
def rule_document(rules):
    from ..models import as_data
    return {"schema_version":1,"rules":[as_data(r) for r in parse_rules({"schema_version":1,"rules":rules})]}
