# SPDX-License-Identifier: GPL-3.0-or-later
"""Single camera/video tracking. Store landmarks and scores only for this take."""

import time
import numpy as np
from contextlib import ExitStack
from ..tracking.adapters.mediapipe_pose import PoseAdapter
from ..tracking.models import resolve, model_dir
from ..tracking.association import HandAssociator
from ..face_mapping.perception import Coordinator
from ..reconstruction.skeleton import Solver, INDEX, pack
from ..reconstruction.orientation import to_matrix, continuous
from ..animation.data import canonical
from . import models

LINKS = [
    (11, 12),
    (11, 23),
    (12, 24),
    (23, 24),
    (11, 13),
    (13, 15),
    (12, 14),
    (14, 16),
    (23, 25),
    (25, 27),
    (24, 26),
    (26, 28),
    (27, 31),
    (28, 32),
]
FINGERS = [(0, i) for i in [1, 5, 9, 13, 17]] + [
    (i, i + 1) for i in range(1, 21) if i % 4
]


def solve(rows):
    if len(rows) < 3:
        raise ValueError("Graba un poco más. Se necesitan al menos tres muestras.")
    times = np.array([row[0] for row in rows], float)
    times -= times[0]
    points = np.stack([r[1] for r in rows])
    valid = np.isfinite(points).all(axis=-1)
    body = valid[:, [11, 12]].all(axis=1)
    faces = [r[2] for r in rows]
    if body.sum() < 2 and sum(bool(f) for f in faces) < 2:
        raise ValueError(
            "No se detectó una persona. Mejora la luz y encuadra el torso o la cara."
        )
    # Three sample low-pass, never substitute zeros for missing joints.
    if len(rows) > 2:
        ok = valid[:-2] & valid[1:-1] & valid[2:]
        mid = (points[:-2] + 2 * points[1:-1] + points[2:]) * 0.25
        points[1:-1][ok] = mid[ok]
    raw = Solver(
        points,
        valid.astype("uint8"),
        "standing",
        dict(elbow_min_deg=30, wrist_max_deg=85),
    ).solve()
    local = to_matrix(raw["local_quat_xyzw"])
    heads = [i for i, r in enumerate(rows) if r[3] is not None]
    if len(heads) >= 2:
        qs = continuous(np.array([rows[i][3] for i in heads]))
        q = np.column_stack([np.interp(times, times[heads], v) for v in qs.T])
        q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-9)
        parent = to_matrix(raw["global_quat_xyzw"][:, INDEX["neck"]])
        local[:, INDEX["head"]] = parent.transpose(0, 2, 1) @ to_matrix(q)
    root = raw["root_position_m"].copy()
    root -= root[0]
    root[:, 1] += float(
        np.clip(
            -np.median(
                raw["positions_m"][:, [INDEX["left_foot"], INDEX["right_foot"]], 1]
            ),
            0.5,
            1.4,
        )
    )
    data = pack(local, root, raw["rest_offsets_m"], raw["joint_state"])
    data["times_s"] = times
    data = canonical(data)
    data["face"] = {
        k: np.array([(f or {}).get(k, 0.0) for f in faces])
        for k in set().union(*(f or {} for f in faces))
        if k != "_neutral"
    }
    return data


def sample(pose, packet, assoc, t):
    import cv2

    points = np.full((75, 3), np.nan)
    rgb = packet.rgb
    size = np.array(rgb.shape[1::-1])
    assigned = assoc.assign(assoc.deduplicate(packet.hands), pose, pose is not None, t)
    assoc.commit(assigned, t)
    edges = []
    if pose is not None:
        use = (pose.visibility > 0.35) & (pose.presence > 0.3)
        if use[11] and use[12]:
            use[23:25] = True
        points[:33][use] = pose.world[use] * [1, -1, -1]
        edges.append(
            (pose.xy, [(a, b) for a, b in LINKS if use[a] and use[b]], (75, 224, 199))
        )
    for side, item in enumerate(assigned):
        if not item:
            continue
        hand = item[0]
        start = 33 + 21 * side
        wrist = points[15 + side]
        if not np.isfinite(wrist).all():
            wrist = np.array([0.45 if not side else -0.45, 0.05, 0.12])
        points[start : start + 21] = (hand.world - hand.world[0]) * [1, -1, -1] + wrist
        edges.append((hand.xy, FINGERS, (252, 181, 74)))
    for xy, links, color in edges:
        px = np.rint(xy * size).astype(int)
        for a, b in links:
            cv2.line(rgb, tuple(px[a]), tuple(px[b]), color, 2, cv2.LINE_AA)
            cv2.circle(rgb, tuple(px[b]), 3, color, -1)
    if packet.face is not None:
        for i in [1, 33, 133, 362, 263, 61, 291, 13, 14, 152, 10]:
            cv2.circle(
                rgb, tuple(packet.face[i, :2].astype(int)), 2, (150, 207, 255), -1
            )
    return (t, points, packet.scores, packet.quat)


def track(source, allowed, stop, status, preview):
    import cv2

    live = isinstance(source, int)
    with ExitStack() as stack:
        folder = models.ensure(allowed=allowed, cancelled=stop.is_set, status=status)
        status("Iniciando captura…")
        if stop.is_set():
            return None
        pose = PoseAdapter(resolve(model_dir(), "pose")[0], 1, 0.5)
        stack.callback(pose.close)
        pair = Coordinator(folder)
        stack.callback(pair.close)
        cap = cv2.VideoCapture(source)
        stack.callback(cap.release)
        if not cap.isOpened():
            raise ValueError(
                "No se pudo abrir la cámara o el vídeo. Comprueba permisos, cámara y formato."
            )
        if live:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not 1 <= fps <= 240:
            fps = 30
        rows = []
        index = 0
        assoc = None
        start = time.monotonic()
        origin = None
        while not stop.is_set():
            ok, bgr = cap.read()
            if not ok:
                if live and not rows:
                    raise ValueError("La cámara no entrega imágenes.")
                break
            t = time.monotonic() - start if live else index / fps
            if not live:
                pts = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if origin is None:
                    origin = pts if np.isfinite(pts) else 0
                pts -= origin
                if np.isfinite(pts) and pts > 0 and (not rows or pts > rows[-1][0]):
                    t = pts
            index += 1
            if rows and t - rows[-1][0] < 0.064:
                continue
            if t > 300 or len(rows) >= 4800:
                status("Límite de cinco minutos. Guardando…")
                break
            if max(bgr.shape[:2]) > 640:
                scale = 640 / max(bgr.shape[:2])
                bgr = cv2.resize(
                    bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
                )
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            if assoc is None:
                assoc = HandAssociator(rgb.shape[1::-1], pair.anatomical, True)
            if stop.is_set():
                break
            poses = pose.detect(rgb, int(t * 1000))
            packet = pair.infer(rgb, index, int(t * 1e9))
            rows.append(sample(poses[0] if poses else None, packet, assoc, t))
            preview(
                rgb, t, bool(poses), packet.count == 1, len(packet.hands), rows[-1][1]
            )
    if stop.is_set() and (not live or not rows):
        return None
    status("Calculando movimiento…")
    return solve(rows)
