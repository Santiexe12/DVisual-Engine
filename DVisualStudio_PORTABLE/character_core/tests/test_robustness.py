"""Seguridad de archivos, caché, fallos y herramientas de la tanda E. Sin motor, salvo donde se indica."""
import json
import stat
import struct
import zipfile

import pytest

from character_core import cache, safety
from character_core.api import CharacterCore
from character_core.errors import CoreError
from character_core.jobs import JobQueue
from character_core.model_import import copy_model


def code(call):
    with pytest.raises(CoreError) as error:
        call()
    return error.value.code


def bundle(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, mode in entries:
            info = zipfile.ZipInfo(name)
            info.external_attr = mode << 16
            z.writestr(info, "x")
    return path


FILE = stat.S_IFREG | 0o644


@pytest.mark.parametrize("entries", [
    [("../fuera.txt", FILE)], [("/abs.txt", FILE)], [("a\\b", FILE)], [("C:/x", FILE)], [("nul.txt", FILE)],
    [("enlace", stat.S_IFLNK | 0o777)], [("tubo", stat.S_IFIFO | 0o644)], [("A.txt", FILE), ("a.TXT", FILE)]])
def test_adversarial_zip_writes_nothing(tmp_path, entries):
    archive = bundle(tmp_path / "mal.zip", [("ok.txt", FILE), *entries])
    assert code(lambda: safety.safe_unzip(archive, tmp_path / "dentro")) == "ASSET_CORRUPT"
    assert not (tmp_path / "dentro").exists() and not (tmp_path / "fuera.txt").exists()


def test_zip_size_limit(tmp_path, monkeypatch):
    archive = bundle(tmp_path / "a.zip", [("uno", FILE), ("dos", FILE)])
    monkeypatch.setitem(safety.LIMITS, "max_zip_entries", 1)
    assert code(lambda: safety.safe_unzip(archive, tmp_path / "d")) == "ASSET_CORRUPT"


@pytest.mark.parametrize("uri", ["http://example.org/x.bin", "file:///etc/passwd", "../secreto.bin", "/etc/passwd"])
def test_gltf_and_glb_cannot_reach_outside(tmp_path, uri):
    (tmp_path / "m").mkdir()
    (tmp_path / "secreto.bin").write_bytes(b"s")
    scene = json.dumps({"asset": {"version": "2.0"}, "images": [{"uri": uri}], "buffers": [{"uri": uri}]}).encode()
    scene += b" " * (-len(scene) % 4)
    (tmp_path / "m" / "a.gltf").write_bytes(scene)
    (tmp_path / "m" / "a.glb").write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 20 + len(scene), len(scene), b"JSON")
                                           + scene)
    for name in ("a.gltf", "a.glb"):
        assert code(lambda: copy_model(tmp_path / "m" / name, tmp_path / "copia")) == "ASSET_CORRUPT"
    assert not (tmp_path / "copia").exists()


def test_cache_limit_removes_oldest_only(tmp_path):
    for index, name in enumerate(("vieja", "nueva")):
        folder = tmp_path / "cache" / "preview" / name
        folder.mkdir(parents=True)
        (folder / "f").write_bytes(b"0" * 600_000)
        import os
        os.utime(folder, (1000 + index, 1000 + index))
    (tmp_path / "revisions").mkdir()
    assert cache.prune(tmp_path, 1)["removed"] == 1
    assert [p.name for p in (tmp_path / "cache" / "preview").iterdir()] == ["nueva"]
    assert (tmp_path / "revisions").is_dir()


def test_stage_key_ignores_materials_and_pose():
    base = {"macro": {}, "targets": [], "height_target_m": None, "rig_profile": "game_engine", "semantic": {},
            "assets": []}
    key = cache.stage_key(base, "4.5", "1")
    assert cache.stage_key({**base, "materials": [1], "pose": {}, "expression": [1], "skin": {}}, "4.5", "1") == key
    assert cache.stage_key({**base, "height_target_m": 1.7}, "4.5", "1") != key


@pytest.mark.parametrize("error, expected", [(OSError(28, "lleno"), "DISK_FULL"),
                                             (PermissionError(13, "bloqueado"), "FILE_ACCESS")])
def test_disk_errors_end_the_job_honestly(tmp_path, error, expected):
    (tmp_path / "reports" / "jobs").mkdir(parents=True)

    def target(job):
        raise error

    queue = JobQueue()
    job = queue.jobs[queue.submit(tmp_path, "prueba", 0, target)]
    assert job.done.wait(10) and job.state == "failed" and job.error["code"] == expected


def test_translations_cover_controls_and_messages():
    core = CharacterCore()
    es, en = core.translations("es"), core.translations("en")
    assert set(es) == set(en)
    assert {f"control.{c['id']}" for c in core.list_controls()} <= set(es)
    assert {"job.reusing_geometry", "error.DISK_FULL"} <= set(es)


def test_paths_with_accents_package_and_diagnostics(backend, core, tmp_path):
    """Motor real: ruta con espacios y acentos, copia portable verificable y diagnóstico sin rutas."""
    folder = tmp_path / "Mi personaje ñandú"
    core.create_project(folder)
    for job in (lambda: core.create_human(folder), lambda: core.set_pose(folder, "arm_flex")):
        status = core.wait_job(job(), 600)
        assert status["state"] == "succeeded", status["error"]
    assert status["result"]["cache"]["geometry"] == "reused"
    stage = next((folder / "cache" / "stage").rglob("stage.blend"))
    stage.write_bytes(b"roto")  # una caché dañada se reconstruye, no rompe el proyecto
    status = core.wait_job(core.set_pose(folder, "rest"), 600)
    assert status["state"] == "succeeded" and status["result"]["cache"]["geometry"] == "built"
    copy = tmp_path / "copia portátil"
    core.package_project(folder, copy)
    assert core.verify_project(copy)["valid"] and len(core.open_project(copy)["history"]) == 1
    assert [p.name for p in (copy / "revisions").iterdir()] == ["3"]
    report = core.export_diagnostics(tmp_path / "diag.zip", folder)
    with zipfile.ZipFile(report["path"]) as z:
        text = "".join(z.read(n).decode() for n in z.namelist())
    assert str(folder) not in text and str(tmp_path) not in text
    assert core.clean_cache(folder)["size_mb"] == 0 and core.verify_project(folder)["valid"]


def test_official_suit_keeps_its_skin_mask(backend, core, tmp_path):
    """Regresión: los vértices auxiliares de la máscara no cuentan como piel lejos de la prenda."""
    import os
    pack = os.environ.get("CHARACTER_CORE_SYSTEM_PACK")
    if not pack:
        pytest.skip("Defina CHARACTER_CORE_SYSTEM_PACK con el ZIP oficial de MakeHuman")
    core.import_asset_pack(pack)
    suit = next(i for i in core.list_assets(filters={"slot": "full_body"})["items"]
                if i["id"].startswith("male-casualsuit01"))
    folder = tmp_path / "p"
    core.create_project(folder)
    for job in (lambda: core.create_human(folder, values={"body_shape": 1.0}),
                lambda: core.attach_asset(folder, suit["id"])):
        status = core.wait_job(job(), 600)
        assert status["state"] == "succeeded", status["error"]
    mask = next(iter(status["result"]["assets"].values()))["delete_mask"]
    assert mask["applied"] and mask["far_from_garment"] == 0 and mask["vertices"] > 1000
