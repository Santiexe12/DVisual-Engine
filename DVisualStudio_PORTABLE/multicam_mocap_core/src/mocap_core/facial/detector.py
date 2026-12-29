"""MediaPipe Tasks FaceLandmarker VIDEO adapter; no remote inference."""
from __future__ import annotations
import importlib.metadata
import math
import time
import shutil
from pathlib import Path
import numpy as np
from ..paths import write_json,sha256_file
from .contracts import (FacialError,require,empty_track,calibrate_filter,read_json,
                        NO_FACE,DARK,OUTSIDE,SMALL,LANDMARK_INVALID,OBSERVED,MAX_FRAMES)
from .project import Job
from .media import probe,frames

MP_VERSION="0.10.32"
OFFICIAL_MODEL="https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
PROFILES={"low_cpu":(320,240,15),"quality":(640,480,30)}

def install_model(source,directory,*,provenance,license_note,expected_sha256=None):
    """Explicit local import only. No silent download. Models aren't distributed."""
    source=Path(source); directory=Path(directory)
    require(source.is_file() and source.suffix.lower()==".task" and 0<source.stat().st_size<=100*1024**2,"Modelo local .task inválido")
    require(isinstance(provenance,str) and provenance.strip() and isinstance(license_note,str) and license_note.strip(),"Indique procedencia y licencia")
    digest=sha256_file(source)
    require(expected_sha256 is None or digest==expected_sha256.lower(),"SHA-256 no coincide")
    directory.mkdir(parents=True,exist_ok=True)
    from ..paths import atomic_open
    with atomic_open(directory/"face_landmarker.task","wb") as dst, open(source,"rb") as src:
        shutil.copyfileobj(src,dst)
    write_json(directory/"model.json",{"schema":1,"sha256":digest,"bytes":source.stat().st_size,"provenance":provenance,
                                      "license":license_note,"mediapipe":MP_VERSION})
    return digest

def verify_model(directory):
    directory=Path(directory); path=directory/"face_landmarker.task"; meta=read_json(directory/"model.json")
    require(meta.get("schema")==1 and meta.get("mediapipe")==MP_VERSION and meta.get("license") and meta.get("provenance"),
            "Registro de modelo incompatible")
    require(path.is_file() and 0<path.stat().st_size<=100*1024**2 and path.stat().st_size==meta.get("bytes")
            and sha256_file(path)==meta.get("sha256"),"Modelo ausente o alterado (SHA-256)")
    return path,meta

def matrix_quat(matrix):
    """Proper rotation from polar decomposition; stable near 180 degrees."""
    m=np.asarray(matrix,dtype=np.float64)
    require(m.shape==(4,4) and np.isfinite(m).all(),"Matriz de cabeza inválida")
    u,_,vh=np.linalg.svd(m[:3,:3]); r=u@vh
    if np.linalg.det(r)<0: u[:,-1]*=-1; r=u@vh
    # Symmetric eigen method; eigenvector xyzw.
    xx,xy,xz=r[0]; yx,yy,yz=r[1]; zx,zy,zz=r[2]
    k=np.array([[xx-yy-zz,xy+yx,xz+zx,zy-yz],[xy+yx,yy-xx-zz,yz+zy,xz-zx],
                [xz+zx,yz+zy,zz-xx-yy,yx-xy],[zy-yz,xz-zx,yx-xy,xx+yy+zz]])/3
    _,v=np.linalg.eigh(k); q=v[:,-1]
    if q[3]<0: q=-q
    return q.astype(np.float32)

class Detector:
    def __init__(self,model_dir,*,max_faces=1):
        path,self.model=verify_model(model_dir)
        require(importlib.metadata.version("mediapipe")==MP_VERSION, f"Instale MediaPipe {MP_VERSION} con el lock Tracking original")
        import mediapipe as mp
        self.mp=mp; vision=mp.tasks.vision
        options=vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(path)),
            running_mode=vision.RunningMode.VIDEO,num_faces=max_faces,output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,min_face_detection_confidence=.5,
            min_face_presence_confidence=.5,min_tracking_confidence=.5)
        self.engine=vision.FaceLandmarker.create_from_options(options); self.ms=-1
    def close(self): self.engine.close()
    def __enter__(self): return self
    def __exit__(self,*args): self.close()
    def infer(self,frame,t_ns,source_mirrored=False):
        import cv2
        # Unmirror the source before inference. Preview reflection is a UI-only operation.
        if source_mirrored: frame=cv2.flip(frame,1)
        rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
        self.ms=max(self.ms+1,int(t_ns//1_000_000))
        value=self.engine.detect_for_video(self.mp.Image(image_format=self.mp.ImageFormat.SRGB,data=rgb),self.ms)
        flag=0
        if not value.face_landmarks:
            return {},None,None,0.0,NO_FACE | (DARK if rgb.mean()<35 else 0)
        lm=np.array([(p.x,p.y,p.z) for p in value.face_landmarks[0]],np.float32)
        if not np.isfinite(lm).all(): return {},None,None,0.,LANDMARK_INVALID
        # Geometric quality heuristics, not a detector/occlusion probability.
        low=lm[:,:2].min(0); high=lm[:,:2].max(0); scale=high-low
        if np.any(low<.015) or np.any(high>.985): flag|=OUTSIDE
        if min(scale)<.12: flag|=SMALL
        h,w=rgb.shape[:2]; x0,y0=np.maximum((low*[w,h]).astype(int),0)
        x1,y1=np.minimum((high*[w,h]).astype(int),[w,h])
        roi=rgb[y0:y1,x0:x1]
        if not roi.size or roi.mean()<35: flag|=DARK
        presence=[float(p.presence) for p in value.face_landmarks[0] if getattr(p,"presence",None) is not None]
        if (roi.size and roi.std()<8) or (presence and np.mean(np.asarray(presence)<.5)>.2):
            flag|=LANDMARK_INVALID
        scores={}
        if value.face_blendshapes:
            for cat in value.face_blendshapes[0]:
                if cat.category_name and math.isfinite(cat.score):
                    require(cat.category_name not in scores,"Categoría duplicada del modelo")
                    scores[cat.category_name]=float(np.clip(cat.score,0,1))
        q=None
        if value.facial_transformation_matrixes:
            q=matrix_quat(value.facial_transformation_matrixes[0])
        confidence=0.0 if flag else 1.0
        # Landmarks centered/scaled in actor space; MP z uses normalized image-width units.
        center=lm[1].copy(); aspect=w/h
        local=lm-center; local[:,1]/=aspect
        local/=max(float(scale[0]),1e-6)
        return scores,local,q,confidence,flag

def track_video(path,model_dir,job=None,*,profile="low_cpu",neutral_s=2,source_mirrored=False,
                sidecar=None,store_landmarks=False,ffprobe=None,ffmpeg=None):
    job=job or Job(); require(profile in PROFILES,"Perfil desconocido")
    width,height,rate=PROFILES[profile]; times,meta=probe(path,job,ffprobe,sidecar)
    samples=[]; names=(); next_time=0; start=time.monotonic()
    with Detector(model_dir) as detector:
        model=dict(detector.model)
        stream=frames(path,times,meta,width,height,job,ffmpeg)
        try:
            for i,(t,frame) in enumerate(stream):
                if t>=next_time or i==len(times)-1:
                    result=detector.infer(frame,t,source_mirrored)
                    scores,lm,q,conf,flag=result
                    if scores and not names: names=tuple(sorted(scores))
                    require(not (set(scores)-set(names)),"El modelo cambió categorías a mitad de la pista")
                    # Retain compact numerical samples, not dictionaries or RGB.
                    vector=np.array([scores.get(c,0.) for c in names],np.float32) if scores else None
                    present=np.array([c in scores for c in names],bool) if scores else None
                    if store_landmarks and lm is not None and not conf: lm=None
                    samples.append((t,vector,present,lm if store_landmarks else None,q,conf,flag))
                    # Anchor to original clock, avoiding nominal-rate drift.
                    next_time=max(t+1,(t*rate//10**9+1)*10**9//rate)
                    if store_landmarks: require(len(samples)<=20_000,"Demasiados landmarks; desactive su almacenamiento")
                    if job.monitor: job.monitor(frame,{"time_ns":t,"flags":flag,"scores":scores,"quality":conf,
                        "landmarks":lm[::2,:2].tolist() if lm is not None and store_landmarks and conf else []})
                if i%15==0: job.update("track",i,len(times))
        finally: stream.close()
    job.update("track",len(times),len(times))
    require(names,"No se detectaron blendshapes en el vídeo")
    track=empty_track([s[0] for s in samples],names)
    indices={c:i for i,c in enumerate(names)}
    if store_landmarks:
        count=next((len(s[3]) for s in samples if s[3] is not None),0)
        if count: track.landmarks=np.zeros((len(samples),count,3),np.float32)
    for i,(_,vector,present,lm,q,conf,flag) in enumerate(samples):
        track.flags[i]=flag
        if conf:
            if vector is not None:
                track.weights[i,present]=vector[present];track.confidence[i,present]=conf;track.state[i,present]=OBSERVED
            if q is not None: track.head_quat_xyzw[i]=q;track.head_valid[i]=True
            if track.landmarks is not None and lm is not None:
                require(lm.shape==track.landmarks.shape[1:],"Topología del modelo cambió")
                track.landmarks[i]=lm
    track.metadata={**meta,"model":model,"profile":profile,"inference_size":[width,height],
                    "source_mirrored":bool(source_mirrored),"confidence":"binary quality heuristic, not probability",
                    "occlusion":"not classified directly; no-face or geometric quality flags only",
                    "landmarks_space":"nose-centered, x/z source width units, y corrected for aspect, normalized by face width",
                    "inference_fps_measured":len(samples)/max(.001,time.monotonic()-start)}
    raw=track.weights.copy()
    return calibrate_filter(track,neutral_s),raw
