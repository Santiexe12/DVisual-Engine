"""Invariantes de la tanda C que no necesitan Blender."""
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from character_core import classification
from character_core.errors import CoreError
from character_core.materials import controls
from character_core.materials import library as materials
from character_core.model_import import copy_model
from character_core.workers.naming import bone_region, tokens

STARTER = materials.HERE / "starter"


def code_of(function, *args, **kwargs):
    with pytest.raises(CoreError) as info:
        function(*args, **kwargs)
    return info.value.code


def role(name, regions=None, position=None, **extra):
    return classification.classify({"object_name": name, "regions": regions, "position": position, **extra})


def test_names_are_tokens_not_substrings():
    assert tokens("MetalShirt_Button.001") == ["metal", "shirt", "button"]
    assert role("metal_shirt_button")["role"] != "upper_clothes"
    assert role("Hairpin")["role"] == role("Chairman")["role"] == "unknown"  # contienen "hair", no son la palabra
    assert role("Pantalón_azul")["role"] == "lower_clothes"
    assert [bone_region(n) for n in ("mixamorig:LeftHandIndex1", "mixamorig:LeftUpLeg", "ball_l", "J_Bip_C_Head")] \
        == ["hands", "legs", "feet", "head"]


def test_confidence_needs_independent_evidence():
    torso = {"torso": 0.7, "arms": 0.3}
    assert role("Shirt")["confidence"] == "medium"  # un nombre solo nunca basta
    both = role("Shirt", torso)
    assert both["role"] == "upper_clothes" and both["confidence"] == "high" and not both["requires_review"]
    assert role("Object_7", torso)["role"] == "unknown" and role("Object_7", torso)["candidates"]
    wrong = role("Hat", {"feet": 1.0})
    assert wrong["role"] == "unknown" and any(e["type"] == "conflict" for e in wrong["evidence"])
    assert role("Body", whole_model=True)["role"] == "unknown"
    strict = classification.classify({"object_name": "Shirt", "regions": torso}, {"min_high_score": 0.95})
    assert strict["confidence"] == "medium"


def test_map_names():
    names = {"Wood_BaseColor.png": "base_color", "x_1K-JPG_Color.jpg": "base_color", "a_nor_gl_1k.jpg": "normal",
             "a_NormalDX.jpg": "normal", "metal_plate_rough.png": "roughness", "Metal049A_1K-JPG_Metalness.jpg": "metallic",
             "cloth_AmbientOcclusion.jpg": "ao", "cloth_ao.png": "ao", "x_Displacement.png": "displacement",
             "x_glossiness.png": "gloss", "foto_vacaciones.png": None,
             "camisa_metal.png": None, "color_de_fondo.png": None}
    assert {n: materials.map_kind(n) for n in names} == names


def clone(tmp_path: Path, rename: dict) -> Path:
    source = next(p for p in STARTER.iterdir() if "vaquero" in p.name)
    folder = tmp_path / "maps"
    folder.mkdir()
    for path in source.glob("*.jpg"):
        kind = next(k for k in ("Color", "NormalGL", "Roughness") if path.stem.endswith(k))
        if rename.get(kind, kind):
            shutil.copy(path, folder / f"tela_{rename.get(kind, kind)}.jpg")
    return folder


def test_ambiguous_materials_ask_instead_of_guessing(tmp_path):
    options = {"category": "denim", "license_id": "CC0-1.0", "library": tmp_path / "lib"}
    folder = clone(tmp_path, {"NormalGL": "Normal", "Roughness": "Gloss"})
    assert code_of(materials.import_material, folder, **options) == "CONFIRMATION_REQUIRED"
    options["normal_convention"] = "directx_minus_y"
    assert code_of(materials.import_material, folder, **options) == "CONFIRMATION_REQUIRED"
    (folder / "vacaciones.png").write_bytes(b"no es imagen")
    done = materials.import_material(folder, gloss_is_inverse_roughness=True, **options)
    maps = done["material"]["maps"]
    assert maps["roughness"]["invert"] and maps["normal"]["convention"] == "directx_minus_y"
    assert maps["base_color"]["color_space"] == "sRGB" and maps["normal"]["color_space"] == "Non-Color"
    assert done["ignored_files"] == ["vacaciones.png"] and done["material"]["tile_size_estimated"]
    assert code_of(materials.import_material, folder, category="denim", gloss_is_inverse_roughness=True,
                   normal_convention="directx_minus_y") == "ASSET_LICENSE_UNKNOWN"
    (folder / "tela_Color.jpg").write_bytes(b"roto")
    assert code_of(materials.import_material, folder, gloss_is_inverse_roughness=True, **options) == "ASSET_CORRUPT"
    (folder / "material.json").write_text(json.dumps({"maps": {"base_color": "falta.png"}}))
    assert code_of(materials.import_material, folder, **options) == "MATERIAL_MAP_MISSING"
    with zipfile.ZipFile(tmp_path / "evil.zip", "w") as bundle:
        bundle.writestr("../fuera_color.png", "x")
    assert code_of(materials.import_material, tmp_path / "evil.zip", **options) == "ASSET_CORRUPT"


def test_catalog_declares_what_is_real(tmp_path, monkeypatch):
    monkeypatch.setenv("CHARACTER_CORE_HOME", str(tmp_path))
    items = materials.list_materials(size=200)["items"]
    installed = [i for i in items if i["installed"]]
    assert {i["category"] for i in installed} >= set(materials.CATEGORIES) - {"other"}
    real = {i["category"] for i in installed if i["source_type"] == "scanned_pbr"}
    assert real == {"fabric", "denim", "wool", "leather"}
    for item in installed:
        assert bool(item["maps"]) == (item["source_type"] != "parametric") and item["license"]
        if item["maps"]:
            materials.verify(item, Path(item["path"]))
            assert item["source_url"] and item["transforms"]
    assert all(i["url"].startswith("https://") for i in items if not i["installed"])
    archive = tmp_path / "x.zip"
    archive.write_bytes(b"otro contenido")
    assert code_of(materials.install_pack, "ambientcg-metal049a", archive) == "ASSET_CORRUPT"


def test_controls_only_offer_what_changes_the_material():
    denim = materials.spec_of(next(r for r, _ in materials.catalog().values() if r["category"] == "denim" and r["maps"]))
    plain = materials.spec_of(materials.parametric()["basic-cotton"])
    for spec, values in ((plain, {"relief": 50}), (plain, {"detail_size_cm": 5}), (denim, {"wear": 10}),
                         (denim, {"roughness": 0.5}), (denim, {"gloss": 101}), (denim, {"color": "rojo"}),
                         (denim, {"color_mode": "recolor"}), (denim, {"brillo": 1})):
        assert code_of(controls.validate, spec, values) == "CONTROL_INVALID"
    dull, shiny = (controls.resolve(denim, controls.validate(denim, {"gloss": g})) for g in (0, 100))
    assert (dull["roughness_target"], shiny["roughness_target"]) == (1.0, 0.55)  # una tela no llega a espejo
    assert shiny["metallic"] is None and controls.srgb_to_linear("#ff8000")[1] == pytest.approx(0.2158605, abs=1e-6)


def test_model_copy_stays_inside_its_folder(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "m.obj").write_text("mtllib m.mtl\nv 0 0 0\n")
    (folder / "m.mtl").write_text("newmtl a\nmap_Kd ausente.png\n")
    copied = copy_model(folder / "m.obj", tmp_path / "out")
    assert copied["files"] == ["m.mtl", "m.obj"] and copied["missing"] == ["ausente.png"]
    (folder / "m.mtl").write_text("newmtl a\nmap_Kd ../../secreto.png\n")
    assert code_of(copy_model, folder / "m.obj", tmp_path / "out2") == "ASSET_CORRUPT"
