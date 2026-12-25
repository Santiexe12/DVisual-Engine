"""Decide si una calibración es utilizable y por qué no."""
from __future__ import annotations

import itertools

import numpy as np

from ..reconstruction.stereo import CameraModel, triangulate


def holdout(pairs: list[tuple], object_points: np.ndarray, cam_a: CameraModel, cam_b: CameraModel) -> dict:
    """Pares no usados en el ajuste: escala entre esquinas y reproyección."""
    scale, reprojection, angles = [], [], []
    for ids, pa, pb in pairs:
        obs = np.stack([pa, pb], axis=1)
        result = triangulate(obs, np.ones(obs.shape[:2], bool), [cam_a, cam_b])
        xyz, true = result["xyz"], object_points[ids]
        for i, j in itertools.combinations(range(len(ids)), 2):
            length = np.linalg.norm(true[i] - true[j])
            scale.append(np.linalg.norm(xyz[i] - xyz[j]) / length - 1)
        reprojection.append(result["error_px"])
        angles.append(result["angle_deg"])
    error = np.concatenate(reprojection)
    return {"pairs": len(pairs), "distance_error_pct": {"median_abs": float(np.median(np.abs(scale)) * 100),
                                                        "p95_abs": float(np.percentile(np.abs(scale), 95) * 100)},
            "reprojection_px": {"median": float(np.nanmedian(error)), "p95": float(np.nanpercentile(error, 95))},
            "ray_angle_deg": float(np.nanmedian(np.concatenate(angles)))}


def judge_camera(cid: str, item: dict, size: tuple[int, int], cfg: dict) -> list[str]:
    k = item["K"]
    reasons = []
    limit = cfg["max_rms_px"] * size[0] / 1280 if size[0] > 1280 else cfg["max_rms_px"]
    if item["rms_px"] > limit:
        reasons.append(f"{cid}: RMS {item['rms_px']:.2f} px > {limit:.2f}")
    if item["coverage"] < cfg["min_coverage"]:
        reasons.append(f"{cid}: el patrón solo cubre {item['coverage']:.0%} de la imagen")
    if item["tilt_range_deg"] < cfg["min_tilt_range_deg"]:
        reasons.append(f"{cid}: poca variedad de inclinación ({item['tilt_range_deg']:.0f}°)")
    if not (0.3 * size[0] < k[0, 0] < 5 * size[0] and 0.8 < k[0, 0] / k[1, 1] < 1.25):
        reasons.append(f"{cid}: focal no plausible ({k[0, 0]:.0f}, {k[1, 1]:.0f})")
    if max(item["focal_std_px"]) > 0.05 * k[0, 0]:
        reasons.append(f"{cid}: focal mal condicionada (±{max(item['focal_std_px']):.0f} px)")
    return reasons


def judge_pair(name: str, edge: dict, check: dict | None, cfg: dict) -> list[str]:
    reasons = []
    baseline = float(np.linalg.norm(edge["t"]))
    if edge["rms_px"] > 1.5 * cfg["max_rms_px"]:
        reasons.append(f"{name}: RMS estéreo {edge['rms_px']:.2f} px (¿cámara movida o desfase temporal?)")
    if not 0.05 <= baseline <= 10:
        reasons.append(f"{name}: distancia entre cámaras no plausible ({baseline:.3f} m)")
    if check is None:
        reasons.append(f"{name}: sin pares reservados para comprobar")
    else:
        if check["ray_angle_deg"] < cfg["min_ray_angle_deg"]:
            reasons.append(f"{name}: ángulo entre cámaras insuficiente ({check['ray_angle_deg']:.1f}°)")
        if check["distance_error_pct"]["median_abs"] > cfg["max_scale_error_pct"]:
            reasons.append(f"{name}: error de distancia {check['distance_error_pct']['median_abs']:.1f} %")
    return reasons
