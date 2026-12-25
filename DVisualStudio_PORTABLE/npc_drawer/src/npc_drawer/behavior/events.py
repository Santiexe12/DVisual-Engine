"""Typed simulation event activation, edge-triggered conditions and bounded manual IDs."""
from __future__ import annotations
from collections import OrderedDict
from .conditions import evaluate,value_type
from ..core.errors import check
class EventEngine:
    def __init__(self,events,keys,max_seen=4096):
        self.events={e["id"]:e for e in events};self.keys=keys;self.active={};self.last={};self.seen=OrderedDict();self.max_seen=max_seen
    def emit(self,event_id,instance_id,payload,now,context):
        check(event_id in self.events and isinstance(instance_id,str) and 0<len(instance_id)<=128 and isinstance(payload,dict),"EVENT","Evento inválido")
        if instance_id in self.seen:return False
        for k,v in payload.items():check(k in self.keys and value_type(v,self.keys[k]),"EVENT_PAYLOAD","Valor no tipado",key=k)
        self.seen[instance_id]=now
        while len(self.seen)>self.max_seen:self.seen.popitem(last=False)
        context.update(payload);e=self.events[event_id]
        if evaluate(e.get("condition"),context,self.keys) is True:self.active[event_id]=now
        return True
    def refresh(self,now,ctx):
        changes=[]
        for id,e in self.events.items():
            cond=e.get("condition")
            current=evaluate(cond,ctx,self.keys) if cond is not None else False
            if current is True and self.last.get(id) is not True and id not in self.active:
                self.active[id]=now;changes.append(("event_start",id))
            self.last[id]=current
            if id in self.active:
                expired=bool(e.get("duration",0)>0 and now-self.active[id]>=e["duration"])
                ended=e.get("end_condition") is not None and evaluate(e["end_condition"],ctx,self.keys) is True
                if expired or ended or (cond is not None and current is not True):
                    self.active.pop(id);changes.append(("event_end",id))
        return changes
    def best(self,agent):
        es=[self.events[id] for id in self.active if (not self.events[id].get("agent_ids") or agent["id"] in self.events[id]["agent_ids"]) and (not self.events[id].get("group_ids") or agent.get("group_id") in self.events[id]["group_ids"])]
        return min(es,key=lambda e:(-e.get("priority",0),e["id"])) if es else None
