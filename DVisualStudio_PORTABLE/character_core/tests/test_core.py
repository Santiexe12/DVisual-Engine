"""Invariantes que no necesitan Blender."""
import json
import os
import zipfile

import pytest

from character_core.backend.install import install
from character_core.errors import CoreError
from character_core.generation.controls import CONTROLS, defaults, merge, recipe
from character_core.generation.presets import PRESETS


def code_of(function, *args):
    with pytest.raises(CoreError) as info:
        function(*args)
    return info.value.code


def test_controls_reject_without_clipping():
    for bad in ({"muscle": 1.01}, {"muscle": float("nan")}, {"muscle": True}, {"nose": 1}, {"apparent_age": 0.3}):
        assert code_of(merge, defaults(), bad) == "CONTROL_INVALID"
    assert code_of(recipe, merge(defaults(), {"shape_african": 0, "shape_asian": 0, "shape_caucasian": 0}))
    for preset in PRESETS.values():
        recipe(merge(defaults(), preset["values"]))
    assert all(c["labels"]["es"] and c["available"] for c in CONTROLS.values())


def test_two_projects_isolated_and_no_overwrite(core, tmp_path):
    first, second = core.create_project(tmp_path / "a"), core.create_project(tmp_path / "b", seed=7)
    assert first["project_id"] != second["project_id"] and first["revision"] == 0
    before = (tmp_path / "a" / "project.json").read_bytes()
    assert code_of(core.create_project, tmp_path / "a") == "PROJECT_EXISTS"
    assert code_of(core.create_project, tmp_path / "c", "nadie") == "INVALID_INPUT"
    assert (tmp_path / "a" / "project.json").read_bytes() == before and not (tmp_path / "c").exists()
    auto = core.create_project()
    assert core.open_project(auto["project_id"])["path"].endswith(auto["project_id"])
    assert code_of(core.measure_character, tmp_path / "a") == "NOTHING_GENERATED"
    assert code_of(core.export_character, tmp_path / "a") == "NOTHING_GENERATED"


def test_missing_backend_is_not_success(core, tmp_path, monkeypatch):
    core.config["backend"]["blender_executable"] = str(tmp_path / "no-existe" / "blender")
    core.create_project(tmp_path / "p")
    assert code_of(core.create_human, tmp_path / "p") == "DEPENDENCY_MISSING"
    report = core.doctor()
    assert not report["ready"] and report["blender"]["status"] == "not_installed" and report["suggestions"]
    assert core.open_project(tmp_path / "p")["revision"] == 0


def test_setup_rejects_tampered_or_dangerous_archives(tmp_path, monkeypatch):
    monkeypatch.setenv("CHARACTER_CORE_HOME", str(tmp_path / "home"))
    for name, entry in (("evil.zip", "x/src/mpfb/../../../evil.py"), ("other.zip", "x/src/mpfb/__init__.py")):
        with zipfile.ZipFile(tmp_path / name, "w") as bundle:
            bundle.writestr(entry, "pass")
        assert code_of(install, tmp_path / name) == "ASSET_CORRUPT"
    assert not (tmp_path / "evil.py").exists() and not (tmp_path / "home" / "blender_profile" / "extensions"
                                                        / "user_default" / "mpfb").exists()


def test_corrupt_project_is_reported(core, tmp_path):
    core.create_project(tmp_path / "p")
    data = json.loads((tmp_path / "p" / "project.json").read_text("utf-8"))
    data["active_snapshot"] = "../../x.blend"
    (tmp_path / "p" / "project.json").write_text(json.dumps(data), "utf-8")
    assert code_of(core.open_project, tmp_path / "p") == "PROJECT_CORRUPT"


@pytest.mark.skipif(os.name == "nt", reason="usa ejecutables de prueba con shebang")
def test_doctor_distinguishes_incompatible_and_broken(core, tmp_path):
    for name, body, expected in (("old", "echo 'Blender 3.6.0'", "incompatible"),
                                 ("broken", "exit 1", "installed_but_failed")):
        fake = tmp_path / name
        fake.write_text(f"#!/bin/sh\n{body}\n")
        fake.chmod(0o755)
        core.config["backend"]["blender_executable"] = str(fake)
        report = core.doctor()
        assert report["blender"]["status"] == expected and not report["ready"]
