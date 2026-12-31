"""Paired local inference. A single producer feeds the most recent frame."""
import time
from dataclasses import dataclass
from queue import Queue,Empty
from threading import Thread,Event
import numpy as np
from ..facial.detector import Detector,matrix_quat
from ..facial.contracts import require
from ..tracking.models import resolve,model_dir
from ..tracking.adapters.mediapipe_hands import HandsAdapter

@dataclass
class Packet:
    frame_id:int
    t_ns:int
    rgb:np.ndarray
    count:int=0
    face:object=None
    hands:tuple=()
    scores:object=None
    quat:object=None
    angles:tuple=(0.,0.)
    gap:int=0

    def tips(self):
        for hand in self.hands:
            p=hand.xy*self.rgb.shape[1::-1]
            a,b=p[6]-p[5],p[8]-p[6]
            if a@b>.72*np.linalg.norm(a)*np.linalg.norm(b) and np.linalg.norm(p[8]-p[0])>np.linalg.norm(p[6]-p[0]):
                yield p[8]

class Coordinator:
    def __init__(self,face_dir,hand_dir=None,*,enable_face=True,enable_hands=True):
        self.face=self.hands=None
        self.models={}
        self.anatomical=False
        try:
            if enable_face:
                self.face=Detector(face_dir,max_faces=2)
                self.models["face"]=self.face.model["sha256"]
            if enable_hands:
                data,meta=resolve(model_dir(hand_dir),"hands")
                self.anatomical=bool(meta.get("handedness_verified",False))
                self.hands=HandsAdapter(data,.5)
                self.models["hands"]=meta["sha256"]
        except Exception:
            self.close()
            raise
        self.last=self.index=self.ms=-1
        self.channels=None

    def close(self):
        try:
            if self.face is not None:self.face.close()
        finally:
            if self.hands is not None:self.hands.close()

    def infer(self,rgb,index,t,mirrored=False):
        import cv2
        require(index>self.index and t>self.last and rgb.ndim==3 and rgb.shape[2]==3 and rgb.dtype==np.uint8,"Invalid frame")
        raw=np.ascontiguousarray(rgb[:,::-1] if mirrored else rgb)
        packet=Packet(index,t,raw,gap=index-self.index-1)
        self.index,self.last,self.ms=index,t,max(self.ms+1,t//1000000)
        if self.hands is not None:packet.hands=tuple(self.hands.detect(raw,self.ms))
        if self.face is None:return packet
        mp=self.face.mp
        result=self.face.engine.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,data=raw),self.ms)
        packet.count=len(result.face_landmarks)
        if packet.count==1:
            pts=np.array([(p.x,p.y,p.z) for p in result.face_landmarks[0]],np.float32)
            require(pts.shape in ((478,3),(468,3)) and np.isfinite(pts).all(),"Invalid face topology")
            pts[:,:2]*=raw.shape[1::-1]
            packet.face=pts
            cats=result.face_blendshapes[0] if result.face_blendshapes else []
            names=tuple(c.category_name for c in cats)
            require(len(set(names))==len(names) and (self.channels is None or names==self.channels),"Inconsistent channels")
            self.channels=names
            packet.scores={c.category_name:float(np.clip(c.score,0,1)) for c in cats}
            if result.facial_transformation_matrixes:
                mat=result.facial_transformation_matrixes[0]
                packet.quat=matrix_quat(mat)
                pitch,yaw,_=cv2.RQDecomp3x3(np.array(mat[:3,:3],dtype=float))[0]
                packet.angles=(yaw,pitch)
        return packet

def _camera_rgb(frame):
    """Return an owned RGB8 image or skip an incomplete/unsupported camera read."""
    import cv2
    if not isinstance(frame,np.ndarray) or not frame.size or frame.dtype!=np.uint8:
        return None
    if frame.ndim==2 or (frame.ndim==3 and frame.shape[2]==1):
        return cv2.cvtColor(frame,cv2.COLOR_GRAY2RGB)
    if frame.ndim==3 and frame.shape[2] in (3,4):
        return cv2.cvtColor(frame,cv2.COLOR_BGR2RGB if frame.shape[2]==3 else cv2.COLOR_BGRA2RGB)
    return None

class Camera:
    def __init__(self,index=0,low=True):
        self.queue=Queue(1)
        self.stop=Event()
        self.thread=Thread(target=self.run,args=(index,low),daemon=True)
        self.thread.start()

    def run(self,index,low):
        source=None
        try:
            import cv2
            from ..capture.backend import OpenCVCameraSource,default_backends
            source=OpenCVCameraSource("local",default_backends()[0],index,
                dict(width=640 if low else 1280,height=480 if low else 720,fps=24,fourcc="MJPG",lock_controls=False))
            source.open()
            misses=0
            n=last=-1
            shape=None
            while not self.stop.is_set():
                try:
                    frame,_=source.read()
                    # Windows 3.11 monotonic_ns can repeat on buffered camera reads.
                    t=time.perf_counter_ns()
                    rgb=_camera_rgb(frame)
                except cv2.error:
                    rgb=None
                n+=1
                if rgb is None or t<=last or (shape is not None and rgb.shape!=shape):
                    misses+=1
                    if misses>=20:raise RuntimeError("CAMERA_LOST")
                    self.stop.wait(.03)
                    continue
                misses=0
                shape,last=rgb.shape,t
                try:self.queue.get_nowait()
                except Empty:pass
                self.queue.put((rgb,n,t))
        except Exception as exc:
            try:self.queue.get_nowait()
            except Empty:pass
            self.queue.put(exc)
        finally:
            if source is not None:source.release()

    def close(self,wait=True):
        self.stop.set()
        if wait:self.thread.join(2)
        return not self.thread.is_alive()
