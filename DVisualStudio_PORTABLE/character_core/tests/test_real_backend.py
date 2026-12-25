"""Con Blender y MPFB2 reales. Se omiten, con motivo, si no están instalados."""
import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import numpy as np
import pytest

import character_core
from character_core.errors import CoreError


def mesh(folder: Path, revision: int):
    with np.load(folder / "revisions" / str(revision) / "mesh.npz") as data:
        return data["body"], data["master"]


def run(core, job_id):
    status = core.wait_job(job_id, 600)
    assert status["state"] == "succeeded", status["error"]
    return status


def test_generate_modify_save_reopen(backend, core, tmp_path):
    events = []
    core.subscribe(events.append)
    folder = tmp_path / "p"
    core.create_project(folder)
    run(core, core.create_human(folder))
    base = core.measure_character(folder)
    body1, master1 = mesh(folder, 1)
    assert 1.4 < base["measurements"]["height_m"] < 2.0 and abs(base["measurements"]["min_z_m"]) < 1e-4
    assert base["geometry"]["uv_layers"] and base["geometry"]["master_vertices"] == len(master1)
    with pytest.raises(CoreError, match="REVISION_CONFLICT"):
        core.set_controls(folder, {"build": 0.9}, expected_revision=0)

    # el frente declarado (-Y) se comprueba con la nariz
    run(core, core.set_controls(folder, {"nose_size": 1.0}, 1))
    master2 = mesh(folder, 2)[1]
    moved = np.linalg.norm(master2 - master1, axis=1)
    head = moved > moved.max() * 0.5
    assert moved.max() > 0.001 and master1[head, 2].mean() > 0.8 * master1[:, 2].max()
    assert master1[head, 1].mean() < np.median(master1[master1[:, 2] > master1[head, 2].min(), 1])

    run(core, core.set_controls(folder, {"build": 0.95, "height": 0.8}, 2))
    after = core.measure_character(folder)
    body3, master3 = mesh(folder, 3)
    assert np.linalg.norm(master3 - master2, axis=1).max() > 0.01
    assert after["measurements"]["height_m"] > base["measurements"]["height_m"] + 0.02
    for key in ("topology_sha256", "uv_sha256", "master_vertices", "body_polygons"):
        assert after["geometry"][key] == base["geometry"][key]
    assert core.verify_project(folder) == {"valid": True, "revision": 3, "problems": []}
    assert core.open_project(folder)["controls"]["build"] == 0.95
    assert np.array_equal(mesh(folder, 1)[1], master1)  # las revisiones anteriores no se tocan

    schema = json.loads((Path(character_core.__file__).parent / "schemas" / "job_event.schema.json").read_text())
    for event in events:
        jsonschema.validate(event, schema)
        assert event["progress"] != 1.0 or event["event"] == "completed"
    assert sum(e["event"] in ("completed", "failed", "cancelled") for e in events) == 3


def test_cancel_and_backend_failure_keep_last_revision(backend, core, tmp_path):
    folder = tmp_path / "p"
    core.create_project(folder, preset="athletic")
    run(core, core.create_human(folder))
    before = (folder / "project.json").read_bytes()

    core.subscribe(lambda e: e["event"] == "progress" and core.queue.jobs[e["job_id"]].cancel_event.set())
    job = core.set_controls(folder, {"build": 0.1}, 1)
    assert core.wait_job(job, 600)["state"] == "cancelled"
    core.queue.subscribers.clear()

    core.config["backend"]["timeout_s"] = 0.2
    status = core.wait_job(core.set_controls(folder, {"build": 0.1}, 1), 600)
    assert status["state"] == "failed" and status["error"]["code"] == "BACKEND_TIMEOUT"
    assert (folder / "project.json").read_bytes() == before
    assert not list((folder / "cache").glob("job-*")) and not (folder / "revisions" / "2").exists()


def test_cli_process(backend, tmp_path):
    def cli(*args):
        done = subprocess.run([sys.executable, "-m", "character_core", *args], capture_output=True, text=True,
                              encoding="utf-8", timeout=600, cwd=tmp_path)
        return done.returncode, done.stdout

    assert cli("create", "p", "--preset", "slim")[0] == 0
    code, out = cli("generate", "p", "muscle=0.7", "--events")
    events = [json.loads(line) for line in out.splitlines()]
    assert code == 0 and events[-1]["event"] == "completed"
    assert all((tmp_path / "p" / a["path"]).is_file() for a in events[-1]["artifacts"])
    assert json.loads(cli("job-cancel", "p", events[0]["job_id"])[1])["state"] == "succeeded"
    assert cli("set", "p", "muscle=2", "--expected-revision", "1")[0] == 2
