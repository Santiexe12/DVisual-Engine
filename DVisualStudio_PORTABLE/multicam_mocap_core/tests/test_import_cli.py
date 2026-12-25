"""Importación (VFR, sin ffprobe, corrupto), marcas y contrato de la CLI por subproceso."""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conftest import make_video
from mocap_core.schema import validate

PROFILE = Path(__file__).parents[1] / "configs" / "retarget_mixamo.json"


def cli(*args, cwd, **kw):
    return subprocess.run([sys.executable, "-m", "mocap_core.cli", *args], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", timeout=90, **kw)


def test_import_mark_sync_via_cli(tmp_path):
    a, b = make_video(tmp_path / "toma ñ.mp4", 45, 30), make_video(tmp_path / "b.avi", 45, 30)
    result = cli("import", "--video", str(a), "--video", str(b), "--out", "s", cwd=tmp_path)
    assert result.returncode == 0, result.stderr + result.stdout
    info = json.loads(result.stdout)
    path = info["path"]
    assert [c["frames"] for c in info["cameras"]] == [45, 45]
    assert a.exists()  # la fuente no se toca

    result = cli("sync", path, "--report", cwd=tmp_path)
    report = json.loads(result.stdout)
    assert result.returncode == 3 and report["alignment"]["evidence"] == "none"
    assert not report["alignment"]["triangulation_eligible"]
    assert report["alignment"]["pairs"]["valid"] == 0 and report["alignment"]["pairs"]["approximate"] == 45

    assert cli("mark", path, "--camera", "cam0", "--label", "clap", "--frame", "10", cwd=tmp_path).returncode == 0
    assert cli("mark", path, "--camera", "cam1", "--label", "clap", "--frame", "13", cwd=tmp_path).returncode == 0
    result = cli("sync", path, "--events", "jsonl", cwd=tmp_path)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    for event in events:
        validate(event, "job_event")
    assert result.returncode == 0 and events[-1]["event"] == "job.terminal"
    alignment = json.loads(open(f"{path}/sync/alignment.json", encoding="utf-8").read())
    assert alignment["cameras"]["cam1"]["offset_ns"] == pytest.approx(-100_000_000, abs=1_000_000)
    assert alignment["pairs"]["valid"] == 42
    assert json.loads(cli("validate", path, cwd=tmp_path).stdout)["valid"]

    blocked = cli("retarget", path, "--rig", "no.fbx", "--profile", str(PROFILE), "--blender", "no-existe", cwd=tmp_path)
    assert blocked.returncode == 5 and json.loads(blocked.stdout)["error"]["code"] == "BLENDER_MISSING"
    bad = cli("sync", path, "--offset", "cam1", cwd=tmp_path)
    assert bad.returncode == 2 and json.loads(bad.stdout)["error"]["code"] == "CONFIG_INVALID"


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requiere FFmpeg")
def test_vfr_pts_preserved(core, tmp_path):
    source = make_video(tmp_path / "a.mp4", 30, 30)
    vfr = tmp_path / "vfr.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(source), "-vf", "setpts=if(lt(N\\,15)\\,N\\,15+(N-15)*3)/30/TB",
                    "-fps_mode", "vfr", "-c:v", "mpeg4", str(vfr)], check=True, timeout=60)
    info = core.import_videos([vfr])
    assert info["job_state"] == "succeeded"
    report = json.loads(open(f"{info['path']}/capture/capture_report.json", encoding="utf-8").read())
    camera = report["cameras"]["cam0"]
    assert camera["timestamp_source"] == "container_pts" and camera["variable_frame_rate"]
    # Encoder timestamp quantization and frame dropping differ by FFmpeg version.
    # The import contract is to preserve the actual PTS, not ideal generated PTS.
    frames = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(vfr)]))["frames"]
    pts = [round(float(frame["best_effort_timestamp_time"]) * 1e9) for frame in frames]
    import csv
    with open(f"{info['path']}/{camera['timestamps']}", newline="", encoding="utf-8") as stream:
        rows = list(csv.reader(stream))[1:]
    assert len(pts) == len(rows) == camera["frames_written"] and len(pts) >= 29
    assert [int(row[4]) for row in rows] == pts
    assert [int(row[2]) for row in rows] == [t - pts[0] for t in pts]
    assert camera["duration_s"] == pytest.approx((pts[-1]-pts[0])/1e9, abs=0.001)


def test_import_without_ffprobe_is_flagged(core, tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    info = core.import_videos([make_video(tmp_path / "a.avi", 12, 30)])
    assert info["job_state"] == "succeeded"
    assert info["cameras"][0]["timestamp_source"] in ("decoder_position", "nominal_fps_assumed")


def test_corrupt_video_fails_cleanly(core, tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video" * 100)
    info = core.import_videos([bad])
    assert info["job_state"] == "failed" and info["state"] == "failed"
    assert info["error"]["code"] == "INPUT_CORRUPT" and "capture" not in info["stages"]


def test_cli_stop_and_cross_process_cancel(tmp_path):
    command = [sys.executable, "-m", "mocap_core.cli", "capture", "--camera", "synthetic:", "--out", "s",
               "--events", "jsonl"]
    for mode in ("stdin", "control"):
        proc = subprocess.Popen(command + (["--stop-on-stdin"] if mode == "stdin" else []), cwd=tmp_path,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        first = json.loads(proc.stdout.readline())
        time.sleep(1.5)
        if mode == "stdin":
            rest, _ = proc.communicate("stop\n", timeout=30)
            expected = (0, "succeeded")
        else:
            session = str(tmp_path / "s" / first["session_id"])
            assert cli("job", "cancel", session, first["job_id"], cwd=tmp_path).returncode == 0
            rest, _ = proc.communicate(timeout=30)
            expected = (4, "canceled")
        last = json.loads(rest.splitlines()[-1])
        assert (proc.returncode, last["state"]) == expected
