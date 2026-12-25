"""Criterios B.4 con Blender, MPFB2 y los recursos CC0 iniciales."""
import json
from pathlib import Path

import numpy as np
import pytest

from character_core.errors import CoreError
from character_core.generation import wardrobe


def asset(prefix: str) -> str:
    return next(p.name for p in wardrobe.STARTER.iterdir() if p.name.startswith(prefix))


SOCKS = Path(__file__).parent / "data" / "socks" / "better_socks_low.mhclo"


@pytest.fixture(autouse=True)
def isolated_library(tmp_path, monkeypatch):
    """Biblioteca de usuario propia; el perfil del motor se conserva."""
    from character_core.backend import discovery
    profile = discovery.profile_dir()
    monkeypatch.setattr(discovery, "profile_dir", lambda: profile)
    monkeypatch.setenv("CHARACTER_CORE_HOME", str(tmp_path / "home"))


def run(core, job_id) -> dict:
    status = core.wait_job(job_id, 600)
    assert status["state"] == "succeeded", status["error"]
    return status["result"]


def arrays(folder: Path, core) -> dict:
    revision = core.open_project(folder)["revision"]
    with np.load(folder / "revisions" / str(revision) / "mesh.npz") as data:
        return {k: data[k] for k in data.files}


def test_dressed_rigged_character_survives_edits(backend, core, tmp_path, monkeypatch):
    folder = tmp_path / "p"
    core.create_project(folder, preset="athletic")
    first = run(core, core.create_human(folder))
    socks_id = core.import_asset(SOCKS)["asset"]["id"]
    run(core, core.attach_asset(folder, socks_id, options={"color": "#804020"}))
    dressed = run(core, core.attach_asset(folder, asset("low-poly")))
    socks = next(k for k, v in dressed["assets"].items() if v["slot"] == "footwear")
    eyes = next(k for k, v in dressed["assets"].items() if v["slot"] == "eyes")
    for report in dressed["assets"].values():
        assert report["material"] and report["weights"]["unweighted"] == 0
    # el archivo de prueba declara borrar vértices de la cara: la máscara se rechaza y la piel queda entera
    mask = next(v["delete_mask"] for v in dressed["assets"].values() if v["slot"] == "footwear")
    assert not mask["applied"] and mask["far_from_garment"] > 100
    before = arrays(folder, core)
    top = before["body"][:, 2].max()
    assert before[f"asset_{socks}"][:, 2].max() < 0.3 * top and before[f"asset_{eyes}"][:, 2].min() > 0.85 * top
    rig = core.get_rig(folder)
    assert rig["profile"] == "game_engine" and not rig["missing"] and rig["weights"]["unweighted"] == 0

    # estatura en metros, mantenida al cambiar la complexión; la ropa se reajusta
    tall = run(core, core.set_height(folder, 1.85))
    assert tall["height_solution"]["converged"] and abs(tall["measurements"]["height_m"] - 1.85) <= 0.01
    revision = core.open_project(folder)["revision"]
    heavy = run(core, core.set_controls(folder, {"build": 0.9}, revision))
    assert abs(heavy["measurements"]["height_m"] - 1.85) <= 0.01
    assert heavy["geometry"]["topology_sha256"] == first["geometry"]["topology_sha256"]
    after = arrays(folder, core)
    assert np.linalg.norm(after[f"asset_{socks}"] - before[f"asset_{socks}"], axis=1).max() > 0.005
    assert core.open_project(folder)["asset_instances"][0]["color"] == "#804020"

    run(core, core.set_expression(folder, "smile"))
    smiling = arrays(folder, core)
    assert np.linalg.norm(smiling["master"] - after["master"], axis=1).max() > 0.002

    height = smiling["body"][:, 2]
    for pose in ("arm_flex", "knee_bend"):
        result = run(core, core.set_pose(folder, pose))
        data = arrays(folder, core)
        delta = data["posed_body"] - smiling["body"]
        assert result["pose"]["max_displacement_m"] > 0.1
        if pose == "arm_flex":  # las manos suben
            assert delta[np.linalg.norm(delta, axis=1) > 0.1, 2].mean() > 0.1
        else:  # las rodillas avanzan (-Y) y los pies suben
            knees = (height > 0.25 * height.max()) & (height < 0.3 * height.max())
            assert delta[knees, 1].mean() < -0.05 and delta[height < 0.05 * height.max(), 2].mean() > 0.05
    assert np.linalg.norm(data[f"posed_{socks}"] - data[f"asset_{socks}"], axis=1).max() > 0.05
    fist = run(core, core.set_pose(folder, "hand_fist"))
    assert fist["pose"]["moved_vertices"] > 200 and fist["pose"]["max_displacement_m"] < 0.2
    assert core.verify_project(folder)["problems"] == []
    assert core.open_project(folder)["expression"]["id"] == "smile"

    # quitar, volver a una revisión anterior y conflicto
    run(core, core.remove_asset(folder, socks))
    assert [i["slot"] for i in core.open_project(folder)["asset_instances"]] == ["eyes"]
    run(core, core.revert(folder, 3))
    assert len(core.open_project(folder)["asset_instances"]) == 2
    with pytest.raises(CoreError, match="REVISION_CONFLICT"):
        core.set_pose(folder, "rest", expected_revision=1)


def test_preset_file_and_seed_reproduce_the_same_body(backend, core, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    core.create_project(a)
    run(core, core.create_human(a))
    run(core, core.randomize(a, seed=1234, strength=0.8))
    core.save_preset(a, tmp_path / "preset.json", "Variante 1234")
    core.create_project(b)
    run(core, core.apply_preset(b, tmp_path / "preset.json"))
    assert np.allclose(arrays(a, core)["master"], arrays(b, core)["master"], atol=1e-5)
    assert core.measure_character(a)["measurements"] == core.measure_character(b)["measurements"]
    detailed = run(core, core.set_rig(b, "default"))
    assert detailed and core.get_rig(b)["profile"] == "default" and not core.get_rig(b)["missing"]
    assert run(core, core.set_pose(b, "hand_fist"))["pose"]["moved_vertices"] > 200


def test_external_garment_is_reported_honestly(backend, core, tmp_path):
    source = SOCKS.with_suffix(".obj")
    with pytest.raises(CoreError, match="INVALID_INPUT"):
        core.import_asset(source, "footwear", unit=None, license_id="CC0-1.0")
    with pytest.raises(CoreError, match="ASSET_LICENSE_UNKNOWN"):
        core.import_asset(source, "footwear", unit="dm")
    imported = core.import_asset(source, "footwear", unit="dm", license_id="CC0-1.0")
    assert imported["warnings"] and imported["asset"]["kind"] == "mesh"
    folder = tmp_path / "p"
    core.create_project(folder)
    run(core, core.create_human(folder))
    good = run(core, core.attach_asset(folder, imported["asset"]["id"], options={"bind": "weights", "hide_body": True}))
    (first_id, report), = good["assets"].items()
    assert report["binding"] == "weights" and report["weights"]["unweighted"] == 0
    assert report["hidden_skin_vertices"] > 50 and core.verify_project(folder)["valid"]
    # está en su sitio, pero sin autoajuste atraviesa algo la piel y así se informa
    assert report["fit"]["far_share"] == 0 and 0 < report["fit"]["inside_share"] < 0.3
    assert report["fit"]["regions"].get("pies")
    floating = run(core, core.attach_asset(folder, imported["asset"]["id"], slot="accessory",
                                           options={"offset": [0, 0, 2.5], "bind": "bone:head"}))
    accessory = next(v for v in floating["assets"].values() if v["slot"] == "accessory")
    assert accessory["fit"]["status"] == "detached_warning" and accessory["weights"]["unweighted"] == 0
    revision = core.open_project(folder)["revision"]
    bad = run(core, core.attach_asset(folder, imported["asset"]["id"], options={"bind": "static",
                                                                                "offset": [0, 0.04, 0]},
                                      expected_revision=revision))
    (second_id, wrong), = ((k, v) for k, v in bad["assets"].items() if v["slot"] == "footwear")  # calzado es exclusivo: sustituye al anterior
    assert second_id != first_id and wrong["fit"]["status"] == "intersection_warning" and wrong["fit"]["regions"]
    events = (folder / "reports" / "events.jsonl").read_text("utf-8").splitlines()
    assert any(json.loads(e).get("code") == "CLOTH_INTERSECTION" for e in events)


def test_tanda_a_project_opens_and_grows(backend, core, tmp_path):
    folder = tmp_path / "old"
    core.create_project(folder)
    data = json.loads((folder / "project.json").read_text("utf-8"))
    for key in ("height_target_m", "expression", "pose"):
        del data[key]
    data.update(schema_version="1.0", rig_profile=None, controls={"build": 0.7})
    (folder / "project.json").write_text(json.dumps(data), "utf-8")
    assert core.open_project(folder)["schema_version"] == "1.2"
    run(core, core.create_human(folder))
    stored = json.loads((folder / "project.json").read_text("utf-8"))
    assert stored["schema_version"] == "1.2" and stored["controls"]["skin_tone"] == 0.35
