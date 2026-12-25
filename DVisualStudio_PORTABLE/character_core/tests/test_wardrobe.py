"""Invariantes de la tanda B que no necesitan Blender."""
import shutil
import zipfile
from pathlib import Path

import pytest

from character_core.errors import CoreError
from character_core.generation import expressions, variation, wardrobe
from character_core.generation.controls import CONTROLS, defaults, merge, recipe

SOCKS = Path(__file__).parent / "data" / "socks"


def code_of(function, *args, **kwargs):
    with pytest.raises(CoreError) as info:
        function(*args, **kwargs)
    return info.value.code


def clone(folder: Path, old: str = "", new: str = "") -> Path:
    shutil.copytree(SOCKS, folder)
    mhclo = folder / "better_socks_low.mhclo"
    if old:
        text = mhclo.read_text()
        assert old in text
        mhclo.write_text(text.replace(old, new))
    return mhclo


def test_variation_is_reproducible_and_bounded():
    first = variation.randomize(defaults(), 7, 1.0)
    assert first == variation.randomize(defaults(), 7, 1.0) != variation.randomize(defaults(), 8, 1.0)
    assert recipe(merge(defaults(), first))  # dentro de límites
    head_only = variation.randomize(defaults(), 7, 1.0, ["head"])
    assert head_only and all(CONTROLS[c]["category"] == "head" and first[c] == v for c, v in head_only.items())
    assert first["apparent_age"] >= 0.5
    assert expressions.resolve({"id": "smile", "intensity": 1.0}, {"asian": 0.5, "caucasian": 0.5})
    assert code_of(expressions.resolve, {"id": "nada", "intensity": 1.0}, {}) == "INVALID_INPUT"


def test_library_rejects_unsafe_or_unlicensed(tmp_path):
    library = tmp_path / "lib"
    for name, old, new, expected in (
            ("nolicense", "# license: CC0", "# sin datos", "ASSET_LICENSE_UNKNOWN"),
            ("noncommercial", "# license: CC0", "# license: CC-BY-NC", "ASSET_LICENSE_UNKNOWN"),
            ("agpl", "# license: CC0", "# license AGPL3", "ASSET_LICENSE_UNKNOWN"),
            ("otherbase", "basemesh hm08", "basemesh hm09", "UNSUPPORTED_TOPOLOGY"),
            ("escape", "obj_file better_socks_low.obj", "obj_file ../../x.obj", "ASSET_CORRUPT")):
        mhclo = clone(tmp_path / name, old, new)
        if expected == "ASSET_LICENSE_UNKNOWN":
            material = mhclo.with_suffix(".mhmat")
            material.write_text(material.read_text().replace("license CC0", "author x"))
        assert code_of(wardrobe.import_mhclo, mhclo, library=library) == expected, name
    assert not library.exists()
    private = wardrobe.import_mhclo(tmp_path / "nolicense" / "better_socks_low.mhclo", private=True, library=library)
    assert private["license"] == "user-private" and not private["redistributable"]
    with zipfile.ZipFile(tmp_path / "evil.zip", "w") as bundle:
        bundle.writestr("clothes/../../evil.mhclo", "x")
    assert code_of(wardrobe.import_pack, tmp_path / "evil.zip", library=library) == "ASSET_CORRUPT"


def test_pack_import_and_project_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("CHARACTER_CORE_HOME", str(tmp_path / "home"))
    clone(tmp_path / "pack" / "clothes" / "socks")
    with zipfile.ZipFile(tmp_path / "pack.zip", "w") as bundle:
        for path in (tmp_path / "pack").rglob("*"):
            bundle.write(path, path.relative_to(tmp_path / "pack"))
    report = wardrobe.import_pack(tmp_path / "pack.zip")
    assert [r["slot"] for r in report["imported"]] == ["footwear"] and not report["rejected"]
    found = wardrobe.list_assets(filters={"slot": "footwear"})
    assert found["total"] == 1
    assert wardrobe.import_pack(tmp_path / "pack.zip")["imported"] and \
        wardrobe.list_assets(filters={"slot": "footwear"})["total"] == 1  # reimportar no duplica
    asset_id = found["items"][0]["id"]
    record = wardrobe.copy_to_project(asset_id, tmp_path / "project")
    (tmp_path / "project" / "assets" / asset_id / record["mesh"]).write_text("v 0 0 0")
    assert code_of(wardrobe.copy_to_project, asset_id, tmp_path / "project") == "ASSET_CORRUPT"
