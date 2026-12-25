"""Reference-safe atomic commands with bounded reversible record diffs."""
from __future__ import annotations
import copy
from ..core.errors import check,NDError
from ..core.safeio import canonical
from .models import COLLECTIONS,init,validate_behavior
class Command:
    def __init__(self,label,changes):
        self.label=label;self.changes=copy.deepcopy(changes);self.bytes=len(canonical(changes))
    def _use(self,doc,side):
        opposite="before" if side=="after" else "after";updated={}
        for k,change in self.changes.items():
            existing=doc.data.get(k,[]);rows={r["id"]:r for r in existing}
            check([r["id"] for r in existing]==change["order_"+opposite] and all(rows.get(id)==v for id,v in change[opposite].items()),"HISTORY_CONFLICT","Documento cambió fuera del comando")
            for id,value in change[side].items():
                if value is None:rows.pop(id,None)
                else:rows[id]=copy.deepcopy(value)
            updated[k]=[rows[id] for id in change["order_"+side]]
        before={k:doc.data[k] for k in updated};revision=doc.data["behavior_revision"]
        try:
            doc.data.update(updated);doc.data["behavior_revision"]=revision+1;validate_behavior(doc)
        except BaseException:doc.data.update(before);doc.data["behavior_revision"]=revision;raise
    def apply(self,doc):self._use(doc,"after")
    def revert(self,doc):self._use(doc,"before")
class CommandHistory:
    def __init__(self,doc,max_bytes=64*1024**2,max_commands=256):
        self.doc=doc;init(doc);self.max_bytes=max_bytes;self.max_commands=max_commands;self.undo_stack=[];self.redo_stack=[];self.bytes=0;self.compacted=0
    @staticmethod
    def _diff(before,after):
        out={}
        for k in COLLECTIONS:
            a,b=before[k],after[k]
            if a==b:continue
            ma={r["id"]:r for r in a};mb={r["id"]:r for r in b};changed={i for i in ma.keys()|mb.keys() if ma.get(i)!=mb.get(i)}
            out[k]={"before":{i:ma.get(i) for i in sorted(changed)},"after":{i:mb.get(i) for i in sorted(changed)},"order_before":[r["id"] for r in a],"order_after":[r["id"] for r in b]}
        return out
    def transact(self,label,func):
        d=self.doc.data;before={k:copy.deepcopy(d.get(k,[])) for k in COLLECTIONS};rr=d["behavior_revision"]
        try:
            result=func(d);validate_behavior(self.doc)
            c=Command(label,self._diff(before,{k:d.get(k,[]) for k in COLLECTIONS}))
            if not c.changes:return result
            check(c.bytes<=self.max_bytes,"UNDO_BUDGET","Comando excede presupuesto de historial; divida operación")
            d["behavior_revision"]=rr+1
        except BaseException:
            d.update(before);d["behavior_revision"]=rr;raise
        self.bytes-=sum(x.bytes for x in self.redo_stack);self.redo_stack.clear()
        self.undo_stack.append(c);self.bytes+=c.bytes
        while self.bytes>self.max_bytes or len(self.undo_stack)>self.max_commands:
            self.bytes-=self.undo_stack.pop(0).bytes;self.compacted+=1
        return result
    def undo(self):
        if not self.undo_stack:return False
        c=self.undo_stack[-1];c.revert(self.doc);self.undo_stack.pop();self.redo_stack.append(c);return True
    def redo(self):
        if not self.redo_stack:return False
        c=self.redo_stack[-1];c.apply(self.doc);self.redo_stack.pop();self.undo_stack.append(c);return True
    def report(self):return {"undo":len(self.undo_stack),"redo":len(self.redo_stack),"bytes":self.bytes,"compacted":self.compacted,"revision":self.doc.data["behavior_revision"]}
