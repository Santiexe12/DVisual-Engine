# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused regional brush checks. Optional integration uses an isolated Character project."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import numpy as np
from mocap_core.face_mapping import project, paint
from mocap_core.face_mapping.gestures import REGION

SAMPLE=Path(__file__).resolve().parents[1]/"examples/face_map_synthetic"


def stroke(s,region,xy):
    brush=paint.Brush()
    brush.begin(s,"front",region,"manual")
    for p in xy:assert brush.append(p,s.views["front"])
    assert brush.finish(s)=="review"
    assert brush.commit(s)


def check():
    s=project.load(SAMPLE)
    before=s.points("front")
    s.fit={"previous":True}
    s.calibration={"previous":True}
    stroke(s,"mouth",[[433,424],[440,423],[448,425]])
    after=s.points("front")
    changed={k for k in before if before[k]!=after[k]}
    assert changed and all(REGION[k]=="mouth" for k in changed)
    assert "corner.L" not in changed and not s.fit and not s.calibration
    s.undo()
    assert s.points("front")==before and not paint.strokes(s,"front")
    s.undo(1)
    assert s.points("front")==after
    with TemporaryDirectory() as d:
        s.version=0
        project.save(s,d)
        reopened=project.load(d)
        assert paint.strokes(s,"front")==paint.strokes(reopened,"front")
        assert reopened.points("front")==after and not reopened.frames
    # A change of camera position and scale keeps the same facial coordinates.
    target={k:(np.array(v)*.8+[70,40]).tolist() for k,v in before.items()}
    warp=paint.Warp(before,target)
    np.testing.assert_allclose(warp([[482,370]]),[[455.6,336]],atol=.05)
    brush=paint.Brush()
    def feed(i,pt,count=1):
        hand=SimpleNamespace(xy=np.zeros((21,2)))
        p=SimpleNamespace(t_ns=i*100_000_000,angles=(0,0),count=count,
                          rgb=np.empty((720,960,3),np.uint8),hands=[hand] if pt else [],
                          tips=lambda:[np.asarray(pt)*.8+[70,40]] if pt else [])
        return brush.feed(s,"front","nose",p,target)
    for i,x in enumerate([470,470,470,470,477,482,490]):
        result=feed(i,[x,378])
    assert result=="drawing"
    for i in range(7,10):result=feed(i,None)
    assert result=="review",result
    assert brush.commit(s)
    assert s.edits[-1]["source"]=="finger"
    for i in range(10,15):feed(i,[480,380])
    assert feed(15,[481,380],2)=="lost" and not brush.path
    brush.begin(s,"front","eyes","manual")
    for xy in [[450,425],[510,425]]:brush.append(xy,s.views["front"])
    assert brush.finish(s)=="outside" and not brush.commit(s)
    s.views["front"]["sha256"]="0"*64
    assert not paint.strokes(s,"front")
    print("PASS local edit, history, private reload, tracking transform, gesture, loss, wrong zone")


def integration(ref):
    from character_core.api import CharacterCore
    from mocap_core.face_mapping import fit,mesh
    core=CharacterCore()
    s=project.load(SAMPLE)
    b,doc=fit.character_basis(core,ref)
    prior=fit.measure(s,b)
    stroke(s,"mouth",[[432,423],[438,425],[442,429]])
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
