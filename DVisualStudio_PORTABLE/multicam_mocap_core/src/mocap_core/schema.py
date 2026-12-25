"""Carga y validación de los esquemas JSON del contrato."""
from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources

from jsonschema import Draft202012Validator

from .errors import MocapError


@lru_cache
def validator(name: str) -> Draft202012Validator:
    text = resources.files("mocap_core").joinpath(f"schemas/{name}.schema.json").read_text(encoding="utf-8")
    return Draft202012Validator(json.loads(text))


def validate(data: object, name: str) -> None:
    error = next(iter(validator(name).iter_errors(data)), None)
    if error:
        where = "/".join(str(p) for p in error.absolute_path) or "<raíz>"
        raise MocapError("SCHEMA_INVALID", f"{name}: {where}: {error.message}"[:500])
