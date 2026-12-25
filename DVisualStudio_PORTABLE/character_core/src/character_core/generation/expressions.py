"""Expresiones compuestas con las unidades de expresión incluidas en MPFB2 (se cargan como shape keys)."""
from __future__ import annotations

from ..errors import CoreError

_BOTH = lambda name, weight: {name.format("left"): weight, name.format("right"): weight}  # noqa: E731

EXPRESSIONS = {
    "neutral": {"labels": {"es": "Neutral", "en": "Neutral"}, "units": {}},
    "smile": {"labels": {"es": "Sonrisa", "en": "Smile"},
              "units": {"mouth-corner-puller": 1.0, "mouth-elevation": 0.3, **_BOTH("eye-{}-slit", 0.25)}},
    "surprise": {"labels": {"es": "Sorpresa", "en": "Surprise"},
                 "units": {**_BOTH("eyebrows-{}-up", 1.0), **_BOTH("eye-{}-opened-up", 0.8), "mouth-open": 0.6}},
    "frown": {"labels": {"es": "Ceño fruncido", "en": "Frown"},
              "units": {**_BOTH("eyebrows-{}-down", 1.0), "mouth-depression": 0.6}},
    "blink": {"labels": {"es": "Ojos cerrados", "en": "Eyes closed"}, "units": _BOTH("eye-{}-closure", 1.0)},
    "mouth_open": {"labels": {"es": "Boca abierta", "en": "Mouth open"}, "units": {"mouth-open": 1.0}},
}


def resolve(expression: dict, race: dict) -> list[list]:
    """[[ruta relativa, peso]] repartiendo cada unidad según la mezcla de forma base."""
    definition = EXPRESSIONS.get(expression.get("id"))
    intensity = expression.get("intensity", 1.0)
    if definition is None or isinstance(intensity, bool) or not isinstance(intensity, (int, float)) \
            or not 0.0 <= intensity <= 1.0:
        raise CoreError("INVALID_INPUT", "Expresión desconocida o intensidad fuera de 0..1",
                        f"Disponibles: {', '.join(EXPRESSIONS)}")
    return [[f"expression/units/{origin}/{unit}.target.gz", weight * intensity * share]
            for unit, weight in definition["units"].items() for origin, share in race.items()
            if weight * intensity * share > 1e-4]
