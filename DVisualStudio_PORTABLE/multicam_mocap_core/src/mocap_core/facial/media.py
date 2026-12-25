"""File-only decoding, real presentation timestamps, and a single selected camera."""
from __future__ import annotations
import csv
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from decimal import Decimal
import numpy as np
from .contracts import require, FacialError, MAX_FRAMES, MAX_DURATION_NS
from .project import Job
from ..capture.sync import load_times

def check_source(path: Path):
    """Same local file/extension gate as Motion, without importing its OpenCV recorder."""
    require(path.is_file(), "No existe el archivo de vídeo")
    extensions = {".mp4", ".avi", ".mov", ".mkv", ".m4v", ".webm"}
    require(path.suffix.lower() in extensions,
            f"Extensión no admitida ({', '.join(sorted(extensions))})")

def binary(name, explicit=None):
    exe=shutil.which(explicit or name)
    require(exe, f"No se encuentra {name}; instálelo localmente o indique su ruta")
    return exe

def run_local(args, job, timeout=600):
    """Bounded local subprocess; file-backed output, cancellation and cleanup."""
    job.check()
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=out,stderr=err,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as p:
            start=time.monotonic()
            try:
                while p.poll() is None:
                    job.check()
                    require(time.monotonic()-start<timeout,"Decoder excedió el tiempo límite")
                    time.sleep(.05)
                err.seek(0); require(p.returncode==0, f"Decoder rechazó archivo: {err.read(2048).decode(errors='replace')}")
                require(out.tell()<=64*1024**2,"Metadatos del decoder demasiado grandes")
                out.seek(0); return out.read()
            finally:
                if p.poll() is None: p.kill(); p.wait()

def probe(path,job=None,ffprobe=None,sidecar=None):
    job=job or Job(); path=Path(path); check_source(path)
    exe=binary("ffprobe",ffprobe)
    def query(args):
        return json.loads(run_local([exe,"-v","error","-protocol_whitelist","file",*args,
                                     "-of","json",f"file:{path.resolve()}"],job))
    info=query(["-show_streams","-show_format"])
    videos=[s for s in info.get("streams",[]) if s["codec_type"]=="video" and not s.get("disposition",{}).get("attached_pic")]
    require(len(videos)==1,"Se requiere exactamente una pista de vídeo (sin imágenes adjuntas)")
    video=videos[0]; require(video["width"]*video["height"]<=4096*4096,"Resolución de origen demasiado grande")
    if info.get("format",{}).get("duration") not in (None,"N/A"):
        require(0<float(info["format"]["duration"])<=3600,"Vídeo de duración superior a una hora o inválido")
    audios=[s for s in info["streams"] if s["codec_type"]=="audio"]
    frames=query(["-select_streams",str(video["index"]),"-show_entries","frame=best_effort_timestamp_time"])
    values=frames.get("frames",[])
    require(0<len(values)<=MAX_FRAMES,"Número de cuadros fuera de rango")
    if sidecar:
        require(Path(sidecar).stat().st_size<=32*1024**2,"Sidecar demasiado grande")
        # Motion's public contract: t_relative_ns per frame, read-only.
        times=load_times(Path(sidecar))
        require(len(times)==len(values),"Sidecar no coincide con el número de cuadros")
        origin=int(times[0]); times=times-origin; source="motion_or_camera_sidecar"
        audio_offset=None
        astart=audios[0].get("start_time") if audios else None
        if astart not in (None,"N/A") and all(x.get("best_effort_timestamp_time") not in (None,"N/A") for x in values):
            raw=np.array([int(Decimal(x["best_effort_timestamp_time"])*10**9) for x in values],np.int64)
            if np.max(np.abs((raw-raw[0])-times))<=1_000_000:
                audio_offset=float(Decimal(astart)-Decimal(int(raw[0]))/10**9)
    else:
        require(all(x.get("best_effort_timestamp_time") not in (None,"N/A") for x in values),"PTS ausentes; no se sustituye por FPS nominal")
        raw=np.array([int(Decimal(x["best_effort_timestamp_time"])*10**9) for x in values],np.int64)
        origin=int(raw[0]); times=raw-origin; source="container_pts"
        astart=audios[0].get("start_time") if audios else None
        audio_offset=float(Decimal(astart)-Decimal(origin)/10**9) if astart not in (None,"N/A") else None
    require(times[-1]<=MAX_DURATION_NS and (np.diff(times)>0).all(),"PTS duplicados/no crecientes o duración inválida")
    return times,{"timing":source,"source_origin_ns":origin,"audio_offset_s":audio_offset,
                  "audio_stream":audios[0]["index"] if audios else None,"video_stream":video["index"],
                  "width":video["width"],"height":video["height"],"frames":len(times)}

def frames(path,times,meta,width,height,job,ffmpeg=None):
    """FFmpeg emits one bounded BGR frame in presentation order; no retained video."""
    exe=binary("ffmpeg",ffmpeg); n=width*height*3
    args=[exe,"-nostdin","-v","error","-protocol_whitelist","file","-i",f"file:{Path(path).resolve()}",
          "-map",f"0:{meta['video_stream']}","-an","-sn","-dn","-vf",
          f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2",
          "-vsync","0","-threads","1","-f","rawvideo","-pix_fmt","bgr24","pipe:1"]
    import queue,threading
    with tempfile.TemporaryFile() as err, subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=err,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as p:
        q=queue.Queue(maxsize=2);stop=threading.Event()
        def send(data):
            while not stop.is_set():
                try:q.put(data,timeout=.1);return True
                except queue.Full:pass
            return False
        def read():
            try:
                while not stop.is_set():
                    data=p.stdout.read(n)
                    if not send(data) or len(data)!=n:return
            except (OSError,ValueError):send(b"")
        worker=threading.Thread(target=read,daemon=True);worker.start()
        def receive():
            deadline=time.monotonic()+20
            while True:
                job.check();require(time.monotonic()<deadline,"Decoder sin cuadros durante 20 s")
                try:return q.get(timeout=.1)
                except queue.Empty:pass
        try:
            for t in times:
                data=receive();require(len(data)==n,"El decoder terminó antes de los PTS")
                yield int(t),np.frombuffer(data,np.uint8).reshape(height,width,3)
            require(not receive(),"El decoder produjo más frames que PTS")
            require(p.wait(timeout=10)==0,"Error del decoder de vídeo")
        finally:
            stop.set()
            if p.poll() is None:p.kill();p.wait()
            worker.join(timeout=2)

def _record_camera(folder,device_id,seconds,job,width,height,fps,model_dir=None,source_mirrored=False):
    """Child process only. Camera controller cannot block the parent indefinitely."""
    from ..capture.devices import make_source
    from ..capture.clock import Clock
    import cv2
    folder=Path(folder); video=folder/"capture.avi";csvpath=folder/"capture.csv"
    source=make_source(device_id,{"width":width,"height":height,"fps":fps,"fourcc":"MJPG","lock_controls":False},Clock())
    writer=None;engine=None;next_preview=0
    try:
        if model_dir:
            from .detector import Detector
            engine=Detector(model_dir)
        source.open();origin=time.perf_counter_ns();last=-1;count=0
        with open(csvpath,"w",newline="",encoding="utf-8") as f:
            rows=csv.writer(f);rows.writerow(["frame_index","t_relative_ns"])
            while time.perf_counter_ns()-origin<seconds*1e9:
                job.check();frame,_=source.read();now=time.perf_counter_ns()-origin
                require(frame is not None,"Cámara interrumpida")
                if writer is None:
                    h,w=frame.shape[:2];writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*"MJPG"),fps,(w,h))
                    require(writer.isOpened(),"No se pudo crear la grabación")
                require(frame.shape[:2]==(h,w),"La cámara cambió de resolución")
                writer.write(frame);now=max(last+1,now);last=now;rows.writerow([count,now]);count+=1
                require(count<=MAX_FRAMES,"Grabación demasiado larga")
                job.update("capture",min(now/1e9,seconds),seconds)
                if job.monitor and now>=next_preview:
                    ih,iw=frame.shape[:2];scale=min(1,320/iw,240/ih)
                    preview=cv2.resize(frame,(max(1,int(iw*scale)),max(1,int(ih*scale))))
                    info={"time_ns":now,"stage":"capture"}
                    if engine:
                        scores,lm,_,conf,flags=engine.infer(preview,now,source_mirrored)
                        info.update({"scores":scores,"quality":conf,"flags":flags,"landmarks":lm[::2,:2].tolist() if lm is not None and conf else []})
                    job.monitor(preview,info);next_preview=now+100_000_000
            require(count>=3,"Grabación vacía o demasiado corta")
    finally:
        if writer is not None:writer.release()
        try:source.release()
        finally:
            if engine is not None:engine.close()
    return {"device_id":device_id,"timing":"host_arrival_not_exposure","audio_offset_s":None,
            "source_mirrored":source_mirrored,"frames":count}

def capture(project,device_id,seconds,job=None,width=640,height=480,fps=24,model_dir=None,source_mirrored=False):
    """Capture one real selected camera in an isolated process. Latest-only monitor.
    Parent cancels/kills a hung driver; no partial source becomes a revision."""
    import sys,struct
    from ..paths import write_json
    from .contracts import read_json
    job=job or Job();job.check()
    require(1<=seconds<=3600 and 160<=width<=1920 and 120<=height<=1080 and 1<=fps<=60,"Configuración de cámara inválida")
    require(isinstance(device_id,str) and not device_id.startswith("synthetic:"),"La captura facial requiere una cámara física seleccionada")
    state=project.state()
    with tempfile.TemporaryDirectory(prefix="facial_camera_") as temp:
        temp=Path(temp)
        request={"folder":str(temp),"device_id":device_id,"seconds":seconds,"width":width,"height":height,"fps":fps,
                 "model_dir":str(Path(model_dir).resolve()) if model_dir else None,"source_mirrored":bool(source_mirrored)}
        write_json(temp/"request.json",request)
        with open(temp/"camera.log","wb") as log,subprocess.Popen([sys.executable,"-m","mocap_core.facial.camera_worker",str(temp/"request.json")],
                stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
            start=time.monotonic();last_stamp=-1
            try:
                while proc.poll() is None:
                    job.check();require(time.monotonic()-start<=seconds+25,"Cámara excedió plazo; controlador liberado")
                    latest=temp/"latest.bin"
                    try:
                        # Atomic snapshot, bounded (320x240x3 plus JSON). No multi-frame queue.
                        if latest.is_file():
                            data=latest.read_bytes();n,h,w=struct.unpack_from("<III",data)
                            require(n<=64*1024 and 0<h<=240 and 0<w<=320 and len(data)==12+n+h*w*3,"Monitor inválido")
                            info=json.loads(data[12:12+n]);stamp=info["time_ns"]
                            if stamp!=last_stamp:
                                last_stamp=stamp;job.update("capture",min(stamp/1e9,seconds),seconds)
                                if job.monitor:job.monitor(np.frombuffer(data[12+n:],np.uint8).reshape(h,w,3),info)
                    except (FileNotFoundError,PermissionError):pass
                    time.sleep(.075)
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
        require((temp/"result.json").is_file(),"La cámara terminó sin resultado")
        result=read_json(temp/"result.json");require(result.get("ok"),result.get("error","Captura fallida"))
        job.check()
        state["assets"]["video"]=project.put(temp/"capture.avi",job)
        state["assets"]["timestamps"]=project.put(temp/"capture.csv",job)
        state["video_info"]=result["info"]
        for key in ("track","raw_track","edits","evaluated","evaluated_report"): state["assets"].pop(key,None)
        if state.get("audio_from_video"):
            for key in ("voice","pcm"):state["assets"].pop(key,None)
            state.pop("audio_from_video",None)
        project.commit(state,job)
    return state["video_info"]
