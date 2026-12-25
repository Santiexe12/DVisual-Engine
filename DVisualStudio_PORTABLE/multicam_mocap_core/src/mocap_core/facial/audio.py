"""Local PCM analysis and manual Spanish viseme cues (no automatic phoneme claims)."""
from __future__ import annotations
import math
import wave
from pathlib import Path
import numpy as np
from .contracts import FacialError,require,read_json,AUTHORED
from .media import binary,run_local
from .project import Job

LABELS={"A","E","I","O","U","MBP","FV","S","REST"}
ALIASES={**{x:x for x in LABELS},"M":"MBP","P":"MBP","B":"MBP","F":"FV","V":"MBP","Z":"S","C/S":"S",
         "SIL":"REST","SILENCE":"REST"} # Spanish V normally bilabial; FV reserved for explicit labiodental articulation.
VISEMES=tuple("viseme_"+s for s in sorted(LABELS-{"REST"}))

def pcm(source,destination,job=None,ffmpeg=None,stream=None):
    job=job or Job(); source=Path(source); destination=Path(destination)
    require(source.is_file() and source.resolve()!=destination.resolve(),"Audio fuente inválido")
    require(source.suffix.lower() in {".wav",".mp3",".m4a",".aac",".flac",".ogg",".opus",".mp4",".mov",".avi",".mkv",".webm",".m4v"},"Formato de audio no admitido")
    args=[binary("ffmpeg",ffmpeg),"-nostdin","-v","error","-protocol_whitelist","file","-i",f"file:{source.resolve()}",
          "-map",f"0:{stream}" if stream is not None else "0:a:0","-vn","-sn","-dn","-t","3600.02",
          "-ac","1","-ar","16000","-c:a","pcm_s16le","-f","wav","-n",f"file:{destination.resolve()}"]
    run_local(args,job)
    with wave.open(str(destination),"rb") as f:
        require(0<f.getnframes()<=3600*f.getframerate(),"Duración de audio inválida o mayor a una hora")
    return destination

def energy(path,job=None):
    """20ms mono signed PCM windows, normalized robustly; not phoneme recognition."""
    job=job or Job()
    with wave.open(str(path),"rb") as f:
        rate=f.getframerate(); count=f.getnframes()
        require(f.getnchannels()==1 and f.getsampwidth()==2 and 8000<=rate<=192000 and rate%50==0 and f.getcomptype()=="NONE" and 0<count<=3600*rate,"Se requiere PCM mono s16 con frecuencia compatible")
        win=rate//50; values=[]
        for i in range(0,count,win):
            x=np.frombuffer(f.readframes(win),dtype="<i2").astype(np.float32)/32768
            values.append(float(np.sqrt(np.mean(x*x))))
            if i%(win*100)==0: job.update("audio",i,count)
    rms=np.array(values,np.float32); peak=float(np.percentile(rms,95))
    noise=float(np.percentile(rms,15)); floor=max(.003,min(.04,noise*2.5))
    result=np.clip((rms-floor)/max(.025,peak-floor),0,1)
    # Preserve silence; fast attack, gentle release.
    for i in range(1,len(result)):
        if result[i]>0: result[i]=.70*result[i]+.30*result[i-1]
    return (np.arange(len(rms),dtype=np.float64)+.5)*.02,result, count/rate

def validate_cues(data):
    require(isinstance(data,dict) and data.get("schema")==1 and isinstance(data.get("cues"),list) and
            len(data["cues"])<=100_000,"Cues JSON inválidos")
    require(isinstance(data.get("transcript",""),str) and len(data.get("transcript",""))<=200_000,"Transcripción inválida")
    cues=[]; end=0.
    for cue in data["cues"]:
        require(isinstance(cue,dict),"Cue inválido")
        label=cue.get("label"); start=cue.get("start"); stop=cue.get("end"); confidence=cue.get("confidence",1.)
        require(isinstance(label,str) and label.upper() in ALIASES and
                all(type(v) in (int,float) and math.isfinite(v) for v in (start,stop,confidence)) and
                end<=start<stop<=3600 and 0<=confidence<=1,"Cue inválido o solapado")
        origin=cue.get("origin","manual")
        require(isinstance(origin,str) and 0<len(origin)<=128,"Origen del cue inválido")
        cues.append({"start":float(start),"end":float(stop),"label":ALIASES[label.upper()],"confidence":float(confidence),"origin":origin})
        end=stop
    return {"schema":1,"transcript":data.get("transcript",""),"cues":cues}

def cue_curves(cue_doc,times_s,fade=.045):
    cues=validate_cues(cue_doc)["cues"]
    weights=np.zeros((len(times_s),len(VISEMES)),np.float32); conf=np.zeros_like(weights)
    for cue in cues:
        label=cue["label"]
        if label=="REST": continue
        start,end=cue["start"],cue["end"]
        # Center transition around boundary; short vowels still reach full intensity.
        a=np.searchsorted(times_s,start-fade); b=np.searchsorted(times_s,end+fade,side="right")
        t=times_s[a:b]
        amount=np.minimum(np.clip((t-start+fade)/(2*fade),0,1),np.clip((end+fade-t)/(2*fade),0,1))
        if end-start<2*fade:
            amount=np.minimum(np.clip((t-start+fade)/(fade+(end-start)/2),0,1),
                              np.clip((end+fade-t)/(fade+(end-start)/2),0,1))
        j=VISEMES.index("viseme_"+label); weights[a:b,j]=np.maximum(weights[a:b,j],amount)
        conf[a:b,j]=np.maximum(conf[a:b,j],np.where(amount>0,cue["confidence"],0))
    weights/=np.maximum(1,weights.sum(axis=1,keepdims=True))
    return weights,conf

def apply_mouth(track,mode,offset,pcm_path=None,cue_doc=None,intensity=1.,job=None,channel_controls=None,*,finalize=True):
    from .contracts import empty_track
    require(mode in ("video","energy","cues") and math.isfinite(offset) and 0<=intensity<=1,"Modo/offset/intensidad inválidos")
    controls=channel_controls or {}
    require(isinstance(controls,dict) and len(controls)<=256,"Controles inválidos")
    from .edits import CHANNELS
    require(set(controls)<=set(track.channels)|set(CHANNELS),"Control de canal desconocido")
    names=tuple(dict.fromkeys((*track.channels,"jawOpen",*VISEMES,*controls))) if mode!="video" or controls else track.channels
    out=empty_track(track.times_ns,names); out.metadata=dict(track.metadata or {})
    for i,c in enumerate(track.channels):
        j=names.index(c); out.weights[:,j]=track.weights[:,i]; out.state[:,j]=track.state[:,i];out.confidence[:,j]=track.confidence[:,i]
    out.flags[:]=track.flags; out.head_quat_xyzw[:]=track.head_quat_xyzw;out.head_valid[:]=track.head_valid
    time_s=track.times_ns/1e9-offset
    generated={}
    modes={mode}
    for name,control in controls.items():
        require(name in names and isinstance(control,dict),"Control de canal desconocido")
        src=control.get("source",mode if name.startswith(("mouth","jaw","viseme_")) else "video")
        require(src in ("video","energy","cues","off"),"Fuente de canal inválida")
        require(src in ("video","off") or name.startswith(("mouth","jaw","viseme_")),"Audio solo puede controlar boca/mandíbula")
        modes.add(src)
    if "energy" in modes:
        require(pcm_path is not None,"Modo energía requiere audio")
        t,y,duration=energy(pcm_path,job)
        curve=np.interp(time_s,t,y,left=0,right=0)
        generated["energy"]={"jawOpen":(curve,np.where((time_s>=0)&(time_s<=duration),1.,0.))}
    if "cues" in modes:
        require(cue_doc is not None,"Modo cues requiere cues editables")
        weights,conf=cue_curves(cue_doc,time_s)
        generated["cues"]={c:(weights[:,i],conf[:,i]) for i,c in enumerate(VISEMES)}
        # jawOpen is not duplicated into every vowel; distinct viseme targets are required.
    for j,c in enumerate(names):
        mouth=c.startswith(("mouth","jaw","viseme_"))
        ctrl=controls.get(c,{})
        source=ctrl.get("source", mode if mouth else "video")
        gain=ctrl.get("intensity",intensity if mouth else 1.)
        require(type(gain) in (int,float) and math.isfinite(gain) and 0<=gain<=2,"Intensidad inválida")
        if source!="video":
            out.weights[:,j]=0;out.state[:,j]=AUTHORED;out.confidence[:,j]=0
            if source in generated and c in generated[source]:
                curve,conf=generated[source][c];out.weights[:,j]=curve;out.confidence[:,j]=conf
        out.weights[:,j]=np.clip(out.weights[:,j]*gain,0,1)
    if finalize: enforce_conflicts(out)
    out.metadata.update({"mouth_mode":mode,"audio_offset_s":offset,"channel_controls":controls})
    return out.validate()

def enforce_conflicts(out):
    names=out.channels
    # Normalize visemes and avoid contradictory closure/opening, without coupling eye/brow channels.
    vis=[names.index(c) for c in VISEMES if c in names]
    if vis: out.weights[:,vis]/=np.maximum(1,out.weights[:,vis].sum(axis=1,keepdims=True))
    closure=np.zeros(len(out.times_ns),np.float32)
    for c in ("mouthClose","viseme_MBP"):
        if c in names: closure=np.maximum(closure,out.weights[:,names.index(c)])
    if "jawOpen" in names: out.weights[:,names.index("jawOpen")]*=1-closure
    for side in ("Left","Right"):
        blink,wide="eyeBlink"+side,"eyeWide"+side
        if blink in names and wide in names:out.weights[:,names.index(wide)]*=1-out.weights[:,names.index(blink)]
    return out

def aligned_sidecars(source_pcm,destination,cue_doc,settings,duration_s,job):
    """Render aligned PCM and remap authored cues to concatenated cut time.
    Keep source audio separately; extension is silence, trimming is explicit."""
    require(0<=duration_s<=3600,"Duración de sidecar inválida")
    offset=float(settings["audio_offset_s"])
    cuts=settings["cuts"] or [[0,duration_s]]
    cursor=0.0
    mute=settings.get("silence",[])
    new_cues=[]
    for a,b in cuts:
        length=min(b-a,max(0,duration_s-cursor))
        if length<=0: break
        if cue_doc:
            for cue in cue_doc["cues"]:
                start=max(a,cue["start"]+offset);end=min(a+length,cue["end"]+offset)
                if start<end:
                    segments=[(start,end)]
                    for ma,mb in mute:
                        segments=[v for x,y in segments for v in ((x,min(y,ma)),(max(x,mb),y)) if v[0]<v[1]]
                    new_cues.extend({**cue,"start":cursor+x-a,"end":cursor+y-a} for x,y in segments)
        cursor+=length
    if source_pcm:
        with wave.open(str(source_pcm),"rb") as src, wave.open(str(destination),"wb") as dst:
            rate=src.getframerate(); require(src.getnchannels()==1 and src.getsampwidth()==2 and 8000<=rate<=192000 and rate%50==0,"PCM auxiliar inválido")
            dst.setparams((1,2,rate,0,"NONE","not compressed"))
            total=round(duration_s*rate); written=0
            def silence(n):
                while n>0:
                    job.check();k=min(n,rate);dst.writeframesraw(b"\0"*(2*k));n-=k
            timeline=0.
            for a,b in cuts:
                length=min(b-a,max(0,duration_s-timeline))
                if length<=0: break
                count=min(total-written,round((timeline+length)*rate)-written)
                start=round((a-offset)*rate); lead=min(count,max(0,-start))
                silence(lead); start=max(0,start); available=max(0,min(count-lead,src.getnframes()-start))
                if available:
                    src.setpos(start);remaining=available;position=round(a*rate)+lead
                    while remaining>0:
                        job.check();k=min(remaining,rate);block=src.readframes(k)
                        if mute:
                            buf=bytearray(block)
                            for ma,mb in mute:
                                lo=max(0,round(ma*rate)-position);hi=min(k,round(mb*rate)-position)
                                if hi>lo:buf[2*lo:2*hi]=b"\0"*(2*(hi-lo))
                            block=bytes(buf)
                        dst.writeframesraw(block);remaining-=k;position+=k
                silence(count-lead-available);written+=count;timeline+=length
            silence(total-written)
    return {"schema":1,"transcript":cue_doc.get("transcript","") if cue_doc else "",
            "cues":new_cues,"timebase":"export_clip_seconds"} if cue_doc else None
