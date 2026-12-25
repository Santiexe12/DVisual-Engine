"""Validación de anotaciones y conversión a ventanas de contacto. Intervalos [start_s, end_s)."""
from __future__ import annotations

from ..errors import MocapError
from ..schema import validate
from .fingering import reference


def _err(message: str, index: int) -> MocapError:
    return MocapError("ANNOTATION_INVALID", f"Evento {index}: {message}", stage="instrument", recoverable=True)


def check(data: dict, profile: dict) -> None:
    validate(data, "annotations")
    fretting = "left" if profile["handedness"] == "right" else "right"
    holds = []
    for i, event in enumerate(data["events"]):
        if "start_s" in event and not event["start_s"] < event["end_s"]:
            raise _err("start_s debe ser menor que end_s", i)
        if event["type"] == "chord_hold":
            contacts = event.get("finger_contacts")
            if contacts is None and event.get("use_reference"):
                contacts = reference(event.get("chord", ""), fretting)
            if not contacts:
                raise _err("indique finger_contacts, o use_reference=true con un acorde conocido", i)
            fingers = [(c["hand"], c["finger"]) for c in contacts]
            if len(set(fingers)) != len(fingers):
                raise _err("un dedo no puede ocupar dos puntos; use barre_strings para la cejilla", i)
            for c in contacts:
                if ("string" in c) == ("barre_strings" in c):
                    raise _err("cada contacto lleva string o barre_strings", i)
                if c["finger"] == "thumb" and "barre_strings" in c:
                    raise _err("la cejilla se modela con un dedo, no con el pulgar", i)
            for a, b, hands in holds:
                if event["start_s"] < b and a < event["end_s"] and hands & {c["hand"] for c in contacts}:
                    raise _err("dos chord_hold de la misma mano se solapan", i)
            holds.append((event["start_s"], event["end_s"], {c["hand"] for c in contacts}))


def contacts_of(event: dict, profile: dict) -> list[dict]:
    fretting = "left" if profile["handedness"] == "right" else "right"
    return event.get("finger_contacts") or reference(event["chord"], fretting)
