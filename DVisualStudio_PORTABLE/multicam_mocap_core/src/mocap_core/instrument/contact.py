"""Corrección de contactos: coloca la mano (IK del brazo) y luego cada dedo, solo en ventanas anotadas.

Mejora la plausibilidad visual. No prueba qué cuerda sonó.
"""
from __future__ import annotations

import numpy as np

from ..reconstruction.orientation import align, axis_angle, to_matrix, to_quat, slerp, unit
from ..reconstruction.skeleton import (CONTACT, FINGERS, INDEX, PARENTS, SIDES, X, Z, side_sign)

FLEX_LIMITS = np.radians([[-20, 95], [0, 110], [0, 80]])
SPREAD_LIMIT = np.radians(22)
THUMB_DEVIATION = np.radians(40)


def ramp(t: np.ndarray, start: float, end: float, blend_s: float) -> np.ndarray:
    """1 dentro de [start,end], con transición suave fuera."""
    distance = np.maximum(np.maximum(start - t, t - end), 0) / max(blend_s, 1e-6)
    w = np.clip(1 - distance, 0, 1)
    return w * w * (3 - 2 * w)


def toward(a: np.ndarray, b: np.ndarray, max_rad: float) -> np.ndarray:
    """Gira a hacia b como mucho max_rad."""
    angle = np.arccos(np.clip((np.trace(a.T @ b) - 1) / 2, -1, 1))
    return b if angle <= max_rad else to_matrix(slerp(to_quat(a), to_quat(b), max_rad / angle))


def playing_orientation(base: np.ndarray, side: int, sign: float) -> np.ndarray:
    """Mano de los trastes típica: entra por el lado agudo, nudillos al frente, índice hacia la cejuela."""
    reach, across = base[:3, :3] @ [0, -0.5 * sign, 0.6], base[:3, :3] @ [-1.0, 0, 0]
    return align(reach, across, X * side_sign(side), Z)


def merge_by_finger(now: list[dict], f: int) -> list[dict]:
    """En la transición entre dos acordes el mismo dedo pasa gradualmente de un objetivo al otro."""
    merged = []
    for finger in dict.fromkeys(w["finger"] for w in now):
        group = [w for w in now if w["finger"] == finger]
        gains = np.array([w["weight"][f] for w in group])
        mix = lambda values: np.tensordot(gains / gains.sum(), np.array(values), 1)
        knuckles = [(g, w["knuckle"]) for g, w in zip(gains, group) if w.get("knuckle")]
        merged.append({"finger": finger, "weight": min(1.0, float(gains.sum())), "mode": group[0]["mode"],
                       "place": mix([w["place"](f) for w in group]), "target": mix([w["target"](f) for w in group]),
                       "knuckle": max(knuckles)[1] if knuckles else None,
                       "knuckle_gain": max(knuckles)[0] if knuckles else 0.0,
                       "guided": any(w.get("guided") for w in group)})
    return merged


class HandSolver:
    """Trabaja sobre un cuadro: matrices locales de todas las articulaciones."""

    def __init__(self, offsets: np.ndarray, side: int, limits: dict):
        self.offsets, self.side, self.limits = offsets, side, limits
        name = SIDES[side]
        self.s = side_sign(side)
        self.shoulder, self.arm, self.fore, self.hand = (INDEX[f"{name}_{k}"] for k in ("shoulder", "arm", "forearm", "hand"))
        self.fingers = {f: [INDEX[f"{name}_{f}_{k}"] for k in ("1", "2", "3", "tip")] for f in FINGERS}
        self.upper, self.lower = np.linalg.norm(offsets[self.fore]), np.linalg.norm(offsets[self.hand])

    def chain(self, local, joints, glob, pos):
        """FK de una cadena desde un padre conocido."""
        points, frames = [], []
        for j in joints:
            pos = pos + glob @ self.offsets[j]
            glob = glob @ local[j]
            points.append(pos)
            frames.append(glob)
        return np.array(points), frames

    def tip(self, local, finger, hand_glob, hand_pos) -> np.ndarray:
        return self.chain(local, self.fingers[finger], hand_glob, hand_pos)[0][3]

    def reach(self, local, clavicle_glob, arm_pos, hand_glob, target) -> tuple[np.ndarray, np.ndarray]:
        """IK de dos huesos hasta la muñeca `target`, conservando el plano del codo y la mano global."""
        a, b, rest = self.upper, self.lower, X * self.s
        old_arm = clavicle_glob @ local[self.arm]
        elbow = arm_pos + old_arm @ self.offsets[self.fore]
        line = target - arm_pos
        shortest = np.sqrt(a * a + b * b - 2 * a * b * np.cos(np.radians(self.limits["elbow_min_deg"])))
        d = np.clip(np.linalg.norm(line), shortest, 0.9995 * (a + b))
        u = unit(line)
        bend = elbow - arm_pos
        bend = bend - (bend @ u) * u
        if np.linalg.norm(bend) < 1e-5:
            bend = np.cross(u, old_arm[:, 1])
        bend = unit(bend)
        along = (a * a + d * d - b * b) / (2 * d)
        joint = arm_pos + u * along + bend * np.sqrt(max(a * a - along * along, 0))
        wrist = arm_pos + u * d
        hinge = np.cross(unit(joint - arm_pos), unit(wrist - joint))
        hinge = hinge if np.linalg.norm(hinge) > 0.05 else old_arm @ (-np.array([0, 1.0, 0]) * self.s)
        arm = align(joint - arm_pos, hinge, rest, [0, -self.s, 0])
        palm = hand_glob[:, 2]
        fore_dir = wrist - joint
        if np.linalg.norm(np.cross(unit(fore_dir), palm)) < 0.35:
            palm = (old_arm @ local[self.fore])[:, 2]
        fore = align(fore_dir, palm, rest, Z)
        local[self.arm] = clavicle_glob.T @ arm
        local[self.fore] = arm.T @ fore
        hand_local = fore.T @ hand_glob
        axis = hand_local @ rest
        angle = np.arccos(np.clip(axis @ rest, -1, 1))
        excess = angle - np.radians(self.limits["wrist_max_deg"])
        if excess > 0:
            hinge = np.cross(axis, rest)
            hand_local = axis_angle(hinge / np.linalg.norm(hinge), excess) @ hand_local
        local[self.hand] = hand_local
        return fore @ hand_local, wrist

    # --- dedos: separación + tres flexiones, con límites anatómicos ----------
    LOW = np.array([-SPREAD_LIMIT, *FLEX_LIMITS[:, 0]])
    HIGH = np.array([SPREAD_LIMIT, *FLEX_LIMITS[:, 1]])

    def angles_of(self, local, finger) -> np.ndarray:
        joints, s = self.fingers[finger], self.s
        d = local[joints[0]] @ (X * s)
        q = [np.arctan2(-d[2] * s, d[0] * s), np.arcsin(np.clip(-d[1], -1, 1))]
        for j in joints[1:3]:
            d = local[j] @ (X * s)
            q.append(np.arctan2(-d[1], d[0] * s))
        return np.clip(np.array(q), self.LOW, self.HIGH)

    def tip_and_jacobian(self, finger, q) -> tuple[np.ndarray, np.ndarray]:
        """Punta en ejes de la mano: avance y descenso en el plano del dedo, girado por la separación."""
        joints, s = self.fingers[finger], self.s
        lengths = np.array([np.linalg.norm(self.offsets[j]) for j in joints[1:]])
        total = np.cumsum(q[1:])
        forward, down = lengths @ np.cos(total), lengths @ np.sin(total)
        c, n = np.cos(q[0]), np.sin(q[0])
        jac = np.zeros((3, 4))
        jac[:, 0] = [-s * forward * n, 0, -s * forward * c]
        for k in range(3):
            df, dd = -lengths[k:] @ np.sin(total[k:]), lengths[k:] @ np.cos(total[k:])
            jac[:, k + 1] = [s * df * c, -dd, -s * df * n]
        return self.offsets[joints[0]] + np.array([s * forward * c, -down, -s * forward * n]), jac

    def bend(self, local, finger, q) -> None:
        joints, s = self.fingers[finger], self.s
        local[joints[0]] = axis_angle(np.array([0, 1.0, 0]), q[0]) @ axis_angle(Z, -s * q[1])
        local[joints[1]] = axis_angle(Z, -s * q[2])
        local[joints[2]] = axis_angle(Z, -s * q[3])

    def fit(self, local, hand_glob, wrist, items, warm, move: bool, turn: bool, budget: float, center, radius,
            shoulder=None):
        """Gauss-Newton conjunto: colocación de la mano y flexión de cada dedo hacia sus contactos.

        items: [{finger, goal, gain, knuckle|None}]. Preferencia débil por la pose de partida.
        """
        reference, r, w = hand_glob.copy(), hand_glob.copy(), wrist.copy()
        prior = {i["finger"]: self.angles_of(local, i["finger"]) for i in items}
        q = {f: warm.get(f, prior[f]).copy() for f in prior}
        size = 6 + 4 * len(items)
        for _ in range(40):
            jtj, jtr = np.eye(size) * 1e-6, np.zeros(size)
            worst = 0.0

            def add(jac, error, gain):
                nonlocal jtj, jtr
                jtj = jtj + gain * jac.T @ jac
                jtr = jtr + gain * jac.T @ error

            for k, item in enumerate(items):
                tip, jac = self.tip_and_jacobian(item["finger"], q[item["finger"]])
                blocks = [(tip, item["goal"], item["gain"], jac)]
                if item["knuckle"] is not None:
                    blocks.append((self.offsets[self.fingers[item["finger"]][0]], item["knuckle"], 0.3 * item["knuckle_gain"], None))
                for point, goal, gain, inner in blocks:
                    arm = r @ point
                    row = np.zeros((3, size))
                    row[:, :3] = np.eye(3) * move
                    row[:, 3:6] = np.array([[0, arm[2], -arm[1]], [-arm[2], 0, arm[0]], [arm[1], -arm[0], 0]]) * turn
                    if inner is not None:
                        row[:, 6 + 4 * k:10 + 4 * k] = r @ inner
                        worst = max(worst, float(np.linalg.norm(goal - w - arm)))
                    add(row, goal - w - arm, gain)
                angles = np.zeros((4, size))
                angles[:, 6 + 4 * k:10 + 4 * k] = np.eye(4) * 1e-3
                add(angles, 1e-3 * (prior[item["finger"]] - q[item["finger"]]), 1.0)
            back = r @ reference.T
            deviation = 0.5 * np.array([back[2, 1] - back[1, 2], back[0, 2] - back[2, 0], back[1, 0] - back[0, 1]])
            hold = np.zeros((3, size))
            hold[:, 3:6] = np.eye(3) * 2e-3
            add(hold, -2e-3 * deviation, 1.0)
            if worst < 3e-4:
                break
            free = np.ones(size, bool)  # ángulos en su límite que empujan hacia fuera
            for k, item in enumerate(items):
                now, g = q[item["finger"]], jtr[6 + 4 * k:10 + 4 * k]
                free[6 + 4 * k:10 + 4 * k] = ~(((now <= self.LOW) & (g < 0)) | ((now >= self.HIGH) & (g > 0)))
            step = np.zeros(size)
            step[free] = np.linalg.solve(jtj[np.ix_(free, free)], jtr[free])
            step *= min(1.0, 0.3 / max(np.abs(step[3:]).max(), 1e-9))
            if move:
                w = w + step[:3]
                offset = w - center
                w = center + offset * min(1.0, radius / max(np.linalg.norm(offset), 1e-9))
                if shoulder is not None:  # la muñeca no sale del alcance del brazo
                    arm = w - shoulder
                    w = shoulder + arm * min(1.0, 0.995 * (self.upper + self.lower) / np.linalg.norm(arm))
            angle = np.linalg.norm(step[3:6])
            if turn and angle > 1e-9:
                r = toward(reference, axis_angle(step[3:6] / angle, angle) @ r, budget)
            for k, item in enumerate(items):
                q[item["finger"]] = np.clip(q[item["finger"]] + step[6 + 4 * k:10 + 4 * k], self.LOW, self.HIGH)
            if np.abs(step).max() < 1e-5:
                break
        for finger, value in q.items():
            self.bend(local, finger, value)
            warm[finger] = value
        return r, w

    def thumb(self, local, hand_glob, hand_pos, target) -> None:
        """CCD con desviación limitada respecto a la pose capturada."""
        joints = self.fingers["thumb"]
        original = [local[j].copy() for j in joints[:3]]
        for _ in range(12):
            for k in (2, 1, 0):
                points, frames = self.chain(local, joints, hand_glob, hand_pos)
                if np.linalg.norm(points[3] - target) < 5e-4:
                    return
                a, b = unit(points[3] - points[k]), unit(target - points[k])
                axis = np.cross(a, b)
                norm = np.linalg.norm(axis)
                if norm < 1e-6:
                    continue
                parent = hand_glob if k == 0 else frames[k - 1]
                turn = axis_angle(axis / norm, np.arctan2(norm, a @ b))
                candidate = parent.T @ turn @ frames[k]
                change = np.arccos(np.clip((np.trace(original[k].T @ candidate) - 1) / 2, -1, 1))
                if change > THUMB_DEVIATION:
                    candidate = to_matrix(slerp(to_quat(original[k]), to_quat(candidate), THUMB_DEVIATION / change))
                local[joints[k]] = candidate


def solve_hand(skeleton_local: np.ndarray, root: np.ndarray, offsets: np.ndarray, state: np.ndarray, side: int,
               windows: list[dict], instrument_pose: np.ndarray, instrument, times_s: np.ndarray, cfg: dict,
               cancelled) -> list[dict]:
    """windows: {event, contact, finger, weight[F], target(f)->local|None, place(f)->local, check[F], mode}.

    Modifica skeleton_local y state. Devuelve un registro de residuo por contacto.
    """
    solver = HandSolver(offsets, side, cfg)
    path = []
    j = solver.shoulder
    while j >= 0:
        path.insert(0, j)
        j = PARENTS[j]
    active = np.max([w["weight"] for w in windows], axis=0) > 1e-3
    residual = {id(w): np.full(len(times_s), np.nan) for w in windows}
    moved = np.zeros(len(times_s))
    warm: dict[str, np.ndarray] = {}
    previous = -2
    touched = [solver.arm, solver.fore, solver.hand] + sum(solver.fingers.values(), [])
    for f in np.flatnonzero(active):
        if cancelled():
            break
        if f != previous + 1:
            warm.clear()
        previous = f
        original = skeleton_local[f].copy()
        local = original.copy()
        glob, pos = np.eye(3), root[f]
        for j in path:
            pos = pos if PARENTS[j] < 0 else pos + glob @ offsets[j]
            glob = glob @ local[j]
        clavicle, arm_pos = glob, pos + glob @ offsets[solver.arm]
        arm_glob = clavicle @ local[solver.arm]
        elbow = arm_pos + arm_glob @ offsets[solver.fore]
        fore_glob = arm_glob @ local[solver.fore]
        wrist = elbow + fore_glob @ offsets[solver.hand]
        hand_glob = fore_glob @ local[solver.hand]
        base = instrument_pose[f]

        def world(p):
            return base[:3, :3] @ p + base[:3, 3]

        owners = [w for w in windows if w["weight"][f] > 1e-3]
        now = merge_by_finger(owners, f)
        weights = np.array([w["weight"] for w in now])
        start_wrist, limit = wrist.copy(), cfg["max_correction_m"]
        budget = np.radians(cfg["hand_rotation_max_deg"])
        if any(w.get("guided") for w in now):
            hand_glob = toward(hand_glob, playing_orientation(base, side, instrument.sign), budget)
            budget = np.radians(25)
            for w in now:  # dedos curvados como punto de partida, no estirados
                if w["finger"] != "thumb":
                    solver.bend(local, w["finger"], np.array([0, 0.8, 0.7, 0.4]))
        fingers = [{"finger": w["finger"], "goal": world(w["target"]), "gain": w["weight"], "knuckle_gain": w["knuckle_gain"],
                    "knuckle": None if w["knuckle"] is None else world(w["knuckle"])} for w in now if w["finger"] != "thumb"]
        if all(w["mode"] == "press" for w in now) and len(fingers) == len(now):
            # la mano se recoloca entera; si la muñeca llega a su límite, se repite con el giro bloqueado
            for attempt in range(4):
                goal_glob, goal = solver.fit(local, hand_glob, wrist, fingers, warm, attempt < 3, attempt == 0, budget,
                                             start_wrist, limit, arm_pos)
                hand_glob, wrist = solver.reach(local, clavicle, arm_pos, goal_glob, goal)
                if np.allclose(hand_glob, goal_glob, atol=1e-4) and np.linalg.norm(wrist - goal) < 1e-4:
                    break
        else:  # ataques: la mano se traslada hacia la cuerda y el dedo hace el gesto
            for _ in range(8):
                errors = [world(w["place"]) - solver.tip(local, w["finger"], hand_glob, wrist) for w in now]
                goal = wrist + weights @ np.array(errors) / weights.sum()
                offset = goal - start_wrist
                goal = start_wrist + offset * min(1.0, limit / max(np.linalg.norm(offset), 1e-9))
                hand_glob, wrist = solver.reach(local, clavicle, arm_pos, hand_glob, goal)
                for w in now:
                    if w["finger"] == "thumb":
                        solver.thumb(local, hand_glob, wrist, world(w["target"]))
                if fingers:
                    solver.fit(local, hand_glob, wrist, fingers, warm, False, False, 0.0, wrist, 0.0)
        busy = {w["finger"] for w in now}
        if any(w["mode"] == "press" for w in now):  # los dedos libres no atraviesan el diapasón
            inverse = base[:3, :3].T
            for finger in set(FINGERS[1:]) - busy:
                p = inverse @ (solver.tip(local, finger, hand_glob, wrist) - base[:3, 3])
                if -0.05 < p[2] - instrument.nut[2] < 0.002 and instrument.over_board(p):
                    p[2] = instrument.nut[2] + 0.010
                    solver.fit(local, hand_glob, wrist, [{"finger": finger, "goal": world(p), "gain": 1.0, "knuckle": None}],
                               {}, False, False, 0.0, wrist, 0.0)
        amount = float(weights.max())
        if amount < 0.9999:
            for j in touched:
                local[j] = to_matrix(slerp(to_quat(original[j]), to_quat(local[j]), amount))
        skeleton_local[f] = local
        state[f, touched] |= CONTACT
        # residuo con la pose final
        arm_glob = clavicle @ local[solver.arm]
        fore_glob = arm_glob @ local[solver.fore]
        wrist = arm_pos + arm_glob @ offsets[solver.fore] + fore_glob @ offsets[solver.hand]
        hand_glob = fore_glob @ local[solver.hand]
        moved[f] = np.linalg.norm(wrist - start_wrist)
        for w in owners:
            if w["check"][f]:
                residual[id(w)][f] = np.linalg.norm(solver.tip(local, w["finger"], hand_glob, wrist) - world(w["target"](f)))
    records = []
    for w in windows:
        r = residual[id(w)]
        ok = np.isfinite(r)
        worst = float(np.percentile(r[ok], 95)) if ok.any() else None
        span = w["weight"] > 1e-3
        records.append({"event": w["event"], **w["contact"], "frames": int(ok.sum()),
                        "residual_mm": None if worst is None else {"median": round(float(np.median(r[ok])) * 1000, 2),
                                                                   "p95": round(worst * 1000, 2)},
                        "wrist_correction_mm": round(float(moved[span].max(initial=0)) * 1000, 1),
                        "satisfied": worst is not None and worst <= cfg["tolerance_m"]})
    return records
