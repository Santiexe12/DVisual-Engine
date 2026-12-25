"""Etapa de reconstrucción: observaciones -> puntos 3D con procedencia -> filtrado -> esqueleto."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import SCHEMA_VERSION
from ..errors import MocapError
from ..paths import atomic_open, read_json, sha256_file, sha256_json, write_json
from ..tracking import landmark_store as store
from . import filters, monocular
from .missing_data import fill_short
from .orientation import basis, similarity, to_matrix, to_quat, unit
from .skeleton import INDEX, Solver, forward_kinematics, pack
from .stereo import triangulate

ALGORITHM = "reconstruction-1"
# bits de provenance_flags (0 = ausente)
TRIANGULATED, MONO_PRIOR, GAP_INTERPOLATED, CONTACT_ESTIMATE, LOW_VISIBILITY, SECONDARY_VIEW, MANUAL = \
    1, 2, 4, 8, 16, 32, 64
FLAG_NAMES = {"triangulated": 1, "mono_prior": 2, "short_gap_interpolation": 4, "contact_estimate": 8,
              "low_visibility": 16, "secondary_view": 32, "manual": 64}
GROUPS = {"head": list(range(0, 11)), "torso": [11, 12, 23, 24], "arms": [13, 14, 15, 16], "legs": list(range(25, 33)),
          "left_hand": list(range(33, 54)), "right_hand": list(range(54, 75))}
BODY_NAMES = ("nose left_eye_inner left_eye left_eye_outer right_eye_inner right_eye right_eye_outer left_ear right_ear "
              "mouth_left mouth_right left_shoulder right_shoulder left_elbow right_elbow left_wrist right_wrist "
              "left_pinky right_pinky left_index right_index left_thumb right_thumb left_hip right_hip left_knee "
              "right_knee left_ankle right_ankle left_heel right_heel left_foot_index right_foot_index").split()
POINT_NAMES = BODY_NAMES + [f"{s}_hand_{i}" for s in ("left", "right") for i in range(21)]


def _err(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="reconstruction", recoverable=True, context=context)


# --- entrada ------------------------------------------------------------------
def observations_at(data: dict, size, aligned_ns: np.ndarray, ticks: np.ndarray, max_nearest_ns: float):
    """Observación 2D (px) de una cámara en cada tiempo común.

    Entre dos cuadros consecutivos válidos se interpola la posición 2D: reduce el error por desfase
    en movimientos rápidos. Si no, se usa el cuadro más cercano dentro de la tolerancia.
    """
    done = np.flatnonzero(data["frame_status"] != store.FRAME_SKIPPED)
    xy = np.concatenate([data["body_xy"], data["hands_xy"].reshape(-1, 42, 2)], axis=1)[done].astype(float)
    valid = np.concatenate([data["body_valid"], data["hands_valid"].reshape(-1, 42)], axis=1)[done]
    px, t = xy * size - 0.5, aligned_ns[done].astype(float)
    if len(t) < 2:
        raise _err("SESSION_STATE", "Muy pocos cuadros procesados")
    after = np.clip(np.searchsorted(t, ticks), 1, len(t) - 1)
    before = after - 1
    span = t[after] - t[before]
    w = (ticks - t[before]) / span
    limit = 1.6 * np.median(np.diff(t))
    nearest = np.where(w > 0.5, after, before)
    out, ok = px[nearest].copy(), valid[nearest] & (np.abs(t[nearest] - ticks) <= max_nearest_ns)[:, None]
    both = valid[before] & valid[after] & ((w >= 0) & (w <= 1) & (span <= limit))[:, None]
    mixed = (1 - w)[:, None, None] * px[before] + w[:, None, None] * px[after]
    out = np.where(both[..., None], mixed, out)
    ok |= both
    return np.where(ok[..., None], out, np.nan), ok, done[nearest]


# --- modo calibrado -----------------------------------------------------------
def solve_calibrated(tracks: dict, sizes: dict, aligned: dict, pairs: dict, cams: dict, cfg: dict, max_skew_ns: float):
    ids = pairs["camera_ids"].tolist()
    reference = int(np.argmax((pairs["frame_index"] >= 0).sum(axis=0)))
    column = pairs["frame_index"][:, reference]
    skipped = tracks[ids[reference]]["frame_status"][np.maximum(column, 0)] == store.FRAME_SKIPPED
    keep = ~((column >= 0) & skipped)
    ticks = pairs["times_ns"][keep].astype(float)
    present = pairs["frame_index"][keep] >= 0
    frames, count = len(ticks), len(ids)
    px, ok = np.full((frames, 75, count, 2), np.nan), np.zeros((frames, 75, count), bool)
    nearest = {}
    for c, cid in enumerate(ids):
        px[:, :, c], valid, nearest[cid] = observations_at(tracks[cid], sizes[cid], aligned[cid], ticks, max_skew_ns)
        ok[:, :, c] = valid & present[:, c, None]
    width = max(s[0] for s in sizes.values())
    limits = np.full(75, cfg["max_reprojection_px_hand"] * width / 1280)
    limits[:33] = cfg["max_reprojection_px_body"] * width / 1280
    models = [cams[c] for c in ids]
    result = triangulate(px.reshape(-1, count, 2), ok.reshape(-1, count), models, np.tile(limits, frames),
                         cfg["min_ray_angle_deg"], (0.15, 10.0))
    good = result["ok"].reshape(frames, 75)
    tried = ok.sum(axis=2) >= 2
    mismatch = np.zeros((frames, 3), bool)
    for g, group in enumerate((slice(0, 33), slice(33, 54), slice(54, 75))):
        # si falla la mayoría, no son el mismo actor o la misma mano en ambas vistas
        n = tried[:, group].sum(axis=1)
        mismatch[:, g] = (n >= 4) & (good[:, group].sum(axis=1) < 0.5 * n)
        good[mismatch[:, g], group] = False
    # Con cámaras a la misma altura, manos intercambiadas pueden reproyectar bien pero a otra profundidad:
    # la mano debe estar junto a su muñeca corporal y tener el tamaño de una mano.
    points = result["xyz"].reshape(frames, 75, 3)
    for side, group in enumerate(monocular.HANDS):
        hand = np.where(good[:, group, None], points[:, group], np.nan)
        wrist = np.where(good[:, 15 + side, None], points[:, 15 + side], np.nan)
        away = np.sort(np.linalg.norm(hand - wrist[:, None], axis=2), axis=1)  # NaN al final
        seen = np.isfinite(away).sum(axis=1)
        middle = away[np.arange(frames), np.maximum(seen // 2, 0)]
        ref = np.array([np.ptp(h[np.isfinite(h[:, 0])], axis=0).max() if n else 0 for h, n in
                        zip(hand, np.isfinite(hand[..., 0]).sum(axis=1))])
        wrong = ((seen > 0) & (middle > 0.16)) | (ref > 0.32)
        mismatch[:, side + 1] |= wrong
        good[wrong, group] = False
    xyz = np.where(good[..., None], result["xyz"].reshape(frames, 75, 3), np.nan)
    flags = np.where(good, TRIANGULATED, 0).astype(np.uint8)
    used = result["used"].reshape(frames, 75, count) & good[..., None]
    error = np.where(tried[..., None], result["error_px"].reshape(frames, 75, count), np.nan)
    reason = result["reason"].reshape(frames, 75)
    stats = {"attempted": int(tried.sum()), "accepted": int(good.sum()),
             "rejected_reprojection": int((reason == 1).sum()), "rejected_angle": int((reason == 2).sum()),
             "rejected_depth": int((reason == 3).sum()),
             "cross_view_mismatch_frames": dict(zip(("body", "left_hand", "right_hand"), mismatch.sum(axis=0).tolist()))}
    if cfg["allow_mono_fallback"]:
        _fill_from_model(xyz, flags, tracks, nearest, ids, cams, present)
    return ticks.astype(np.int64), xyz, flags, used, error, ids, stats


def _fill_from_model(xyz, flags, tracks, nearest, ids, cams, present) -> None:
    """Completa puntos con el prior de UNA cámara, alineado a lo triangulado. Marcado MONO_PRIOR."""
    frames = len(xyz)
    body = {c: (tracks[c]["body_world_model"][nearest[c]].astype(float), monocular.usable_body(tracks[c])[nearest[c]])
            for c in ids}
    hands = {c: (tracks[c]["hands_world_model"][nearest[c]].astype(float), tracks[c]["hands_valid"][nearest[c]])
             for c in ids}

    def typical_scale(models, group):
        values = []
        for c, cid in enumerate(ids):
            model, valid = models[cid]
            for f in np.linspace(0, frames - 1, min(frames, 120)).astype(int):
                ok = np.isfinite(xyz[f, group, 0]) & valid[f]
                if ok.sum() >= 5 and present[f, c]:
                    values.append(similarity(model[f, ok], xyz[f, group][ok])[0])
        return float(np.clip(np.median(values), 0.5, 2.0)) if values else 1.0

    scale = typical_scale(body, slice(0, 33))
    last_center = None
    seen_low = {c: ~tracks[c]["body_valid"][nearest[c]] for c in ids}
    previous = 0
    for f in range(frames):
        tri = np.isfinite(xyz[f, :33, 0])
        order = sorted(range(len(ids)), key=lambda c: (-int(body[ids[c]][1][f].sum()) if present[f, c] else 1, c != previous))
        c = order[0]
        model, valid = (a[f] for a in body[ids[c]])
        if present[f, c] and valid.sum() >= 4:
            previous = c
            shared = tri & valid
            if shared.sum() >= 4 and np.linalg.svd(xyz[f, :33][shared] - xyz[f, :33][shared].mean(0), compute_uv=False)[1] > 0.05:
                _, r, t = similarity(model[shared], xyz[f, :33][shared], scale)
            else:
                r = cams[ids[c]].R.T  # ejes del modelo ~ ejes de la cámara
                anchor = np.flatnonzero(shared)
                if len(anchor):
                    t = (xyz[f, anchor] - scale * model[anchor] @ r.T).mean(axis=0)
                else:
                    t = last_center
            if t is not None:
                missing = valid & ~tri
                xyz[f, :33][missing] = scale * model[missing] @ r.T + t
                flags[f, :33][missing] = MONO_PRIOR
                flags[f, :33][missing & seen_low[ids[c]][f]] |= LOW_VISIBILITY
                last_center = t
    for side, group in enumerate(monocular.HANDS):
        models = {c: (hands[c][0][:, side], hands[c][1][:, side]) for c in ids}
        scale = typical_scale(models, group)
        previous = 0
        for f in range(frames):
            tri = np.isfinite(xyz[f, group, 0])
            views = [c for c in range(len(ids)) if present[f, c] and models[ids[c]][1][f].sum() >= 10]
            if tri.all() or not views:
                continue
            c = previous if previous in views else views[0]
            previous = c
            model, valid = models[ids[c]][0][f], models[ids[c]][1][f]
            shared = tri & valid
            if shared.sum() >= 5:
                _, r, t = similarity(model[shared], xyz[f, group][shared], scale)
            else:
                wrist = xyz[f, group][0] if tri[0] else xyz[f, monocular.WRISTS[side]]
                if not np.isfinite(wrist).all():
                    continue
                r = cams[ids[c]].R.T
                t = wrist - scale * r @ model[0]
            missing = valid & ~tri
            xyz[f, group][missing] = scale * model[missing] @ r.T + t
            flags[f, group][missing] = MONO_PRIOR


# --- modos estimados ----------------------------------------------------------
def solve_estimated(tracks: dict, sizes: dict, aligned: dict, pairs: dict | None, cfg: dict):
    ids = list(tracks)
    scores = {c: round(monocular.coverage(tracks[c]), 4) for c in ids}
    primary = cfg["primary_camera"] or max(ids, key=lambda c: scores[c])
    if primary not in tracks:
        raise _err("CONFIG_INVALID", f"primary_camera desconocida: {primary}")
    data = tracks[primary]
    rows = np.flatnonzero(data["frame_status"] != store.FRAME_SKIPPED)
    factor, source = monocular.scale_factor(data, cfg)
    xyz, low = monocular.points(data, sizes[primary], factor, cfg["root_mode"])
    flags = np.where(np.isfinite(xyz[..., 0]), MONO_PRIOR, 0).astype(np.uint8) | np.where(low, LOW_VISIBILITY, 0).astype(np.uint8)
    used = np.zeros((*flags.shape, len(ids)), bool)
    used[..., ids.index(primary)] = flags > 0
    info = {"primary_camera": primary, "coverage": scores, "scale_factor": round(factor, 4), "scale_source": source}
    if pairs is not None and len(ids) > 1 and cfg["use_secondary_hands"]:
        info["secondary"] = {}
        order = pairs["camera_ids"].tolist()
        for cid in ids:
            if cid == primary or cid not in order or primary not in order:
                continue
            a, b = pairs["frame_index"][:, order.index(primary)], pairs["frame_index"][:, order.index(cid)]
            both = (a >= 0) & (b >= 0)
            a, b = a[both], b[both]
            other, _ = monocular.points(tracks[cid], sizes[cid], factor, "fixed")
            r, rms, support = monocular.relative_rotation(xyz[a, :33], other[b, :33])
            accepted = support >= 5 and rms <= cfg["max_view_alignment_rms_m"]
            borrowed = 0
            if accepted:
                for side, group in enumerate(monocular.HANDS):
                    hand = other[b][:, group]
                    wrist = xyz[a, monocular.WRISTS[side]]
                    take = (flags[a][:, group] == 0).all(axis=1) & np.isfinite(hand[:, 0, 0]) & np.isfinite(wrist[:, 0])
                    moved = (hand[take] - hand[take][:, :1]) @ r.T + wrist[take][:, None]
                    xyz[a[take], group] = moved
                    flags[a[take], group] = np.where(np.isfinite(moved[..., 0]), MONO_PRIOR | SECONDARY_VIEW, 0)
                    used[a[take], group, ids.index(cid)] = True
                    borrowed += int(take.sum())
            info["secondary"][cid] = {"accepted": accepted, "alignment_rms_m": None if np.isnan(rms) else round(rms, 4),
                                      "support_frames": support, "rotation_to_primary": r.tolist(),
                                      "borrowed_hand_frames": borrowed,
                                      "method": "Procrustes de priors monoculares (heurístico, no métrico)"}
    error = np.full((len(rows), 75, len(ids)), np.nan)
    return aligned[primary][rows].astype(np.int64), xyz[rows], flags[rows], used[rows], error, ids, info


# --- marco del mundo ----------------------------------------------------------
def world_transform(xyz: np.ndarray, vertical: np.ndarray | None, source: str) -> tuple[np.ndarray, dict]:
    """4x4 rígida: espacio de reconstrucción -> canónico (+Y arriba, +Z frente, origen en la pelvis)."""
    def middle(ix):
        p = xyz[:, ix].mean(axis=1)
        p = p[np.isfinite(p).all(axis=1)]
        return np.median(p, axis=0) if len(p) else None

    hips, shoulders = middle([23, 24]), middle([11, 12])
    if shoulders is None:
        raise _err("NO_ACTOR", "No hay hombros reconstruidos en toda la toma")
    if vertical is None:
        if hips is None:
            raise _err("NO_ACTOR", "Sin vertical de calibración ni caderas para estimarla")
        vertical, source = shoulders - hips, "actor_torso"
    across = xyz[:, 11] - xyz[:, 12]
    across = np.nanmedian(unit(across), axis=0)
    up = unit(np.asarray(vertical, float))
    left = across - (across @ up) * up
    if not np.linalg.norm(left) > 0.1:
        raise _err("NO_ACTOR", "Orientación del actor indeterminada")
    r = basis(left, up).T  # filas: izquierda, arriba, frente
    origin = hips if hips is not None else shoulders - 0.48 * up
    matrix = np.eye(4)
    matrix[:3, :3], matrix[:3, 3] = r, -r @ origin
    return matrix, {"vertical_source": source, "origin": "hips_median" if hips is not None else "below_shoulders",
                    "facing": "shoulders_median", "determinant": round(float(np.linalg.det(r)), 6)}


# --- correcciones manuales ----------------------------------------------------
def load_edits(path: Path) -> dict:
    return read_json(path) if path.exists() else {"schema_version": SCHEMA_VERSION, "cuts_s": [], "edits": []}


def check_edits(edits: dict) -> None:
    for item in edits.get("edits", []):
        op, joint = item.get("op"), item.get("joint")
        known = INDEX if op == "set_rotation" else POINT_NAMES
        size = {"set_point": ("xyz", 3), "set_rotation": ("quaternion_xyzw", 4), "drop_point": (None, 0)}.get(op)
        if size is None or joint not in known or not float(item.get("start_s", -1)) < float(item.get("end_s", -1)):
            raise _err("CONFIG_INVALID", f"Corrección no válida: {item}")
        value = item.get(size[0], []) if size[0] else []
        if len(value) != size[1] or not np.isfinite(value).all() or (size[1] == 4 and np.linalg.norm(value) < 1e-6):
            raise _err("CONFIG_INVALID", f"Valor no válido en {op} {joint}")


def _window(t: np.ndarray, item: dict) -> np.ndarray:
    return (t >= item["start_s"]) & (t < item["end_s"])


# --- etapa --------------------------------------------------------------------
def run_reconstruction(session, cfg: dict, cams_loader, calibration: dict | None, job) -> dict:
    if not session.outputs_valid("tracking"):
        raise _err("STAGE_NOT_READY", "Ejecute primero el seguimiento")
    meta = read_json(session.dir / "tracking" / "metadata.json")
    ids = list(meta["cameras"])
    sync_ok = session.outputs_valid("sync")
    alignment = read_json(session.dir / "sync" / "alignment.json") if sync_ok else None
    edits_path = session.dir / "reconstruction" / "edits.json"
    edits = load_edits(edits_path)
    check_edits(edits)

    mode, warnings, cams = cfg["mode"], [], None
    if mode in ("auto", "multi_calibrated"):
        problem = None
        if len(ids) < 2:
            problem = ("CALIBRATION_INVALID", "Hace falta más de una cámara")
        elif calibration is None:
            problem = ("CALIBRATION_INVALID", "No se indicó una calibración")
        elif not alignment or not alignment["triangulation_eligible"]:
            problem = ("INSUFFICIENT_SYNC", "Sin pares sincronizados verificables")
        else:
            try:
                cams = cams_loader()
            except MocapError as exc:
                problem = (exc.code, exc.message)
        if problem and mode == "multi_calibrated":
            raise _err(*problem)
        if problem:
            mode = "multi_uncalibrated" if len(ids) > 1 else "mono_estimated"
            if len(ids) > 1:
                warnings.append(("CALIBRATION_FALLBACK", f"{problem[1]}: se usa {mode}"))
        else:
            mode = "multi_calibrated"
    if mode == "multi_uncalibrated" and len(ids) < 2:
        raise _err("CONFIG_INVALID", "multi_uncalibrated requiere dos cámaras")
    fingerprint = sha256_json({
        "algorithm": ALGORITHM, "mode": mode, "cfg": cfg, "edits": edits, "calibration": calibration if cams else None,
        "sync": [sha256_file(session.dir / "sync" / n) for n in ("alignment.json", "pairs.npz")] if sync_ok else None,
        "tracks": {c: sha256_file(session.dir / "tracking" / f"{c}.landmarks.npz") for c in ids}})
    if session.stages.get("reconstruction", {}).get("fingerprint") == fingerprint and session.outputs_valid("reconstruction"):
        job.emit("job.progress", "CACHE_HIT", "Reconstrucción vigente reutilizada")
        return read_json(session.dir / "reconstruction" / "quality.json")
    session.invalidate("reconstruction")

    tracks = {c: store.load(session.dir / "tracking" / f"{c}.landmarks.npz") for c in ids}
    sizes = {c: (meta["cameras"][c]["width"], meta["cameras"][c]["height"]) for c in ids}
    aligned, pairs = {}, None
    for c in ids:
        a = alignment["cameras"].get(c) if alignment else None
        t = tracks[c]["times_ns"].astype(float)
        aligned[c] = t * a["scale"] + a["offset_ns"] if a else t
    if sync_ok and len(ids) > 1:
        with np.load(session.dir / "sync" / "pairs.npz", allow_pickle=False) as archive:
            pairs = {k: archive[k] for k in archive.files}
    if mode == "multi_calibrated":
        times, xyz, flags, used, error, order, details = solve_calibrated(
            tracks, sizes, aligned, pairs, cams, cfg, alignment["max_pair_skew_ms"] * 1e6)
        if details["accepted"] < 0.1 * max(1, details["attempted"]):
            raise _err("CALIBRATION_MISMATCH", "Casi ningún punto coincide entre cámaras: probablemente se movió una "
                       "cámara o los vídeos no están sincronizados", **details)
        if details["rejected_reprojection"] > 0.35 * details["attempted"]:
            warnings.append(("CALIBRATION_SUSPECT", "Muchos puntos no coinciden entre vistas; ¿se movió una cámara?"))
        vertical = calibration["vertical_ref"]
        vertical_source = "calibration_pattern"
        if cfg["vertical"] == "camera":
            vertical, vertical_source = cams[calibration["reference_camera"]].R.T @ [0, -1, 0], "reference_camera"
        elif cfg["vertical"] == "actor":
            vertical = None
        units = "m"
    else:
        times, xyz, flags, used, error, order, details = solve_estimated(
            tracks, sizes, aligned, pairs if mode == "multi_uncalibrated" else None, cfg)
        vertical, vertical_source = (None, "") if cfg["vertical"] == "actor" else (np.array([0, 1.0, 0]), "camera_axis")
        units = "m_estimated"
    if job.cancel_event.is_set():
        raise _err("CANCELLED", "Reconstrucción cancelada")
    matrix, frame_info = world_transform(xyz, None if vertical is None else np.asarray(vertical), vertical_source)
    raw = xyz @ matrix[:3, :3].T + matrix[:3, 3]

    # --- estabilización -------------------------------------------------------
    t = times / 1e9
    points, flags = raw.copy(), flags.copy()
    for item in edits["edits"]:
        if item["op"] in ("set_point", "drop_point"):
            rows, j = _window(t, item), POINT_NAMES.index(item["joint"])
            points[rows, j] = item["xyz"] if item["op"] == "set_point" else np.nan
            flags[rows, j] = MANUAL if item["op"] == "set_point" else 0
    parts = filters.segments(times, edits["cuts_s"])
    worst = np.nanmax(np.where(np.isfinite(error), error, -1), axis=2)
    typical = np.median(worst[worst > 0]) if (worst > 0).any() else 0
    suspicious = ((flags & TRIANGULATED) == 0) | (worst > 2 * typical)
    outliers = np.zeros(flags.shape, bool)
    outliers[:, :33] = filters.spikes(points[:, :33], parts, cfg["spike_body_m"], suspicious[:, :33])
    for side, group in enumerate(monocular.HANDS):  # dedos: relativo a la muñeca
        root = np.nan_to_num(points[:, group][:, :1])
        outliers[:, group] = filters.spikes(points[:, group] - root, parts, cfg["spike_hand_m"], suspicious[:, group])
    outliers &= (flags & MANUAL) == 0
    points[outliers], flags[outliers] = np.nan, 0
    points, filled = fill_short(points, times, parts, cfg["max_short_gap_frames"], cfg["max_gap_speed_mps"])
    flags[filled] = GAP_INTERPOLATED
    filtered = points.copy()
    if cfg["filter"]:
        groups = (("head", "torso", "legs", cfg["cutoff_body_hz"], cfg["beta_body"]),
                  ("arms", cfg["cutoff_arm_hz"], cfg["beta_arm"]))
        for *names, cutoff, beta in groups:
            ix = sum((GROUPS[n] for n in names), [])
            filtered[:, ix] = filters.smooth(points[:, ix], times, parts, cutoff, beta)
        for side, group in enumerate(monocular.HANDS):
            wrist = points[:, group][:, :1]
            smooth_wrist = filters.smooth(wrist, times, parts, cfg["cutoff_arm_hz"], cfg["beta_arm"])
            filtered[:, group] = smooth_wrist + filters.smooth(points[:, group] - wrist, times, parts,
                                                               cfg["cutoff_hand_hz"], cfg["beta_hand"])
        manual = (flags & MANUAL) > 0
        filtered[manual] = points[manual]
    solver = Solver(filtered, flags, cfg["posture"], {"elbow_min_deg": cfg["elbow_min_deg"],
                                                      "wrist_max_deg": cfg["wrist_max_deg"]})
    skeleton = solver.solve()
    rotation_edits = [e for e in edits["edits"] if e["op"] == "set_rotation"]
    if rotation_edits:
        local = to_matrix(skeleton["local_quat_xyzw"])
        for item in rotation_edits:
            q = np.asarray(item["quaternion_xyzw"], float)
            local[_window(t, item), INDEX[item["joint"]]] = to_matrix(q / np.linalg.norm(q))
        skeleton = pack(local, skeleton["root_position_m"], skeleton["rest_offsets_m"], skeleton["joint_state"])

    # --- publicación ----------------------------------------------------------
    for name in ("local_quat_xyzw", "positions_m", "root_position_m"):
        if not np.isfinite(skeleton[name]).all():
            raise _err("INTERNAL_ERROR", f"Esqueleto no finito: {name}")
    folder = session.dir / "reconstruction"
    folder.mkdir(exist_ok=True)
    with atomic_open(folder / "world.npz", "wb") as fh:
        np.savez_compressed(fh, times_ns=times, point_names=np.asarray(POINT_NAMES), camera_ids=np.asarray(order),
                            points_raw_m=raw.astype(np.float32), points_filtered_m=filtered.astype(np.float32),
                            provenance_flags=flags, cameras_used=used, reprojection_error_px=error.astype(np.float32),
                            outlier=outliers)
    with atomic_open(folder / "skeleton.npz", "wb") as fh:
        np.savez_compressed(fh, times_ns=times, **skeleton)
    quality = _quality(mode, units, times, raw, flags, error, outliers, skeleton, solver.limited, details, frame_info,
                       matrix, parts, order, calibration if cams else None, cfg, alignment)
    write_json(folder / "quality.json", quality)
    outputs = [f"reconstruction/{n}" for n in ("world.npz", "skeleton.npz", "quality.json")]
    session.publish_stage("reconstruction", "succeeded", outputs, fingerprint=fingerprint, parameters=cfg, mode=mode)
    for code, message in warnings:
        job.warn(code, message)
    return quality


def _quality(mode, units, times, raw, flags, error, outliers, skeleton, limited, details, frame_info, matrix, parts,
             order, calibration, cfg, alignment) -> dict:
    def share(mask):
        return round(float(mask.mean()), 4)

    points = {}
    for name, ix in GROUPS.items():
        f = flags[:, ix]
        e = error[:, ix][(f & TRIANGULATED) > 0]
        e = e[np.isfinite(e)]
        points[name] = {"triangulated": share((f & TRIANGULATED) > 0), "mono_prior": share((f & MONO_PRIOR) > 0),
                        "interpolated": share((f & GAP_INTERPOLATED) > 0), "missing": share(f == 0),
                        "reprojection_px": {"median": round(float(np.median(e)), 2),
                                            "p95": round(float(np.percentile(e, 95)), 2)} if len(e) else None}
    bones = {}
    for name, (a, b) in {"left_upper_arm": (11, 13), "right_upper_arm": (12, 14), "left_forearm": (13, 15),
                         "right_forearm": (14, 16)}.items():
        d = np.linalg.norm(raw[:, a] - raw[:, b], axis=1)
        d = d[np.isfinite(d)]
        if len(d):
            bones[name] = {"median_m": round(float(np.median(d)), 4), "raw_std_m": round(float(d.std()), 4)}
    limits = {"mono_estimated": "Profundidad ambigua: estimación del modelo, no medida.",
              "multi_uncalibrated": "Una vista principal; la secundaria solo aporta priors alineados. No es triangulación.",
              "multi_calibrated": "Los puntos 'triangulated' son medidas; el resto son estimaciones. Con dos vistas no se "
                                  "puede saber cuál falla."}[mode]
    held = (skeleton["joint_state"] & (8 | 16)) > 0
    return {"schema_version": SCHEMA_VERSION, "mode": mode, "units": units, "metric": mode == "multi_calibrated",
            "frames": len(times), "duration_s": round(float(times[-1] - times[0]) / 1e9, 3) if len(times) else 0,
            "segments": len(parts), "cameras": order,
            "calibration_id": calibration["calibration_id"] if calibration else None,
            "sync_evidence": alignment["evidence"] if alignment else None, "points": points, "bones": bones,
            "outliers_removed": int(outliers.sum()), "limited_joints": limited,
            "held_joint_fraction": {n: share(held[:, INDEX[n]]) for n in
                                    ("left_forearm", "right_forearm", "left_hand", "right_hand", "left_upleg")},
            "details": details, "frame": {**frame_info, "axes": "+X izquierda del actor, +Y arriba, +Z frente; diestro",
                                          "reconstruction_to_canonical": matrix.tolist(),
                                          "canonical_to_blender": [[1, 0, 0], [0, 0, -1], [0, 1, 0]]},
            "provenance_bits": FLAG_NAMES, "limitation": limits}
