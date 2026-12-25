"""Etapas retarget (preparar y validar el rig) y export (clip -> archivo verificado)."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import numpy as np

from .. import SCHEMA_VERSION, __version__
from ..errors import MocapError
from ..instrument.engine import attacks, solve_contacts
from ..instrument.geometry import Instrument
from ..paths import atomic_open, read_json, replace, sha256_file, sha256_json, write_json
from ..reconstruction.orientation import slerp, to_matrix, to_quat
from ..reconstruction.skeleton import CONTACT, DEFAULT, ESTIMATED, HELD, INDEX, INTERPOLATED, NAMES, OBSERVED
from ..schema import validate
from . import blender_runner, clips, retarget, rig as rig_mod, validation

RIG_EXTENSIONS = {".fbx", ".glb", ".blend"}
FORMATS = ("fbx", "glb", "canonical")


def _err(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="export", recoverable=True, context=context)


def make_test_rig(path: Path, blender: str = "", **options) -> dict:
    executable, _ = blender_runner.require(blender)
    if path.suffix.lower() not in (".fbx", ".blend"):
        raise _err("CONFIG_INVALID", "El rig de prueba se genera como .fbx o .blend")
    path.parent.mkdir(parents=True, exist_ok=True)
    reply = blender_runner.run("make_rig.py", {**rig_mod.test_rig(**options), "output": str(path.resolve())}, executable,
                               path.with_suffix(".log"))
    path.with_suffix(".log").unlink(missing_ok=True)
    return {"path": str(path), "bones": reply["bones"], "note": "Rig de prueba generado; no es un personaje final"}


def inspect(path: Path, armature: str | None, blender: str, log: Path, cancelled=lambda: False) -> dict:
    if not path.is_file():
        raise _err("INPUT_MISSING", "No existe el archivo del rig", file=path.name)
    if path.suffix.lower() not in RIG_EXTENSIONS:
        raise _err("INPUT_UNSUPPORTED", f"Rig no admitido; use {', '.join(sorted(RIG_EXTENSIONS))}")
    executable, _ = blender_runner.require(blender)
    reply = blender_runner.run("inspect_rig.py", {"rig": str(path.resolve()), "armature": armature}, executable, log, cancelled)
    return {"schema_version": SCHEMA_VERSION, "file": {"name": path.name, "sha256": sha256_file(path)},
            **{k: v for k, v in reply.items() if k != "ok"}}


def run_retarget(session, rig_path: Path, profile: dict, cfg: dict, job) -> dict:
    validate(profile, "rig_profile")
    folder = session.dir / "retarget"
    _, blender = blender_runner.require(cfg["blender_executable"])
    if not rig_path.is_file():
        raise _err("INPUT_MISSING", "No existe el archivo del rig", file=rig_path.name)
    fingerprint = sha256_json({"v": "retarget-1", "rig": sha256_file(rig_path), "profile": profile, "blender": blender})
    if session.stages.get("retarget", {}).get("fingerprint") == fingerprint and session.outputs_valid("retarget"):
        job.emit("job.progress", "CACHE_HIT", "Rig ya inspeccionado")
        report = read_json(folder / "report.json")
        if report["rig_path"] != str(rig_path.resolve()):
            report["rig_path"] = str(rig_path.resolve())
            write_json(folder / "report.json", report)
            session.publish_stage("retarget", "succeeded", [f"retarget/{n}.json" for n in ("rig", "profile", "report")], fingerprint=fingerprint)
        return report
    session.invalidate("retarget")
    folder.mkdir(exist_ok=True)
    rig = inspect(rig_path, profile["armature"], cfg["blender_executable"], session.dir / "logs" / "blender.log", job.cancel_event.is_set)
    warnings = rig_mod.check(rig)
    mapping, more = rig_mod.resolve(rig, profile)
    target = rig_mod.Target(rig, mapping)
    height = max(p[2] for p in target.head.values()) - min(p[2] for p in target.head.values())
    report = {"schema_version": SCHEMA_VERSION, "rig_path": str(rig_path.resolve()), "rig_sha256": rig["file"]["sha256"],
              "armature": rig["armature"], "bones": len(rig["bones"]), "mapping": mapping, "warnings": warnings + more,
              "unmapped_bones": [n for n in target.names if n not in mapping.values()],
              "axes_canonical_to_blender": target.axes.tolist(), "size_m": round(float(height), 4),
              "rest_alignment_deg": {j: round(float(np.degrees(np.arccos(np.clip((np.trace(r) - 1) / 2, -1, 1)))), 1)
                                     for j, r in target.align.items() if abs(np.trace(r) - 3) > 1e-4},
              "blender": rig["blender"]}
    if not 0.5 <= height <= 3:
        report["warnings"].append(f"El rig mide {height:.2f} m en Blender: revise su escala")
    write_json(folder / "rig.json", rig)
    write_json(folder / "profile.json", profile)
    write_json(folder / "report.json", report)
    session.publish_stage("retarget", "succeeded", [f"retarget/{n}.json" for n in ("rig", "profile", "report")], fingerprint=fingerprint)
    for message in report["warnings"]:
        job.warn("RIG_WARNING", message)
    return report


def _load(path: Path) -> dict:
    with np.load(path, allow_pickle=False) as archive:
        return {k: archive[k] for k in archive.files}


def _source_quality(state: np.ndarray) -> dict:
    groups = {"torso": ["hips", "chest", "head"], "legs": [n for n in NAMES if n.endswith(("_upleg", "_leg", "_foot"))]}
    for s in ("left", "right"):
        groups[f"{s}_arm"] = [f"{s}_arm", f"{s}_forearm"]
        groups[f"{s}_hand"] = [n for n in NAMES if n.startswith(f"{s}_") and n.split("_")[1] in
                               ("hand", "thumb", "index", "middle", "ring", "pinky") and not n.endswith("_tip")]
    out = {}
    for name, joints in groups.items():
        block = state[:, [INDEX[j] for j in joints]]
        share = lambda bits: round(float(((block & bits) > 0).mean()), 4)
        out[name] = {"measured": share(OBSERVED), "estimated": share(ESTIMATED), "interpolated": share(INTERPOLATED),
                     "held": share(HELD), "no_data": share(DEFAULT), "contact_corrected": share(CONTACT)}
    return out


def run_export(session, clip: dict, cfg: dict, job, output_dir: Path | None) -> dict:
    fmt = cfg["format"]
    for name, message in (("reconstruction", "Reconstruya la toma antes de exportar"),
                          ("retarget", "Prepare antes el rig (retarget)")):
        if not (name == "retarget" and fmt == "canonical") and not session.outputs_valid(name):
            raise _err("STAGE_NOT_READY", message)
    corrected = session.outputs_valid("instrument")
    source_dir = session.dir / ("instrument" if corrected else "reconstruction")
    source = _load(source_dir / "skeleton.npz")
    quality = read_json(session.dir / "reconstruction" / "quality.json")
    t = (source["times_ns"] - source["times_ns"][0]) / 1e9
    clock_start = float(source["times_ns"][0]) / 1e9  # las anotaciones usan el tiempo de sesión
    clip = clips.check(clip, float(t[-1]))
    fps_pair = clips.fps_ratio(float(clip["fps"]))
    fps = fps_pair[0] / fps_pair[1]
    clip_id, warnings = clip["clip_id"], []
    annotations = read_json(session.dir / "instrument" / "annotations.json") if corrected else {"events": []}
    hits = [{**a, "time_s": round(a["time_s"] - clock_start, 5)} for a in attacks(annotations["events"])]
    hits = [a for a in hits if clip["start_s"] <= a["time_s"] <= clip["end_s"]]
    if clip["loop"] and any(a["time_s"] > clip["end_s"] - clip["loop_blend_s"] for a in hits):
        raise _err("CLIP_INVALID", "Hay ataques dentro del fundido del bucle: acórtelo o cambie el rango")
    inside = (t >= clip["start_s"]) & (t <= clip["end_s"])
    gaps = np.diff(t[inside])
    if len(gaps) and gaps.max() > max(0.25, 3.5 * np.median(gaps)):
        warnings.append(f"La toma tiene un salto de {gaps.max():.2f} s dentro del clip")

    # con contactos se parte de la captura sin corregir y se resuelven otra vez con las manos del rig
    refit = corrected and cfg["refit_contacts"] and fmt != "canonical"
    base = _load(session.dir / "reconstruction" / "skeleton.npz") if refit else source
    sampler = clips.Sampler(t, base["local_quat_xyzw"], base["root_position_m"], base["joint_state"])
    at, quats, root, state, loop_info = clips.sample(sampler, clip)
    if clip["root_mode"] == "in_place":
        reference = root.copy()
    else:
        reference = np.broadcast_to(root[0], root.shape)
    local = to_matrix(quats)
    # cuadros de salida sin muestra capturada a menos de un cuarto de periodo: son interpolados
    near = np.clip(np.searchsorted(t, at), 1, max(len(t) - 1, 1))
    distance = np.minimum(np.abs(t[near] - at), np.abs(t[near - 1] - at)) if len(t) > 1 else np.zeros(len(at))
    interpolated = distance > 0.25 / fps
    for hit in hits:
        frame = int(np.argmin(np.abs(at - hit["time_s"])))
        hit.update(clip_time_s=round(hit["time_s"] - clip["start_s"], 5), frame=frame,
                   frame_offset_ms=round(float(at[frame] - hit["time_s"]) * 1000, 2))
    folder = session.dir / "exports"
    folder.mkdir(exist_ok=True)
    session.invalidate(f"export:{clip_id}")
    motion = {"times_s": at - clip["start_s"], "joint_names": np.asarray(NAMES), "parents": base["parents"],
              "joint_state": state, "local_quat_xyzw": quats, "root_position_m": root - reference,
              "rest_offsets_m": base["rest_offsets_m"], "frame_interpolated": interpolated}
    report = {"schema_version": SCHEMA_VERSION, "clip_id": clip_id, "format": fmt, "frames": len(at), "fps": fps,
              "duration_s": round((len(at) - 1) / fps, 6), "loop": loop_info, "source_quality": _source_quality(state),
              "interpolated_frames": int(interpolated.sum())}
    meta = {"schema_version": SCHEMA_VERSION, "core_version": __version__, "session_id": session.id, "clip": clip,
            "origin": "captured_corrected" if corrected or _edited(session) else "captured",
            "reconstruction_mode": quality["mode"], "metric": quality["metric"], "limitation": quality["limitation"],
            "frames": len(at), "fps": fps, "fps_rational": list(fps_pair),
            "interval": "sin bucle incluye el cuadro final; en bucle se omite por ser igual al primero",
            "interpolation": {"rotation": "slerp", "position": "linear"}, "events": hits,
            "canonical_axes": "+X izquierda del actor, +Y arriba, +Z frente; diestro; metros; cuaterniones [x,y,z,w]"}
    files: dict[str, Path] = {}
    with tempfile.TemporaryDirectory(prefix=".tmp_", dir=folder) as tmp_name:
        tmp = Path(tmp_name)
        if fmt != "canonical":
            files |= _to_rig(session, clip, cfg, job, tmp, motion, meta, report, base, local, root, reference, state, at,
                             clock_start, annotations, refit, fps_pair, fps, hits)
        with atomic_open(tmp / "motion.npz", "wb") as fh:
            np.savez_compressed(fh, **motion)
        files["motion.npz"] = tmp / "motion.npz"
        report["warnings"] = warnings + report.get("warnings", [])
        validate(meta, "clip")
        write_json(tmp / "motion.json", meta)
        write_json(tmp / "report.json", report)
        files |= {"motion.json": tmp / "motion.json", "report.json": tmp / "report.json"}
        for old in folder.glob(f"{clip_id}.*"):
            if old.name[len(clip_id) + 1:] in ("fbx", "glb", "blend", "motion.npz", "motion.json", "report.json"):
                old.unlink()
        outputs = []
        for suffix, path in files.items():
            replace(path, folder / f"{clip_id}.{suffix}")
            outputs.append(f"exports/{clip_id}.{suffix}")
    session.publish_stage(f"export:{clip_id}", "succeeded", outputs, parameters=cfg, format=fmt)
    if output_dir and output_dir.resolve() != folder.resolve():
        output_dir.mkdir(parents=True, exist_ok=True)
        for relative in outputs:
            shutil.copy2(session.path(relative), output_dir / Path(relative).name)
    for message in report["warnings"]:
        job.warn("EXPORT_WARNING", message)
    return {"clip_id": clip_id, "files": outputs, "frames": len(at), "fps": fps, "validation": report.get("validation"),
            "contacts_unmet": report.get("contacts_unmet", 0), "output_dir": str(output_dir or folder)}


def _edited(session) -> bool:
    path = session.dir / "reconstruction" / "edits.json"
    return path.exists() and bool(read_json(path)["edits"])


def _instrument_for_rig(session, at, clock_start, root, reference, ratio) -> tuple[np.ndarray, np.ndarray]:
    """Lleva la guitarra al cuerpo del rig: misma orientación, distancia a la pelvis según el torso."""
    data = _load(session.dir / "instrument" / "contacts.npz")
    t = data["times_ns"] / 1e9 - clock_start
    after = np.clip(np.searchsorted(t, at), 1, len(t) - 1)
    before = after - 1
    w = np.clip((at - t[before]) / (t[after] - t[before]), 0, 1)
    known = data["instrument_known"][before] & data["instrument_known"][after]
    poses = np.full((len(at), 4, 4), np.nan)
    q = np.where(np.isfinite(data["instrument_quat_xyzw"]), data["instrument_quat_xyzw"], [0, 0, 0, 1.0])
    place = (1 - w)[:, None] * data["instrument_position_m"][before] + w[:, None] * data["instrument_position_m"][after]
    poses[known] = np.eye(4)
    poses[known, :3, :3] = to_matrix(slerp(q[before], q[after], w))[known]
    poses[known, :3, 3] = ((root - reference) * ratio + ratio * (place - root))[known]
    return poses, known


def _to_rig(session, clip, cfg, job, tmp, motion, meta, report, base, local, root, reference, state, at, clock_start,
            annotations, refit, fps_pair, fps, hits) -> dict[str, Path]:
    executable, version = blender_runner.require(cfg["blender_executable"])
    prepared = read_json(session.dir / "retarget" / "report.json")
    rig, rig_path = read_json(session.dir / "retarget" / "rig.json"), Path(prepared["rig_path"])
    if not rig_path.is_file() or sha256_file(rig_path) != prepared["rig_sha256"]:
        raise _err("INPUT_MISSING", "El archivo del rig cambió o ya no está; repita retarget", file=rig_path.name)
    target = rig_mod.Target(rig, prepared["mapping"])
    ratio = retarget.body_ratio(target, base["rest_offsets_m"])
    moved = (root - reference) * ratio
    local = retarget.adapt(local, target)
    if refit:
        profile = read_json(session.dir / "instrument" / "profile.json")
        poses, known = _instrument_for_rig(session, at, clock_start, root, reference, ratio)
        parameters = session.stages["instrument"]["parameters"]
        # solo eventos que tocan el clip, y solo dedos que el rig tiene
        events = [e for e in annotations["events"]]
        skipped: list[str] = []
        records = solve_contacts(local, moved, target.offsets, state, poses, known, at + clock_start, events, profile,
                                 Instrument(profile), parameters, job.cancel_event.is_set,
                                 available=lambda hand, finger: all(f"{hand}_{finger}_{k}" in target.mapping for k in "123"),
                                 skipped=skipped)
        if job.cancel_event.is_set():
            raise _err("CANCELLED", "Exportación cancelada")
        records = [r for r in records if r["frames"]]
        unmet = [r for r in records if not r["satisfied"]]
        report.update(contacts=records, contacts_unmet=len(unmet))
        report["warnings"] = [f"El rig no tiene los dedos de {len(set(skipped))} contactos: {sorted(set(skipped))}"] if skipped else []
        if unmet:
            report["warnings"].append(f"{len(unmet)} de {len(records)} contactos no se alcanzan con las proporciones del rig")
        motion["instrument_position_m"], motion["instrument_quat_xyzw"] = poses[:, :3, 3], np.where(
            known[:, None], to_quat(np.where(known[:, None, None], poses[:, :3, :3], np.eye(3))), np.nan)
    result = retarget.apply(local, moved, target)
    if not all(np.isfinite(result[k]).all() for k in ("basis_wxyz", "root_location", "heads_world")):
        raise _err("INTERNAL_ERROR", "Animación no finita")
    jump = np.linalg.norm(np.diff(result["heads_world"][:, target.names.index(target.mapping["hips"])], axis=0), axis=1)
    if len(jump) and jump.max() * fps > 6:
        report.setdefault("warnings", []).append(f"La pelvis alcanza {jump.max() * fps:.1f} m/s: posible salto")
    driven = set(result["driven"])
    np.savez(tmp / "blender.npz", bones=np.asarray(target.names), basis_wxyz=result["basis_wxyz"],
             root_location=result["root_location"], root_bone=np.asarray(target.mapping["hips"]))
    outputs = [{"format": cfg["format"], "path": str((tmp / f"clip.{cfg['format']}").resolve())}]
    if cfg["save_blend"]:
        outputs.append({"format": "blend", "path": str((tmp / "clip.blend").resolve())})
    log = session.dir / "logs" / "blender.log"
    job.emit("job.progress", "EXPORT_BLENDER", "Horneando y exportando")
    blender_runner.run("export_animation.py", {
        "rig": str(rig_path.resolve()), "armature": rig["armature"], "motion": str((tmp / "blender.npz").resolve()),
        "clip": clip["clip_id"], "fps": list(fps_pair), "include_mesh": cfg["include_mesh"], "outputs": outputs,
        "markers": [{"name": f"{h['kind']}_{h['string']}", "frame": h["frame"]} for h in hits]}, executable, log,
        job.cancel_event.is_set, cfg["timeout_s"])
    if job.cancel_event.is_set():
        raise _err("CANCELLED", "Exportación cancelada")
    job.emit("job.progress", "EXPORT_VERIFY", "Reimportando para comprobar")
    exported = Path(outputs[0]["path"])
    if not exported.is_file() or not exported.stat().st_size:
        raise _err("EXPORT_FAILED", "Blender no generó el archivo")
    reply = blender_runner.run("verify_export.py", {"file": str(exported), "frames": len(at), "fps": fps,
                                                    "output": str((tmp / "check.npz").resolve())}, executable, log,
                               job.cancel_event.is_set, cfg["timeout_s"])
    report["validation"] = validation.compare({"names": target.names, **result}, reply, _load(tmp / "check.npz"), rig,
                                              len(at), fps, cfg["format"])
    report["static_bones"] = [n for n in target.names if n not in driven]
    report["warnings"] = prepared["warnings"] + report.get("warnings", [])
    meta["rig"] = {"file": rig["file"], "armature": rig["armature"], "mapping": target.mapping, "body_ratio": round(ratio, 4),
                   "blender": version, "axes_canonical_to_blender": target.axes.tolist(), "file_axes": "FBX: Y arriba, -Z frente"
                   if cfg["format"] == "fbx" else "glTF: Y arriba", "rest_pose": "la original del archivo, sin modificar",
                   "units": "metros en Blender", "includes_mesh": cfg["include_mesh"]}
    motion.update(rig_bones=np.asarray(target.names), rig_basis_quat_wxyz=result["basis_wxyz"].astype(np.float32),
                  rig_root_location=result["root_location"], rig_heads_world_m=result["heads_world"].astype(np.float32))
    files = {cfg["format"]: exported}
    if cfg["save_blend"]:
        files["blend"] = Path(outputs[1]["path"])
    return files
