"""E.3: entradas no confiables y ausencia de ejecución/deserialización insegura."""
import re
from pathlib import Path

import pytest

from mocap_core.api import MocapCore
from mocap_core.errors import MocapError
from mocap_core.paths import safe_join

SOURCE = Path(__file__).parents[1] / "src"


def test_hostile_inputs_are_rejected_with_clear_errors(tmp_path):
    core = MocapCore(tmp_path / "s")
    broken = tmp_path / "roto; rm -rf x.mp4"
    broken.write_bytes(b"\x00" * 5000)
    info = core.import_videos([broken])
    assert info["job_state"] == "failed" and info["error"]["code"] and info["error"]["message"]
    script = tmp_path / "rig.py"
    script.write_text("raise SystemExit", "utf-8")
    with pytest.raises(MocapError):
        core.inspect_rig(script)
    for path in ("../fuera", "/etc/passwd", "a/../../fuera"):
        with pytest.raises(MocapError):
            safe_join(tmp_path, path)


def test_no_unsafe_calls_or_network_listeners_in_source():
    forbidden = re.compile(r"(?<![\w.])(eval|exec)\(|shell=True|os\.system\(|import pickle|allow_pickle=True|"
                           r"extractall\(|^import socket|\.listen\(|HTTPServer", re.M)
    hits = [f"{p.name}: {m.group()}" for p in SOURCE.rglob("*.py") for m in forbidden.finditer(p.read_text("utf-8"))]
    assert not hits
