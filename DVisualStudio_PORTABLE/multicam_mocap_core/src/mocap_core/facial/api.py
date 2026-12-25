"""Public F1 operations. Each mutating job commits precisely one project revision."""
from __future__ import annotations
import math
import shutil
import tempfile
from pathlib import Path
import numpy as np
from ..paths import write_json
from ..export import blender_runner
from .contracts import Track, empty_track, resample, output_times, fps_fraction, require, read_json, FacialError
from .project import Project, Job
from . import audio, media, detector, rig

def invalidate(state,*keys):
    for key in keys: state["assets"].pop(key,None)

def import_video(project,path,*,timestamps=None,job=None,ffprobe=None):
    job=job or Job();state=project.state()
    # Read copy, not original, for stable provenance.
    state["assets"]["video"]=project.put(path,job)
    if timestamps: state["assets"]["timestamps"]=project.put(timestamps,job)
    else: invalidate(state,"timestamps")
    source=project.asset(state["assets"]["video"])
    side=project.asset(state["assets"]["timestamps"]) if timestamps else None
    _,meta=media.probe(source,job,ffprobe,side)
    state["video_info"]=meta
    invalidate(state,"track","raw_track","edits","evaluated","evaluated_report")
    if state.get("audio_from_video"):
        invalidate(state,"voice","pcm");state.pop("audio_from_video",None)
    project.commit(state,job);return meta

def track(project,model,*,job=None,**options):
    job=job or Job();state=project.state();assets=state["assets"]
    require("video" in assets,"Importe o capture un vídeo")
    path=project.asset(assets["video"]); sidecar=project.asset(assets["timestamps"]) if "timestamps" in assets else None
    if options.get("source_mirrored") is None: options["source_mirrored"]=bool(state.get("video_info",{}).get("source_mirrored",False))
    result,raw=detector.track_video(path,model,job,sidecar=sidecar,**options)
    with tempfile.TemporaryDirectory(prefix="facial_track_") as d:
        p=Path(d)/"track.npz";result.save(p);assets["track"]=project.put(p,job)
        # Preserve raw category values with original observation validity.
        r=empty_track(result.times_ns,result.channels)
        r.flags[:]=result.flags
        observed=result.state==1
        r.state[observed]=1;r.confidence[observed]=1;r.weights[observed]=raw[observed]
        r.metadata={**result.metadata,"calibrated":False};p=Path(d)/"raw.npz";r.save(p)
        assets["raw_track"]=project.put(p,job)
    invalidate(state,"evaluated","evaluated_report")
    project.commit(state,job)
    return {"frames":len(result.times_ns),"channels":list(result.channels),"metadata":result.metadata,
            "lost_frames":int(np.sum((result.state==0).all(axis=1))),"interpolated":int(np.sum(result.state==2))}

def import_audio(project,path=None,*,embedded=False,job=None,ffmpeg=None,preserve_pcm=False):
    state=project.state();job=job or Job();assets=state["assets"]
    require(bool(embedded)!=bool(path),"Seleccione voz independiente o audio del vídeo")
    if embedded:
        require("video" in assets,"No hay vídeo")
        info=state.get("video_info",{}); require(info.get("audio_stream") is not None,"Vídeo sin audio o sin PTS sincronizables")
        require(info.get("audio_offset_s") is not None,"PTS de audio desconocido; importe voz y ajuste offset manual")
        source=project.asset(assets["video"]);assets["voice"]=assets["video"]
        stream=info["audio_stream"];state["settings"]["audio_offset_s"]=info["audio_offset_s"];state["audio_from_video"]=True
    else:
        assets["voice"]=project.put(path,job);source=project.asset(assets["voice"]);stream=None
        state["settings"]["audio_offset_s"]=0.;state["audio_from_video"]=False
    if preserve_pcm:
        require(not embedded and source.suffix.lower()==".wav","PCM original requiere WAV independiente")
        _,_,duration=audio.energy(source,job)
        assets["pcm"]=assets["voice"]
    else:
        with tempfile.TemporaryDirectory(prefix="facial_pcm_") as d:
            target=audio.pcm(source,Path(d)/"voice.wav",job,ffmpeg,stream)
            assets["pcm"]=project.put(target,job)
            _,_,duration=audio.energy(target,job)
    state["audio_duration_s"]=duration
    invalidate(state,"evaluated","evaluated_report");project.commit(state,job)
    return {"duration_s":duration,"offset_s":state["settings"]["audio_offset_s"]}

def import_cues(project,path,job=None):
    job=job or Job();state=project.state();doc=audio.validate_cues(read_json(path))
    with tempfile.TemporaryDirectory(prefix="facial_cues_") as d:
        p=Path(d)/"cues.json";write_json(p,doc);state["assets"]["cues"]=project.put(p,job)
    invalidate(state,"evaluated","evaluated_report");project.commit(state,job);return doc

def align(project,job=None,**settings):
    state=project.state();s=state["settings"];job=job or Job()
    require(set(settings)<=set(s),"Opción de alineación desconocida")
    s.update(settings)
    s["fps"]=str(fps_fraction(s["fps"]))
    for k in ("audio_offset_s","face_offset_s","intensity"):
        v=s[k];require(type(v) in (int,float) and math.isfinite(v) and abs(v)<=3600,"Offset/intensidad inválido")
    require(0<=s["intensity"]<=1 and s["mouth_mode"] in ("video","energy","cues"),"Intensidad/modo inválido")
    cuts=s["cuts"];require(isinstance(cuts,list) and len(cuts)<=1000,"Cortes inválidos")
    previous=0
    for c in cuts:
        require(isinstance(c,list) and len(c)==2 and all(type(x) in (float,int) and math.isfinite(x) for x in c)
                and previous<=c[0]<c[1]<=3600,"Cortes deben ser intervalos ordenados sin solape")
        previous=c[1]
    require(isinstance(s["channel_controls"],dict),"Controles inválidos")
    invalidate(state,"evaluated","evaluated_report");project.commit(state,job);return s

def inspect_target(path,*,blender="",job=None,log=None):
    job=job or Job();path=Path(path).resolve()
    require(path.is_file() and path.suffix.lower() in (".glb",".fbx",".blend"),"Destino requiere GLB/FBX/BLEND")
    exe,version=blender_runner.require(blender)
    if log is None:
        with tempfile.TemporaryDirectory(prefix="facial_inspect_") as d:
            return inspect_target(path,blender=exe,job=job,log=Path(d)/"blender.log")
    job.update("inspect",0,1)
    result=blender_runner.run("facial_worker.py",{"operation":"inspect","source":str(path)},exe,Path(log),job.cancelled)
    job.update("inspect",1,1);return result["rig"]

def map_target(project,path=None,*,profile=None,accept=False,rig_json=None,blender="",job=None):
    job=job or Job();state=project.state();assets=state["assets"]
    if path:
        state.pop("editor",None)
        invalidate(state,"character_source","body_source")
        assets["target"]=project.put(path,job)
        companion=Path(rig_json) if rig_json else Path(path).with_name("rig.json")
        if companion.is_file():
            doc=read_json(companion);require(isinstance(doc,dict),"rig.json inválido")
            assets["rig_contract"]=project.put(companion,job)
        else: invalidate(state,"rig_contract")
    require("target" in assets,"Seleccione un rig")
    source=project.asset(assets["target"])
    info=inspect_target(source,blender=blender,job=job,log=project.root/"logs"/"facial_blender.log")
    if "rig_contract" in assets:
        companion=read_json(project.asset(assets["rig_contract"]))
        actual_morphs={m["name"]:{v["name"] for v in m["shapes"]} for m in info["meshes"]}
        declared=companion.get("morph_targets",{})
        missing=[]
        if isinstance(declared,dict):
            for mesh,names in declared.items():
                if isinstance(names,list):
                    missing.extend([f"{mesh}/{name}" for name in names if isinstance(name,str) and name not in actual_morphs.get(mesh,set())])
        bones={b["name"] for arm in info["armatures"] for b in arm["bones"]}
        declared_bones=companion.get("bones",[])
        missing_bones=[b["name"] for b in declared_bones if isinstance(b,dict) and isinstance(b.get("name"),str) and b["name"] not in bones] if isinstance(declared_bones,list) else []
        info["rig_contract_check"]={"sha256":assets["rig_contract"]["sha256"],"missing_morphs":missing,"missing_bones":missing_bones,
                                    "authority":"actual Blender geometry; rig.json is advisory"}
    channels=Track.load(project.asset(assets["track"])).channels if "track" in assets else ()
    # Offer standard channels even before tracking; only exact names and actual geometry.
    from .edits import CHANNELS
    channels=tuple(dict.fromkeys((*channels,*CHANNELS,*[x for cs,_ in rig.CHARACTER.values() for x in cs])))
    mapping=read_json(profile) if profile else rig.propose(info,channels)
    if accept or profile:
        mapping["confirmed"]=True;rig.validate_profile(mapping,info,channels)
    with tempfile.TemporaryDirectory(prefix="facial_mapping_") as d:
        for key,value in (("rig",info),("mapping",mapping)):
            p=Path(d)/(key+".json");write_json(p,value);assets[key]=project.put(p,job)
    invalidate(state,"evaluated","evaluated_report");project.commit(state,job);return mapping

def compute(project,*,job=None,state=None,targets_sink=None):
    """Evaluate without committing, used by F2 preview and F1 publication."""
    job=job or Job();state=state if state is not None else project.state();a=state["assets"];s=state["settings"]
    src=Track.load(project.asset(a["track"])) if "track" in a else None
    cues=read_json(project.asset(a["cues"])) if "cues" in a else None
    pcm=project.asset(a["pcm"]) if "pcm" in a else None
    require(src is not None or (s["mouth_mode"]=="energy" and pcm) or (s["mouth_mode"]=="cues" and cues),"Importe una pista o seleccione audio/cues")
    duration=max(0.,float(src.times_ns[-1]/1e9+s["face_offset_s"]) if src is not None else 0.,
                 float(state.get("audio_duration_s",0)+s["audio_offset_s"]) if pcm else 0.,
                 max((c["end"] for c in cues["cues"]),default=0)+s["audio_offset_s"] if cues else 0.)
    # Cuts are retained intervals of the common source timeline (not destructive).
    cuts=s["cuts"] or [[0,duration]]
    require(cuts[-1][1]<=duration+1e-6,"Corte fuera de duración")
    rate=fps_fraction(s["fps"]); new_times=output_times(round(sum(b-a for a,b in cuts)*1e9),rate)
    source_ts=np.empty(len(new_times),np.float64); cursor=0.
    for j,(start,end) in enumerate(cuts):
        length=end-start; mask=(new_times/1e9>=cursor)&((new_times/1e9<cursor+length) if j<len(cuts)-1 else np.ones(len(new_times),bool))
        source_ts[mask]=np.clip(new_times[mask]/1e9-cursor+start,start,end);cursor+=length
    # Evaluate original timeline before applying cuts, so phonetic transitions and offsets use source clock.
    common=np.unique(np.r_[np.round(source_ts*1e9).astype(np.int64),0])
    if src is not None:
        delta=round(s["face_offset_s"]*1e9); valid=common>=delta
        track=empty_track(common,src.channels)
        if valid.any():
            temp=resample(src,common[valid]-delta)
            for k in ("weights","confidence","state","flags","head_quat_xyzw","head_valid"):
                getattr(track,k)[valid]=getattr(temp,k)
            track.metadata=dict(src.metadata or {})
    else: track=empty_track(common)
    from . import edits
    track=edits.add_head_channels(track)
    mixed=audio.apply_mouth(track,s["mouth_mode"],s["audio_offset_s"],pcm,cues,s["intensity"],job,s["channel_controls"],finalize=False)
    mixed=edits.mute_channels(mixed,s,edits.silence_ranges(state))
    mixed=edits.apply_keys(mixed,edits.read_keys(project,state),rate,disabled={c for c,v in s["channel_controls"].items() if v.get("source")=="off"})
    ix=np.searchsorted(common,np.round(source_ts*1e9).astype(np.int64))
    out=Track(new_times,mixed.channels,mixed.weights[ix],mixed.confidence[ix],mixed.state[ix],mixed.flags[ix],
              mixed.head_quat_xyzw[ix],mixed.head_valid[ix],metadata={**mixed.metadata,"fps":str(rate),"cuts":cuts,
              "face_offset_s":s["face_offset_s"],"source_revision":project.revision})
    out.validate()
    report={"frames":len(new_times),"duration_s":new_times[-1]/1e9,"fps":str(rate),
            "channels":list(out.channels),"lost_samples":int(np.sum(out.state==0)),
            "interpolated_samples":int(np.sum(out.state==2)),"mouth_mode":s["mouth_mode"]}
    if "mapping" in a:
        mapping=read_json(project.asset(a["mapping"]))
        if mapping["confirmed"]:
            info=read_json(project.asset(a["rig"]));targets=rig.evaluate_targets(out,info,mapping,as_arrays=targets_sink is not None)
            if targets_sink is not None:targets_sink.extend(targets)
            report["coverage"]=mapping["coverage"];report["mapped_targets"]=len(targets)
            mapped={c for target in targets for c in target["entry"]["channels"]}
            required={c for j,c in enumerate(out.channels) if (c.startswith("viseme_") or (s["mouth_mode"]=="energy" and c=="jawOpen"))
                      and np.any(out.weights[:,j]>.01)}
            report["unmapped_active_voice_channels"]=sorted(required-mapped)
            if required-mapped: report["voice_warning"]="Canales activos sin morph compatible; no equivalen a lip-sync completo."
    return out,report

def evaluate(project,*,job=None):
    job=job or Job();state=project.state();a=state["assets"]
    out,report=compute(project,job=job,state=state)
    with tempfile.TemporaryDirectory(prefix="facial_evaluate_") as d:
        p=Path(d)/"evaluated.npz";out.save(p);a["evaluated"]=project.put(p,job)
        p=Path(d)/"evaluation.json";write_json(p,report);a["evaluated_report"]=project.put(p,job)
    job.update("evaluate",1,1);project.commit(state,job);return report

def export(project,destination,*,format="glb",clip=None,duration="match",blender="",job=None):
    """Publish a new directory atomically; always canonical NPZ + metadata, optional verified 3D."""
    job=job or Job();state=project.state();a=state["assets"]
    require("evaluated" in a,"Evalúe primero la pista")
    dst=Path(destination).resolve();require(not dst.exists() and dst.parent.is_dir(),"Destino nuevo requerido; no se sobrescribe")
    require(not dst.is_relative_to(project.root),"Exporte fuera del proyecto")
    require(format in ("glb","fbx","canonical"),"Formato no admitido")
    out=Track.load(project.asset(a["evaluated"]));rate=fps_fraction(state["settings"]["fps"])
    with tempfile.TemporaryDirectory(prefix=".facial_export_",dir=dst.parent) as d:
        stage=Path(d)/"result";stage.mkdir()
        shutil.copyfile(project.asset(a["evaluated"]),stage/"curves.npz")
        report=read_json(project.asset(a["evaluated_report"]))
        report.update({"revision":project.revision,"settings":state["settings"],"source_hashes":{k:v["sha256"] for k,v in a.items()}})
        for key,name in (("voice","voice_source"),("pcm","voice_pcm_source"),("cues","cues_source"),("edits","keys_source"),("mapping","mapping"),("rig","rig")):
            if key in a:
                src=project.asset(a[key]);shutil.copyfile(src,stage/(name+src.suffix))
        if format!="canonical":
            require("target" in a and "mapping" in a and "rig" in a,"Falta rig/perfil confirmado")
            info=read_json(project.asset(a["rig"]));mapping=read_json(project.asset(a["mapping"]))
            targets=rig.evaluate_targets(out,info,mapping)
            required={c for j,c in enumerate(out.channels) if (c.startswith("viseme_") or (state["settings"]["mouth_mode"]=="energy" and c=="jawOpen")) and np.any(out.weights[:,j]>.01)}
            mapped={c for target in targets for c in target["entry"]["channels"]}
            require(not required or bool(required&mapped),"El rig no tiene destinos para la voz activa; elija otro modo o rig (exportación canónica disponible)")
            require(len(out.times_ns)*len(targets)<=2_000_000,"Demasiadas curvas para exportar")
            exe,version=blender_runner.require(blender)
            source=project.asset(a["target"]);payload={"operation":"export","source":str(source),"clip":clip,
                "frames":len(out.times_ns),"fps_num":rate.numerator,"fps_den":rate.denominator,
                "duration":duration,"targets":targets}
            job.update("export",0,1)
            def run(fmt):
                dest=stage/("performance."+fmt)
                response=blender_runner.run("facial_worker.py",{**payload,"output":str(dest)},exe,stage/"blender.log",job.cancelled)
                require(dest.is_file(),"Blender no creó el archivo")
                return response
            # GLB mandatory canonical 3D first. FBX is optional and rejected if roundtrip loses morphs.
            report["glb"]=run("glb");report["blender_version"]=version
            if format=="fbx":
                try: report["fbx"]=run("fbx")
                except Exception as exc:
                    job.check();(stage/"performance.fbx").unlink(missing_ok=True)
                    report["fbx"]={"ok":False,"warning":str(exc),"fallback":"performance.glb+curves.npz"}
            job.update("export",1,1)
            if report["glb"]["frames"]!=len(out.times_ns):
                shutil.copyfile(stage/"curves.npz",stage/"curves_before_duration_adjustment.npz")
                out=resample(out,output_times(round(report["glb"]["duration_s"]*1e9),rate))
                out.metadata["duration_adjustment"]=duration
                out.save(stage/"curves.npz")
                report["frames"]=len(out.times_ns);report["duration_s"]=out.times_ns[-1]/1e9
        pcm_source=project.asset(a["pcm"]) if "pcm" in a else None
        cue_doc=read_json(project.asset(a["cues"])) if "cues" in a else None
        from .edits import silence_ranges
        align_settings={**state["settings"],"cuts":out.metadata.get("cuts",state["settings"]["cuts"]),"silence":silence_ranges(state)}
        report["silence"]=align_settings["silence"];report["editor"]=state.get("editor",{})
        aligned=audio.aligned_sidecars(pcm_source,stage/"audio_aligned.wav",cue_doc,align_settings,report["duration_s"],job)
        if aligned: write_json(stage/"cues_aligned.json",aligned)
        write_json(stage/"report.json",report);job.check()
        # Same-volume atomic directory rename; refuses existing destination.
        require(not dst.exists(),"El destino apareció durante la exportación")
        stage.rename(dst)
    return report

def diagnose(model=None,blender=""):
    from importlib.metadata import version,PackageNotFoundError
    report={}
    for name in ("numpy","opencv-contrib-python","mediapipe","cv2-enumerate-cameras"):
        try: report[name]=version(name)
        except PackageNotFoundError: report[name]=None
    report.update({"ffmpeg":shutil.which("ffmpeg"),"ffprobe":shutil.which("ffprobe"),
                   "blender":blender_runner.find(blender)})
    if model:
        try: report["model"]=detector.verify_model(model)[1]
        except Exception as exc: report["model_error"]=str(exc)
    return report
