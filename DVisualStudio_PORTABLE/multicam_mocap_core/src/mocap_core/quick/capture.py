# SPDX-License-Identifier: GPL-3.0-or-later
"""Single camera/video tracking. Store landmarks and scores only for this take."""

import time
import numpy as np
from contextlib import ExitStack
from ..tracking.adapters.mediapipe_pose import PoseAdapter
from ..tracking.models import resolve, model_dir
from ..tracking.association import HandAssociator, ActorSelector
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


class FrameClock:
    """Reject duplicate/regressive live timestamps; video falls back to frame/FPS."""
    def __init__(self, live, fps=30):
        self.live, self.fps = live, fps
        self.origin = None
        self.last = -1

    def stamp(self, index, ns):
        if self.origin is None and np.isfinite(ns) and ns >= 0:
            self.origin = int(ns)
        t = int(ns) - self.origin if self.origin is not None and np.isfinite(ns) and ns >= 0 else -1
        if not self.live and (t <= self.last):
            t = max(int(index / self.fps * 1e9), self.last + int(1e9/self.fps))
        if t <= self.last:
            return None
        self.last = t
        return t


def source_frames(source, stop, high=False):
    """One owner, bounded backend attempts, no frame persistence."""
    import cv2
    from ..capture.backend import OpenCVCameraSource, default_backends
    from ..face_mapping.perception import _camera_rgb
    live = isinstance(source, int)
    with ExitStack() as stack:
        if live:
            errors = []
            for backend in default_backends():
                if stop.is_set():
                    return
                cam = OpenCVCameraSource("motion", backend, source,
                    dict(width=960 if high else 640, height=540 if high else 480,
                         fps=24, fourcc="MJPG", lock_controls=False))
                try:
                    cam.open()
                    stack.callback(cam.release)
                    break
                except Exception as exc:
                    cam.release()
                    errors.append(str(exc))
            else:
                raise RuntimeError("Camera unavailable: " + "; ".join(errors))
            fps = 24
        else:
            cap = cv2.VideoCapture(str(source))
            stack.callback(cap.release)
            if not cap.isOpened():
                raise ValueError("Video unavailable or unsupported codec")
            fps = cap.get(cv2.CAP_PROP_FPS)
            fps = fps if 1 <= fps <= 240 else 30
        clock = FrameClock(live, fps)
        misses = 0
        index = -1
        while not stop.is_set():
            index += 1
            try:
                if live:
                    bgr, _ = cam.read()
                    ns = time.perf_counter_ns()
                else:
                    ok, bgr = cap.read()
                    if not ok:
                        if index == 0:
                            raise ValueError("Video has no decodable frames")
                        break
                    ns = cap.get(cv2.CAP_PROP_POS_MSEC) * 1e6
                rgb = _camera_rgb(bgr)
            except cv2.error:
                rgb = None
            t = clock.stamp(index, ns) if rgb is not None else None
            if rgb is None or t is None:
                misses += 1
                if misses >= 20:
                    raise RuntimeError("Camera lost or invalid frames. Reconnect and retry.")
                stop.wait(.025)
                continue
            misses = 0
            limit = 960 if high else 640
            if max(rgb.shape[:2]) > limit:
                factor = limit / max(rgb.shape[:2])
                rgb = cv2.resize(rgb, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
            yield index, t, np.ascontiguousarray(rgb)


def unified_track(source, allowed, stop, status, preview, controller, high=False,
                  frame_source=source_frames, detector_factory=None, enable_face=True, enable_hands=True):
    """Shared webcam/video pipeline. Last-frame mailbox lives in the caller.
    An interrupted live take is finalized when possible; a failed one retains checkpoints.
    """
    from collections import deque
    from .session import State
    from ..face_mapping.resources import memory
    live = isinstance(source, int)
    recent = deque(maxlen=7)
    delays = deque(maxlen=120)
    previous = -1
    index_last = None
    assoc = selector = None
    samples = skipped = 0
    start = time.perf_counter()
    snapshot = None
    rss=None
    failure = None
    try:
        with ExitStack() as stack:
            if detector_factory is None:
                kinds=("pose",)+(("face",) if enable_face else ())+(("hands",) if enable_hands else ())
                folder = models.ensure(kinds=kinds,allowed=allowed, cancelled=stop.is_set, status=status)
                if stop.is_set():
                    controller.set(State.IDLE)
                    return None
                pose = PoseAdapter(resolve(model_dir(), "pose")[0], 1, .5)
                stack.callback(pose.close)
                pair = Coordinator(folder,enable_face=enable_face,enable_hands=enable_hands)
                stack.callback(pair.close)
            else:
                pose, pair = detector_factory()
                stack.callback(pose.close)
                stack.callback(pair.close)
            status("Opening camera…" if live else "Processing video…")
            frames = frame_source(source, stop, high)
            stack.callback(frames.close)
            for index, stamp, rgb in frames:
                if stop.is_set() or controller.state == State.FINALIZING:
                    break
                if previous >= 0 and stamp - previous < (48_000_000 if high else 66_000_000):
                    skipped += 1
                    continue
                if stamp <= previous:
                    skipped += 1
                    continue
                previous = stamp
                begun = time.perf_counter()
                if assoc is None or tuple(assoc.size) != rgb.shape[1::-1]:
                    assoc = HandAssociator(rgb.shape[1::-1], pair.anatomical, True)
                    selector = ActorSelector(rgb.shape[1::-1])
                poses = pose.detect(rgb, stamp // 1_000_000)
                packet = pair.infer(rgb, index, stamp)
                ref = controller.pop_reference()
                if ref is not None:
                    try:
                        status(controller.save_reference(ref,packet))
                    except Exception as exc:
                        status("Face Map: "+str(exc))
                selected,ambiguous=selector.update(poses,stamp/1e9)
                actor=poses[selected] if selected>=0 and not ambiguous else None
                row = sample(actor, packet, assoc, stamp / 1e9)
                controller.ready(video=not live)
                controller.consume(row)
                recent.append(row)
                samples += 1
                if samples % 3 == 0 and len(recent) >= 3:
                    try:
                        snapshot = solve(list(recent))
                    except ValueError:
                        snapshot = None
                delays.append((time.perf_counter() - begun) * 1000)
                if samples==1 or samples%30==0:rss=memory()[0]
                preview(rgb, snapshot, dict(body=actor is not None, face=packet.count==1,
                    hands=len(packet.hands), elapsed=controller.elapsed, samples=samples,
                    skipped=skipped, fps=samples/max(.001,time.perf_counter()-start),
                    p95_ms=float(np.percentile(delays,95)),rss=rss))
    except Exception as exc:
        failure = exc
    if controller.journal is not None:
        key = controller.finalize()
        if failure:
            status("Source interrupted; take saved: " + str(failure))
        return key
    if failure:
        controller.set(State.ERROR)
        raise failure
    controller.set(State.IDLE)
    return None
