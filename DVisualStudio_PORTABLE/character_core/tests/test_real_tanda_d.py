"""Criterios D.7 con Blender y MPFB2 reales. Cada exportación ya se reimporta y compara dentro del núcleo."""
import json
from pathlib import Path

import pytest

from character_core.errors import CoreError
from character_core.export import gltf_check
from character_core.generation import wardrobe
from character_core.paths import sha256_file
from test_real_tanda_b import SOCKS, asset, isolated_library, run  # noqa: F401  (isolated_library es autouse)
from test_real_tanda_c import MODELS, PACK, material

MORPHS = ["smile", "surprise", "frown", "blink", "mouth_open"]


def report_of(result) -> dict:
    return json.loads((Path(result["folder"]) / "export_report.json").read_text("utf-8"))


def test_native_export(backend, core, tmp_path):
    folder = tmp_path / "p"
    core.create_project(folder)
    run(core, core.create_human(folder))
    run(core, core.attach_asset(folder, core.import_asset(SOCKS)["asset"]["id"]))
    run(core, core.attach_asset(folder, asset("low-poly")))
    shoes = next(p["part_id"] for p in core.list_parts(folder)["parts"] if p["role"] == "footwear")
    run(core, core.apply_material(folder, shoes, material("denim"), {"detail_size_cm": 8}))
    run(core, core.set_expression(folder, "smile"))
    revision = core.open_project(folder)["revision"]
    source = {p: sha256_file(p) for p in (folder / "revisions" / str(revision)).iterdir()}

    before = run(core, core.analyze_character(folder, "mobile_light"))
    assert before["audit"]["triangles"] > 25000 and before["audit"]["problems"] == []
    assert not next(c for c in before["budget"] if c["item"] == "triangles")["met"]
    with pytest.raises(CoreError, match="mhm"):
        core.export_character(folder, "mhm")

    result = run(core, core.export_character(folder, ["glb", "fbx", "obj", "blend"], tmp_path / "out", "mobile_light",
                                             {"pose_clips": True}))
    assert result["status"] == "complete" and all(result["validation"].values()) and len(result["validation"]) == 8
    report, after = report_of(result), result["metrics"]["after"]
    assert after["triangles"] <= 15000 < result["metrics"]["before"]["triangles"]
    assert after["texture_gpu_bytes_estimate"] < 0.6 * result["metrics"]["before"]["texture_gpu_bytes_estimate"]
    levels = result["metrics"]["lods"]
    assert [round(level["triangles"] / after["triangles"], 1) for level in levels] == [1.0, 0.5, 0.2]
    assert levels[1]["worst_p95_m"]["arm_flex"] < 0.01 and levels[2]["morph_targets"] == 0
    main = report["validation"]["character.glb"]
    stats = main["structure"]["stats"]
    assert stats["triangles"] == after["triangles"] and stats["max_influences"] <= 4 and stats["joints"] == 53
    assert stats["morph_targets"] == {"body": MORPHS} and set(stats["animations"]) >= {"arm_flex", "knee_bend"}
    assert "KHR_texture_transform" not in stats["extensions"]
    assert {n["name"]: n["extras"]["role"] for n in stats["nodes"]} == {
        "body": "body_skin", "eyes": "eyes", "footwear": "footwear"}
    assert main["roundtrip"]["arm_flex"]["surface_max_m"] < 0.001 > main["roundtrip"]["clip_arm_flex"]["surface_max_m"]
    assert report["validation"]["fbx/character.fbx"]["roundtrip"]["bones"] == 53
    contract = json.loads((tmp_path / "out" / "rig.json").read_text("utf-8"))
    assert contract["reference_pose"]["kind"] == "A" and contract["missing"] == [] and contract["morph_targets"]
    assert all("gltf_rest_local" in b for b in contract["bones"])
    # ni la revisión cambia ni salen rutas del equipo
    assert source == {p: sha256_file(p) for p in source} and core.open_project(folder)["revision"] == revision
    for path in (tmp_path / "out").rglob("*"):
        if path.is_file() and path.suffix != ".blend":  # el .blend va comprimido
            assert str(tmp_path).encode() not in path.read_bytes(), path.name
    assert {n: v["sha256"] for n, v in report["files"].items()} == {
        n: sha256_file(tmp_path / "out" / n) for n in report["files"]}

    with pytest.raises(CoreError, match="EXPORT_EXISTS"):
        core.export_character(folder, "glb", tmp_path / "out")
    (tmp_path / "ajena").mkdir()
    (tmp_path / "ajena" / "foto.png").write_bytes(b"x")
    with pytest.raises(CoreError, match="EXPORT_EXISTS"):
        core.export_character(folder, "glb", tmp_path / "ajena", options={"overwrite": True})
    strict = core.wait_job(core.export_character(folder, "glb", tmp_path / "no", "mobile_light", {
        "strict_budget": True, "triangles": [200, 800], "lods": []}), 600)
    assert strict["error"]["code"] == "BUDGET_NOT_MET" and not (tmp_path / "no").exists()

    full = run(core, core.export_character(folder, "gltf", tmp_path / "out", "cinematic", {"overwrite": True}))
    assert not (tmp_path / "out" / "character.glb").exists() and (tmp_path / "out" / "gltf" / "character.bin").is_file()
    assert full["metrics"]["after"]["triangles"] == before["audit"]["triangles"]
    largest = report_of(full)["optimization"]["textures"]
    assert largest and all(t["from"] == t["to"] for t in largest)
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]


def test_external_model_export(backend, core, tmp_path):
    folder = tmp_path / "named"
    run(core, core.import_character(MODELS / "named.glb", folder, license_id="CC0-1.0")["job_id"])
    result = run(core, core.export_character(folder, ["glb", "fbx"], profile="mobile_balanced", options={
        "triangles": [2000, 4000], "lods": [0.5], "lod_layout": "nodes"}))
    assert result["metrics"]["after"]["triangles"] <= 4000 and set(result["validation"]) == {
        "character.glb", "fbx/character.fbx"}
    names = {n["name"] for n in report_of(result)["validation"]["character.glb"]["structure"]["stats"]["nodes"]}
    assert {"Chaqueta_Verde", "Chaqueta_Verde_LOD1"} <= names
    contract = json.loads((Path(result["folder"]) / "rig.json").read_text("utf-8"))
    assert contract["profile"] == "imported" and contract["missing"] == []
    folder = tmp_path / "fused"
    run(core, core.import_character(MODELS / "fused.glb", folder)["job_id"])
    static = run(core, core.export_character(folder, "glb", options={"triangles": [500, 3000], "lods": []}))
    assert static["metrics"]["after"]["triangles"] <= 3000 and not (Path(static["folder"]) / "rig.json").exists()
    assert any("redistribución" in w for w in static["warnings"])


@pytest.mark.skipif(not PACK, reason="defina CHARACTER_CORE_SYSTEM_PACK con el ZIP oficial de MakeHuman")
def test_dressed_character_for_mobile(backend, core, tmp_path):
    core.install_pack("makehuman-system-assets", PACK)
    ids = {r["name"].lower(): r["id"] for r, _ in wardrobe.catalog().values()}
    folder = tmp_path / "p"
    core.create_project(folder, preset="athletic")
    run(core, core.create_human(folder))
    for name in ("male_casualsuit05", "shoes01", "short02", "highpolyeyes", "eyebrow001", "eyelashes01"):
        run(core, core.attach_asset(folder, ids[name]))
    result = run(core, core.export_character(folder, ["glb"], profile="mobile_light", options={"strict_budget": True}))
    report = report_of(result)
    assert result["metrics"]["budget_met"] and report["optimization"]["hidden_body"]["removed"] > 3000
    assert {a["material"] for a in report["optimization"]["atlas"]["built"]} == {"atlas_opaque", "atlas_blend"}
    assert result["metrics"]["lods"][0]["worst_p95_m"]["knee_bend"] < 0.005
    checked = gltf_check.check(Path(result["folder"]) / "character.glb")
    assert {m["alpha_mode"] for m in checked["stats"]["materials"]} == {"OPAQUE", "MASK", "BLEND"}
