"""Configuración TOML/dict con valores por defecto y validación."""
from __future__ import annotations

import copy
import tomllib
from pathlib import Path

from .errors import MocapError

DEFAULTS: dict = {
    "project": {"schema_version": "1.0", "output_root": "sessions", "temp_dir": ""},
    "capture": {
        "width": 1280, "height": 720, "fps": 30, "fourcc": "MJPG",
        "max_queue_frames_per_camera": 8, "drop_policy": "drop_newest", "stop_policy": "drain",
        "preview_fps": 0, "preview_width": 320, "lock_controls": False,
        "on_camera_failure": "continue", "open_timeout_s": 15.0, "stall_timeout_s": 3.0,
        "max_duration_s": 0.0, "min_free_disk_mb": 500, "mode": "record_then_process",
    },
    "sync": {
        "target_fps": 30.0, "max_pair_skew_ms": 16.7, "allow_partial_pairs": True,
        "timeline": "reference", "reference_camera": "cam0", "min_valid_pair_fraction": 0.5,
    },
    "tracking": {
        "device": "cpu", "max_workers": 1, "detect_pose": True, "detect_hands": True, "actor_count": 1,
        "actor_candidates": 2, "frame_stride": 1, "inference_width": 0, "hand_roi": "fallback",
        "roi_min_size": 256, "min_confidence": 0.5, "visibility_threshold": 0.5, "model_dir": "",
        "save_debug_overlay": False, "overlay_every": 1, "block_frames": 1800, "cameras": {},
    },
    "calibration": {
        "sample_interval_s": 0.3, "start_s": 0.0, "end_s": 0.0, "vertical_time_s": -1.0, "min_views": 10, "max_views": 30,
        "min_common_views": 8, "max_motion_px": 1.5, "max_rms_px": 1.5, "min_coverage": 0.5, "min_tilt_range_deg": 25.0,
        "min_ray_angle_deg": 5.0, "max_scale_error_pct": 2.0,
    },
    "reconstruction": {
        "mode": "auto", "allow_mono_fallback": True, "preserve_provenance": True, "max_short_gap_frames": 4,
        "max_reprojection_px_body": 20.0, "max_reprojection_px_hand": 12.0, "min_ray_angle_deg": 3.0,
        "primary_camera": "", "use_secondary_hands": True, "max_view_alignment_rms_m": 0.12,
        "shoulder_width_m": 0.0, "actor_height_m": 0.0, "root_mode": "fixed", "vertical": "auto", "posture": "seated",
        "filter": True, "cutoff_body_hz": 1.5, "beta_body": 8.0, "cutoff_arm_hz": 2.5, "beta_arm": 12.0,
        "cutoff_hand_hz": 3.0, "beta_hand": 40.0, "spike_body_m": 0.12, "spike_hand_m": 0.04, "max_gap_speed_mps": 5.0,
        "elbow_min_deg": 30.0, "wrist_max_deg": 85.0,
    },
    "instrument": {
        "enabled": True, "profile": "", "contact_mode": "annotated", "blend_s": 0.12, "clearance_m": 0.012,
        "max_correction_m": 0.15, "hand_rotation_max_deg": 40.0, "tolerance_m": 0.006, "max_rigid_residual_m": 0.015,
        "elbow_min_deg": 30.0, "wrist_max_deg": 85.0,
    },
    "retarget": {"rig": "", "rig_profile": "", "root_motion_mode": "in_place", "export_fps": 30.0},
    "export": {"format": "fbx", "blender_executable": "", "include_mesh": False, "save_blend": False, "refit_contacts": True,
               "timeout_s": 600.0},
    "cameras": [],
}
RANGES = {
    ("retarget", "export_fps"): (1, 240), ("export", "timeout_s"): (10, 86400),
    ("calibration", "sample_interval_s"): (0.05, 5), ("calibration", "start_s"): (0, 86400),
    ("calibration", "end_s"): (0, 86400), ("calibration", "vertical_time_s"): (-1, 86400),
    ("calibration", "min_views"): (6, 200), ("calibration", "max_views"): (8, 200),
    ("calibration", "min_common_views"): (6, 200), ("calibration", "max_motion_px"): (0.1, 20),
    ("calibration", "max_rms_px"): (0.1, 5), ("calibration", "min_coverage"): (0, 1),
    ("calibration", "min_tilt_range_deg"): (0, 90), ("calibration", "min_ray_angle_deg"): (1, 90),
    ("calibration", "max_scale_error_pct"): (0.1, 10),
    ("reconstruction", "max_short_gap_frames"): (0, 15), ("reconstruction", "max_reprojection_px_body"): (1, 100),
    ("reconstruction", "max_reprojection_px_hand"): (1, 100), ("reconstruction", "min_ray_angle_deg"): (0.5, 45),
    ("reconstruction", "max_view_alignment_rms_m"): (0.01, 1), ("reconstruction", "shoulder_width_m"): (0, 0.8),
    ("reconstruction", "actor_height_m"): (0, 2.5), ("reconstruction", "cutoff_body_hz"): (0.05, 30),
    ("reconstruction", "beta_body"): (0, 1000), ("reconstruction", "cutoff_arm_hz"): (0.05, 30),
    ("reconstruction", "beta_arm"): (0, 1000), ("reconstruction", "cutoff_hand_hz"): (0.05, 30),
    ("reconstruction", "beta_hand"): (0, 1000), ("reconstruction", "spike_body_m"): (0.01, 2),
    ("reconstruction", "spike_hand_m"): (0.005, 1), ("reconstruction", "max_gap_speed_mps"): (0.1, 50),
    ("reconstruction", "elbow_min_deg"): (5, 90), ("reconstruction", "wrist_max_deg"): (30, 120),
    ("instrument", "blend_s"): (0.01, 1), ("instrument", "clearance_m"): (0.002, 0.05),
    ("instrument", "max_correction_m"): (0, 0.6), ("instrument", "hand_rotation_max_deg"): (0, 180),
    ("instrument", "tolerance_m"): (0.001, 0.05), ("instrument", "max_rigid_residual_m"): (0.001, 0.1),
    ("instrument", "elbow_min_deg"): (5, 90), ("instrument", "wrist_max_deg"): (30, 120),
    ("capture", "width"): (64, 7680), ("capture", "height"): (48, 4320), ("capture", "fps"): (1, 240),
    ("capture", "max_queue_frames_per_camera"): (1, 120), ("capture", "preview_fps"): (0, 30),
    ("capture", "preview_width"): (64, 1280), ("capture", "open_timeout_s"): (0.5, 120),
    ("capture", "stall_timeout_s"): (0.2, 60), ("capture", "max_duration_s"): (0, 86400),
    ("capture", "min_free_disk_mb"): (0, 10_000_000), ("sync", "target_fps"): (1, 240),
    ("sync", "max_pair_skew_ms"): (0, 1000), ("tracking", "max_workers"): (1, 4),
    ("tracking", "actor_count"): (1, 1), ("tracking", "actor_candidates"): (1, 4),
    ("tracking", "frame_stride"): (1, 30), ("tracking", "inference_width"): (0, 4096),
    ("tracking", "roi_min_size"): (64, 1024), ("tracking", "min_confidence"): (0.05, 0.95),
    ("tracking", "visibility_threshold"): (0, 1), ("tracking", "overlay_every"): (1, 300), ("tracking", "block_frames"): (30, 1_000_000), ("sync", "min_valid_pair_fraction"): (0, 1),
}
CHOICES = {
    ("retarget", "root_motion_mode"): {"in_place", "root_motion"}, ("export", "format"): {"fbx", "glb", "canonical"},
    ("reconstruction", "mode"): {"auto", "mono_estimated", "multi_uncalibrated", "multi_calibrated"},
    ("reconstruction", "root_mode"): {"fixed", "estimated"},
    ("reconstruction", "vertical"): {"auto", "camera", "actor"},
    ("reconstruction", "posture"): {"seated", "standing"},
    ("reconstruction", "preserve_provenance"): {True}, ("instrument", "contact_mode"): {"annotated"},
    ("capture", "drop_policy"): {"drop_newest", "drop_oldest"},
    ("capture", "stop_policy"): {"drain", "discard"},
    ("capture", "on_camera_failure"): {"continue", "abort"},
    ("sync", "timeline"): {"reference", "grid"},
    ("tracking", "device"): {"cpu"}, ("tracking", "hand_roi"): {"off", "fallback", "always"},
}


def _bad(message: str) -> MocapError:
    return MocapError("CONFIG_INVALID", message, stage="config")


def load_config(source: str | Path | dict | None = None) -> dict:
    if source is None:
        data: dict = {}
    elif isinstance(source, dict):
        data = source
    else:
        try:
            with open(source, "rb") as fh:
                data = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise _bad(f"No se pudo leer la configuración: {exc}") from exc
    cfg = copy.deepcopy(DEFAULTS)
    for section, values in data.items():
        if section == "cameras":
            cfg["cameras"] = _cameras(values)
        elif section in cfg:
            if not isinstance(values, dict):
                raise _bad(f"[{section}] debe ser una tabla")
            unknown = set(values) - set(cfg[section])
            if unknown:
                raise _bad(f"Claves desconocidas en [{section}]: {', '.join(sorted(unknown))}")
            cfg[section].update(values)
        else:
            raise _bad(f"Sección desconocida: {section}")
    for (section, key), (low, high) in RANGES.items():
        value = cfg[section][key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise _bad(f"{section}.{key} fuera de rango [{low}, {high}]")
    for (section, key), allowed in CHOICES.items():
        if cfg[section][key] not in allowed:
            raise _bad(f"{section}.{key} debe ser uno de {sorted(allowed)}")
    for camera_id, item in cfg["tracking"]["cameras"].items():
        hint = item.get("actor_hint") if isinstance(item, dict) else None
        stride = item.get("frame_stride", 1) if isinstance(item, dict) else 1
        if not isinstance(item, dict) or set(item) - {"mirrored", "actor_hint", "frame_stride"} \
                or type(stride) is not int or not 1 <= stride <= 30 \
                or not isinstance(item.get("mirrored", False), bool) \
                or (hint is not None and (len(hint) != 2 or not all(0 <= v <= 1 for v in hint))):
            raise _bad(f"tracking.cameras.{camera_id}: admite mirrored (bool), frame_stride (1..30) y actor_hint [x, y] en 0..1")
    if len(cfg["capture"]["fourcc"]) != 4:
        raise _bad("capture.fourcc debe tener 4 caracteres")
    return cfg


def _cameras(values: list) -> list[dict]:
    cameras = []
    for index, item in enumerate(values):
        if isinstance(item, str):
            item = {"device_id": item}
        if not isinstance(item, dict) or not item.get("device_id") or set(item) - {"camera_id", "device_id"}:
            raise _bad("Cada [[cameras]] requiere device_id (y opcionalmente camera_id)")
        camera_id = item.get("camera_id", f"cam{index}")
        if not (camera_id.isascii() and camera_id.replace("_", "").isalnum() and len(camera_id) <= 32):
            raise _bad(f"camera_id inválido: {camera_id}")
        cameras.append({"camera_id": camera_id, "device_id": item["device_id"]})
    if len({c["camera_id"] for c in cameras}) != len(cameras) or \
            len({c["device_id"] for c in cameras}) != len(cameras):
        raise _bad("camera_id y device_id no pueden repetirse")
    return cameras
