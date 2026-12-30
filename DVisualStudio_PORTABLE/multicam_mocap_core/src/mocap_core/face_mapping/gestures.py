"""Anatomical sides of a subject facing an unmirrored RGB camera."""
from collections import deque
from copy import deepcopy
from uuid import uuid4
from datetime import datetime, timezone
import numpy as np
from ..facial.contracts import require

# Face Mesh topology. Hairline, temples and external ears are always manual.
REGIONS = {
    "forehead": {"forehead":10, "hairline":None, "temple.L":None, "temple.R":None},
    "brow": {"innerBrow.L":336, "arch.L":334, "outerBrow.L":300,
             "innerBrow.R":107, "arch.R":105, "outerBrow.R":70},
    "eyes": {"innerEye.L":362,"outerEye.L":263,"lid.L":386,"lowerLid.L":374,
             "innerEye.R":133,"outerEye.R":33,"lid.R":159,"lowerLid.R":145},
    "nose": {"root":168,"bridge":6,"tip":1,"wing.L":358,"wing.R":129,"base":2},
    "cheeks": {"cheek.L":454,"cheek.R":234,"malar.L":352,"malar.R":123},
    "mouth": {"corner.L":291,"corner.R":61,"upperLip":0,"lowerLip":17,"bow.L":267,"bow.R":37},
    "jaw": {"jaw.L":397,"jaw.R":172,"chin":152,"chin.L":377,"chin.R":148},
    "ears": {"earTop.L":None,"earTop.R":None,"earBase.L":None,"earBase.R":None,
             "earEdge.L":None,"earEdge.R":None},
}
ANCHORS = {k:v for group in REGIONS.values() for k,v in group.items()}
REGION = {k:r for r,group in REGIONS.items() for k in group}

def mirror(xy,width,enabled=True):
    return [width-1-xy[0] if enabled else xy[0],xy[1]]

def automatic(face):
    return {key:face[i,:2].tolist() for key,i in ANCHORS.items() if i is not None}

class Session:
    def __init__(self,profile=3):
        require(profile in (3,6,20),"Invalid profile")
        self.meta=dict(schema_version=1,session_id=str(uuid4()),created_utc=datetime.now(timezone.utc).isoformat(),
                       camera_id=str(uuid4()),profile=profile,state="new",neutral_revision=0,
                       consent_scope="ephemeral",reference_scale="relative",model_id={},asset_refs=[],
                       calibration_id=None,topology_fingerprint=None,target_catalog_version=1)
        self.views={}
        self.edits=[]
        self.cursor=0
        self.history_epoch=0
        self.version=0
        self.fit=None
        self.calibration=None
        self.frames={}

    def touch(self):
        self.meta.update(state="annotating",calibration_id=None,neutral_revision=self.meta["neutral_revision"]+1)
        self.fit=self.calibration=None

    def points(self,slot):
        result=deepcopy(self.views[slot]["automatic"])
        for event in self.edits[:self.cursor]:
            if event["slot"]==slot and event["sha256"]==self.views[slot]["sha256"]:
                result.update(event["points"])
        return {k:v for k,v in result.items() if v is not None}

    def edit(self,slot,points,source="manual",**info):
        view=self.views[slot]
        require(source in ("manual","finger") and
                (points or {"paint", "clear_region", "forehead_limit"} & info.keys()), "Invalid edit")
        for key,p in points.items():
            require(key in ANCHORS and (p is None or (np.shape(p)==(2,) and
                np.isfinite(p).all() and 0<=p[0]<view["width"] and 0<=p[1]<view["height"])),"Invalid anchor")
        prior=self.points(slot)
        self.edits[self.cursor:]=[dict(slot=slot,sha256=view["sha256"],source=source,operator="local",
            previous={k:prior.get(k) for k in points},points=deepcopy(points),revision=self.meta["neutral_revision"]+int(bool(points)),**info)]
        self.cursor+=1
        self.history_epoch+=1
        if points:self.touch()

    def undo(self,delta=-1):
        if 0<=self.cursor+delta<=len(self.edits):
            lo,hi=sorted((self.cursor,self.cursor+delta))
            self.cursor+=delta
            self.history_epoch+=1
            if any(e["points"] for e in self.edits[lo:hi]):self.touch()

    def status(self,slot):
        view=self.views[slot]
        states={k:("AUTOMATIC" if k in view["automatic"] else "MISSING") for k in ANCHORS}
        for e in self.edits[:self.cursor]:
            if e["slot"]==slot and e["sha256"]==view["sha256"]:
                for k,p in e["points"].items():states[k]="CONFIRMED" if p is not None else "REJECTED"
        return states

    def coverage(self,slot):
        pts=self.points(slot)
        return {r:(len(pts.keys() & group.keys()),len(group)) for r,group in REGIONS.items()}

class Pointer:
    """Hold relative to the face. Only confirm() can produce an edit."""
    def __init__(self,hold_ms=450,radius=.065):
        self.hold=hold_ms*1000000
        self.radius=radius
        self.state="IDLE"
        self.path=[]
        self.samples=deque(maxlen=128)
        self.last=-1

    def arm(self,region,action="point",key=None):
        require(region in REGIONS and action in ("point","pair","trace") and
                (key is None or key in REGIONS[region]),"Invalid selection")
        self.region,self.action,self.key=region,action,key
        self.reset("ARMED")
        self.path=[]

    def reset(self,state="CANCELLED"):
        self.state=state
        self.samples.clear()
        self.keys=()
        self.pending={}
        return state

    def step(self,t,anchors,tips,faces=1,occluded=False):
        if self.state not in ("ARMED","CANDIDATE","STABLE","REVIEW"):
            return self.state
        if faces!=1 or t<=self.last or not {"cheek.L","cheek.R","tip"}<=anchors.keys():
            return self.reset("LOST")
        if self.last>=0 and t-self.last>200000000:
            self.reset("ARMED")
        self.last=t
        scale=np.linalg.norm(np.subtract(anchors["cheek.L"],anchors["cheek.R"]))
        if scale<1 or not np.isfinite(scale):
            return self.reset("LOST")
        origin=np.asarray(anchors["tip"])
        if self.state=="REVIEW":
            return self.state
        if self.state=="STABLE" and not tips and not occluded:
            self.state="REVIEW"
            return self.state
        if occluded or len(tips)!=(2 if self.action=="pair" else 1):
            return self.reset("ARMED")
        chosen={}
        for tip in tips:
            distances=sorted((np.linalg.norm(np.subtract(tip,anchors[k]))/scale,k)
                for k in REGIONS[self.region] if k in anchors and (not self.key or k==self.key))
            if not distances or distances[0][0]>self.radius*(1.5 if self.keys else 1):
                return self.reset("ARMED")
            if len(distances)>1 and distances[1][0]-distances[0][0]<.012:
                return self.reset("ARMED")
            key=distances[0][1]
            if key in chosen:
                return self.reset("ARMED")
            chosen[key]=(np.asarray(tip)-origin)/scale
        keys=tuple(sorted(chosen))
        pts=np.array([chosen[k] for k in keys])
        if self.action=="trace":
            if len(self.path)<512 and (not self.path or np.linalg.norm(pts[0]-self.path[-1][1])>.012):
                self.path.append((keys[0],pts[0].tolist()))
            self.state="CANDIDATE"
            return self.state
        if keys!=self.keys or (self.samples and np.linalg.norm(pts-self.samples[0][1],axis=1).max()>.025):
            self.reset("CANDIDATE")
        self.keys=keys
        self.samples.append((t,pts))
        if t-self.samples[0][0]>=self.hold:
            self.pending=dict(zip(keys,np.median([p for _,p in self.samples],axis=0)))
            self.state="STABLE"
        return self.state

    def finish_trace(self):
        require(self.state=="CANDIDATE" and self.action=="trace" and len(self.path)>=2,"Empty trace")
        self.pending={k:np.median([p for name,p in self.path if name==k],axis=0) for k,_ in self.path}
        self.state="REVIEW"

    def project(self,anchors):
        scale=np.linalg.norm(np.subtract(anchors["cheek.L"],anchors["cheek.R"]))
        return {k:(anchors["tip"]+scale*np.array(p)).tolist() for k,p in self.pending.items()}

    def confirm(self,session,slot):
        require(self.state=="REVIEW" and self.pending,"AMBIGUOUS_GESTURE")
        session.edit(slot,self.project(session.points(slot)),"finger",t_ns=self.last,trace=self.path)
        self.reset("COMMITTED")
