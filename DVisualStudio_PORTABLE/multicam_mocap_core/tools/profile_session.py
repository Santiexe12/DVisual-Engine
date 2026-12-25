"""Mide tiempo, CPU, RAM pico y disco de cada etapa sobre vídeos dados (cada etapa en su propio proceso).

Uso: python tools/profile_session.py --video a.avi --video b.avi --work carpeta [--config x.toml] [--test-rig]
RAM pico y CPU usan os.wait4 (Linux/macOS); en Windows quedan en null.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def measure(argv: list[str]) -> tuple[dict, str]:
    with tempfile.TemporaryFile("w+", encoding="utf-8") as out:
        start = time.perf_counter()
        process = subprocess.Popen([sys.executable, "-m", "mocap_core.cli", *argv], stdout=out,
                                   stderr=subprocess.DEVNULL)
        usage = None
        if hasattr(os, "wait4"):
            _, status, usage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
        else:
            process.wait()
        wall = time.perf_counter() - start
        out.seek(0)
        text = out.read()
    scale = 1 if sys.platform == "darwin" else 1024
    return ({"wall_s": round(wall, 2), "exit_code": process.returncode,
             "cpu_s": round(usage.ru_utime + usage.ru_stime, 2) if usage else None,
             "peak_rss_mb": round(usage.ru_maxrss * scale / 1e6) if usage else None}, text)


def folder_mb(path: Path) -> float:
    return round(sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6, 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", action="append", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--config")
    parser.add_argument("--test-rig", action="store_true")
    args = parser.parse_args()
    work = Path(args.work).resolve()
    config = ["--config", args.config] if args.config else []
    videos = [x for v in args.video for x in ("--video", v)]
    stats, text = measure(["import", *videos, "--out", str(work), *config])
    session = json.loads(text)["path"]
    stages = {"import": stats}
    base = ["pipeline", session, *config, "--format", "canonical"]
    for name, extra in (("sync", []), ("tracking", []), ("reconstruction", []), ("export", [])):
        stages[name], text = measure([*base, "--until", name, *extra])
    report = json.loads(text)["result"]["stages"]
    if args.test_rig:
        stages["export_fbx"], text = measure(["pipeline", session, "--format", "fbx", "--test-rig", "--rig-profile",
                                              str(ROOT / "configs" / "retarget_mixamo.json")])
        report = json.loads(text)["result"]["stages"]
    session = Path(session)
    alignment = json.loads((session / "sync" / "alignment.json").read_text("utf-8"))
    quality = json.loads((session / "tracking" / "quality.json").read_text("utf-8"))
    print(json.dumps({
        "date": date.today().isoformat(),
        "environment": {"os": platform.platform(), "cpu_count": os.cpu_count(), "python": platform.python_version()},
        "note": "Medido en este equipo; no predice el rendimiento de otro.",
        "stages": stages, "session_mb": folder_mb(session),
        "session_mb_by_folder": {p.name: folder_mb(p) for p in sorted(session.iterdir()) if p.is_dir()},
        "pairs": alignment["pairs"], "tracking_quality": quality["cameras"],
        "final_status": {k: v["status"] for k, v in report.items()}}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
