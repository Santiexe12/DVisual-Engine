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


def centers(points, region, cap=None):
    """Build guides from actual anchors. The two sides are never averaged together."""
    size = span(points)
    for side in ((".L", ".R") if region in SPLIT else ("",)):
        xy = [points[k] for k in group(region,side) if k in points]
        if not xy:
            continue
        if region == "forehead":
            if cap is not None:
                xy.extend(cap)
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


def history(s, slot):
    if slot not in s.views:
        return
    digest = s.views[slot]["sha256"]
    for e in s.edits[:s.cursor]:
        if e["slot"] == slot and e["sha256"] == digest:
            yield e


def strokes(s, slot, unapplied=False):
    result = []
    for e in history(s, slot):
        clear = e.get("clear_region") or (e.get("paint_fit") if unapplied else None)
        if clear:
            result = [p for p in result if p["region"] != clear]
        if "paint" in e and (not unapplied or e["paint"]["v"] == 2):
            result.append(e["paint"])
    return result


def forehead_cap(s, slot, points, paths):
    """A visual guide only. A manually chosen upper edge takes precedence."""
    if not {"root", "forehead"} <= points.keys():
        return None
    top = np.asarray(points["forehead"])
    size = span(points)
    up = top.astype(float) - points["root"]
    up /= max(1., np.linalg.norm(up))
    side = np.array([-up[1], up[0]])
    limit = None
    for e in history(s, slot):
        if "forehead_limit" in e:
            limit = e["forehead_limit"]
        if e.get("clear_region") == "forehead":
            limit = None
    height = max(0., (np.asarray(points.get("hairline", top))-top)@up)
    width = .29*size
    for item in paths:
        if item["region"] != "forehead":
            continue
        delta = np.array(item["path"])-top
        height = max(height, (delta@up).max())
        width = max(width, abs(delta@side).max())
    if limit is not None:
        height = (np.asarray(limit)-top)@up
    center = top + np.clip(height, 0, .48*size)*up
    edge = min(.50*size, width)*side
    return [center-edge, center, center+edge]


def validate(event, view):
    brush = event.get("paint")
    require(isinstance(brush, dict) and brush.get("region") in COLORS and
            brush.get("v") in (1, 2) and isinstance(brush.get("path"), list) and
            (2 if brush["v"] == 1 else 1) <= len(brush["path"]) <= MAX_PATH, "Invalid brush")
    path = np.asarray(brush["path"], float)
    require(path.shape == (len(path), 2) and np.isfinite(path).all() and
            np.all(path >= 0) and np.all(path < [view["width"], view["height"]]) and
            isinstance(brush.get("radius"), (int, float)) and
            1 <= brush["radius"] <= max(view["width"], view["height"]) and
            bool(event["points"]) == (brush["v"] == 1) and
            all(REGION.get(k) == brush["region"] for k in event["points"]),
            "Invalid stroke geometry")


def propose(s, slot, region):
    """Pool new strokes once. Never push anatomical points toward distant ink."""
    pts = s.points(slot)
    width = span(pts)
    if width < 30 or not region:
        return {}
    radius = max(2., width*RADII[region])
    samples = []
    for item in strokes(s, slot, unapplied=True):
        if item["region"] != region:
            continue
        path = np.asarray(item["path"])
        samples.append(path)
        for a, b in zip(path, path[1:]):
            length = np.linalg.norm(a-b)
            if length > radius:
                samples.append(np.linspace(a, b, min(80, 2+int(length/radius*2))))
    if not samples:
        return {}
    dense = np.concatenate(samples)
    result = {}
    for k in REGIONS[region]:
        if k not in pts:
            continue
        p = np.asarray(pts[k])
        dist = np.linalg.norm(dense-p, axis=1)
        if dist.min() > 1.8*radius:
            continue
        delta = np.median(dense[dist <= dist.min()+radius*.45], axis=0)-p
        length = np.linalg.norm(delta)
        if length > .25:
            result[k] = (p+delta*min(.72, .032*width/length, .85*radius/length)).tolist()
    return result


def apply_region(s, slot, region):
    updates = propose(s, slot, region)
    if not updates or s.cursor >= 10000:
        return False
    s.edit(slot, updates, paint_fit=region)
    return True


class Brush:
    def __init__(self):
        self.factor = 1.
        self.reset()

    def reset(self):
        self.path = []
        self.last = None
        self.token = None
        self.radius = 1.
        self.source = None

    def begin(self, s, slot, region, source):
        self.reset()
        view = s.views[slot]
        if len(strokes(s, slot)) >= MAX_STROKES or s.cursor >= 10000:
            return False
        self.token = (slot, view["sha256"], s.meta["session_id"], region)
        self.source = source
        scale = span(s.points(slot)) or min(view["width"], view["height"])*.35
        self.radius = max(2., scale*RADII[region]*self.factor)
        return True

    def append(self, xy, view):
        p = np.asarray(xy, float)
        if not np.isfinite(p).all() or np.any(p < 0) or np.any(p >= [view["width"], view["height"]]):
            return False
        if self.path:
            delta = np.linalg.norm(p-self.path[-1])
            if delta < max(.65, .09*self.radius):
                return True
            if self.source == "finger":
                # Adaptive low-pass in reference space, so head motion isn't ink.
                alpha = np.clip(delta/max(1., self.radius), .38, .92)
                p = alpha*p+(1-alpha)*np.asarray(self.path[-1])
        if len(self.path) >= MAX_PATH:
            # Prefer removing nearly collinear samples over losing sharp turns.
            path = np.array(self.path)
            importance = np.linalg.norm(np.diff(path, n=2, axis=0), axis=1)
            keep = np.sort(np.argpartition(importance, -118)[-118:]+1)
            self.path = path[np.r_[0, keep, len(path)-1]].tolist()
        self.path.append(p.tolist())
        return True

    def finish(self, s):
        if not self.path:
            self.reset()
            return "ready"
        slot, sha, session, region = self.token
        if (session != s.meta["session_id"] or slot not in s.views or
                s.views[slot]["sha256"] != sha):
            self.reset()
            return "lost"
        item = dict(v=2, region=region, path=self.path, radius=float(self.radius))
        validate(dict(paint=item, points={}), s.views[slot])
        s.edit(slot, {}, self.source, paint=item)
        self.reset()
        return "saved"

    def feed(self, s, slot, region, packet, surface):
        """Capture immediately. Break on a gap instead of drawing across it."""
        def pause(reason):
            self.finish(s)
            return reason
        if packet.count != 1:
            return pause("lost")
        if surface is None or not surface.valid:
            return pause("align")
        if self.last is not None and not 0 < packet.t_ns-self.last <= 480_000_000:
            return pause("gap")
        if not packet.hands:
            return self.finish(s)
        if len(packet.hands) != 1:
            return pause("blocked")
        tips = list(packet.tips())
        if not tips:
            # The index often bends slightly against the forehead.
            p = packet.hands[0].xy * packet.rgb.shape[1::-1]
            a, b = p[6]-p[5], p[8]-p[6]
            if (a@b > .23*np.linalg.norm(a)*np.linalg.norm(b) and
                    np.linalg.norm(p[8]-p[0]) > np.linalg.norm(p[6]-p[0])):
                tips = [p[8]]
        if len(tips) != 1:
            return pause("blocked")
        tip = surface.unproject(tips[0])
        if tip is None:
            return pause("align")
        view = s.views[slot]
        width = surface.size
        if self.path and np.linalg.norm(tip-self.path[-1]) > .25*width:
            return pause("gap")
        if self.path and not self.token == (slot, view["sha256"], s.meta["session_id"], region):
            return pause("gap")
        if not self.path:
            # Ignore a hand approaching from the edge of the camera. The
            # corridor is intentionally much wider than the colored guide.
            pts = s.points(slot)
            guides = list(centers(pts, region))
            if guides and min(np.linalg.norm(xy-tip, axis=1).min() for xy, _ in guides) > (
                    .64 if region == "forehead" else .31)*width:
                return "ready"
            if not self.begin(s, slot, region, "finger"):
                return "full"
        if not self.append(tip, view):
            return pause("edge")
        self.last = packet.t_ns
        return "drawing"
