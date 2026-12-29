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
