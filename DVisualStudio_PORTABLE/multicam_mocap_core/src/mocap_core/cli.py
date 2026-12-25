"""CLI mocap-core. stdout: solo JSON/JSONL; mensajes humanos por stderr."""
from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import tempfile
import threading
from pathlib import Path

from .api import MocapCore
from .calibration import pattern
from .paths import read_json
from .tracking import models
from .config import load_config
from .doctor import run_doctor
from .errors import EXIT_CODES, EXIT_USAGE, TERMINAL_STATES, MocapError
from .events import to_line
from .export.engine import make_test_rig
from .export.rig import check as check_rig
from .export.rig import resolve as resolve_rig


PRESETS = {"low_cpu": {"inference_width": 640, "hand_roi": "fallback", "actor_candidates": 2},
           "quality": {"inference_width": 0, "hand_roi": "always", "actor_candidates": 2}}


def parse_set(items: list[str]) -> dict:
    result = {}
    for item in items:
        key, _, value = item.partition("=")
        try:
            result[key] = json.loads(value)
        except json.JSONDecodeError:
            result[key] = value
    return result


def out(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mocap-core")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, **kw):
        p = sub.add_parser(name, **kw)
        p.add_argument("--json", action="store_true", help="salida JSON (es la predeterminada)")
        p.add_argument("--events", choices=["jsonl"], help="eventos JSONL en stdout")
        return p

    add("doctor")
    p = add("capabilities")
    p.add_argument("session", nargs="?")
    add("recover").add_argument("session")
    cfg = sub.add_parser("config").add_subparsers(dest="action", required=True)
    p = cfg.add_parser("export")
    p.add_argument("--session")
    p.add_argument("--out", help="archivo TOML; sin él se imprime JSON")
    p = cfg.add_parser("validate")
    p.add_argument("file")
    p = cfg.add_parser("import")
    p.add_argument("file")
    p.add_argument("--session", required=True)

    p = add("pipeline", help="de la toma a la animación en un solo comando")
    p.add_argument("session", nargs="?")
    p.add_argument("--video", action="append", help="importa estos vídeos y procesa la sesión nueva")
    p.add_argument("--sessions-dir", help="carpeta de sesiones al usar --video")
    p.add_argument("--config", help="TOML: sus claves se aplican a la sesión")
    p.add_argument("--from", dest="from_stage", help="rehace desde esta etapa")
    p.add_argument("--until")
    p.add_argument("--sync-method", choices=["timestamps", "offset", "markers"])
    p.add_argument("--offset", action="append", default=[], metavar="CAM=SEGUNDOS")
    p.add_argument("--pattern")
    p.add_argument("--calibration", help="sesión calibrada o cameras.json")
    p.add_argument("--accept-setup", action="store_true")
    p.add_argument("--mirrored", action="append", default=[], metavar="CAM")
    p.add_argument("--annotations")
    p.add_argument("--instrument-profile")
    p.add_argument("--rig")
    p.add_argument("--rig-profile")
    p.add_argument("--test-rig", action="store_true", help="genera y usa un rig de prueba si no hay uno")
    p.add_argument("--format", choices=["fbx", "glb", "canonical"])
    p.add_argument("--clip", action="append")
    p.add_argument("--out")
    dev = sub.add_parser("devices").add_subparsers(dest="action", required=True)
    for name in ("list", "probe", "test"):
        p = dev.add_parser(name)
        p.add_argument("--json", action="store_true")
        if name != "list":
            p.add_argument("--id", action="append", required=True)
            p.add_argument("--config")
        if name == "test":
            p.add_argument("--seconds", type=float, default=10.0)

    p = add("capture")
    p.add_argument("--config")
    p.add_argument("--camera", action="append", help="device_id (repetible); sustituye [[cameras]]")
    p.add_argument("--out")
    p.add_argument("--duration", type=float)
    p.add_argument("--stop-on-stdin", action="store_true", help="'stop' o 'cancel' por stdin")

    p = add("import")
    p.add_argument("--video", action="append", required=True)
    p.add_argument("--out")
    p.add_argument("--config")

    p = add("mark")
    p.add_argument("session")
    p.add_argument("--camera", required=True)
    p.add_argument("--label", required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--frame", type=int)
    group.add_argument("--time-s", type=float)

    p = add("sync")
    p.add_argument("session")
    p.add_argument("--method", choices=["timestamps", "offset", "markers"])
    p.add_argument("--offset", action="append", default=[], metavar="CAM=SEGUNDOS")
    p.add_argument("--max-skew-ms", type=float)
    p.add_argument("--timeline", choices=["reference", "grid"])
    p.add_argument("--report", action="store_true", help="incluye el informe completo")

    p = add("track")
    p.add_argument("session")
    p.add_argument("--preset", choices=["low_cpu", "quality"])
    p.add_argument("--model-dir")
    p.add_argument("--stride", type=int)
    p.add_argument("--hand-roi", choices=["off", "fallback", "always"])
    p.add_argument("--mirrored", action="append", default=[], metavar="CAM")
    p.add_argument("--overlay", action="store_true")
    p.add_argument("--overlay-every", type=int)

    p = add("calibrate")
    p.add_argument("session")
    p.add_argument("--pattern")
    p.add_argument("--mirrored", action="append", default=[], metavar="CAM")
    p.add_argument("--start-s", type=float)
    p.add_argument("--end-s", type=float)
    p.add_argument("--vertical-time-s", type=float, help="instante con el patrón vertical y derecho")
    p.add_argument("--revoke", action="store_true", help="invalida la calibración de la sesión")

    p = add("reconstruct")
    p.add_argument("session")
    p.add_argument("--mode", choices=["auto", "mono_estimated", "multi_uncalibrated", "multi_calibrated"])
    p.add_argument("--calibration", help="sesión calibrada o cameras.json")
    p.add_argument("--accept-setup", action="store_true", help="confirma que las cámaras no se han movido ni cambiado")
    p.add_argument("--primary")
    p.add_argument("--height-m", type=float)
    p.add_argument("--shoulder-width-m", type=float)
    p.add_argument("--vertical", choices=["auto", "camera", "actor"])
    p.add_argument("--posture", choices=["seated", "standing"])
    p.add_argument("--set", action="append", default=[], metavar="CLAVE=VALOR", help="otra opción de [reconstruction]")

    p = add("annotate")
    p.add_argument("session")
    p.add_argument("--annotations", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--set", action="append", default=[], metavar="CLAVE=VALOR", help="opción de [instrument]")

    p = add("edit")
    p.add_argument("session")
    p.add_argument("--edits", help="JSON {cuts_s, edits}; sin él, muestra las actuales")

    pat = sub.add_parser("pattern").add_subparsers(dest="action", required=True)
    p = pat.add_parser("create")
    p.add_argument("--out", required=True)
    p.add_argument("--cols", type=int, default=7)
    p.add_argument("--rows", type=int, default=5)
    p.add_argument("--square-px", type=int, default=150)
    p.add_argument("--nominal-mm", type=float, default=30.0, help="tamaño de impresión del SVG")
    p = pat.add_parser("measure")
    p.add_argument("pattern")
    p.add_argument("--square-mm", type=float, required=True)

    model = sub.add_parser("models").add_subparsers(dest="action", required=True)
    for name in ("status", "fetch", "from-wheel"):
        p = model.add_parser(name)
        p.add_argument("--model-dir")
        p.add_argument("--json", action="store_true")
        if name == "fetch":
            p.add_argument("--pose", choices=["lite", "full"], default="lite")
        if name == "from-wheel":
            p.add_argument("wheel")

    for name in ("validate", "inspect"):
        add(name).add_argument("session")

    job = sub.add_parser("job").add_subparsers(dest="action", required=True)
    for name in ("status", "stop", "cancel"):
        p = job.add_parser(name)
        p.add_argument("session")
        p.add_argument("job_id")
        p.add_argument("--json", action="store_true")

    p = add("retarget")
    p.add_argument("session")
    p.add_argument("--rig", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--blender", help="ruta de blender.exe")

    p = add("export")
    p.add_argument("session")
    p.add_argument("--clip", default="full_take")
    p.add_argument("--format", choices=["fbx", "glb", "canonical"])
    p.add_argument("--rig")
    p.add_argument("--profile")
    p.add_argument("--out")
    p.add_argument("--blender", help="ruta de blender.exe")
    p.add_argument("--save-blend", action="store_true")
    p.add_argument("--include-mesh", action="store_true", help="incluye las mallas del rig en el archivo")

    clip = sub.add_parser("clip").add_subparsers(dest="action", required=True)
    for name in ("list", "set", "remove"):
        p = clip.add_parser(name)
        p.add_argument("session")
        p.add_argument("--json", action="store_true")
        if name != "list":
            p.add_argument("--id", required=True)
        if name == "set":
            p.add_argument("--start-s", type=float, required=True)
            p.add_argument("--end-s", type=float, required=True)
            p.add_argument("--type", default="other")
            p.add_argument("--fps", type=float, default=30.0)
            p.add_argument("--loop", action="store_true")
            p.add_argument("--loop-blend-s", type=float, default=0.3)
            p.add_argument("--root-mode", choices=["in_place", "root_motion"], default="in_place")

    rig = sub.add_parser("rig").add_subparsers(dest="action", required=True)
    p = rig.add_parser("inspect")
    p.add_argument("rig")
    p.add_argument("--profile", help="comprueba también la correspondencia de huesos")
    p.add_argument("--armature")
    p.add_argument("--blender", default="")
    p = rig.add_parser("make-test", help="genera un rig de prueba de 65 huesos")
    p.add_argument("--out", required=True)
    p.add_argument("--blender", default="")
    return parser


def parse_offsets(items: list[str]) -> dict:
    offsets = {}
    for item in items:
        camera, sep, value = item.partition("=")
        try:
            offsets[camera] = float(value) if sep else float("x")
        except ValueError as exc:
            raise MocapError("CONFIG_INVALID", f"Use --offset cam1=-0.12, no '{item}'") from exc
    return offsets


def _follow(core: MocapCore, job_id: str, stop_on_stdin: bool = False) -> dict:
    """Espera el trabajo. 1er Ctrl+C: detener y guardar; 2º: cancelar."""
    job = core.manager.get(job_id)

    def interrupt(*_):
        if job.stop_event.is_set():
            job.cancel_event.set()
        job.stop_event.set()
        print("Deteniendo… (repita para cancelar)", file=sys.stderr)

    previous = signal.signal(signal.SIGINT, interrupt)
    if stop_on_stdin:
        def reader():
            for line in sys.stdin:
                command = line.strip().lower()
                if command == "cancel":
                    job.cancel_event.set()
                if command in ("stop", "cancel"):
                    job.stop_event.set()
                    return
            job.stop_event.set()  # EOF: el proceso padre desapareció
        threading.Thread(target=reader, daemon=True).start()
    try:
        while not job.done.wait(0.2):
            pass
    finally:
        signal.signal(signal.SIGINT, previous)
    return job.status()


def _report(args, status: dict, extra: dict | None = None) -> int:
    if args.events != "jsonl":
        out({**status, **(extra or {})})
    return EXIT_CODES[status["state"]]


def run(args) -> int:
    core = MocapCore()
    if getattr(args, "events", None) == "jsonl":
        core.subscribe_events(lambda e: print(to_line(e), flush=True))
    if args.command == "doctor":
        out(run_doctor())
        return 0
    if args.command == "capabilities":
        out(core.capabilities(args.session))
        return 0
    if args.command == "recover":
        out(core.recover(args.session))
        return 0
    if args.command == "config":
        if args.action == "export":
            config = core.export_config(args.session, args.out)
            out({"written": args.out} if args.out else config)
        elif args.action == "validate":
            out({"valid": True, "resolved": load_config(args.file)})
        else:
            out(core.import_config(args.session, args.file))
        return 0
    if args.command == "pipeline":
        if bool(args.session) == bool(args.video):
            raise MocapError("CONFIG_INVALID", "Indique una sesión o --video (solo uno)")
        session = args.session
        if args.video:
            cfg = load_config(args.config)
            info = core.import_videos(args.video, {"config": cfg,
                                                   "output_root": args.sessions_dir or cfg["project"]["output_root"]})
            if info["job_state"] not in ("succeeded", "partial"):
                if args.events != "jsonl":
                    out(info)
                return EXIT_CODES[info["job_state"]]
            session = info["path"]
            print(f"Sesión {session}", file=sys.stderr)
        options = {"config": args.config, "from_stage": args.from_stage, "until": args.until,
                   "sync_method": args.sync_method, "offsets_s": parse_offsets(args.offset), "pattern": args.pattern,
                   "calibration": args.calibration, "accept_setup": args.accept_setup, "mirrored": args.mirrored,
                   "annotations": args.annotations, "instrument_profile": args.instrument_profile, "rig": args.rig,
                   "rig_profile": args.rig_profile, "test_rig": args.test_rig, "format": args.format,
                   "clips": args.clip, "output_dir": args.out}
        return _report(args, _follow(core, core.run_pipeline(session, options)))
    if args.command == "devices":
        if args.action == "list":
            out(core.list_devices())
            return 0
        config = load_config(args.config)
        if args.action == "probe":
            out([core.probe_device(i, config["capture"]) for i in args.id])
            return 0
        config["cameras"] = [{"device_id": i} for i in args.id]
        config["capture"]["max_duration_s"] = args.seconds
        with tempfile.TemporaryDirectory(prefix="mocap_test_") as tmp:  # se borra al terminar
            session = core.create_session(config, tmp)
            status = _follow(core, core.start_recording(session["session_id"]))
            report_path = Path(session["path"]) / "capture" / "capture_report.json"
            result = {"job": status, "capture": json.loads(report_path.read_text("utf-8"))
                      if report_path.exists() else None}
            if status["state"] in ("succeeded", "partial") and len(args.id) > 1:
                sync = core.wait_job(core.start_job(session["session_id"], "sync"))
                result["sync"] = sync["result"] or sync["error"]
        out(result)
        return EXIT_CODES[status["state"]]
    if args.command == "capture":
        config = load_config(args.config)
        if args.camera:
            config["cameras"] = [{"device_id": i} for i in args.camera]
        if args.duration is not None:
            config["capture"]["max_duration_s"] = args.duration
        if not config["cameras"]:
            raise MocapError("CONFIG_INVALID", "Indique --camera o [[cameras]] en la configuración")
        session = core.create_session(config, args.out or config["project"]["output_root"])
        job_id = core.start_recording(session["session_id"])
        print(f"Sesión {session['path']}\nTrabajo {job_id}. Ctrl+C detiene.", file=sys.stderr)
        return _report(args, _follow(core, job_id, args.stop_on_stdin))
    if args.command == "import":
        cfg = load_config(args.config)
        previous = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, lambda *_: [j.cancel_event.set() for j in core.manager.jobs.values()])
        try:
            info = core.import_videos(args.video, {"config": cfg,
                                                   "output_root": args.out or cfg["project"]["output_root"]})
        finally:
            signal.signal(signal.SIGINT, previous)
        if args.events != "jsonl":
            out(info)
        return EXIT_CODES[info["job_state"]]
    if args.command == "mark":
        out(core.add_mark(args.session, args.camera, args.label, frame_index=args.frame, time_s=args.time_s))
        return 0
    if args.command == "sync":
        offsets = parse_offsets(args.offset)
        overrides = {k: v for k, v in (("max_pair_skew_ms", args.max_skew_ms), ("timeline", args.timeline))
                     if v is not None}
        job_id = core.start_job(args.session, "sync", {"method": args.method, "offsets_s": offsets,
                                                       "overrides": overrides})
        status = _follow(core, job_id)
        extra = {}
        if args.report and status["result"]:
            path = Path(core.inspect_session(args.session)["path"]) / "sync" / "alignment.json"
            extra["alignment"] = json.loads(path.read_text("utf-8"))
        return _report(args, status, extra)
    if args.command == "models":
        directory = models.model_dir(args.model_dir)
        if args.action == "status":
            out({"model_dir": str(directory), **models.status(directory)})
        elif args.action == "fetch":
            out(models.fetch(directory, args.pose))
        else:
            out(models.from_wheel(directory, Path(args.wheel)))
        return 0
    if args.command == "track":
        overrides = dict(PRESETS.get(args.preset, {}))
        for key, value in (("model_dir", args.model_dir), ("frame_stride", args.stride),
                           ("hand_roi", args.hand_roi), ("overlay_every", args.overlay_every)):
            if value is not None:
                overrides[key] = value
        if args.overlay:
            overrides["save_debug_overlay"] = True
        if args.mirrored:
            overrides["cameras"] = {c: {"mirrored": True} for c in args.mirrored}
        return _report(args, _follow(core, core.start_job(args.session, "tracking", {"overrides": overrides})))
    if args.command == "pattern":
        if args.action == "create":
            out(pattern.write_files(pattern.make(args.cols, args.rows, square_px=args.square_px), args.out, args.nominal_mm))
        else:
            out(pattern.set_measure(args.pattern, args.square_mm))
        return 0
    if args.command == "edit":
        if args.edits:
            out(core.set_edits(args.session, read_json(Path(args.edits))))
        else:
            out(core.get_edits(args.session))
        return 0
    if args.command == "calibrate":
        if args.revoke:
            out(core.revoke_calibration(args.session))
            return 0
        overrides = {k: getattr(args, k) for k in ("start_s", "end_s", "vertical_time_s") if getattr(args, k) is not None}
        return _report(args, _follow(core, core.start_job(args.session, "calibration", {
            "pattern": args.pattern, "mirrored": args.mirrored, "overrides": overrides})))
    if args.command == "reconstruct":
        overrides = parse_set(args.set)
        for key, value in (("mode", args.mode), ("primary_camera", args.primary), ("actor_height_m", args.height_m),
                           ("shoulder_width_m", args.shoulder_width_m), ("vertical", args.vertical), ("posture", args.posture)):
            if value is not None:
                overrides[key] = value
        return _report(args, _follow(core, core.start_job(args.session, "reconstruction", {
            "calibration": args.calibration, "accept_setup": args.accept_setup, "overrides": overrides})))
    if args.command == "annotate":
        return _report(args, _follow(core, core.start_job(args.session, "instrument", {
            "annotations": args.annotations, "profile": args.profile, "overrides": parse_set(args.set)})))
    if args.command == "validate":
        report = core.validate_session(args.session)
        out(report)
        return 0 if report["valid"] else 1
    if args.command == "inspect":
        out(core.inspect_session(args.session))
        return 0
    if args.command == "job":
        if args.action == "status":
            out(core.get_job(args.job_id, args.session))
        else:
            status = core.cancel_job(args.job_id, args.session, args.action)
            if status["state"] in TERMINAL_STATES:
                print("El trabajo ya había terminado", file=sys.stderr)
            out(status)
        return 0
    if args.command == "clip":
        if args.action == "set":
            out(core.set_clip(args.session, {"clip_id": args.id, "type": args.type, "start_s": args.start_s, "end_s": args.end_s,
                                             "fps": args.fps, "loop": args.loop, "loop_blend_s": args.loop_blend_s,
                                             "root_mode": args.root_mode}))
        else:
            if args.action == "remove":
                core.remove_clip(args.session, args.id)
            out(core.list_clips(args.session))
        return 0
    if args.command == "rig":
        if args.action == "make-test":
            out(make_test_rig(Path(args.out), args.blender))
            return 0
        data = core.inspect_rig(args.rig, args.armature, args.blender)
        if args.profile:
            mapping, warnings = resolve_rig(data, read_json(Path(args.profile)))
            data = {"mapping": mapping, "warnings": check_rig(data) + warnings, **data}
        out(data)
        return 0
    overrides = {k: v for k, v in (("blender_executable", args.blender), ("format", getattr(args, "format", None)),
                                   ("save_blend", getattr(args, "save_blend", False) or None),
                                   ("include_mesh", getattr(args, "include_mesh", False) or None)) if v is not None}
    options = {"rig": args.rig, "profile": args.profile, "overrides": overrides}
    if args.command == "export":
        options.update(clip_id=args.clip, output_dir=args.out)
    return _report(args, _follow(core, core.start_job(args.session, args.command, options)))


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # consolas Windows cp1252
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(levelname)s %(message)s")
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except MocapError as exc:
        print(json.dumps({"error": exc.to_dict()}, ensure_ascii=False), flush=True)
        return EXIT_USAGE if exc.code == "CONFIG_INVALID" else EXIT_CODES["failed"]
    except KeyboardInterrupt:
        return EXIT_CODES["canceled"]


if __name__ == "__main__":
    sys.exit(main())
