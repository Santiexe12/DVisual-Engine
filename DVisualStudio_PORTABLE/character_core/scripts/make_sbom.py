"""Genera docs/sbom.spdx.json desde las versiones fijadas. No es una auditoría legal."""
import json
import re
from importlib.metadata import metadata, PackageNotFoundError
from pathlib import Path

root = Path(__file__).resolve().parents[1]
lock = json.loads((root / "upstream.lock.json").read_text("utf-8"))["backend"]
packages = []


def add(name, version, license_id, source):
    packages.append({"SPDXID": f"SPDXRef-{re.sub(r'[^A-Za-z0-9.-]', '-', name)}", "name": name,
                     "versionInfo": version, "licenseDeclared": license_id, "licenseConcluded": "NOASSERTION",
                     "downloadLocation": source, "filesAnalyzed": False})


add("character-core", re.search(r'version = "(.+?)"', (root / "pyproject.toml").read_text())[1], "GPL-3.0-or-later",
    "NOASSERTION")
for name, version in re.findall(r"^([A-Za-z0-9_.-]+)==([\w.]+)", (root / "requirements.lock").read_text(), re.M):
    try:
        info = metadata(name)
        declared = info.get("License-Expression") or info.get("License") or "NOASSERTION"
    except PackageNotFoundError:
        declared = "NOASSERTION"
    add(name, version, declared if len(declared) < 60 and "\n" not in declared else "NOASSERTION",
        f"https://pypi.org/project/{name}/{version}/")
mpfb = lock["mpfb"]
add("MPFB2", mpfb["version"], "GPL-3.0-or-later AND CC0-1.0", mpfb["archive_url"])
add("Blender (no incluido)", ", ".join(lock["blender"]["tested"]), "GPL-3.0-or-later", "https://www.blender.org/")
document = {"spdxVersion": "SPDX-2.3", "dataLicense": "CC0-1.0", "SPDXID": "SPDXRef-DOCUMENT",
            "name": "dvisual-character-core", "documentNamespace": "urn:dvisual:character-core:sbom",
            "creationInfo": {"created": "2026-12-22T00:00:00Z", "creators": ["Tool: make_sbom.py"]},
            "comment": "Los recursos (texturas, ropa, ojos) y sus licencias figuran en assets_manifest.json.",
            "packages": packages}
(root / "docs" / "sbom.spdx.json").write_text(json.dumps(document, ensure_ascii=False, indent=2), "utf-8")
print(len(packages), "paquetes")
