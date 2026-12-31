# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply cumulative source updates from the project's GitHub branch."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import time
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, build_opener

SOURCE = ("https://raw.githubusercontent.com/Santiexe12/DVisual-Engine/"
          "refs/heads/feature/face-map-performance-capture/")
CATALOG = "internal-updates.json"
VERSION = "desktop/internal-version.json"
SUITE = "SUITE_MANIFEST.json"
LINUX = "APP_SHA256.txt"
METADATA = {SUITE, LINUX}
MAX_FILE = 4 * 1024**2
MAX_TOTAL = 30 * 1024**2
MAX_FILES = 500
ALLOWED_DIRS = {
    "desktop", "workspace", "qtui", "dvisual_i18n", "asset_core",
    "character_core", "multicam_mocap_core", "npc_drawer", "optimization_core",
    "folder_optimizer", "voice_core",
}
ROOT_SCRIPTS = {"launcher.py", "desktop_manager.py", "face_map_studio.py"}
PATH_CHARS = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")
HASH = re.compile(r"[a-f0-9]{64}")
NUMBER = re.compile(r"[0-9]{1,4}\.[0-9]{1,4}(?:\.[0-9]{1,4})?")


def version_key(label):
    if not isinstance(label, str) or not NUMBER.fullmatch(label):
        raise ValueError("Invalid internal version")
    numbers = tuple(map(int, label.split(".")))
    return numbers + (0,) * (3 - len(numbers))


def validate_path(name, metadata=False):
    if metadata and isinstance(name, str) and name in METADATA:
        return
    if not isinstance(name, str) or len(name) > 220 or not PATH_CHARS.fullmatch(name):
        raise ValueError("Invalid update path")
    path = PurePosixPath(name)
    if path.as_posix() != name or any(
        part.startswith(".") or part.endswith(".") or
        part.split(".")[0].upper() in {"CON", "NUL", "PRN", "AUX"} or
        re.fullmatch(r"(?:COM|LPT)[0-9]", part.split(".")[0], re.I)
        for part in path.parts
    ):
        raise ValueError("Invalid update path")
    if name in ROOT_SCRIPTS:
        return
    if len(path.parts) < 2 or path.parts[0] not in ALLOWED_DIRS or path.suffix not in {".py", ".json"}:
        raise ValueError("Path outside the supported application files")
    if any(part.lower() in {"runtime", "projects", "sessions", "outputs", "tests", "examples", "__pycache__"} for part in path.parts[:-1]):
        raise ValueError("Update path includes a protected directory")


def safe_path(base, name):
    """Check existing ancestors. Links and Windows reparse points are refused."""
    current = base
    parts = PurePosixPath(name).parts
    for index, part in enumerate(parts):
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(
            info, "st_file_attributes", 0
        ) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise ValueError(f"Linked update path: {name}")
        regular = stat.S_ISREG(info.st_mode) if index == len(parts) - 1 else stat.S_ISDIR(info.st_mode)
        if not regular:
            raise ValueError(f"Unexpected file type: {name}")
    return current


def digest(path):
    try:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except FileNotFoundError:
        return None


def read_version(root):
    try:
        value = json.loads(safe_path(root, VERSION).read_text(encoding="utf-8"))["version"]
        version_key(value)
        return value
    except (OSError, ValueError, KeyError, TypeError):
        return "31.0"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError("Internal update canceled before commit")


def fetch(path, limit, cancel=None):
    _check_cancel(cancel)
    if path != CATALOG:
        if not path.startswith("DVisualStudio_PORTABLE/"):
            raise ValueError("Invalid download path")
        validate_path(path.removeprefix("DVisualStudio_PORTABLE/"))
    with build_opener(NoRedirect).open(SOURCE + quote(path, safe="/"), timeout=18) as response:
        body = bytearray()
        deadline = time.monotonic() + 60
        while len(body) <= limit:
            _check_cancel(cancel)
            if time.monotonic() >= deadline:
                raise TimeoutError("Internal update download timed out")
            chunk = response.read1(min(65536, limit + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
    if len(body) > limit:
        raise ValueError("Update download exceeds its limit")
    _check_cancel(cancel)
    return bytes(body)


@dataclass(frozen=True)
class Entry:
    path: str
    sha256: str
    size: int


def catalog(data):
    obj = json.loads(data)
    if not isinstance(obj, dict) or obj.get("schema") != 1 or obj.get("channel") != "internal":
        raise ValueError("Unsupported update catalog")
    label = obj["version"]
    version_key(label)
    items = obj["files"]
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_FILES:
        raise ValueError("Invalid update file count")
    seen = set()
    prefixes = {}
    entries = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Invalid update file")
        entry = Entry(item["path"], item["sha256"], item["bytes"])
        validate_path(entry.path)
        key = entry.path.casefold()
        if (key in seen or type(entry.size) is not int or not 0 <= entry.size <= MAX_FILE or
                not isinstance(entry.sha256, str) or not HASH.fullmatch(entry.sha256)):
            raise ValueError("Invalid update file")
        for part in (*PurePosixPath(entry.path).parents, PurePosixPath(entry.path)):
            value = part.as_posix()
            if prefixes.setdefault(value.casefold(), value) != value:
                raise ValueError("Update contains conflicting path casing")
        seen.add(key)
        entries.append(entry)
    if any(parent.as_posix().casefold() in seen for entry in entries for parent in PurePosixPath(entry.path).parents):
        raise ValueError("Update contains conflicting files and directories")
    if VERSION not in {e.path for e in entries} or sum(e.size for e in entries) > MAX_TOTAL:
        raise ValueError("Incomplete or oversized update")
    return label, entries


@contextmanager
def lock(base):
    base.mkdir(mode=0o700, exist_ok=True)
    info = base.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Invalid update folder")
    target = safe_path(base, "update.lock")
    with target.open("ab+") as lease:
        lease.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lease.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _checked_directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Invalid update transaction folder")


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _backup_path(pending, name):
    return safe_path(pending, "backup/" + name)


def _recover(root, base):
    pending = base / "pending"
    if not os.path.lexists(pending):
        return
    _checked_directory(pending)
    journal = safe_path(pending, "journal.json")
    if journal.exists():
        changes = json.loads(journal.read_text(encoding="utf-8"))
        if not isinstance(changes, dict) or len(changes) > MAX_FILES + len(METADATA):
            raise ValueError("Invalid update recovery journal")
        for name, existed in reversed(list(changes.items())):
            validate_path(name, metadata=True)
            dest = safe_path(root, name)
            if type(existed) is not bool:
                raise ValueError("Invalid recovery state")
            if existed:
                saved = _backup_path(pending, name)
                restored = safe_path(pending, "restore/" + name)
                _write(restored, saved.read_bytes())
                os.chmod(restored, stat.S_IMODE(saved.stat().st_mode))
                os.replace(restored, dest)
            else:
                dest.unlink(missing_ok=True)
    shutil.rmtree(pending)


@dataclass(frozen=True)
class Plan:
    version: str
    entries: tuple[Entry, ...]
    before: tuple[str | None, ...]
    inventory: tuple[Entry, ...] = ()
    repair_inventory: bool = False
    recovered: bool = False


def recover(root):
    root = Path(root).resolve()
    base = root / ".dvisual-update"
    if not os.path.lexists(base / "pending"):
        return False
    with lock(base):
        _recover(root, base)
    return True


def check(root, download=fetch, cancel=None):
    _check_cancel(cancel)
    root = Path(root).resolve()
    recovered = recover(root)
    label, entries = catalog(fetch(CATALOG, 256 * 1024, cancel) if download is fetch else download(CATALOG, 256 * 1024))
    _check_cancel(cancel)
    if version_key(label) < version_key(read_version(root)):
        return Plan(read_version(root), (), (), recovered=recovered)
    todo, present = [], []
    for entry in entries:
        _check_cancel(cancel)
        current = digest(safe_path(root, entry.path))
        if current != entry.sha256:
            todo.append(entry)
            present.append(current)
    manifest = safe_path(root, SUITE)
    repair = False
    if manifest.is_file():
        installed = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(installed, dict):
            raise ValueError("Invalid installation inventory")
        repair = any(installed.get(entry.path) != entry.sha256 for entry in entries)
    return Plan(label, tuple(todo), tuple(present), tuple(entries), repair, recovered)


def _installed_metadata(root, entries):
    manifest = safe_path(root, SUITE)
    if not manifest.is_file():
        return {}
    installed = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(installed, dict):
        raise ValueError("Invalid installation inventory")
    for entry in entries:
        installed[entry.path] = entry.sha256
    body = (json.dumps(installed, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    result = {SUITE: body}
    # Linux's repair check validates this file separately from the JSON inventory.
    checksum = safe_path(root, LINUX)
    if checksum.is_file():
        lines = checksum.read_text(encoding="utf-8").splitlines()
        patches = {entry.path: entry.sha256 for entry in entries}
        patches[SUITE] = hashlib.sha256(body).hexdigest()
        original = {}
        for line in lines:
            value, sep, name = line.partition("  ")
            if not sep or not HASH.fullmatch(value) or not name or name in original:
                raise ValueError("Invalid Linux installation checksums")
            original[name] = value
        original.update(patches)
        result[LINUX] = "".join(f"{value}  {name}\n" for name, value in original.items()).encode("utf-8")
    return result


def apply(root, plan, download=fetch, cancel=None):
    _check_cancel(cancel)
    if not plan.entries and not plan.repair_inventory:
        raise ValueError("No update is pending")
    root = Path(root).resolve()
    base = root / ".dvisual-update"
    backup = base / "previous"
    with lock(base):
        _recover(root, base)
        pending = base / "pending"
        pending.mkdir(mode=0o700)
        try:
            # Recheck the exact files that the user approved before replacing them.
            actual = tuple(digest(safe_path(root, entry.path)) for entry in plan.entries)
            if actual != plan.before or version_key(plan.version) < version_key(read_version(root)):
                raise ValueError("Files changed since the last update check")
            names = []
            for entry in plan.entries:
                validate_path(entry.path)
                _check_cancel(cancel)
                path = "DVisualStudio_PORTABLE/" + entry.path
                body = fetch(path, entry.size, cancel) if download is fetch else download(path, entry.size)
                if len(body) != entry.size or hashlib.sha256(body).hexdigest() != entry.sha256:
                    raise ValueError(f"Update checksum mismatch: {entry.path}")
                if entry.path == VERSION and json.loads(body) != {"version": plan.version}:
                    raise ValueError("Update contains the wrong internal version")
                _write(pending / "new" / entry.path, body)
                names.append(entry.path)
            for entry in plan.inventory:
                _check_cancel(cancel)
                if entry.path not in names and digest(safe_path(root, entry.path)) != entry.sha256:
                    raise ValueError(f"Files changed since the last check: {entry.path}")
            for name, body in _installed_metadata(root, plan.inventory).items():
                _write(pending / "new" / name, body)
                names.append(name)
            # Publish the version after the code and installation inventories.
            if VERSION in names:
                names.remove(VERSION)
                names.append(VERSION)
            state = {}
            for name in names:
                _check_cancel(cancel)
                original = safe_path(root, name)
                state[name] = original.exists()
                if state[name]:
                    saved = _backup_path(pending, name)
                    saved.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(original, saved)
                    os.chmod(pending / "new" / name, stat.S_IMODE(original.stat().st_mode))
            # Cancellation is honored only before the atomic replacement begins.
            _check_cancel(cancel)
            _write(pending / "journal.tmp", json.dumps(state).encode("utf-8"))
            os.replace(pending / "journal.tmp", pending / "journal.json")
            for name in names:
                dest = safe_path(root, name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.replace(pending / "new" / name, dest)
            # A rename also commits the transaction for recovery. Keep the preceding files.
            if os.path.lexists(backup):
                _checked_directory(backup)
                shutil.rmtree(backup)
            pending.rename(backup)
        except Exception:
            _recover(root, base)
            raise
    return backup / "backup"
