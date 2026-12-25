"""Editor orchestration: one cancellable job, immutable revisions, bounded previews."""
from __future__ import annotations
import copy, hashlib, json, shutil, subprocess, tempfile, threading, time, wave, sys, struct, os
from dataclasses import dataclass,field
from pathlib import Path
import numpy as np
from .. import api,audio,edits,media
from ..contracts import Track,read_json,require
from ..project import Project,Job
from .preview import PreviewCache,nearest

@dataclass
class Snapshot:
    state:dict; revision:str; cursor:int; history:int
    track:object=None; raw:object=None; scene:object=None; rig:dict=field(default_factory=dict)
    mapping:dict=field(default_factory=dict); keys:dict=field(default_factory=dict)
    cues:dict=field(default_factory=dict); report:dict=field(default_factory=dict)
    clip:str|None=None; duration:float=0.; audio_path:Path|None=None
    waveform:object=None; video_path:Path|None=None; video_times:object=None
    warnings:list=field(default_factory=list); targets:list=field(default_factory=list)

def waveform(path,job):
    """Fixed 50 Hz extrema, no complete decoded audio in memory."""
    with wave.open(str(path),"rb") as f:
        n=f.getnframes();step=max(1,f.getframerate()//50);out=[]
        for i in range(0,n,step*256):
            job.check()
            a=np.frombuffer(f.readframes(step*256),dtype="<i2")
            if len(a)%step:a=np.pad(a,(0,step-len(a)%step))
            a=a.reshape(-1,step);out.extend(np.stack((a.min(1),a.max(1)),1)/32768.)
        return np.asarray(out,np.float32).reshape(-1,2)

class Session:
    def __init__(self,blender=""):
        self.project=None;self.cache=PreviewCache();self.blender=blender
        self.temp=tempfile.TemporaryDirectory(prefix="dvisual_facial_editor_")
        self.audio_key=None;self.audio_data=None;self.video_key=None;self.video_data=None
    def open(self,path,create=False):
        p=Project.create(path) if create else Project(path)
        p.state();self.project=p;self.cache.clear();self.audio_key=self.video_key=None
    def set_clip(self,clip,job):
        p=self.project;s=p.state();rig=read_json(p.asset(s["assets"]["rig"]))
        require(clip in rig["clips"],"Clip no encontrado")
        s["editor"]={"clip":clip};api.invalidate(s,"evaluated","evaluated_report");p.commit(s,job)
    def snapshot(self,job):
        p=self.project;s=p.state();a=s["assets"]
        snap=Snapshot(s,p.revision,p.index["cursor"],len(p.index["history"]))
        def doc(k,default):return read_json(p.asset(a[k])) if k in a else default
        snap.rig=doc("rig",{});snap.mapping=doc("mapping",{});snap.cues=doc("cues",{"schema":1,"cues":[],"transcript":""})
        snap.keys=edits.read_keys(p,s)
        if "track" in a:snap.raw=Track.load(p.asset(a["track"]))
        snap.duration=max(0.,float(snap.raw.times_ns[-1]/1e9+s["settings"]["face_offset_s"]) if snap.raw is not None else 0.,
                          float(s.get("audio_duration_s",0)+s["settings"]["audio_offset_s"]),
                          max((c["end"] for c in snap.cues["cues"]),default=0)+s["settings"]["audio_offset_s"])
        if s["settings"]["cuts"]:snap.duration=sum(b-a0 for a0,b in s["settings"]["cuts"])
        if snap.raw is not None or s["settings"]["mouth_mode"]!="video":
            try:
                snap.track,snap.report=api.compute(p,job=job,state=s,targets_sink=snap.targets)
                snap.duration=float(snap.track.times_ns[-1]/1e9)
            except Exception as exc:
                job.check();snap.warnings.append("Evaluación: "+str(exc))
        if "target" in a:
            clips=list(snap.rig.get("clips",{}))
            clip=s.get("editor",{}).get("clip")
            snap.clip=clip if clip in clips else (clips[0] if len(clips)==1 else None)
            try:
                snap.scene=self.cache.load(p,s,snap.clip,job,self.blender)
                snap.warnings.extend(snap.scene.warnings)
                if not snap.duration:snap.duration=float(snap.scene.body_times[-1])
            except Exception as exc:
                job.check();snap.warnings.append("Vista 3D: "+str(exc))
        if "pcm" in a and snap.duration>0:
            key=(a["pcm"]["sha256"],snap.duration,s["settings"]["audio_offset_s"],json.dumps(s["settings"]["cuts"]),json.dumps(edits.silence_ranges(s)))
            try:
                if self.audio_key!=key:
                    dst=Path(self.temp.name)/(hashlib.sha256(repr(key).encode()).hexdigest()+".wav")
                    audio.aligned_sidecars(p.asset(a["pcm"]),dst,None,{**s["settings"],"silence":edits.silence_ranges(s)},snap.duration,job)
                    data=waveform(dst,job)
                    for old in Path(self.temp.name).glob("*.wav"):
                        if old!=dst:old.unlink(missing_ok=True)
                    self.audio_key=key;self.audio_data=(dst,data)
                snap.audio_path,snap.waveform=self.audio_data
            except Exception as exc:job.check();snap.warnings.append("Audio de vista: "+str(exc))
        if "video" in a:
            key=(a["video"]["sha256"],a.get("timestamps",{}).get("sha256"))
            try:
                if self.video_key!=key:
                    src=p.asset(a["video"]);side=p.asset(a["timestamps"]) if "timestamps" in a else None
                    ts,_=media.probe(src,job,sidecar=side)
                    self.video_key=key;self.video_data=(src,ts/1e9)
                snap.video_path,snap.video_times=self.video_data
                if not snap.duration:snap.duration=float(snap.video_times[-1])
            except Exception as exc:job.check();snap.warnings.append("Vídeo de vista: "+str(exc))
        return snap
    def close(self):
        self.cache.clear();self.temp.cleanup()

class Jobs:
    def __init__(self):
        self.lock=threading.Lock();self.thread=None;self.job=None
        self.progress=None;self.monitor=None;self.result=None
    @property
    def busy(self):return self.thread is not None
    def start(self,func):
        require(not self.busy,"Ya hay un trabajo en curso")
        self.progress=self.monitor=self.result=None
        def progress(*x):
            with self.lock:self.progress=x
        def monitor(frame,info):
            h,w=frame.shape[:2];step=max(1,int(np.ceil(max(w/320,h/240))))
            rgb=np.ascontiguousarray(frame[::step,::step,::-1],dtype=np.uint8)
            with self.lock:self.monitor=(rgb,info)
        self.job=Job(progress,monitor)
        def work():
            try:r=(True,func(self.job))
            except Exception as exc:r=(False,str(exc))
            with self.lock:self.result=r
        self.thread=threading.Thread(target=work,name="facial-job")
        self.thread.start()
    def poll(self):
        with self.lock:
            p,m,r=self.progress,self.monitor,self.result
            self.progress=self.monitor=None
        if self.thread and not self.thread.is_alive():
            self.thread.join();self.thread=None;self.result=None
            return p,m,r
        return p,m,None
    def cancel(self):
        if self.job:self.job.cancel()

class FileVideo:
    """Latest-only file decoder child; driver/decoder hangs cannot keep the editor open."""
    def __init__(self,path):
        self.path=str(path);self.cv=threading.Condition();self.index=None;self.latest=None;self.closed=False;self.proc=None
        self.thread=threading.Thread(target=self._run,name="facial-file-video",daemon=True);self.thread.start()
    def request(self,index):
        with self.cv:self.index=int(index);self.cv.notify()
    def poll(self):
        with self.cv:r=self.latest;self.latest=None;return r
    @staticmethod
    def _stop(p):
        if p.poll() is None:
            try:p.terminate();p.wait(timeout=.5)
            except subprocess.TimeoutExpired:p.kill();p.wait()
            except ProcessLookupError:pass
    def _run(self):
        p=None
        try:
            options={"creationflags":subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {}
            p=subprocess.Popen([sys.executable,"-m","mocap_core.facial.editor.file_video_worker",self.path],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,**options)
            with self.cv:self.proc=p
            last=-2
            while True:
                with self.cv:
                    self.cv.wait_for(lambda:self.closed or self.index is not None)
                    if self.closed:return
                    i=self.index;self.index=None
                if i==last:continue
                p.stdin.write(f"{i}\n".encode());p.stdin.flush()
                h,w,n=struct.unpack("<III",p.stdout.read(12))
                if n:raise RuntimeError(p.stdout.read(min(n,4096)).decode(errors="replace"))
                require(0<h<=240 and 0<w<=320,"Monitor inválido")
                data=p.stdout.read(h*w*3);require(len(data)==h*w*3,"Monitor interrumpido")
                last=i;rgb=np.frombuffer(data,np.uint8).reshape(h,w,3)
                with self.cv:self.latest=(rgb,{"frame":i})
        except Exception as exc:
            with self.cv:
                if not self.closed:self.latest=(None,{"error":"Monitor local: "+str(exc)})
        finally:
            if p:
                self._stop(p);p.stdin.close();p.stdout.close()
    def close(self):
        with self.cv:self.closed=True;p=self.proc;self.cv.notify()
        if p:self._stop(p)
        self.thread.join(timeout=2)


class AudioPlayer:
    def __init__(self):self.proc=None;self.backend=None
    def start(self,path,t):
        self.stop()
        if not path:return "Sin audio"
        exe=shutil.which("ffplay")
        if exe:
            self.proc=subprocess.Popen([exe,"-loglevel","error","-nodisp","-autoexit","-ss",str(t),"-i",str(path)],
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            self.backend="ffplay";return "Audio ffplay · reloj monotónico"
        if t<.01:
            try:
                import winsound
                winsound.PlaySound(str(path),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
                self.backend="winsound";return "Audio Windows · desde inicio"
            except Exception:pass
        return "Audio no disponible en esta posición"
    def ended(self):return self.proc is not None and self.proc.poll() is not None
    def stop(self):
        if self.proc:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:self.proc.wait(timeout=.5)
                except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
            self.proc=None
        if self.backend=="winsound":
            import winsound
            winsound.PlaySound(None,0)
        self.backend=None
