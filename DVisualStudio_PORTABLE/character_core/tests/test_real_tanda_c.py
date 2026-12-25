"""Criterios C.8 con Blender y MPFB2 reales."""
import json
import os
from pathlib import Path

import numpy as np
import pytest

from character_core.errors import CoreError
from character_core.generation import wardrobe
from character_core.materials import library as materials
from test_real_tanda_b import SOCKS, asset, isolated_library, run  # noqa: F401  (isolated_library es autouse)

MODELS = Path(__file__).parent / "data" / "models"
PACK = os.environ.get("CHARACTER_CORE_SYSTEM_PACK")  # ZIP oficial de MakeHuman ya descargado


def material(category: str) -> str:
    return next(i for i, (r, _) in materials.catalog().items() if r["category"] == category and r["maps"])


def by_role(core, folder) -> dict:
    return {p["role"]: p for p in core.list_parts(folder)["parts"] if p["kind"] != "component"}


def load(core, folder) -> dict:
    revision = core.open_project(folder)["revision"]
    with np.load(folder / "revisions" / str(revision) / "mesh.npz") as data:
        return {k: data[k] for k in data.files}


def test_native_parts_and_materials(backend, core, tmp_path):
    folder = tmp_path / "p"
    core.create_project(folder)
    run(core, core.create_human(folder))
    socks_id = core.import_asset(SOCKS)["asset"]["id"]
    # dos ejemplares del mismo recurso parten del mismo material
    run(core, core.attach_asset(folder, socks_id, slot="accessory"))
    run(core, core.attach_asset(folder, socks_id))
    base = run(core, core.attach_asset(folder, asset("low-poly")))
    parts = by_role(core, folder)
    assert set(parts) == {"body_skin", "head_skin", "hands", "eyes", "footwear", "accessory", "skeleton"}
    assert all(p["source"] == "known_metadata" and p["score"] is None for p in parts.values())
    arrays, height = load(core, folder), core.measure_character(folder)["measurements"]["height_m"]
    assert parts["head_skin"]["bounds_m"][1][2] == pytest.approx(height, abs=0.02)
    assert parts["head_skin"]["bounds_m"][0][2] > 0.8 * height and len(arrays["faces_p-hands"]) == parts["hands"]["faces"]

    shoes, other = parts["footwear"]["part_id"], parts["accessory"]["part_id"]
    before = base["materials"][other]
    dull = run(core, core.apply_material(folder, shoes, material("denim"), {"gloss": 0}))["materials"][shoes]
    done = run(core, core.apply_material(folder, shoes, material("denim"),
                                         {"color": "#c08040", "gloss": 100, "relief": 150, "detail_size_cm": 5}))
    report, nodes = done["materials"][shoes], done["materials"][shoes]["nodes"]
    assert report["roughness_mean"] < dull["roughness_mean"] - 0.2 and report["metallic_mean"] == 0
    assert nodes["base_color"]["color_space"] == "sRGB" and nodes["base_color"]["factor"][2] < 0.06
    assert nodes["roughness"]["color_space"] == nodes["normal"]["color_space"] == "Non-Color"
    assert nodes["normal"]["factor"] == 1.5 and nodes["base_color"]["repeat"] == pytest.approx(
        5 * dull["nodes"]["base_color"]["repeat"], rel=1e-3)  # de 25 a 5 cm
    assert done["materials"][other] == before and report["faces"] == parts["footwear"]["faces"]

    # la cabeza es una subpieza del cuerpo: cambia sola
    head = run(core, core.apply_material(folder, "p-head", "original", {"color": "#ff0000"}))["materials"]
    assert head["p-head"]["faces"] == parts["head_skin"]["faces"]
    assert head["p-body"]["faces"] == parts["body_skin"]["faces"] - head["p-head"]["faces"]
    low, high = [-9, -9, 0], [9, 9, 0.5]
    run(core, core.define_region(folder, "p-body", "body_skin", box=low + high, label="Piernas"))
    region = next(p for p in core.list_parts(folder)["parts"] if p["kind"] == "region")
    assert region["label"] == "Piernas" and region["bounds_m"][1][2] < 0.6 and region["faces"] > 500
    run(core, core.apply_material(folder, region["part_id"], "basic-rubber"))

    for part, chosen in ((shoes, "p-body"), ("p-body", material("leather"))):
        with pytest.raises(CoreError):
            core.apply_material(folder, part, chosen)
    core.set_part_override(folder, shoes, "accessory")
    run(core, core.set_pose(folder, "knee_bend"))  # reconstruye: todo se conserva
    again = type(core)(core.config)  # otra sesión
    kept = {p["part_id"]: p for p in again.list_parts(folder)["parts"]}
    assert kept[shoes]["role"] == "accessory" and kept[shoes]["user_override"] == "accessory"
    assert kept[shoes]["material"]["values"]["color"] == "#c08040"
    assert kept[region["part_id"]]["material"]["applied"]["faces"] == region["faces"]
    assert core.verify_project(folder)["problems"] == []

    preview = run(core, core.get_preview(folder, {"image": True, "width": 96, "height": 128, "max_texture": 128}))
    names = preview["glb"]["materials"]
    assert {shoes, other, "p-body", "p-head", region["part_id"]} <= set(names)
    assert names[shoes]["textures"] == ["normalTexture", "baseColorTexture", "metallicRoughnessTexture"]
    assert preview["glb"]["bytes"] < 3_000_000 and (Path(preview["folder"]) / "preview.png").stat().st_size > 1000
    assert run(core, core.get_preview(folder, {"image": True, "width": 96, "height": 128, "max_texture": 128})) == preview

    run(core, core.remove_asset(folder, "i-" + shoes[2:]))
    listed = core.list_parts(folder)
    assert listed["stale_overrides"] == [shoes] and shoes not in core.open_project(folder)["material_assignments"]


def test_named_external_model(backend, core, tmp_path):
    folder = tmp_path / "named"
    created = core.import_character(MODELS / "named.glb", folder)
    result = run(core, created["job_id"])
    assert result["model_assessment"]["status"] == "human_candidate" and result["model"]["rig"]["bones"] == 53
    parts = by_role(core, folder)
    for role, confidence in (("body_skin", "medium"), ("outerwear", "high"), ("lower_clothes", "high"),
                             ("footwear", "high")):
        assert parts[role]["confidence"] == confidence and len(parts[role]["evidence"]) >= 2
    jacket, pants = parts["outerwear"]["part_id"], parts["lower_clothes"]["part_id"]
    red = run(core, core.apply_material(folder, jacket, "original", {"color": "#a01010"}))["materials"]
    assert set(red) == {jacket}  # el pantalón compartía ese material y sigue con el importado
    both = run(core, core.apply_material(folder, pants, material("denim")))["materials"]
    assert both[jacket]["nodes"]["base_color"] != both[pants]["nodes"]["base_color"]
    assert core.verify_project(folder)["problems"] == []
    glb = run(core, core.get_preview(folder))["glb"]
    assert "Mat_02" in glb["materials"] and "Shared_01" not in glb["materials"]
    capabilities = core.open_project(folder)["model_capabilities"]
    assert capabilities["material_edit"]["available"] and not capabilities["body_morphs"]["available"]
    with pytest.raises(CoreError, match="MODEL_NOT_PARAMETRIC"):
        core.set_height(folder, 1.8)
    with pytest.raises(CoreError, match="UV_INCOMPATIBLE"):
        core.apply_material(folder, parts["body_skin"]["part_id"], material("wool"))


def test_ambiguous_and_fused_models_stay_unknown(backend, core, tmp_path):
    folder = tmp_path / "ambiguous"
    run(core, core.import_character(MODELS / "ambiguous.glb", folder)["job_id"])
    parts = core.list_parts(folder)["parts"]
    assert {p["role"] for p in parts} == {"unknown"} and all(p["requires_review"] for p in parts)
    fixed = core.set_part_override(folder, parts[0]["part_id"], "body_skin")
    assert fixed["role"] == "body_skin" and fixed["inferred_role"] == "unknown"
    run(core, core.classify_parts(folder, {"min_medium_score": 0.3}))
    assert core.list_parts(folder)["parts"][0]["user_override"] == "body_skin"

    folder = tmp_path / "fused"
    result = run(core, core.import_character(MODELS / "fused.glb", folder)["job_id"])
    assert result["model_assessment"]["status"] == "undetermined"
    parts = core.list_parts(folder)["parts"]
    assert {p["role"] for p in parts} == {"unknown"}
    root = parts[0]
    assert any(e["type"] == "fused_mesh" for e in root["evidence"])
    run(core, core.define_region(folder, root["part_id"], "footwear", box=[-2, -2, -1, 2, 2, 0.1]))
    region = core.list_parts(folder)["parts"][-1]
    assert region["source"] == "user_override" and region["geometry_ref"]["topology_sha256"] == \
        root["geometry_ref"]["topology_sha256"]


def test_model_without_uv_or_human_evidence(backend, core, tmp_path):
    x, y, z = 1.0, 0.15, 0.15  # caja tumbada
    corners = [(a, b, c) for a in (-x, x) for b in (-y, y) for c in (-z, z)]
    faces = ((1, 2, 4, 3), (5, 7, 8, 6), (1, 5, 6, 2), (3, 4, 8, 7), (1, 3, 7, 5), (2, 6, 8, 4))
    (tmp_path / "box.obj").write_text("o Cosa\n" + "".join(f"v {a} {b} {c}\n" for a, b, c in corners)
                                      + "".join(f"f {' '.join(map(str, f))}\n" for f in faces))
    with pytest.raises(CoreError, match="INVALID_INPUT"):
        core.import_character(tmp_path / "box.obj", tmp_path / "x")
    folder = tmp_path / "box"
    result = run(core, core.import_character(tmp_path / "box.obj", folder, unit="m", up="Z")["job_id"])
    assert result["model_assessment"]["status"] == "not_human_candidate" and result["model"]["frame"]["source"] is None
    part = core.list_parts(folder)["parts"][0]
    with pytest.raises(CoreError, match="UV_INCOMPATIBLE"):
        core.apply_material(folder, part["part_id"], material("wool"))
    run(core, core.apply_material(folder, part["part_id"], "basic-metal"))
    done = run(core, core.apply_material(folder, part["part_id"], material("wool"), generate_uv=True))
    assert done["materials"][part["part_id"]]["generated_uv"]["method"] and core.verify_project(folder)["valid"]


def test_tanda_b_project_opens_and_gains_parts(backend, core, tmp_path):
    folder = tmp_path / "old"
    core.create_project(folder)
    run(core, core.create_human(folder))
    data = json.loads((folder / "project.json").read_text("utf-8"))
    for key in ("part_regions", "classification"):
        del data[key]
    data["schema_version"] = "1.1"
    (folder / "project.json").write_text(json.dumps(data), "utf-8")
    assert core.open_project(folder)["schema_version"] == "1.2"
    run(core, core.classify_parts(folder))
    assert "p-head" in {p["part_id"] for p in core.list_parts(folder)["parts"]}


@pytest.mark.skipif(not PACK, reason="defina CHARACTER_CORE_SYSTEM_PACK con el ZIP oficial de MakeHuman")
def test_official_pack_dresses_a_real_character(backend, core, tmp_path):
    installed = core.install_pack("makehuman-system-assets", PACK)
    assert len(installed["imported"]) == 55 and len(installed["materials"]) == 31
    ids = {r["name"].lower(): r["id"] for r, _ in wardrobe.catalog().values()}
    folder = tmp_path / "p"
    core.create_project(folder, preset="athletic")
    run(core, core.create_human(folder))
    for name in ("male_casualsuit05", "shoes01", "short02", "highpolyeyes"):
        result = run(core, core.attach_asset(folder, ids[name]))
    for report in result["assets"].values():
        assert (report["fit"] or {"status": "no_major_intersection_detected"})["status"] == \
            "no_major_intersection_detected" and report["weights"]["unweighted"] == 0
    parts = {p["role"]: p for p in core.list_parts(folder)["parts"]}
    assert {"body_skin", "eyes", "hair", "full_body_clothes", "footwear", "lower_clothes", "outerwear"} <= set(parts)
    pants, jacket = parts["lower_clothes"]["part_id"], parts["outerwear"]["part_id"]
    run(core, core.apply_material(folder, pants, material("denim")))
    run(core, core.apply_material(folder, jacket, "original", {"color": "#7a1f1f", "color_mode": "recolor"}))
    skin = next(m["id"] for m in installed["materials"] if m["id"].startswith("young-asian-female"))
    done = run(core, core.apply_material(folder, "p-body", skin, {"gloss": 60}))
    assert done["materials"]["p-body"]["nodes"]["base_color"]["size"] == [2048, 2048]
    assert done["materials"][pants]["faces"] == parts["lower_clothes"]["faces"]
    with pytest.raises(CoreError, match="UV_INCOMPATIBLE"):
        core.apply_material(folder, jacket, skin)
    heavy = run(core, core.set_controls(folder, {"build": 0.85}, core.open_project(folder)["revision"]))
    assert heavy["materials"][pants] == {**done["materials"][pants], "repeat": heavy["materials"][pants]["repeat"],
                                         "nodes": heavy["materials"][pants]["nodes"]}
    assert core.verify_project(folder)["problems"] == []
