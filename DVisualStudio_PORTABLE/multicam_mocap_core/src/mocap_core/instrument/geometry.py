"""Geometría de cuerdas y trastes en ejes locales del instrumento.

X: cejuela -> puente. Z: normal a la superficie, hacia fuera (lado de las cuerdas). Y = Z x X.
Para un diestro, +Y apunta al suelo en posición de tocar, hacia la cuerda 1 (aguda).
Cuerda 6 = grave, cuerda 1 = aguda, siempre por número y no por posición en un array.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..errors import MocapError
from ..paths import read_json
from ..reconstruction.orientation import basis
from ..schema import validate

DEFAULT_NUT_SPACING, DEFAULT_BRIDGE_SPACING = 0.0073, 0.0105


def _err(message: str, code: str = "INSTRUMENT_INVALID") -> MocapError:
    return MocapError(code, message, stage="instrument", recoverable=True)


class Instrument:
    def __init__(self, profile: dict):
        validate(profile, "instrument_profile")
        self.profile = profile
        self.length = float(profile["scale_length_m"])
        self.nut, self.bridge = (np.asarray(profile[k], float) for k in ("nut_local", "bridge_local"))
        span = self.bridge - self.nut
        if abs(np.linalg.norm(span) - self.length) > 0.005:
            raise _err("nut_local y bridge_local no coinciden con scale_length_m")
        if span[0] / np.linalg.norm(span) < 0.9998:
            raise _err("El eje X local debe ir de la cejuela al puente")
        self.sign = 1.0 if profile["handedness"] == "right" else -1.0
        self.nut_spacing = profile["nut_string_spacing_m"] or DEFAULT_NUT_SPACING
        self.bridge_spacing = profile["bridge_string_spacing_m"] or DEFAULT_BRIDGE_SPACING
        self.pluck_x = self.length - float(profile.get("pluck_distance_from_bridge_m", 0.14))
        self.warnings = []
        if profile["measurement_status"] != "measured":
            self.warnings.append("Dimensiones de ejemplo: mida su instrumento para que los contactos sean fiables")
        if not profile["nut_string_spacing_m"] or not profile["bridge_string_spacing_m"]:
            self.warnings.append("Separación entre cuerdas supuesta (7,3 mm en cejuela, 10,5 mm en puente)")

    @classmethod
    def load(cls, path: str | Path) -> "Instrument":
        return cls(read_json(Path(path)))

    def fret_x(self, fret: int) -> float:
        return self.length * (1 - 2 ** (-fret / 12))

    def string_y(self, string: int, x: float) -> float:
        spacing = self.nut_spacing + (self.bridge_spacing - self.nut_spacing) * np.clip(x / self.length, 0, 1)
        return self.sign * (3.5 - string) * spacing

    def string_point(self, string: int, x: float) -> np.ndarray:
        return self.nut + np.array([x, self.string_y(string, x), 0.0])

    def press_point(self, string: int, fret: int) -> np.ndarray:
        """Junto al traste, del lado de la cejuela."""
        if fret < 1:
            raise _err("El traste 0 es cuerda al aire: no se presiona")
        width = self.fret_x(fret) - self.fret_x(fret - 1)
        margin = min(float(self.profile.get("fret_margin_m", 0.008)), 0.4 * width)
        return self.string_point(string, self.fret_x(fret) - margin)

    def over_board(self, local: np.ndarray) -> bool:
        x, y, _ = local - self.nut
        return bool(-0.02 <= x <= self.length + 0.02 and abs(y) <= 3.2 * self.bridge_spacing)


def pose_from_axes(nut, bridge, normal, instrument: Instrument) -> np.ndarray:
    """4x4 instrumento -> padre a partir de cejuela, puente (dirección) y normal."""
    nut, bridge, normal = (np.asarray(v, float) for v in (nut, bridge, normal))
    frame = basis(bridge - nut, normal)  # columnas X, Z, X×Z = -Y
    if not np.isfinite(frame).all():
        raise _err("Cejuela, puente y normal son degenerados")
    r = np.stack([frame[:, 0], -frame[:, 2], frame[:, 1]], axis=1)
    matrix = np.eye(4)
    matrix[:3, :3], matrix[:3, 3] = r, nut - r @ instrument.nut
    return matrix
