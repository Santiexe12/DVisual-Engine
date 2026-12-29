import unittest
import numpy as np
from mocap_core.face_mapping import *

class T1(unittest.TestCase):
    def test_intent(self):
        a={"cheek.L":[300,100],"cheek.R":[100,100],"tip":[200,100],"wing.R":[175,100],"wing.L":[225,100]}
        s=Session()
        s.views["front"]=dict(automatic=a,width=400,height=300,sha256="a"*64)
        p=Pointer()
        tips=[[174,101],[226,101]]
        for i in range(8):self.assertEqual(p.step(i,a,tips),"IDLE")
        p.arm("nose","pair")
        self.assertEqual(p.step(10,a,[tips[0]]*2),"ARMED")
        for i in range(1,7):p.step(i*10**8,a,tips[::(-1)**i])
        self.assertEqual(p.state,"STABLE")
        self.assertEqual(p.step(700000000,a,tips,occluded=True),"ARMED")
        self.assertEqual(p.step(800000000,a,[],2),"LOST")
        self.assertEqual(len(s.edits),0)
        p.arm("nose","pair")
        for i in range(9,15):p.step(i*10**8,a,tips[::-1])
        p.step(1500000000,a,[])
        p.confirm(s,"front")
        self.assertEqual(s.points("front")["wing.L"],tips[1])
        self.assertEqual(mirror(mirror(tips[1],400),400),tips[1])
        s.undo()
        self.assertEqual(s.points("front"),a)
        s.undo(1)
        self.assertEqual(s.points("front")["wing.R"],tips[0])
        p.arm("nose")
        self.assertEqual(p.step(1600000000,{},[],0),"LOST")

from mocap_core.face_mapping.views import *
from mocap_core.face_mapping.project import save,load,child
import tempfile
class T3(unittest.TestCase):
    def test_slots(self):
        s=Session()
        rng=np.random.default_rng(10)
        for n in (3,6,20):
            upgrade(s,n)
            for k in slots(s)[len(s.views):]:
                a=rng.integers(30,220,(300,300,3),dtype=np.uint8)
                v=assess(s,k,a,manual_pose=SLOTS[k])
                self.assertTrue(v["accepted"],v)
                accept(s,v,a)
            self.assertEqual(len(s.views),n)
        self.assertEqual(sum(role(k)=="expression" for k in s.views),6)
        self.assertIn("duplicate",assess(s,"front",a,manual_pose=(0,0))["issues"])
        self.assertIn("pose",assess(s,"front",a,manual_pose=(60,0))["issues"])
        self.assertIn("blur",assess(s,"front",a*0,manual_pose=(0,0))["issues"])
        with tempfile.TemporaryDirectory() as d:
            s.edit("front",{"tip":[150,150]})
            save(s,d,True)
            other=load(d)
            self.assertEqual(other.points("front"),s.points("front"))
            self.assertEqual(len(other.frames),20)
            save(s,d)
            with self.assertRaises(ValueError):save(other,d)
            self.assertFalse(load(d).frames)

from mocap_core.face_mapping.fit import *
import os
class T4(unittest.TestCase):
    def test_fit(self):
        import cv2
        b=Basis(os.environ["TEST_MPFB"])
        s=Session(20)
        x=b.start.copy()
        x[:6]=[.24,-.15,.48,.3,.4,-.6]
        for k in slots(s):
            yaw,pitch=SLOTS[k]
            v=dict(width=960,height=720,estimated_pose_deg=(yaw,pitch),sha256=k)
            R=cv2.Rodrigues(np.radians([pitch,yaw,0.]))[0]@np.diag([1.,-1.,-1.])
            pose=np.r_[cv2.Rodrigues(R)[0].ravel(),0.,0.,6.]
            pts=projection(b.shape(x if role(k)!="expression" else -x),pose,camera(v))
            s.views[k]=dict(v,automatic=dict(zip(NAMES,pts.tolist())))
        result=measure(s,b)
        print(result["fit_status"],result["nme"],result["holdout_nme"],result["parameters"])
        before=np.median([r["median"] for k,z in result["before"].items() if k!="validation" for r in z.values()])
        print("base",before,"p95",np.percentile([r["p95"] for z in result["view_residuals"].values() for r in z.values()],95))
        self.assertLess(result["nme"],min(.035,before*.8))
        self.assertLess(result["holdout_nme"],.05)
        self.assertEqual(result["fit_status"],"review")
        self.assertLess(max(abs(result["parameters"][name]-x[i]) for i,name in enumerate(CONTROLS)),.09)
        self.assertTrue(all(role(k)!="expression" for k in result["poses"]))

from mocap_core.face_mapping.performance import Take
from mocap_core.face_mapping.perception import Packet
from mocap_core.tracking.adapters.base import HandDetection
from mocap_core.facial.contracts import Track
from mocap_core.reconstruction.skeleton import NAMES as JOINTS,pack
from mocap_core.animation.data import canonical
def synthetic_take(rig=None,revision=1):
    take=Take(revision,rig)
    take.rows.block=32  # exercise temporary chunks in one short fixture
    for i in range(81):
        t=i*50000000
        a=max(0,np.sin((i-40)*np.pi/40)) if i>40 else 0
        rgb=np.zeros((10,10,3),np.uint8)
        hands=[]
        for side in range(2):
            xyz=np.zeros((21,3),np.float32)
            for f in range(5):
                xyz[1+4*f:5+4*f]=np.array([[f-2,2,0],[f-2,3,0],[f-2,4,a],[f-2,5-a,2*a]])*.01
            hands.append(HandDetection(xyz[:,:2]+[.8-.6*side,.3],xyz[:,2],xyz,("Right","Left")[side],.99,"full"))
        scores={"_neutral":1-a,"jawOpen":a,"eyeBlinkLeft":a,"mouthSmileLeft":a,"browInnerUp":a}
        take.record(Packet(i,t,rgb,0 if 69<=i<=74 else 1,hands=tuple(hands) if i!=70 else (),
            scores=scores,quat=np.array([0,np.sin(.1*a),0,np.cos(.1*a)])))
    return take.finish()

class T7(unittest.TestCase):
    def test_take(self):
        t=synthetic_take()
        self.assertFalse(t.track.state[70].any())
        self.assertFalse(t.hands["state"][70].any())
        self.assertGreater(t.hands["flexion_rad"].max(),.3)
        self.assertTrue(np.allclose(np.linalg.norm(t.track.head_quat_xyzw,axis=1),1))
        with tempfile.TemporaryDirectory() as d:
            project=t.save(Path(d)/"take")
            self.assertEqual(Track.load(project.asset(project.state()["assets"]["track"])).channels,t.track.channels)
        n=len(JOINTS)
        body=pack(np.tile(np.eye(3),(81,n,1,1)),np.zeros((81,3)),np.zeros((n,3)),np.ones((81,n),np.uint8))
        body["times_ns"]=t.track.times_ns
        edited=canonical(t.animate(body))
        self.assertTrue(np.array_equal(edited["root_position_m"],body["root_position_m"]))
        self.assertGreater(np.abs(edited["local_quat_xyzw"][:,:,:3]).max(),.1)

from mocap_core.face_mapping.project import verify_arrays
from mocap_core.facial.detector import verify_model
from mocap_core.face_mapping.export import bake
class T8(unittest.TestCase):
    def test_rejections(self):
        from character_core.project import migrate_1_0,migrate_1_1
        from mocap_core.face_mapping.texture import layer
        old=dict(controls={"nose_width":.3})
        self.assertEqual(migrate_1_1(migrate_1_0(old))["controls"]["nose_width"],.3)
        self.assertNotIn("schema_version",old)
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            for value in ('{"a":0,"a":1}','{"a":NaN}','{"a":1e500}'):
                (d/"bad.json").write_text(value)
                with self.assertRaises(ValueError):read_json(d/"bad.json")
            with self.assertRaises(ValueError):child(d,"../source")
            with self.assertRaises(ValueError):child(d,"..")
            if os.name!="nt":
                (d/"link").symlink_to(d.parent)
                with self.assertRaises(ValueError):child(d,"link")
            np.savez(d/"bad.npz",x=np.array([object()]))
            with self.assertRaises(ValueError):verify_arrays(d/"bad.npz",{"x":np.zeros(1)})
            with (d/"oversized.png").open("wb") as stream:stream.truncate(32*1024**2+1)
            with self.assertRaises(ValueError):decode(d/"oversized.png")
            (d/"model.json").write_text('{}')
            with self.assertRaises(ValueError):verify_model(d)
            s=Session()
            save(s,d)
            self.assertEqual(load(d).version,1)
            with self.assertRaises(ValueError):bake(d,d,synthetic_take(),{"different":1})
            with self.assertRaisesRegex(ValueError,"CANCELLED"):wait(FakeJob(),"job",lambda:True)
            self.assertFalse(any(d.rglob("*.jpg")))

class FakeJob:
    def wait_job(self,*args):return {"state":"running"}
    def cancel_job(self,*args):raise ValueError("CANCELLED")
