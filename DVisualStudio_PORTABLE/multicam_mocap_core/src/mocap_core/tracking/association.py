"""Identidad del actor y asociación mano↔lado anatómico. Todo en píxeles de la imagen sin espejo."""
from __future__ import annotations

import itertools

import numpy as np

SIDES = ("left", "right")
POSE_WRIST, POSE_ELBOW, POSE_SHOULDER, POSE_HIP = (15, 16), (13, 14), (11, 12), (23, 24)
ASSIGN_NONE, ASSIGN_WRIST, ASSIGN_TEMPORAL, ASSIGN_LABEL = 0, 1, 2, 3
MIN_WRIST_VISIBILITY = 0.3
TEMPORAL_MEMORY_S = 0.5


class ActorSelector:
    """Un único actor: el primero es el más grande y centrado; después manda la continuidad."""

    def __init__(self, size: tuple[int, int], hint=None):
        self.size = np.array(size, float)
        self.hint = None if hint is None else np.array(hint, float) * self.size
        self.center = None
        self.scale = None
        self.lost_since: float | None = None

    def _geometry(self, pose) -> tuple[np.ndarray, float]:
        px = pose.xy * self.size
        shoulders, hips = px[list(POSE_SHOULDER)], px[list(POSE_HIP)]
        center = np.vstack([shoulders, hips]).mean(axis=0)
        scale = max(np.linalg.norm(shoulders[0] - shoulders[1]),
                    np.linalg.norm(shoulders.mean(axis=0) - hips.mean(axis=0)), 8.0)
        return center, float(scale)

    def update(self, poses: list, t_s: float) -> tuple[int, bool]:
        """(índice elegido o -1, ambiguo)."""
        if not poses:
            if self.lost_since is None:
                self.lost_since = t_s
            return -1, False
        geometry = [self._geometry(p) for p in poses]
        if self.center is None:
            anchor = self.hint if self.hint is not None else self.size / 2
            score = [s / (1 + np.linalg.norm(c - anchor) / np.linalg.norm(self.size) * (4 if self.hint is not None else 1))
                     for c, s in geometry]
            chosen = int(np.argmax(score))
        else:
            distance = [np.linalg.norm(c - self.center) / self.scale for c, _ in geometry]
            similar = [0.6 < s / self.scale < 1.6 for _, s in geometry]
            lost = 0.0 if self.lost_since is None else t_s - self.lost_since
            gate = min(2.5, 0.8 + lost)
            inside = sorted((d, i) for i, d in enumerate(distance) if d <= gate and similar[i])
            if not inside:
                # Otra persona (o salto): no se adopta. Se recupera solo si es única y de tamaño similar.
                if len(poses) == 1 and similar[0] and lost > 1.0:
                    chosen = 0
                else:
                    if self.lost_since is None:
                        self.lost_since = t_s
                    return -1, True
            elif len(inside) > 1 and inside[1][0] < max(0.25, inside[0][0] * 1.5):
                return -1, True
            else:
                chosen = inside[0][1]
        self.center, self.scale = geometry[chosen]
        self.lost_since = None
        return chosen, False


class HandAssociator:
    def __init__(self, size: tuple[int, int], label_is_anatomical: bool, allow_label_only: bool):
        self.size = np.array(size, float)
        self.label_is_anatomical = label_is_anatomical
        self.allow_label_only = allow_label_only
        self.previous: list[tuple[np.ndarray, float] | None] = [None, None]
        self.label_agree = 0
        self.label_disagree = 0

    def side_of_label(self, label: str) -> int:
        side = 0 if label == "Left" else 1
        return side if self.label_is_anatomical else 1 - side

    def wrists(self, pose) -> list[tuple[np.ndarray, float] | None]:
        """Por lado: (muñeca en px, radio de aceptación) si la muñeca corporal es fiable."""
        result: list = [None, None]
        if pose is None:
            return result
        px = pose.xy * self.size
        shoulder_width = np.linalg.norm(px[11] - px[12])
        for side in (0, 1):
            wrist, elbow = px[POSE_WRIST[side]], px[POSE_ELBOW[side]]
            visibility = pose.visibility[POSE_WRIST[side]]
            if np.isfinite(visibility) and visibility < MIN_WRIST_VISIBILITY:
                continue
            if not np.all((wrist >= -0.05 * self.size) & (wrist <= 1.05 * self.size)):
                continue
            forearm = max(np.linalg.norm(wrist - elbow), 0.4 * shoulder_width)
            result[side] = (wrist, float(max(0.6 * forearm, 0.04 * self.size[0])))
        return result

    @staticmethod
    def hand_size(points: np.ndarray) -> float:
        return float(max(np.linalg.norm(points - points[0], axis=1).max(), 4.0))

    def deduplicate(self, detections: list) -> list:
        kept: list = []
        for det in sorted(detections, key=lambda d: (d.source != "full", -d.score)):
            points = det.xy * self.size
            if all(np.linalg.norm(points.mean(axis=0) - (k.xy * self.size).mean(axis=0))
                   > 0.4 * self.hand_size(k.xy * self.size) for k in kept):
                kept.append(det)
        return kept

    def assign(self, detections: list, pose, pose_present: bool, t_s: float) -> list:
        """Devuelve [(detección, método) | None] para [izquierda, derecha]. No muta el estado."""
        wrists = self.wrists(pose)
        options: list[list[tuple[float, int]]] = [[], []]  # (coste, método) por lado y detección
        for side in (0, 1):
            previous = self.previous[side]
            if previous and t_s - previous[1] > TEMPORAL_MEMORY_S:
                previous = None
            for det in detections:
                root = det.xy[0] * self.size
                mismatch = 0.2 * det.score if self.side_of_label(det.label) != side else 0.0
                cost, method = np.inf, ASSIGN_NONE
                if wrists[side]:
                    wrist, gate = wrists[side]
                    distance = np.linalg.norm(root - wrist) / gate
                    if distance <= 1.0:
                        cost, method = distance + mismatch, ASSIGN_WRIST
                        if previous:
                            cost += 0.5 * min(1.0, np.linalg.norm(root - previous[0]) / gate)
                        else:
                            cost += 0.25
                elif previous and np.linalg.norm(root - previous[0]) <= 1.5 * self.hand_size(det.xy * self.size):
                    cost = 1.0 + np.linalg.norm(root - previous[0]) / self.hand_size(det.xy * self.size) + mismatch
                    method = ASSIGN_TEMPORAL
                elif self.allow_label_only and not pose_present and det.score >= 0.8 \
                        and self.side_of_label(det.label) == side:
                    cost, method = 3.0 - det.score, ASSIGN_LABEL
                options[side].append((float(cost), method))
        best, best_key = [None, None], (0, 0.0)
        indices = [None, *range(len(detections))]
        for pair in itertools.product(indices, indices):
            if pair[0] is not None and pair[0] == pair[1]:
                continue
            chosen = [(side, i) for side, i in enumerate(pair) if i is not None]
            if any(not np.isfinite(options[s][i][0]) for s, i in chosen):
                continue
            key = (len(chosen), -sum(options[s][i][0] for s, i in chosen))
            if key > best_key:
                best_key = key
                best = [None if i is None else (detections[i], options[s][i][1]) for s, i in enumerate(pair)]
        return best

    def commit(self, assigned: list, t_s: float) -> None:
        for side, item in enumerate(assigned):
            if not item:
                continue
            det, method = item
            self.previous[side] = (det.xy[0] * self.size, t_s)
            if method == ASSIGN_WRIST and det.score >= 0.8:
                if self.side_of_label(det.label) == side:
                    self.label_agree += 1
                else:
                    self.label_disagree += 1


def wrist_roi(pose, side: int, size: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """Recorte cuadrado (x, y, ancho, alto) centrado algo más allá de la muñeca."""
    px = pose.xy * np.array(size, float)
    visibility = pose.visibility[POSE_WRIST[side]]
    if np.isfinite(visibility) and visibility < MIN_WRIST_VISIBILITY:
        return None
    wrist, elbow = px[POSE_WRIST[side]], px[POSE_ELBOW[side]]
    forearm = max(np.linalg.norm(wrist - elbow), 0.4 * np.linalg.norm(px[11] - px[12]))
    center = wrist + (wrist - elbow) * 0.3
    half = max(48.0, forearm * 0.8)
    x0, y0 = np.floor(np.maximum(center - half, 0)).astype(int)
    x1, y1 = np.ceil(np.minimum(center + half, size)).astype(int)
    if x1 - x0 < 32 or y1 - y0 < 32:
        return None
    return int(x0), int(y0), int(x1 - x0), int(y1 - y0)


def crop_to_frame(det, roi: tuple[int, int, int, int], size: tuple[int, int]):
    """Convierte una detección normalizada al recorte en normalizada al cuadro completo."""
    x, y, width, height = roi
    det.source = "roi"
    det.xy = (det.xy * np.array([width, height], np.float32) + np.array([x, y], np.float32)) \
        / np.array(size, np.float32)
    det.z = det.z * (width / size[0])  # z usa la escala horizontal de la imagen de entrada
    return det
