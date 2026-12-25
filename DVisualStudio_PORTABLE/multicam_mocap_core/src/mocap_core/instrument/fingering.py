"""Digitaciones de referencia, editables. Nunca se deducen ni se aplican sin pedirlo."""
from __future__ import annotations

from ..errors import MocapError

# cuerda 6 -> cuerda 1; None = no tocar, 0 = al aire
SHAPES = {
    "C": [None, 3, 2, 0, 1, 0], "G": [3, 2, 0, 0, 0, 3], "Am": [None, 0, 2, 2, 1, 0], "Em": [0, 2, 2, 0, 0, 0],
    "Dm": [None, None, 0, 2, 3, 1], "F": [1, 3, 3, 2, 1, 1], "D": [None, None, 0, 2, 3, 2],
}
FINGERINGS = {  # (dedo, cuerda, traste); la cejilla es un contacto extendido del índice
    "C": [("ring", 5, 3), ("middle", 4, 2), ("index", 2, 1)],
    "G": [("middle", 6, 3), ("index", 5, 2), ("ring", 1, 3)],
    "Am": [("middle", 4, 2), ("ring", 3, 2), ("index", 2, 1)],
    "Em": [("middle", 5, 2), ("ring", 4, 2)],
    "Dm": [("middle", 3, 2), ("ring", 2, 3), ("index", 1, 1)],
    "F": [("index", (6, 1), 1), ("ring", 5, 3), ("pinky", 4, 3), ("middle", 3, 2)],
    "D": [("index", 3, 2), ("ring", 2, 3), ("middle", 1, 2)],
}


def reference(chord: str, hand: str) -> list[dict]:
    if chord not in FINGERINGS:
        raise MocapError("ANNOTATION_INVALID", f"Sin digitación de referencia para {chord}: indique finger_contacts",
                         stage="instrument", recoverable=True)
    out = []
    for finger, string, fret in FINGERINGS[chord]:
        item = {"hand": hand, "finger": finger, "fret": fret}
        item.update({"barre_strings": list(string)} if isinstance(string, tuple) else {"string": string})
        out.append(item)
    return out
