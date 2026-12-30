# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the published catalog, repair path and interrupted-file rollback."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "DVisualStudio_PORTABLE"
sys.path.insert(0, str(APP))
from desktop import internal_update as update


def download(path, limit):
    data = (REPO / path).read_bytes()
    if len(data) > limit:
        raise ValueError("Size limit")
    return data


class InternalUpdateTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.local_ui = self.root / "workspace/ui.py"
        self.local_ui.parent.mkdir()
        self.local_ui.write_text("# prior local file\n", encoding="utf-8")
        (self.root / update.SUITE).write_text('{"keep.txt":"old"}', encoding="utf-8")
        (self.root / update.LINUX).write_text("0" * 64 + "  keep.txt\n", encoding="utf-8")
        self.project = self.root / "projects" / "test.project"
        self.project.parent.mkdir()
        self.project.write_bytes(b"personal")

    def test_real_catalog_delta_and_repair(self):
        plan = update.check(self.root, download)
        self.assertEqual(plan.version, update.read_version(APP))
        self.assertGreater(len(plan.entries), 10)
        downloaded = []

        def tracked(path, limit):
            downloaded.append(path)
            return download(path, limit)

        backup = update.apply(self.root, plan, tracked)
        self.assertEqual(len(downloaded), len(plan.entries))
        self.assertEqual((backup / "workspace/ui.py").read_text(), "# prior local file\n")
        self.assertEqual(update.read_version(self.root), plan.version)
        self.assertEqual(self.project.read_bytes(), b"personal")
        suite = json.loads((self.root / update.SUITE).read_text())
        self.assertEqual(suite["keep.txt"], "old")
        for entry in plan.entries:
            self.assertEqual(suite[entry.path], update.digest(self.root / entry.path))
        self.assertIn(update.digest(self.root / update.SUITE), (self.root / update.LINUX).read_text())
        self.assertFalse(update.check(self.root, download).entries)
        self.local_ui.unlink()
        repair = update.check(self.root, download)
        self.assertEqual([entry.path for entry in repair.entries], ["workspace/ui.py"])
        update.apply(self.root, repair, download)
        self.assertFalse(update.check(self.root, download).entries)

    def test_hash_and_interrupted_write(self):
        plan = update.check(self.root, download)
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            update.apply(self.root, plan, lambda *_: b"invalid")
        self.assertEqual(update.read_version(self.root), "31.0")
        replace = update.os.replace

        def interrupted(src, dest):
            if Path(src).parent.name == "workspace" and Path(src).parent.parent.name == "new":
                raise PermissionError("simulated Windows file lock")
            return replace(src, dest)

        with patch.object(update.os, "replace", side_effect=interrupted):
            with self.assertRaises(PermissionError):
                update.apply(self.root, plan, download)
        self.assertEqual(update.read_version(self.root), "31.0")
        self.assertEqual(self.local_ui.read_text(), "# prior local file\n")
        self.assertFalse((self.root / "launcher.py").exists())
        self.assertEqual(self.project.read_bytes(), b"personal")
        self.assertFalse((self.root / ".dvisual-update/pending").exists())

    def test_reject_link_and_unsafe_catalog_path(self):
        payload = json.loads((REPO / update.CATALOG).read_text())
        payload["files"][0]["path"] = "workspace/../projects/changed.json"
        with self.assertRaises(ValueError):
            update.catalog(json.dumps(payload))
        self.local_ui.unlink()
        try:
            self.local_ui.symlink_to(self.project)
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaisesRegex(ValueError, "Linked update path"):
            update.check(self.root, download)
        self.assertEqual(self.project.read_bytes(), b"personal")


if __name__ == "__main__":
    unittest.main()
