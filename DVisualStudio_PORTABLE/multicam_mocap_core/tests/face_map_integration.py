"""Opt-in integration with a dedicated scratch directory, real MPFB and synthetic observations."""
from pathlib import Path
import sys
import cv2
import numpy as np
from character_core.api import CharacterCore
from mocap_core.face_mapping.fit import (NAMES,CONTROLS,wait,character_basis,camera,projection,fit_character,apply)
from mocap_core.face_mapping.views import slots,SLOTS,role,assess,upgrade,accept
from mocap_core.face_mapping import Session
from mocap_core.face_mapping.export import export
from face_map_checks import synthetic_take

def integration(root):
    core=CharacterCore()
    ref=root/"actor"
    if not ref.exists():core.create_project(ref)
    doc=core.open_project(ref)
    if not doc["revision"]:wait(core,core.create_human(ref))
    basis,doc=character_basis(core,ref)
    if doc["revision"]==1:
        s=Session()
        rng=np.random.default_rng(30)
        x=basis.start.copy()
        x[:6]=[.15,-.1,.32,.2,.25,-.3]
        for n in (3,6,20):
            upgrade(s,n)
            for k in slots(s)[len(s.views):]:
                yaw,pitch=SLOTS[k]
                rgb=rng.integers(30,220,(720,960,3),dtype=np.uint8)
                v=assess(s,k,rgb,manual_pose=(yaw,pitch))
                accept(s,v,rgb)
                R=cv2.Rodrigues(np.radians([pitch,yaw,0.]))[0]@np.diag([1.,-1.,-1.])
                pose=np.r_[cv2.Rodrigues(R)[0].ravel(),0.,0.,7.]
                pts=projection(basis.shape(x),pose,camera(v))
                s.edit(k,dict(zip(NAMES,pts.tolist())))
        fit_character(s,core,ref)
        print("fit",s.fit["fit_status"],s.fit["nme"],s.fit["holdout_nme"],flush=True)
        doc=apply(s,core,ref)
        revised,_=character_basis(core,ref)
        predicted=basis.shape(np.array([s.fit["parameters"].get(k,0) for k in CONTROLS]))
        actual=revised.shape(revised.start)
        diff=actual-predicted
        print("max deviation",np.abs(diff-diff.mean(0)).max(),flush=True)
        assert np.abs(diff-diff.mean(0)).max()<.001
    rig=core.get_rig(ref)
    print("rig",doc["revision"],len(rig["bones"]),rig["weights"],flush=True)
    take=synthetic_take(rig,doc["revision"])
    if not (root/"take").exists():take.save(root/"take")
    export(core,ref,root/"result",take,True)
    print((root/"result/performance.json").read_text())

if __name__=="__main__":integration(Path(sys.argv[1]).resolve())
