"""CLI: python -m mocap_core.facial --help."""
import argparse
import json
import sys
from . import api, detector, media, Project, Job
from .contracts import read_json

def main(argv=None):
    parser=argparse.ArgumentParser(prog="DVisual Facial F1",description="Actuación facial local (sin editor F2)")
    subs=parser.add_subparsers(dest="cmd",required=True)
    def cmd(name,project=True):
        p=subs.add_parser(name)
        if project: p.add_argument("project")
        return p
    cmd("create");cmd("status");cmd("undo");cmd("redo")
    p=cmd("diagnose",False);p.add_argument("--model");p.add_argument("--blender",default="")
    cmd("devices",False)
    p=cmd("install-model",False);p.add_argument("source");p.add_argument("directory")
    p.add_argument("--provenance",required=True);p.add_argument("--license",required=True);p.add_argument("--sha256")
    p=cmd("import-video");p.add_argument("path");p.add_argument("--timestamps");p.add_argument("--ffprobe")
    p=cmd("capture");p.add_argument("device");p.add_argument("--seconds",type=float,default=10)
    p.add_argument("--monitor-model");p.add_argument("--source-mirrored",action="store_true");p.add_argument("--width",type=int,default=640);p.add_argument("--height",type=int,default=480);p.add_argument("--fps",type=int,default=24)
    p=cmd("track");p.add_argument("model");p.add_argument("--profile",choices=detector.PROFILES,default="low_cpu")
    p.add_argument("--neutral",type=float,default=2);p.add_argument("--source-mirrored",action=argparse.BooleanOptionalAction,default=None)
    p.add_argument("--landmarks",action="store_true");p.add_argument("--ffmpeg");p.add_argument("--ffprobe")
    p=cmd("import-audio");p.add_argument("path",nargs="?");p.add_argument("--embedded",action="store_true");p.add_argument("--ffmpeg")
    p=cmd("import-cues");p.add_argument("path")
    p=cmd("align");p.add_argument("--fps");p.add_argument("--audio-offset",type=float);p.add_argument("--face-offset",type=float)
    p.add_argument("--mouth",choices=("video","energy","cues"));p.add_argument("--intensity",type=float);p.add_argument("--cuts");p.add_argument("--controls")
    p=cmd("prepare-native",False);p.add_argument("revision");p.add_argument("mpfb");p.add_argument("destination");p.add_argument("--blender",default="")
    p=cmd("inspect",False);p.add_argument("path");p.add_argument("--blender",default="")
    p=cmd("map-target");p.add_argument("path",nargs="?");p.add_argument("--profile");p.add_argument("--accept",action="store_true")
    p.add_argument("--rig-json");p.add_argument("--blender",default="")
    cmd("evaluate")
    p=cmd("export");p.add_argument("destination");p.add_argument("--format",choices=("glb","fbx","canonical"),default="glb")
    p.add_argument("--clip");p.add_argument("--duration",choices=("match","trim","extend"),default="match");p.add_argument("--blender",default="")
    args=parser.parse_args(argv);name=args.cmd
    def progress(stage,done,total):
        if done==total or done==0 or (isinstance(done,int) and done%60==0): print(f"{stage}: {done}/{total}",file=sys.stderr)
    job=Job(progress)
    try:
        if name=="diagnose": result=api.diagnose(args.model,args.blender)
        elif name=="devices":
            from ..capture.devices import list_devices
            result=list_devices()
        elif name=="install-model":result={"sha256":detector.install_model(args.source,args.directory,provenance=args.provenance,license_note=args.license,expected_sha256=args.sha256)}
        elif name=="prepare-native":
            from .native import prepare_native
            result=prepare_native(args.revision,args.mpfb,args.destination,job=job,blender=args.blender)
        elif name=="inspect":result=api.inspect_target(args.path,blender=args.blender,job=job)
        elif name=="create":result={"revision":Project.create(args.project).revision}
        else:
            project=Project(args.project)
            if name=="status": result={"revision":project.revision,"state":project.state()}
            elif name in ("undo","redo"):result={"revision":project.move(-1 if name=="undo" else 1)}
            elif name=="import-video": result=api.import_video(project,args.path,timestamps=args.timestamps,ffprobe=args.ffprobe,job=job)
            elif name=="capture":
                if args.monitor_model:
                    job.monitor=lambda frame,info: print(f"monitor: t={info['time_ns']/1e9:.2f} calidad={info.get('quality')} flags={info.get('flags')}",file=sys.stderr)
                result=media.capture(project,args.device,args.seconds,job,args.width,args.height,args.fps,args.monitor_model,args.source_mirrored)
            elif name=="track":result=api.track(project,args.model,job=job,profile=args.profile,neutral_s=args.neutral,
                source_mirrored=args.source_mirrored,store_landmarks=args.landmarks,ffprobe=args.ffprobe,ffmpeg=args.ffmpeg)
            elif name=="import-audio":result=api.import_audio(project,args.path,embedded=args.embedded,ffmpeg=args.ffmpeg,job=job)
            elif name=="import-cues":result=api.import_cues(project,args.path,job)
            elif name=="align":
                options={k:v for k,v in {"fps":args.fps,"audio_offset_s":args.audio_offset,"face_offset_s":args.face_offset,
                         "mouth_mode":args.mouth,"intensity":args.intensity,"cuts":read_json(args.cuts) if args.cuts else None,
                         "channel_controls":read_json(args.controls) if args.controls else None}.items() if v is not None}
                result=api.align(project,job,**options)
            elif name=="map-target":result=api.map_target(project,args.path,profile=args.profile,accept=args.accept,rig_json=args.rig_json,blender=args.blender,job=job)
            elif name=="evaluate":result=api.evaluate(project,job=job)
            elif name=="export":result=api.export(project,args.destination,format=args.format,clip=args.clip,duration=args.duration,blender=args.blender,job=job)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
        return 0
    except KeyboardInterrupt:
        job.cancel(); print("Trabajo cancelado; revisión anterior conservada.",file=sys.stderr);return 130
    except Exception as exc:
        print(f"Facial: {exc}",file=sys.stderr);return 1

if __name__=="__main__":sys.exit(main())
