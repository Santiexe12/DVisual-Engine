"""Pasada focalizada independiente de cámaras: python tests/animation_a_checks.py."""
import json
import os
import sys
import tempfile
import time
import unittest
import tracemalloc
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from mocap_core.animation import AnimationProject
from mocap_core.animation import mapping, correction
from mocap_core.animation.project import default_profile
from mocap_core.animation.data import save_npz
from mocap_core.errors import MocapError
from mocap_core.export import rig, retarget
from mocap_core.reconstruction.orientation import basis, axis_angle, to_matrix, to_quat
from mocap_core.reconstruction.skeleton import NAMES,INDEX,PARENTS, OBSERVED,pack,forward_kinematics
from mocap_core.instrument.fingering import reference

BASE=Path(__file__).resolve().parents[1]
METRICS={}


def described(**options):
    raw=rig.test_rig(**options); bones=[]
    for b in raw["bones"]:
        head,tail=np.array(b["head"]),np.array(b["tail"]);along=tail-head
        f=basis(along,np.cross(along,[.3,.2,.93]));m=np.eye(4)
        m[:3,:3]=np.stack([f[:,1],f[:,0],-f[:,2]],1)@axis_angle(np.array([0,1.,0]),b["roll"])
        m[:3,3]=head
        bones.append({**b,"matrix_local":m.tolist(),"length":float(np.linalg.norm(along)),"use_inherit_rotation":True})
    return {"bones":bones,"matrix_world":raw["matrix_world"],"initial_pose_differs_from_rest":[],"constrained_bones":[],"meshes":[]}


def make_pose(n=121,fps=30):
    profile=default_profile();r=described()
    target=rig.Target(r,mapping.propose(r,profile)["mapping"])
    l=np.tile(np.eye(3),(n,len(NAMES),1,1))
    root=np.zeros((n,3)); root[:,0]=np.arange(n)*.001
    state=np.full((n,len(NAMES)),OBSERVED,np.uint8)
    out=pack(l,root,target.offsets,state);out["times_s"]=np.arange(n)/fps
    return out


class Checks(unittest.TestCase):
    def test_mapping(self):
        for opt in ({},{"arm_drop_deg":40,"height":.8,"object_scale":1.},{"fingers":False}):
            r=described(**opt);p=mapping.propose(r,default_profile())
            self.assertFalse(p["blocked"])
            target=rig.Target(r,p["mapping"])
            local=to_matrix(make_pose(8)["local_quat_xyzw"]);root=np.zeros((8,3))
            local[:,INDEX["left_arm"]]=axis_angle(np.array([0.,0.,1.]),.25)
            adapted=retarget.adapt(local,target)
            actual=retarget.apply(adapted,root,target)
            _,pos=forward_kinematics(adapted,root,target.offsets)
            errors=[]
            for j,n in p["mapping"].items():
                if j.endswith("_toe"):continue
                got=actual["heads_world"][:,target.names.index(n)]
                expected=pos[:,INDEX[j]]@target.axes.T+target.point["hips"]
                errors.append(np.linalg.norm(got-expected,axis=-1).max())
            self.assertLess(max(errors),.0001)
            for i,par in enumerate(target.parent):
                if par>=0:
                    lengths=np.linalg.norm(actual["heads_world"][:,i]-actual["heads_world"][:,par],axis=-1)
                    self.assertLess(np.ptp(lengths),1e-6)
        r=described()
        b=r["bones"][8]; r["bones"].append({**b,"name":"other:"+b["name"].split(":")[-1]})
        self.assertTrue(mapping.propose(r,default_profile())["blocked"])
        r=described();r["bones"][0]["parent"]=r["bones"][0]["name"]
        with self.assertRaises(MocapError):mapping.propose(r,default_profile())
        r=described();r["matrix_world"][0][0]*=-1
        with self.assertRaises(MocapError):mapping.propose(r,default_profile())
        r=described(prefix=""); aliases=default_profile();aliases["bones"]={}
        for b in r["bones"]:
            if b["name"]=="LeftArm":b["name"]="upper_arm.L"
        for b in r["bones"]:
            if b["parent"]=="LeftArm":b["parent"]="upper_arm.L"
        p=mapping.propose(r,default_profile())
        self.assertEqual(p["mapping"]["left_arm"],"upper_arm.L")
        # metadatos contractuales sintéticos, no MPFB real
        r=described(); n=r["bones"][0]["name"]
        c={"schema_version":"1.0","unit":"m","semantic":{"hips":n},"bones":[{"name":n,"parent":None,"rest_global":r["bones"][0]["matrix_local"]}]}
        self.assertIn("Character",mapping.propose(r,default_profile(),c)["rows"][0]["evidence"])

    def test_project_timeline_cache_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp);p=AnimationProject.create(tmp/"p","proj")
            raw=make_pose(301);raw["local_quat_xyzw"][1::2]*=-1
            source=tmp/"original.npz";save_npz(source,raw);initial=source.read_bytes()
            take=p.import_take("take",source);p.create_clip("clip","take")
            tracemalloc.start();start=time.perf_counter()
            original,r=p.evaluate("clip")
            elapsed=time.perf_counter()-start;peak=tracemalloc.get_traced_memory()[1];tracemalloc.stop()
            METRICS["evaluation_301_frames"]={"seconds":round(elapsed,4),"python_peak_mib":round(peak/1048576,2)}
            self.assertTrue(np.allclose(np.linalg.norm(original["local_quat_xyzw"],axis=-1),1))
            self.assertTrue(np.all((original["local_quat_xyzw"][1:]*original["local_quat_xyzw"][:-1]).sum(-1)>=0))
            p.transform("clip","trim",start_s=1.,end_s=3.)
            p.transform("clip","speed",factor=2.)
            p.transform("clip","reverse")
            a,r2=p.evaluate("clip");self.assertEqual(r2["frames"],31)
            self.assertLess(a["root_position_m"][-1,0],0)
            self.assertNotEqual(r["fingerprint"],r2["fingerprint"])
            p.split("clip",.5,"left","right")
            p.join("left","right","join",fade_s=.1)
            self.assertEqual(p.evaluate("join")[1]["frames"],28)
            p.transform("join","repeat",count=2)
            p.edit_clip("join",loop=True,loop_blend_s=.15)
            result,report=p.evaluate("join")
            self.assertEqual(report["frames"],54)
            p.undo();p.redo()
            p=AnimationProject(tmp/"p");self.assertEqual(p.evaluate("join")[1]["fingerprint"],report["fingerprint"])
            p.add_operation("clip",{"kind":"keyframes","id":"k","start_s":0.,"end_s":1.,"joint":"left_arm",
                                    "keys":[{"time_s":0.,"quat_xyzw":[0,0,0,1]},{"time_s":1.,"quat_xyzw":[0,0,.70710678,.70710678]}]})
            self.assertTrue(p.evaluate("clip")[0]["manual_mask"][:,INDEX["left_arm"]].all())
            p.reset_operation("clip","k")
            with self.assertRaisesRegex(MocapError,"CANCELLED"):p.evaluate("clip",cancelled=lambda:True)
            self.assertEqual(source.read_bytes(),initial)
            (p.root/take["path"]).write_bytes(b"corrupt")
            with self.assertRaisesRegex(MocapError,"ASSET_CHANGED"):p.evaluate("clip")
            self.assertTrue(p.library_list()[0]["missing_sources"])

    def test_feet_and_prop(self):
        data=make_pose(91);l=to_matrix(data["local_quat_xyzw"]);root=data["root_position_m"].copy()
        t=data["times_s"];off=data["rest_offsets_m"];state=data["joint_state"].copy();root[35:50,1]=.24
        manual=np.zeros_like(state,bool);present=np.ones(len(NAMES),bool)
        records=correction.feet(l,root,off,state,t,{"blend_s":.05,"min_contact_s":.15},manual,present,[],lambda:False)
        self.assertGreaterEqual(len(records),4)
        good=[x for x in records if x["residual_max_m"] is not None]
        self.assertTrue(all(x["residual_max_m"]<=.02 for x in good))
        self.assertFalse(manual[40,INDEX["left_foot"]])
        # separate swing: animated left leg lifts the ankle while right stays supported.
        swing_local=to_matrix(data["local_quat_xyzw"])
        swing_local[15:26,INDEX["left_upleg"]]=axis_angle(np.array([1.,0.,0.]),.9)
        swing_manual=np.zeros_like(state,bool)
        correction.feet(swing_local,data["root_position_m"].copy(),off,data["joint_state"].copy(),t,
                        {"min_contact_s":.10},swing_manual,present,[],lambda:False)
        self.assertFalse(swing_manual[20,INDEX["left_foot"]])
        self.assertTrue(swing_manual[20,INDEX["right_foot"]])
        METRICS["feet"]=good
        _,pos=forward_kinematics(l,root,off)
        j=INDEX["left_hand"]; anchor=pos[0,j]+[-.04,.02,.02]
        prop={"keys":[{"time_s":0.,"position_m":anchor.tolist(),"quat_xyzw":[0,0,0,1]},
                      {"time_s":3.,"position_m":(anchor+[0,.02,0]).tolist(),"quat_xyzw":[0,0,0,1]}]}
        track=correction.prop_track(prop,t)
        ops=[{"id":"hand","effector":"left_hand","object_id":"obj","anchor_m":[0,0,0],"start_s":0.,"end_s":3.,"blend_s":0}]
        report=correction.contacts(l,root,off,state,t,ops,{"obj":track},manual,present,lambda:False)
        self.assertLess(report[0]["residual_max_m"],.02)
        track[:,0,3]+=5
        unreachable=correction.contacts(l,root,off,state,t,ops,{"obj":track},manual,present,lambda:False)
        self.assertFalse(unreachable[0]["satisfied"])
        METRICS["prop"]={"reachable":report,"unreachable":unreachable}

    def test_guitar(self):
        profile=json.loads((BASE/"configs/instrument_example.json").read_text())
        n=25;data=make_pose(n,12);l=to_matrix(data["local_quat_xyzw"]);root=data["root_position_m"].copy()
        t=data["times_s"];off=data["rest_offsets_m"];state=data["joint_state"].copy()
        manual=np.zeros_like(state,bool);present=np.ones(len(NAMES),bool)
        _,pos=forward_kinematics(l,root,off)
        # Postura sintética de tocar: muñeca cerca del mástil, no una captura T extendida.
        from mocap_core.instrument.geometry import Instrument, pose_from_axes
        from mocap_core.instrument.contact import playing_orientation
        guitar=Instrument(profile)
        anchor=np.array([.42,.36,.30])
        matrix=pose_from_axes(anchor,[-.18,.14,.24],[0,.15,1],guitar)
        rotation=to_quat(matrix[:3,:3]).tolist()
        poses=correction.prop_track({"keys":[{"time_s":0,"position_m":anchor.tolist(),"quat_xyzw":rotation},
                  {"time_s":2,"position_m":(anchor+[0,.015,0]).tolist(),"quat_xyzw":rotation}]},t)
        hand_rot=playing_orientation(matrix,0,guitar.sign)
        target=matrix[:3,:3]@guitar.press_point(3,2)+matrix[:3,3]
        wrist=target-hand_rot@np.array([.10,0,0])
        for i in range(n):
            correction.reach(l[i],root[i],off,correction.limb("left_hand"),wrist,hand_rot)
        chords=["C","G","Am","Em","Dm","F"]
        events=[{"type":"chord_hold","start_s":i/3,"end_s":(i+1)/3,"chord":v,"use_reference":True} for i,v in enumerate(chords)]
        self.assertTrue(all(len(reference(c,"left"))>=2 for c in chords))
        op={"profile":profile,"events":events,"object_id":"g","settings":{"blend_s":0.,"max_correction_m":.6,"hand_rotation_max_deg":180}}
        result=correction.guitar(l,root,off,state,t,op,{"g":poses},manual,present,lambda:False)
        self.assertEqual(len(result["contacts"]),sum(len(reference(c,"left")) for c in chords))
        self.assertTrue(np.isfinite(l).all())
        self.assertTrue(all(r["satisfied"] for r in result["contacts"]))
        present[INDEX["left_index_1"]]=False
        degraded=correction.guitar(l,root,off,state,t,{**op,"events":events[:1]},{"g":poses},manual,present,lambda:False)
        self.assertIn("left_index",degraded["skipped"])
        METRICS["guitar"]={"contact_count":len(result["contacts"]),"satisfied":sum(r["satisfied"] for r in result["contacts"]),
                           "p95_mm":[r["residual_mm"]["p95"] for r in result["contacts"] if r["residual_mm"]],"missing_finger":degraded["skipped"],"barre_near_p95_mm":[r["barre_near_p95_mm"] for r in result["contacts"] if "barre_near_p95_mm" in r]}

if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    if len(sys.argv)>1:suite=unittest.TestSuite(Checks(x) for x in sys.argv[1:])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    print("METRICS",json.dumps(METRICS,ensure_ascii=False))
    sys.exit(not result.wasSuccessful())
