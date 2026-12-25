"""Exportar/importar configuración (TOML) y aplicarla a una sesión sin tocar sus datos."""
from __future__ import annotations

import json
import tomllib
from pathlib import Path

from .config import load_config
from .errors import MocapError
from .paths import atomic_open, write_json


def _value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)  # cadena TOML básica válida
    return repr(value)


def to_toml(config: dict) -> str:
    lines: list[str] = []
    for section, values in config.items():
        if section == "cameras":
            continue
        lines.append(f"[{section}]")
        lines += [f"{k} = {_value(v)}" for k, v in values.items() if not isinstance(v, dict)]
        for key, table in values.items():
            if isinstance(table, dict):
                for name, item in table.items():
                    lines.append(f"\n[{section}.{key}.{name}]")
                    lines += [f"{k} = {_value(v)}" for k, v in item.items()]
        lines.append("")
    for camera in config.get("cameras", []):
        lines.append("[[cameras]]")
        lines += [f"{k} = {_value(v)}" for k, v in camera.items()]
        lines.append("")
    return "\n".join(lines)


def write_config(config: dict, path: Path) -> None:
    with atomic_open(Path(path), "w") as fh:
        fh.write(to_toml(config))


def read_partial(source: str | Path | dict) -> dict:
    """Solo las claves presentes en el archivo (ya validadas)."""
    if not isinstance(source, dict):
        try:
            with open(source, "rb") as fh:
                source = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise MocapError("CONFIG_INVALID", f"No se pudo leer la configuración: {exc}", stage="config") from exc
    load_config(source)
    return source


def apply_to_session(session, source: str | Path | dict) -> dict:
    """Fusiona las claves del archivo sobre la configuración de la sesión. No cambia cámaras ni capturas."""
    partial = read_partial(source)
    merged = session.config
    for section, values in partial.items():
        if section in ("cameras", "capture", "project"):
            continue
        merged[section] = {**merged.get(section, {}), **values}
    merged = load_config(merged)
    write_json(session.dir / "config_resolved.json", merged)
    return merged
