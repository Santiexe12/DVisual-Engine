# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh the cumulative internal catalog when publishing changes to the branch."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "DVisualStudio_PORTABLE"
sys.path.insert(0, str(APP))
from desktop.internal_update import VERSION, catalog, validate_path, version_key

BETA_BASE = "f4cf11d5807a2599362a7b5d28854d591ee12ab1"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def build(base):
    # New suite files should be staged first. Keep the same baseline for every internal update.
    changes = git("diff", "--no-renames", "--name-status", "-z", base, "--", APP.name).split(b"\0")
    records = []
    for status, path in zip(changes[::2], changes[1::2]):
        path = path.decode("utf-8").removeprefix(APP.name + "/")
        try:
            validate_path(path)
        except ValueError:
            continue  # Tests, docs, installers, runtime and assets are outside this channel.
        if status == b"D":
            raise ValueError(f"Internal updates cannot delete {path}. Use a replacement or a packaged release.")
        data = (APP / path).read_bytes()
        records.append(dict(path=path, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data)))
    version = json.loads((APP / VERSION).read_text(encoding="utf-8"))["version"]
    version_key(version)
    body = json.dumps(dict(schema=1, channel="internal", version=version,
                           files=sorted(records, key=lambda item: item["path"])), indent=2) + "\n"
    catalog(body)
    return body


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=BETA_BASE)
    args = parser.parse_args()
    output = ROOT / "internal-updates.json"
    output.write_text(build(args.base), encoding="utf-8", newline="\n")
    print(output.name)
