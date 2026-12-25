"""Finite capacity, TTL, cooldown, FIFO and explicit cancellation."""
from __future__ import annotations
from collections import OrderedDict
from ..core.errors import check
class ReservationPool:
    def __init__(self,capacity,ttl,cooldown=0.,queue_limit=4096):
        self.capacity=int(capacity);self.ttl=float(ttl);self.cooldown=float(cooldown);self.queue_limit=queue_limit
        self.active={};self.queue=OrderedDict();self.cooling=[];self.max_occupancy=0;self.expired=0;self.denied=0;self.granted=0;self.enabled=True
    def _advance(self,now):
        self.cooling=[v for v in self.cooling if v>now]
        for id,until in list(self.active.items()):
            if until<=now:
                self.active.pop(id);self.expired+=1
                if self.cooldown:self.cooling.append(now+self.cooldown)
        for id,until in list(self.queue.items()):
            if until<=now:self.queue.pop(id);self.expired+=1
        while self.enabled and self.queue and len(self.active)+len(self.cooling)<self.capacity:
            id,_=self.queue.popitem(last=False);self.active[id]=now+self.ttl;self.granted+=1
        self.max_occupancy=max(self.max_occupancy,len(self.active))
    def request(self,id,now,wait_ttl=None):
        self._advance(now)
        if not self.enabled:return "DISABLED"
        if id in self.active:return "GRANTED"
        if id in self.queue:return "QUEUED"
        if len(self.active)+len(self.cooling)<self.capacity and not self.queue:
            self.active[id]=now+self.ttl;self.granted+=1;self.max_occupancy=max(self.max_occupancy,len(self.active));return "GRANTED"
        if len(self.queue)>=self.queue_limit:self.denied+=1;return "FULL"
        self.queue[id]=now+(wait_ttl if wait_ttl is not None else self.ttl);return "QUEUED"
    def status(self,id,now):
        self._advance(now)
        return "GRANTED" if id in self.active else "QUEUED" if id in self.queue else "EXPIRED"
    def release(self,id,now):
        self.queue.pop(id,None)
        if self.active.pop(id,None) is not None and self.cooldown:self.cooling.append(now+self.cooldown)
        self._advance(now)
    def invalidate(self):
        self.enabled=False;ids=set(self.active)|set(self.queue);self.active.clear();self.queue.clear();self.cooling.clear();return ids
    def enable(self):self.enabled=True
    def tick(self,now):self._advance(now)
    def report(self):return {"occupied":len(self.active),"queued":len(self.queue),"capacity":self.capacity,"peak_occupied":self.max_occupancy,"granted":self.granted,"expired":self.expired,"denied":self.denied}
