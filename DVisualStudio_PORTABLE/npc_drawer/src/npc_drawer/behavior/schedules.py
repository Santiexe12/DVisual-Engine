"""Weekly half-open agenda, midnight wrapping, deterministic conflict resolution."""
from __future__ import annotations
from ..core.errors import check
from .conditions import evaluate
DAY=86400;WEEK=7*DAY
def intervals(entry):
    start,end=entry["start"],entry["end"]
    for day in entry.get("days",list(range(7))):
        a=day*DAY+start;b=day*DAY+end+(DAY if end<start else 0)
        if b<=WEEK:yield a,b
        else:yield a,WEEK;yield 0,b-WEEK
def active(entry,seconds):
    sec=int(seconds)
    if entry.get("recurrence","weekly")=="once":
        week=entry.get("week",0)*WEEK
        return any(week+day*DAY+entry["start"]<=sec<week+day*DAY+entry["end"]+(DAY if entry["end"]<entry["start"] else 0) for day in entry.get("days",list(range(7))))
    sec%=WEEK
    return any(a<=sec<b for a,b in intervals(entry))
def choose(schedule,seconds,ctx,keys):
    if not schedule:return None
    candidates=[e for e in schedule.get("entries",[]) if active(e,seconds) and evaluate(e.get("condition"),ctx,keys) is True]
    return min(candidates,key=lambda e:(-e.get("priority",0),e["id"])) if candidates else None
def conflicts(schedule):
    # Sweep weekly intervals sorted by start; cap output for pathological input.
    rows=sorted((a,b,e["id"],e.get("priority",0)) for e in schedule.get("entries",[]) for a,b in intervals(e))
    active_rows=[];seen=set();out=[]
    for a,b,uid,pri in rows:
        active_rows=[x for x in active_rows if x[1]>a]
        for x,y,id2,p2 in active_rows:
            if id2==uid:continue
            pair=tuple(sorted((uid,id2)))
            if pair not in seen:
                seen.add(pair);out.append({"entries":list(pair),"start":a,"end":min(b,y),"equal_priority":pri==p2})
                if len(out)>=10000:return out
        active_rows.append((a,b,uid,pri))
    return out
