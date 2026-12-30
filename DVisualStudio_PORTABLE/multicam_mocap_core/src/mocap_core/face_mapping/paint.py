# SPDX-License-Identifier: GPL-3.0-or-later
"""Regional brush. Coordinates belong to a specific reference, never to the widget."""
import numpy as np
from .gestures import REGIONS, REGION
from ..facial.contracts import require

COLORS = dict(forehead="#f4c557", brow="#c79af8", eyes="#51c9ff", nose="#ff975a",
              cheeks="#45d6ae", mouth="#ff7697", jaw="#919bfa", ears="#c6d885")
RADII = dict(forehead=.062, brow=.027, eyes=.021, nose=.035, cheeks=.064,
             mouth=.024, jaw=.043, ears=.033)
# Geometry used only to guide drawing. Optional landmarks are never inferred as observations.
SPLIT = ("brow", "eyes", "cheeks", "ears")
MAX_PATH = 160
MAX_STROKES = 128


def span(points):
    estimates = []
    for l, r, ratio in (("cheek.L","cheek.R",1), ("outerEye.L","outerEye.R",.68),
                        ("jaw.L","jaw.R",.80), ("forehead","chin",1.35)):
        if l in points and r in points:
            estimates.append(np.linalg.norm(np.subtract(points[l], points[r]))/ratio)
    return max(1., float(np.median(estimates))) if estimates else 0.


def group(region, side):
    return [k for k in REGIONS[region] if not side or k.endswith(side)]


def centers(points, region):
    """Build guides from actual anchors. The two sides are never averaged together."""
    size = span(points)
    for side in ((".L", ".R") if region in SPLIT else ("",)):
        xy = [points[k] for k in group(region,side) if k in points]
        if not xy:
            continue
        if region == "forehead":
            for side_id in (".L",".R"):
                brow=points.get("outerBrow"+side_id)
                if brow is not None and "forehead" in points:
                    top=np.asarray(points["forehead"])
                    xy += [brow, (.72*top+.28*np.asarray(brow)+
                                  .42*(np.asarray(brow)-points.get("root",brow))).tolist()]
        if region == "cheeks" and "malar"+side in points:
            m=np.asarray(points["malar"+side])
            if "jaw"+side in points:
                xy.append(.33*m+.67*np.asarray(points["jaw"+side]))
            if "wing"+side in points:
                xy.append(.35*m+.65*np.asarray(points["wing"+side]))
        if region == "jaw":
            xy += [points[k] for k in ("lowerLip",) if k in points]
        yield np.asarray(xy,float), max(2., size*RADII[region])


def guidance(session, slot):
    """Review missing or geometrically inconsistent points. No invented model confidence."""
    view=session.views[slot]
    points=session.points(slot)
    size=span(points)
    hidden=".L" if view["estimated_pose_deg"][0]>0 else ".R"
    profile=abs(view["estimated_pose_deg"][0])>=55
    corrected={key for e in session.edits[:session.cursor]
               if e["slot"]==slot and e["sha256"]==view["sha256"] for key in e["points"]}
    issues={}
    for name,keys in REGIONS.items():
        expected=[k for k,v in keys.items() if v is not None and not (profile and k.endswith(hidden))]
        missing=[k for k in expected if k not in points and k not in corrected]
        if missing:issues[name]=missing
    if not profile and size:
        for a,b,lo,hi in [("corner.L","corner.R",.13,.70),("wing.L","wing.R",.06,.46),
                          ("forehead","chin",.65,2.15)]+[
                (x+s,y+s,l,h) for s in (".L",".R") for x,y,l,h in
                (("outerEye","innerEye",.06,.41),("outerBrow","innerBrow",.07,.48))]:
            if a in points and b in points and not {a,b}&corrected:
                d=np.linalg.norm(np.subtract(points[a],points[b]))/size
                # Comparable neutral views refine the broad fallback ranges.
                from .views import role
                samples=[]
                if role(slot)=="neutral":
                    for other,v in session.views.items():
                        if other==slot or role(other)!="neutral":continue
                        if max(abs(np.subtract(view["estimated_pose_deg"],v["estimated_pose_deg"])))>25:continue
                        ref=session.points(other)
                        scale=span(ref)
                        if a in ref and b in ref and scale>30:
                            samples.append(np.linalg.norm(np.subtract(ref[a],ref[b]))/scale)
                unusual=False
                if len(samples)>=2:
                    median=np.median(samples)
                    unusual=abs(d-median)>max(.045,.32*median,3*np.median(abs(np.array(samples)-median)))
                if unusual or not lo<=d<=hi:issues.setdefault(REGION[a],[]).extend([a,b])
    return issues


class Warp:
    """Robust similarity transform, with local residuals from neighboring landmarks."""
    def __init__(self, source, target):
        import cv2
        shared=[k for k in source if k in target]
        if len(shared)<6:
            raise ValueError("alignment")
        a=np.array([source[k] for k in shared],float)
        b=np.array([target[k] for k in shared],float)
        width=span(target)
        if width<30 or span(source)<30:
            raise ValueError("alignment")
        m,_=cv2.estimateAffinePartial2D(a,b,method=cv2.LMEDS)
        if m is None or not np.isfinite(m).all():raise ValueError("alignment")
        self.m=m
        residual=b-self.linear(a)
        valid=np.linalg.norm(residual,axis=1)<.13*width
        if valid.sum()<max(6,len(a)*.65):raise ValueError("alignment")
        self.xy=a[valid]
        self.offset=residual[valid]
        self.scale=span(source)

    def linear(self, xy):
        return np.asarray(xy) @ self.m[:,:2].T+self.m[:,2]

    def __call__(self, xy):
        p=np.atleast_2d(xy)
        d2=np.sum((p[:,None]-self.xy)**2,axis=2)
        w=1/(d2+(.025*self.scale)**2)**1.5
        return self.linear(p)+(w@self.offset)/w.sum(axis=1)[:,None]


def strokes(s,slot):
    if slot not in s.views:return []
    return [e["paint"] for e in s.edits[:s.cursor] if "paint" in e and
            e["slot"]==slot and e["sha256"]==s.views[slot]["sha256"]]


def validate(event,view):
    brush=event.get("paint")
    require(isinstance(brush,dict) and brush.get("region") in COLORS and
            brush.get("v")==1 and isinstance(brush.get("path"),list) and
            2<=len(brush["path"])<=MAX_PATH,"Invalid brush")
    path=np.asarray(brush["path"],float)
    require(path.shape==(len(path),2) and np.isfinite(path).all() and
            np.all(path>=0) and np.all(path<[view["width"],view["height"]]) and
            isinstance(brush.get("radius"),(int,float)) and
            1<=brush["radius"]<=max(view["width"],view["height"]) and
            bool(event["points"]) and all(REGION.get(k)==brush["region"] for k in event["points"]),
            "Invalid stroke geometry")


class Brush:
    def __init__(self):
        self.reset()

    def reset(self):
        self.path=[]
        self.pending=None
        self.start=self.last=self.withdraw=None
        self.previous=None
        self.token=None
        self.radius=1.
        self.source=None

    def begin(self,s,slot,region,source):
        self.reset()
        v=s.views[slot]
        self.token=(slot,v["sha256"],s.meta["neutral_revision"],region)
        self.source=source
        self.radius=max(2.,span(s.points(slot))*RADII[region])

    def append(self,xy,view):
        p=np.asarray(xy,float)
        if not np.isfinite(p).all() or np.any(p<0) or np.any(p>=[view["width"],view["height"]]):
            return False
        if self.path:
            delta=np.linalg.norm(p-self.path[-1])
            if delta<max(1.,.14*self.radius):return True
            if self.source=="finger":
                if delta>self.radius*6:return False
                p=.7*p+.3*np.asarray(self.path[-1])
        if len(self.path)>=MAX_PATH:self.path=self.path[::2]
        self.path.append(p.tolist())
        return True

    def finish(self,s):
        """Pull only nearby anchors toward the center of the trace. Never swap sides."""
        if not self.token or len(self.path)<2:return "short"
        slot,sha,revision,region=self.token
        points=s.points(slot)
        width=span(points)
        if width<30:return "anchors"
        path=np.asarray(self.path)
        if np.linalg.norm(np.ptp(path,axis=0))<.55*self.radius:return "short"
        # Sample the full polyline, including quick mouse drags.
        dense=np.concatenate([np.linspace(a,b,min(32,2+int(np.linalg.norm(b-a)/self.radius*3)))
                              for a,b in zip(path,path[1:])])
        guides=list(centers(points,region))
        if not guides:return "anchors"
        import cv2
        inside=np.zeros(len(dense),bool)
        for xy,r in guides:
            hull=cv2.convexHull(xy.astype(np.float32))
            inside |= np.array([cv2.pointPolygonTest(hull,tuple(pt),True)>=-2*r for pt in dense])
        if inside.mean()<.75:return "outside"
        updates={}
        for k in REGIONS[region]:
            if k not in points:continue
            p=np.array(points[k])
            dist=np.linalg.norm(dense-p,axis=1)
            if dist.min()>1.8*self.radius:continue
            # A soft local fit preserves the original anatomy and limits drift.
            close=dist<=dist.min()+self.radius*.45
            delta=np.median(dense[close],axis=0)-p
            length=np.linalg.norm(delta)
            limit=min(.032*width,.85*self.radius)
            target=p+delta*min(.72,limit/max(length,1e-8))
            updates[k]=target.tolist()
        if not updates and region in ("forehead","cheeks","jaw"):
            # Interior strokes identify an area, not an exact boundary. Use only
            # a small translation normal to the local contour and ask for review.
            keys=[k for k in REGIONS[region] if k in points]
            mid=np.median(dense,axis=0)
            if not keys:return "anchors"
            k=min(keys,key=lambda key:np.linalg.norm(mid-points[key]))
            v=np.asarray(points[k])
            if np.linalg.norm(mid-v)>.31*width:return "near"
            center=np.mean(min(guides,key=lambda a:np.linalg.norm(a[0].mean(0)-mid))[0],axis=0)
            axis=v-center
            axis/=max(np.linalg.norm(axis),1.)
            step=np.clip((mid-center)@axis*.18,-.018*width,.018*width)
            updates[k]=np.clip(v+step*axis,[0.,0.],[s.views[slot]["width"]-1,s.views[slot]["height"]-1]).tolist()
        if not updates:return "near"
        self.pending=updates
        return "review"

    def commit(self,s):
        if not self.pending or not self.token:return False
        slot,sha,revision,region=self.token
        if slot not in s.views or s.views[slot]["sha256"]!=sha or revision!=s.meta["neutral_revision"]:
            self.reset()
            return False
        if len(strokes(s,slot))>=MAX_STROKES or s.cursor>=10000:return False
        brush=dict(v=1,region=region,path=self.path,radius=float(self.radius))
        validate(dict(paint=brush,points=self.pending),s.views[slot])
        s.edit(slot,self.pending,self.source,paint=brush)
        self.reset()
        return True

    def feed(self,s,slot,region,packet,live):
        """One deliberate dwell arms a stroke. Loss, jumps and a second hand cancel it."""
        if packet.count!=1 or not live or len(packet.hands)>1:
            self.reset()
            return "lost"
        ref=s.views[slot]
        t=packet.t_ns
        if not self.pending and self.last is not None and (t<=self.last or t-self.last>420_000_000):
            self.reset()
            return "lost"
        if max(abs(np.subtract(packet.angles,ref["estimated_pose_deg"])))>23:
            self.reset()
            return "align"
        if self.pending:
            self.last=t
            return "review"
        tips=list(packet.tips())
        if not packet.hands:
            if self.path:
                if self.withdraw is None:self.withdraw=t
                self.last=t
                if t-self.withdraw>=180_000_000:
                    state=self.finish(s)
                    if state!="review":self.reset()
                    return state
                return "hold"
            self.reset()
            return "ready"
        if len(tips)!=1:
            self.reset()
            return "blocked"
        self.withdraw=None
        try:
            warp=Warp(live,ref["automatic"] or s.points(slot))
        except ValueError:
            self.reset()
            return "align"
        tip=warp(tips[0])[0]
        width=span(live)
        palm=packet.hands[0].xy[[0,5,9,13,17,12,16,20]]*packet.rgb.shape[1::-1]
        anchors=np.array([live[k] for k in REGIONS[region] if k in live])
        if len(anchors) and np.linalg.norm(palm[:,None]-anchors,axis=2).min()<width*.045:
            self.reset()
            return "blocked"
        if self.start is None:
            self.begin(s,slot,region,"finger")
            self.previous=tip
            self.start=t
        self.last=t
        if not self.path:
            if np.linalg.norm(tip-self.previous)>self.radius:
                self.previous=tip
                self.start=t
            if t-self.start<220_000_000:return "hold"
        if not self.append(tip,ref):
            self.reset()
            return "lost"
        return "drawing"
