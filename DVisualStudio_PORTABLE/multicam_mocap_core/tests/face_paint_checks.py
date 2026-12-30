# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic camera gestures, surface projection, saved history and optional hm08 integration."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import numpy as np
from mocap_core.face_mapping import project, paint, views
from mocap_core.face_mapping.gestures import ANCHORS, automatic, Session
from mocap_core.face_mapping.surface import Surface, SAMPLES
from mocap_core.face_mapping.perception import Packet

SAMPLE = Path(__file__).resolve().parents[1]/"examples/face_map_synthetic"


def stroke(s, region, xy):
    brush = paint.Brush()
    assert brush.begin(s, "front", region, "manual")
    for p in xy:
        assert brush.append(p, s.views["front"])
    assert brush.finish(s) == "saved"


def reference():
    pts = project.load(SAMPLE).points("front")
    face = np.tile([480., 350., 0.], (478, 1))
    for key, i in ANCHORS.items():
        if i is not None:
            face[i, :2] = pts[key]
    rng = np.random.default_rng(32)
    face[list(SAMPLES), :2] = rng.uniform([375, 235], [585, 450], (len(SAMPLES), 2))
    rgb = rng.integers(30, 220, (720, 960, 3), np.uint8)
    p = Packet(0, 0, rgb, 1, face, scores={}, quat=[1,0,0,0])
    s = Session()
    v = views.assess(s, "front", rgb, p, low=True)
    views.accept(s, v, rgb)
    return s, face, rgb


def check():
    s, face, rgb = reference()
    before = s.points("front")
    s.fit = {"previous":True}
    s.calibration = {"previous":True}
    stroke(s, "forehead", [[407, 125], [454, 106], [513, 111], [558, 131]])
    stroke(s, "eyes", [[450, 425], [510, 425]])
    assert not paint.propose(s,"front","eyes") and len(paint.strokes(s,"front")) == 2
    stroke(s, "mouth", [[433,424], [440,423], [448,425]])
    s.undo()
    s.undo(1)
    assert s.points("front") == before and s.fit and s.calibration
    assert paint.apply_region(s, "front", "mouth")
    assert not paint.apply_region(s, "front", "mouth")
    assert not s.fit and not s.calibration
    assert {k for k, pt in before.items() if s.points("front")[k] != pt} == {"corner.R"}
    s.undo()
    assert s.points("front") == before and len(paint.strokes(s, "front")) == 3
    s.undo(1)
    surface = Surface(s.views["front"], s.points("front"))
    brush = paint.Brush()
    transform = np.array([[.81, .12], [-.05, .91]])
    moved = face.copy()
    moved[:, :2] = face[:, :2]@transform + [70, 30]
    def feed(i, pt=None, count=1, yaw=0):
        hands = []
        if pt is not None:
            xy = np.zeros((21, 2))
            xy[8] = pt@transform + [70,30]
            xy[6], xy[5] = xy[8]+[0,10], xy[8]+[0,20]
            xy[0] = xy[8]+[0,40]
            hands.append(SimpleNamespace(xy=xy/[960,720]))
        packet = Packet(i, i*60_000_000, rgb, count, moved if count==1 else None,
                        hands=hands, angles=(yaw, 0))
        surface.track(packet, automatic(moved) if count == 1 else {})
        return brush.feed(s, "front", "forehead", packet, surface)
    assert feed(1, [437,128]) == "drawing"
    assert feed(2, [472,123]) == "drawing"
    assert feed(3, count=0) == "lost"
    mark = paint.strokes(s, "front")[-1]
    assert mark["region"] == "forehead" and len(mark["path"]) == 2
    np.testing.assert_allclose(mark["path"][0], [437,128], atol=.01)
    assert feed(4, yaw=39) == "ready"
    xy, visible, pending = surface.project(mark["path"])
    assert visible.all() and pending.all()
    np.testing.assert_allclose(xy, mark["path"]@transform+[70,30], atol=.01)
    assert feed(5, yaw=59) == "ready"
    assert not surface.project([[570,346]])[1][0]
    assert feed(6, yaw=73) == "align"
    assert feed(7, [490,121]) == "drawing"
    assert feed(8) == "saved"
    assert feed(9, count=2) == "lost"
    assert feed(10) == "ready"
    assert surface.project([[570,346]])[1][0]
    assert surface.project([[479,35]])[2][0]
    assert len(paint.strokes(s,"front")[-1]["path"]) == 1
    assert len(paint.strokes(s,"front")) == 5
    # A fingertip covers the landmark while the detector displaces it 10 px.
    obstructed = moved.copy()
    obstructed[10, 0] += 10
    hand = SimpleNamespace(xy=np.broadcast_to(moved[10, :2]/[960,720], (21,2)))
    p = Packet(11, 660_000_000, rgb, 1, obstructed, hands=(hand,))
    assert surface.track(p, automatic(obstructed))
    xy, _, _ = surface.project([before["forehead"]])
    np.testing.assert_allclose(xy[0], moved[10,:2], atol=.1)
    # Reduce detector jitter without holding back deliberate movement.
    jitter = []
    for i in range(12,24):
        noisy = moved.copy()
        noisy[10,0] += (-1)**i*1.5
        assert surface.track(Packet(i, i*40_000_000+220_000_000, rgb, 1, noisy), automatic(noisy))
        jitter.append(surface.project([before["forehead"]])[0][0,0])
    assert np.std(jitter) < 1.
    s.edit("front", {}, forehead_limit=[482,99])
    s.edit("front", {}, clear_region="forehead")
    assert len(paint.strokes(s,"front")) == 2
    s.undo()
    cap = paint.forehead_cap(s,"front",before,paint.strokes(s,"front"))
    assert abs(cap[1][1]-99) < .01
    legacy = dict(v=1,region="mouth",path=[[431,425],[439,423]],radius=4.)
    s.edit("front", {"corner.R":[439.,423.]}, paint=legacy)
    with TemporaryDirectory() as d:
        project.save(s,d)
        reopened = project.load(d)
        assert reopened.points("front") == s.points("front") and not reopened.frames
        assert paint.strokes(s,"front") == paint.strokes(reopened,"front")
        reopened.views["front"]["sha256"] = "0"*64
        assert not paint.strokes(reopened,"front")
    print("PASS gestures, large forehead, hidden side, pose, interrupted strokes, separate fit, clear, v1/v2 reload")


def integration(ref):
    from character_core.api import CharacterCore
    from mocap_core.face_mapping import fit,mesh
    core=CharacterCore()
    s=project.load(SAMPLE)
    b,doc=fit.character_basis(core,ref)
    prior=fit.measure(s,b)
    stroke(s,"mouth",[[432,423],[438,425],[442,429]])
    assert paint.apply_region(s,"front","mouth")
    b=fit.fit_character(s,core,ref)
    delta=abs(s.fit["parameters"]["mouth_width"]-prior["parameters"]["mouth_width"])
    assert delta>1e-6 and s.fit["source_revision"]==s.meta["neutral_revision"]
    x=np.array([s.fit["parameters"].get(k,b.start[i]) for i,k in enumerate(fit.CONTROLS)])
    view=mesh.render(b.preview,x,0,{"mouth"},b.shape(x))
    assert view.shape==(680,800,3) and np.any(view[:,:,0].astype(int)-view[:,:,1]>25)
    result=fit.apply(s,core,ref)
    assert result["revision"]==doc["revision"]+1
    updated,_=fit.character_basis(core,ref)
    assert abs(updated.start[fit.CONTROLS.index("mouth_width")]-s.fit["parameters"]["mouth_width"])<1e-5
    print("PASS hm08, mouth width delta",delta,"revision",result["revision"])


if __name__=="__main__":
    import sys
    check()
    if len(sys.argv)>1:integration(Path(sys.argv[1]))
