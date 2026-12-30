# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused UM regression checks. Simulated detections, real Qt and real video decode.
Run once: PYTHONPATH=src:tests QT_QPA_PLATFORM=offscreen python tests/unified_motion_checks.py <export-dir>
"""
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
import cv2
import numpy as np

from synthetic import actor
from mocap_core.quick import capture, formats, session
from mocap_core.quick.session import TakeStore, SessionController, State, slice_motion
from mocap_core.quick.preview import Mesh, mannequin
from mocap_core.animation.data import canonical, load_npz
from mocap_core.tracking.adapters.base import PoseDetection
from mocap_core.face_mapping.perception import Packet, _camera_rgb

ROOT=Path(__file__).resolve().parents[1]
EXAMPLE=ROOT.parent/"workspace/pulso/Ejemplos/Pulso.npz"

class Pose:
    closed=False
    def detect(self,rgb,t):
        world=actor(t/1000)[:33]
        xy=np.column_stack([world[:,0]*.45+.5,.75-world[:,1]*.45])
        return [PoseDetection(xy,np.zeros(33),world*[1,-1,-1],np.ones(33),np.ones(33))]
    def close(self):self.closed=True

class Pair:
    anatomical=True
    closed=False
    def infer(self,rgb,index,stamp):
        return Packet(index,stamp,rgb,count=1,scores={"jawOpen":.25+.2*np.sin(stamp/1e9)},quat=np.array([0.,0.,0.,1.]))
    def close(self):self.closed=True

def run(out):
    out.mkdir(parents=True,exist_ok=True)
    store=TakeStore(out/"project")
    clock=capture.FrameClock(True)
    assert clock.stamp(0,100)==0 and clock.stamp(1,100) is None and clock.stamp(2,99) is None and clock.stamp(3,200)==100
    assert _camera_rgb(np.zeros((3,3),np.uint8)).shape==(3,3,3)
    assert _camera_rgb(np.zeros((3,3,4),np.uint8)).shape==(3,3,3)
    assert _camera_rgb(np.zeros((0,0),np.uint8)) is None
    controller=SessionController(store)
    assert controller.start_source("camera") and not controller.start_source("camera")
    pose,pair=Pose(),Pair()
    def frames(source,stop,high):
        for i in range(26):
            yield i,i*80_000_000,np.zeros((128,160,3),np.uint8)
        raise RuntimeError("simulated camera disconnected")
    def observe(rgb,data,stats):
        n=stats["samples"]
        if n==1:assert controller.record()
        if n==8:assert controller.pause()
        if n==13:assert controller.pause()
    key=capture.unified_track(0,False,Event(),print,observe,controller,frame_source=frames,detector_factory=lambda:(pose,pair))
    assert pose.closed and pair.closed and controller.state==State.REVIEW
    reopened=TakeStore(store.root)
    d=reopened.load(key)
    assert len(d["times_s"])==20 and d["times_s"][-1]<1.6
    assert "jawOpen" in d["face"] and np.ptp(d["face"]["jawOpen"])>0
    assert reopened.metadata(key)["state"]=="ready"
    trim=slice_motion(d,2,10);k2=reopened.derive(trim,"trim",parent=key)
    assert len(reopened.load(k2)["times_s"])==9
    assert len(reopened.load(key)["times_s"])==20
    # Interrupted journal with uncommitted final manifest.
    journal=reopened.begin("camera")
    for i in range(5):journal.append((i*.08,actor(i*.08),{"jawOpen":.12},None))
    journal.flush(); recovered=reopened.recover(journal.folder.name)
    assert len(reopened.load(recovered)["times_s"])==5
    # Actual video container decode, not a mock for source_frames.
    clip=out/"sample.avi";writer=cv2.VideoWriter(str(clip),cv2.VideoWriter_fourcc(*"MJPG"),15,(160,128))
    assert writer.isOpened()
    for i in range(15):writer.write(np.full((128,160,3),i*4,np.uint8))
    writer.release()
    assert controller.start_source("video")
    key3=capture.unified_track(str(clip),False,Event(),print,lambda *args:None,controller,detector_factory=lambda:(Pose(),Pair()))
    assert len(reopened.load(key3)["times_s"])>=10
    example=canonical(load_npz(EXAMPLE))
    avatar,mesh=mannequin(example,store.root)
    assert np.max(abs(mesh.deform(example,0)[0]-mesh.deform(example,15)[0]))>.02
    assert mesh.triangles>100 and len(mesh.links)==61
    with patch.object(formats,"outputs",lambda:out):
        files=[formats.export(d,f,avatar if f in ("GLB","glTF") else None) for f in ("GLB","glTF","BVH","FBX")]
    assert all(p.is_file() and p.stat().st_size>100 for p in files)
    print("PASS capture, pause, disconnection, reopen, recovery, video, mesh, 4 exporters")
    print("GLB",files[0])
    return files[0]

def ui_test(tmp):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QSettings
    from mocap_core.quick import ui
    app=QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat,QSettings.UserScope,str(tmp))
    def finish(w):
        deadline=time.monotonic()+8
        while w.future is not None and time.monotonic()<deadline:
            app.processEvents();w.poll();time.sleep(.02)
        assert w.future is None,w.status.text()
    with patch.object(session,"outputs",lambda:Path(tmp)):
        w=ui.Quick(lambda:None,lambda:None);w.show();finish(w)
        assert w.viewer.mesh and not w.save.isEnabled()
        w.demo.click();finish(w)
        assert w.take is not None and w.save.isEnabled()
        w.copy.click();finish(w)
        assert w.key and w.store.load(w.key)["times_s"][-1]>0
        w.slider.setValue(15);w.grab()
        w.close()
    print("PASS real Qt offline example, copy and rendered widget")

if __name__=="__main__":
    out=Path(sys.argv[1]).resolve()
    run(out)
    with TemporaryDirectory() as tmp:ui_test(tmp)
