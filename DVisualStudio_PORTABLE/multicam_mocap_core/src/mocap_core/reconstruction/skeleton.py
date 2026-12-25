"""Esqueleto canónico: longitudes constantes, IK de dos huesos, rotaciones y calidad por articulación.

Espacio canónico: diestro, metros, +Y arriba, +Z frente del actor, +X izquierda del actor.
Reposo en T: rotaciones identidad, brazos sobre ±X, palmas hacia abajo, pulgares hacia +Z.
"""
from __future__ import annotations

import numpy as np

from .missing_data import carry, interpolate
from .orientation import align, blend, continuous, limit_swing, to_matrix, to_quat, unit

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
SIDES = ("left", "right")
X, Y, Z = np.eye(3)

NAMES: list[str] = []
PARENTS: list[int] = []


def _add(name: str, parent: str | None) -> None:
    PARENTS.append(-1 if parent is None else NAMES.index(parent))
    NAMES.append(name)


for _n, _p in (("hips", None), ("spine", "hips"), ("chest", "spine"), ("neck", "chest"), ("head", "neck")):
    _add(_n, _p)
for _s in SIDES:
    for _n, _p in (("shoulder", None), ("arm", "shoulder"), ("forearm", "arm"), ("hand", "forearm")):
        _add(f"{_s}_{_n}", "chest" if _p is None else f"{_s}_{_p}")
    for _f in FINGERS:
        for _k in ("1", "2", "3", "tip"):
            _add(f"{_s}_{_f}_{_k}", f"{_s}_hand" if _k == "1" else
                 f"{_s}_{_f}_{ {'2': '1', '3': '2', 'tip': '3'}[_k]}")
for _s in SIDES:
    for _n, _p in (("upleg", None), ("leg", "upleg"), ("foot", "leg"), ("toe", "foot")):
        _add(f"{_s}_{_n}", "hips" if _p is None else f"{_s}_{_p}")
INDEX = {n: i for i, n in enumerate(NAMES)}
PARENTS_ARRAY = np.asarray(PARENTS, np.int32)

# bits de joint_state
OBSERVED, ESTIMATED, INTERPOLATED, HELD, DEFAULT, TWIST_GUESS, CONTACT, LIMITED = 1, 2, 4, 8, 16, 32, 64, 128


def side_sign(side: int) -> float:
    return 1.0 if side == 0 else -1.0


def thumb_rest(side: int) -> np.ndarray:
    return unit(np.array([side_sign(side), -0.3, 1.0]))


def forward_kinematics(local: np.ndarray, root: np.ndarray, offsets: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    glob, pos = np.empty_like(local), np.empty((*local.shape[:2], 3))
    for j, p in enumerate(PARENTS):
        if p < 0:
            glob[:, j], pos[:, j] = local[:, j], root
        else:
            glob[:, j] = glob[:, p] @ local[:, j]
            pos[:, j] = pos[:, p] + glob[:, p] @ offsets[j]
    return glob, pos


class Solver:
    def __init__(self, points: np.ndarray, flags: np.ndarray, posture: str, limits: dict):
        """points [F,75,3] filtrados (NaN = ausente); flags = procedencia de cada punto."""
        self.p, self.flags, self.limits, self.posture = points, flags, limits, posture
        frames, joints = len(points), len(NAMES)
        self.glob = np.tile(np.eye(3), (frames, joints, 1, 1))
        self.pos = np.zeros((frames, joints, 3))
        self.offsets = np.zeros((joints, 3))
        self.state = np.zeros((frames, joints), np.uint8)
        self.limited: dict[str, int] = {}

    def _source(self, *landmarks) -> np.ndarray:
        """Peor procedencia de los puntos que definen una rotación."""
        f = self.flags[:, list(landmarks)]
        estimated = ((f & 1) == 0).any(axis=1)
        return np.where(estimated, ESTIMATED, OBSERVED).astype(np.uint8) | \
            np.where((f & 4).any(axis=1), INTERPOLATED, 0).astype(np.uint8)

    def _length(self, a: np.ndarray, b: np.ndarray, landmarks: list[int], default: float) -> float:
        d = np.linalg.norm(a - b, axis=1)
        ok = np.isfinite(d)
        best = ok & ((self.flags[:, landmarks] & 1) > 0).all(axis=1)
        chosen = best if best.sum() >= 10 else ok
        return float(np.median(d[chosen])) if chosen.any() else default

    def _place(self, name: str, offset: np.ndarray) -> np.ndarray:
        j = INDEX[name]
        p = PARENTS[j]
        self.offsets[j] = offset
        self.pos[:, j] = self.pos[:, p] + self.glob[:, p] @ offset
        return self.pos[:, j]

    def _rotate(self, name: str, measured: np.ndarray, source: np.ndarray, default: np.ndarray = np.eye(3),
                swing: tuple | None = None) -> None:
        """Acepta la rotación global medida o mantiene la rotación local anterior."""
        j = INDEX[name]
        parent = self.glob[:, PARENTS[j]] if PARENTS[j] >= 0 else np.tile(np.eye(3), (len(self.p), 1, 1))
        valid = np.isfinite(measured).all(axis=(1, 2))
        local = np.swapaxes(parent, 1, 2) @ np.where(valid[:, None, None], measured, np.eye(3))
        local = carry(local, valid, default)
        state = np.where(valid, source, HELD if valid.any() else DEFAULT).astype(np.uint8)
        if swing:
            local, over = limit_swing(local, *swing)
            state[over] |= LIMITED
            if over.any():
                self.limited[name] = int(over.sum())
        self.glob[:, j] = parent @ local
        self.state[:, j] |= state

    def _secondary(self, vector: np.ndarray, valid: np.ndarray, parent: np.ndarray, name: str) -> np.ndarray | None:
        """Eje de giro: donde es degenerado se interpola en el sistema del padre, y se marca."""
        if not valid.any():
            return None
        local = np.einsum("fji,fj->fi", parent, np.nan_to_num(vector))
        filled = unit(interpolate(local, valid))
        filled = np.where(np.isfinite(filled), filled, carry(local, valid, X))
        self.state[~valid, INDEX[name]] |= TWIST_GUESS
        return np.einsum("fij,fj->fi", parent, filled)

    # --- solución -------------------------------------------------------------
    def solve(self) -> dict:
        self._torso()
        for side in (0, 1):
            self._arm(side)
            self._leg(side)
        local = self.glob.copy()
        for j, p in enumerate(PARENTS):
            if p >= 0:
                local[:, j] = np.swapaxes(self.glob[:, p], 1, 2) @ self.glob[:, j]
        return pack(local, self.pos[:, 0], self.offsets, self.state)

    def _torso(self) -> None:
        p = self.p
        hips, shoulders = p[:, [23, 24]].mean(axis=1), p[:, [11, 12]].mean(axis=1)
        length = self._length(hips, shoulders, [11, 12, 23, 24], 0.48)
        up = shoulders - hips
        fallback = ~np.isfinite(up).all(axis=1)
        up = np.where(fallback[:, None], Y, up)
        across = p[:, 11] - p[:, 12]
        chest = align(across, up, X, Y)
        pelvis = align(np.where(np.isfinite(p[:, 23] - p[:, 24]), p[:, 23] - p[:, 24], across), up, X, Y)
        source = self._source(11, 12, 23, 24)
        self._rotate("hips", pelvis, source)
        root = np.where(np.isfinite(hips), hips, shoulders - length * self.glob[:, 0, :, 1])
        ok = np.isfinite(root).all(axis=1)
        self.pos[:, 0] = interpolate(np.nan_to_num(root), ok) if ok.any() else 0.0
        self.state[~ok, 0] |= HELD
        valid_chest = np.where(np.isfinite(chest), chest, np.nan)
        self._place("spine", Y * length * 0.25)
        filled = np.where(np.isfinite(valid_chest).all(axis=(1, 2))[:, None, None], valid_chest, self.glob[:, 0])
        self._rotate("spine", blend(self.glob[:, 0], filled, np.full(len(p), 0.5)), source)
        self._place("chest", Y * length * 0.35)
        self._rotate("chest", chest, source)
        ears = p[:, [7, 8]].mean(axis=1)
        neck = self._place("neck", Y * length * 0.42)
        head = align(p[:, 7] - p[:, 8], p[:, 0] - ears, X, [0, -0.25, 1])
        head_valid = np.isfinite(head).all(axis=(1, 2))
        source = self._source(0, 7, 8)
        between = blend(self.glob[:, INDEX["chest"]], np.where(head_valid[:, None, None], head, np.eye(3)),
                        np.full(len(p), 0.5))
        self._rotate("neck", np.where(head_valid[:, None, None], between, np.nan), source)
        self._place("head", Y * 0.55 * self._length(neck, ears, [0, 7, 8], 0.18))
        self._rotate("head", head, source)

    def _two_bone(self, origin, middle, end, a: float, b: float, min_angle: float) -> tuple[np.ndarray, np.ndarray]:
        """Alcanza `end` conservando el plano observado del codo o la rodilla."""
        line = end - origin
        shortest = np.sqrt(a * a + b * b - 2 * a * b * np.cos(np.radians(min_angle)))
        distance = np.clip(np.linalg.norm(line, axis=1), shortest, 0.9995 * (a + b))
        direction = unit(line)
        bend = middle - origin
        bend = unit(bend - (bend * direction).sum(axis=1, keepdims=True) * direction, 1e-5)
        side = np.cross(direction, np.where(np.abs(direction[:, 1:2]) < 0.9, Y, X))
        bend = np.where(np.isfinite(bend), bend, np.where(np.isfinite(middle), unit(side), np.nan))
        along = (a * a + distance ** 2 - b * b) / (2 * distance)
        height = np.sqrt(np.maximum(a * a - along ** 2, 0))
        joint = origin + direction * along[:, None] + bend * height[:, None]
        # sin extremo visible, el primer hueso sigue apuntando a la articulación observada
        joint = np.where(np.isfinite(end), joint, origin + unit(middle - origin) * a)
        return joint, origin + direction * distance[:, None]

    def _arm(self, side: int) -> None:
        p, s, name = self.p, side_sign(side), SIDES[side]
        rest = X * s
        chest = INDEX["chest"]
        shoulder, elbow = p[:, 11 + side], p[:, 13 + side]
        first = 33 + 21 * side
        hand = p[:, first:first + 21]
        wrist = np.where(np.isfinite(hand[:, 0]), hand[:, 0], p[:, 15 + side])
        # hombro medio en el sistema del pecho
        local = np.einsum("fji,fj->fi", self.glob[:, chest], shoulder - self.pos[:, chest])
        ok = np.isfinite(local).all(axis=1)
        mean = np.median(local[ok], axis=0) if ok.any() else np.array([0.18 * s, 0.15, 0.0])
        base = np.array([0.15 * mean[0], 0.85 * mean[1], 0.5 * mean[2]])
        self._place(f"{name}_shoulder", base)
        self._rotate(f"{name}_shoulder", self.glob[:, chest], self._source(11, 12))
        origin = self._place(f"{name}_arm", mean - base)

        a = self._length(shoulder, elbow, [11 + side, 13 + side], 0.28)
        b = self._length(elbow, wrist, [13 + side, 15 + side], 0.25)
        joint, end = self._two_bone(origin, elbow, wrist, a, b, self.limits["elbow_min_deg"])
        upper, fore = joint - origin, end - joint
        hinge = np.cross(unit(upper), unit(fore))
        bent = np.linalg.norm(hinge, axis=1) > 0.2
        hinge_rest = -Y * s  # en reposo el antebrazo flexiona hacia +Z
        axis = self._secondary(hinge, bent, self.glob[:, INDEX[f"{name}_shoulder"]], f"{name}_arm")
        if axis is None:
            axis = np.einsum("fij,j->fi", self.glob[:, chest], hinge_rest)
        source = self._source(11 + side, 13 + side, 15 + side)
        hang = align(-Y, np.array([-s, 0, 0]), rest, hinge_rest)  # sin datos: brazo colgando
        self._rotate(f"{name}_arm", align(upper, axis, rest, hinge_rest), source, hang)
        self._place(f"{name}_forearm", rest * a)

        palm = hand[:, 5] - hand[:, 17]  # meñique -> índice
        reach = hand[:, 9] - hand[:, 0]
        hand_ok = np.isfinite(palm).all(axis=1) & np.isfinite(reach).all(axis=1)
        parent = self.glob[:, INDEX[f"{name}_arm"]]
        sideways = np.linalg.norm(np.cross(unit(np.nan_to_num(palm) + 1e-12), unit(np.nan_to_num(fore) + 1e-12)), axis=1)
        twist = self._secondary(palm, hand_ok & (sideways > 0.35) & np.isfinite(fore).all(axis=1), parent, f"{name}_forearm")
        if twist is None:
            measured = align(fore, axis, rest, hinge_rest)
        else:
            measured = align(fore, twist, rest, Z)
        self._rotate(f"{name}_forearm", measured, source)
        self._place(f"{name}_hand", rest * b)
        source = self._source(first, first + 5, first + 9, first + 17)
        self._rotate(f"{name}_hand", align(reach, palm, rest, Z), source, swing=(rest, self.limits["wrist_max_deg"]))
        self._fingers(side, hand, first)

    def _fingers(self, side: int, hand: np.ndarray, first: int) -> None:
        name, s = SIDES[side], side_sign(side)
        g = self.glob[:, INDEX[f"{name}_hand"]]
        raw = align(hand[:, 9] - hand[:, 0], hand[:, 5] - hand[:, 17], X * s, Z)
        size = self._length(hand[:, 0], hand[:, 9], [first, first + 9], 0.09)
        defaults = {"thumb": (0.25, -0.1, 0.3), "index": (0.98, 0, 0.27), "middle": (1, 0, 0), "ring": (0.93, 0, -0.22),
                    "pinky": (0.84, 0, -0.42)}
        for f, finger in enumerate(FINGERS):
            chain = [1 + 4 * f + k for k in range(4)]
            local = np.einsum("fji,fj->fi", raw, hand[:, chain[0]] - hand[:, 0])
            ok = np.isfinite(local).all(axis=1)
            guess = np.array(defaults[finger]) * [s, 1, 1] * size
            self._place(f"{name}_{finger}_1", np.median(local[ok], axis=0) if ok.any() else guess)
            rest = thumb_rest(side) if finger == "thumb" else X * s
            hinge_rest, column = (Y, 1) if finger == "thumb" else (Z, 2)
            for k in range(3):
                a, b = chain[k], chain[k + 1]
                joint = f"{name}_{finger}_{k + 1}"
                measured = align(hand[:, b] - hand[:, a], g[:, :, column], rest, hinge_rest)
                self._rotate(joint, measured, self._source(first + a, first + b))
                length = self._length(hand[:, a], hand[:, b], [first + a, first + b], size * (0.45, 0.28, 0.22)[k])
                self._place(f"{name}_{finger}_{'tip' if k == 2 else k + 2}", rest * length)
            tip, last = INDEX[f"{name}_{finger}_tip"], INDEX[f"{name}_{finger}_3"]
            self.glob[:, tip], self.state[:, tip] = self.glob[:, last], self.state[:, last]

    def _leg(self, side: int) -> None:
        p, s, name = self.p, side_sign(side), SIDES[side]
        hip, knee, ankle, toe = (p[:, k + side] for k in (23, 25, 27, 31))
        width = self._length(p[:, 23], p[:, 24], [23, 24], 0.2) / 2
        origin = self._place(f"{name}_upleg", X * s * width)
        a = self._length(hip, knee, [23 + side, 25 + side], 0.42)
        b = self._length(knee, ankle, [25 + side, 27 + side], 0.41)
        joint, end = self._two_bone(origin, knee, ankle, a, b, 30)
        pelvis = self.glob[:, 0]
        hinge = np.cross(unit(joint - origin), unit(end - joint))
        axis = self._secondary(hinge, np.linalg.norm(hinge, axis=1) > 0.2, pelvis, f"{name}_upleg")
        if axis is None:
            axis = pelvis[:, :, 0]
        seated = self.posture == "seated"
        thigh = joint - origin
        thigh = np.where(np.isfinite(thigh), thigh, knee - hip)
        source = self._source(23 + side, 25 + side)
        self._rotate(f"{name}_upleg", align(thigh, axis, -Y, X), source, align(Z, X, -Y, X) if seated else np.eye(3))
        self._place(f"{name}_leg", -Y * a)
        self._rotate(f"{name}_leg", align(end - joint, axis, -Y, X), self._source(25 + side, 27 + side),
                     align(-Z, X, -Y, X) if seated else np.eye(3))
        self._place(f"{name}_foot", -Y * b)
        rest = unit(np.array([0, -0.4, 1.0]))
        self._rotate(f"{name}_foot", align(toe - ankle, axis, rest, X), self._source(27 + side, 31 + side))
        self._place(f"{name}_toe", rest * self._length(ankle, toe, [27 + side, 31 + side], 0.16))
        self._rotate(f"{name}_toe", self.glob[:, INDEX[f"{name}_foot"]], self._source(27 + side, 31 + side))


def pack(local: np.ndarray, root: np.ndarray, offsets: np.ndarray, state: np.ndarray) -> dict:
    """Normaliza y recalcula posiciones por cinemática directa: huesos de longitud constante exacta."""
    q = continuous(to_quat(local))
    glob, pos = forward_kinematics(to_matrix(q), root, offsets)
    return {"joint_names": np.asarray(NAMES), "parents": PARENTS_ARRAY, "rest_offsets_m": offsets.copy(),
            "root_position_m": root.copy(), "local_quat_xyzw": q, "global_quat_xyzw": continuous(to_quat(glob)),
            "positions_m": pos, "joint_state": state.copy()}
