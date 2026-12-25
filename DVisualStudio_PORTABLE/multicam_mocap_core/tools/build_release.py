"""Crea el ZIP acumulativo con manifest (SHA-256) y lo verifica. Uso: python tools/build_release.py salida.zip"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
NAME = "multicam_mocap_core"
SKIP_DIRS = {"__pycache__", ".pytest_cache", "build", "dist", "sessions"}
ALLOWED = {".py", ".json", ".toml", ".md", ".txt", ".lock", ".ps1", ".csv", ".fbx", ".npz"}
REQUIRED = ("pyproject.toml", "README.md", "CHANGELOG.md", "TEST_REPORT.md", "docs/GUIA.md", "docs/API.md",
            "requirements.lock", "requirements-tracking.lock", "LICENSES/THIRD_PARTY.md", "tools/setup_windows.ps1",
            "tools/verify_install.py", "src/mocap_core/pipeline.py", "configs/low_cpu.toml", "configs/quality.toml",
            "configs/retarget_mixamo.json", "configs/instrument_example.json", "configs/annotations_example.json")
PRIVATE = re.compile(rb"/home/claude|/mnt/user-data|/tmp/(trk|base)|BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{20}")


def files():
    for path in sorted(ROOT.rglob("*")):
        relative = path.relative_to(ROOT)
        if path.is_file() and not path.is_symlink() and not set(relative.parts) & SKIP_DIRS \
                and not any(p.endswith(".egg-info") for p in relative.parts) and path.suffix in ALLOWED:
            yield path, relative.as_posix()


def main(target: str) -> int:
    entries = []
    for path, relative in files():
        data = path.read_bytes()
        if path.name != "build_release.py" and PRIVATE.search(data):
            raise SystemExit(f"Ruta privada o secreto en {relative}")
        entries.append((relative, data))
    version = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text("utf-8"), re.M)[1]
    manifest = {"name": NAME, "version": version, "schema_version": "1.0",
                "files": [{"path": r, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()} for r, d in entries]}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        for relative, data in entries:
            bundle.writestr(f"{NAME}/{relative}", data)
        bundle.writestr(f"{NAME}/MANIFEST.json", json.dumps(manifest, indent=2, ensure_ascii=False))
    verify(target, version)
    print(json.dumps({"zip": Path(target).name, "files": len(entries) + 1, "version": version,
                      "bytes": Path(target).stat().st_size,
                      "sha256": hashlib.sha256(Path(target).read_bytes()).hexdigest()}))
    return 0


def verify(target: str, version: str) -> None:
    with zipfile.ZipFile(target) as bundle:
        assert bundle.testzip() is None, "ZIP dañado"
        names = bundle.namelist()
        for name in names:
            parts = PurePosixPath(name).parts
            assert parts[0] == NAME and ".." not in parts and "\\" not in name and ":" not in name, name
        manifest = json.loads(bundle.read(f"{NAME}/MANIFEST.json"))
        assert len(names) == len(manifest["files"]) + 1
        for item in manifest["files"]:
            assert hashlib.sha256(bundle.read(f"{NAME}/{item['path']}")).hexdigest() == item["sha256"], item["path"]
        missing = [r for r in REQUIRED if f"{NAME}/{r}" not in names]
        assert not missing, f"Faltan: {missing}"
        package = bundle.read(f"{NAME}/src/mocap_core/__init__.py").decode()
        assert f'__version__ = "{version}"' in package, "Versión incoherente"


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
