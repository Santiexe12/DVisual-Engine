# SPDX-License-Identifier: GPL-3.0-or-later
"""Versioned, hash-verified optional tutorial media. No network on import."""
from __future__ import annotations

from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import zipfile
from urllib.request import build_opener

from desktop.internal_update import NoRedirect, lock, safe_path, digest

INDEX = Path(__file__).with_name("guide_assets.json")
SOURCE = ("https://raw.githubusercontent.com/Santiexe12/DVisual-Engine/"
          "refs/heads/feature/face-map-performance-capture/guide-media/31.3/")
MAX_PACK = 35 * 1024**2
MAX_EXPANDED = 40 * 1024**2


def index():
    obj = json.loads(INDEX.read_text(encoding="utf-8"))
    if obj.get("version") != "31.3" or not 0 < obj["size"] <= MAX_PACK:
        raise ValueError("Invalid visual guide index")
    return obj


def cache_root():
    root = (Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) if os.name == "nt"
            else Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))))
    return root / "DVisualDesktop" / "visual-guide"


def installed(meta=None):
    meta = meta or index()
    folder = cache_root() / meta["version"]
    try:
        if folder.is_symlink() or not folder.is_dir():
            return False
        marker = safe_path(folder, "manifest.json")
        return digest(marker) == meta["manifest_sha256"]
    except (OSError, ValueError):
        return False


def clip_path(clip, lang, meta=None):
    meta = meta or index()
    if not installed(meta):
        raise FileNotFoundError("Visual guide is not installed")
    item = clip["files"][lang]
    path = safe_path(cache_root() / meta["version"], item["path"])
    if path.stat().st_size != item["size"] or digest(path) != item["sha256"]:
        raise ValueError("Visual guide video is damaged")
    return path


@contextmanager
def media_lock(root, cancel, timeout=120):
    """Wait for another studio's media installation without blocking the UI."""
    deadline = time.monotonic() + timeout
    while True:
        if cancel.is_set():
            raise InterruptedError("Visual guide download canceled")
        lease = lock(root)
        try:
            lease.__enter__()
        except OSError as exc:
            # Only contention is retryable, not permissions or unsafe paths.
            if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK) and not (os.name == "nt" and exc.errno == errno.EACCES):
                raise
            if time.monotonic() >= deadline:
                raise TimeoutError("Visual guide is busy; retry after the other studio finishes") from exc
            cancel.wait(.25)
            continue
        try:
            yield
        finally:
            lease.__exit__(None, None, None)
        return


def install(meta, cancel, progress=lambda done, total: None, fetch=None, root=None):
    """Download in a worker; validate every file and commit the complete directory."""
    root = root or cache_root()
    root.mkdir(parents=True, exist_ok=True)
    target = root / meta["version"]
    if meta["version"] != "31.3" or not 0 < meta["size"] <= MAX_PACK:
        raise ValueError("Invalid visual guide version")
    def check_cancel():
        if cancel.is_set():
            raise InterruptedError("Visual guide download canceled")
    # A separate, local lock prevents concurrent studio processes from replacing the same pack.
    with media_lock(root, cancel):
        check_cancel()
        # A partially deleted cache must be repairable, including missing manifest.
        try:
            if (target.is_dir() and not target.is_symlink()
                    and digest(safe_path(target, "manifest.json")) == meta["manifest_sha256"]
                    and all(digest(safe_path(target, item["path"])) == item["sha256"]
                            for clip in meta["clips"] for item in clip["files"].values())):
                return target
        except (OSError, ValueError):
            pass
        with tempfile.TemporaryDirectory(prefix=".guide-", dir=root) as temp:
            stage = Path(temp)
            archive = stage / "media.zip"
            total = 0
            overall = hashlib.sha256()
            with archive.open("wb") as out:
                for n, part in enumerate(meta["parts"]):
                    check_cancel()
                    name = f"part-{n:03d}.bin"
                    if part["name"] != name or not 0 < part["size"] <= 1024**2:
                        raise ValueError("Invalid media part")
                    if fetch is not None:  # deterministic test injection only
                        body = fetch(name, part["size"])
                    else:
                        with build_opener(NoRedirect).open(SOURCE + name, timeout=18) as response:
                            body = bytearray()
                            deadline = time.monotonic() + 60
                            while len(body) <= part["size"]:
                                check_cancel()
                                if time.monotonic() >= deadline:
                                    raise TimeoutError("Visual guide download timed out")
                                chunk = response.read1(min(65536, part["size"] + 1 - len(body)))
                                if not chunk:
                                    break
                                body.extend(chunk)
                    if (len(body) != part["size"] or
                            hashlib.sha256(body).hexdigest() != part["sha256"]):
                        raise ValueError("Visual guide download integrity check failed")
                    total += len(body)
                    if total > meta["size"]:
                        raise ValueError("Visual guide download too large")
                    overall.update(body)
                    out.write(body)
                    progress(total, meta["size"])
            if total != meta["size"] or overall.hexdigest() != meta["sha256"]:
                raise ValueError("Visual guide archive integrity check failed")
            expected = dict(meta["extra_files"])
            for clip in meta["clips"]:
                for lang, item in clip["files"].items():
                    name = f'{lang}/{clip["id"]}.mp4'
                    if item["path"] != name or name in expected:
                        raise ValueError("Invalid media file name")
                    expected[name] = {"size": item["size"], "sha256": item["sha256"]}
            if sum(x["size"] for x in expected.values()) > MAX_EXPANDED:
                raise ValueError("Visual guide expanded size limit")
            unpack = stage / "unpack"
            unpack.mkdir()
            with zipfile.ZipFile(archive) as z:
                names = z.namelist()
                if len(names) != len(expected) or set(names) != set(expected):
                    raise ValueError("Unexpected files in visual guide")
                for name, item in expected.items():
                    check_cancel()
                    info = z.getinfo(name)
                    if info.file_size != item["size"]:
                        raise ValueError("Unexpected visual guide file size")
                    body = z.read(info)
                    if hashlib.sha256(body).hexdigest() != item["sha256"]:
                        raise ValueError("Visual guide file integrity check failed")
                    destination = safe_path(unpack, name)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(body)
            check_cancel()
            # Keep the prior cache intact until the replacement is fully staged.
            old = stage / "previous"
            if os.path.lexists(target):
                if target.is_symlink() or not target.is_dir():
                    raise ValueError("Unsafe visual guide cache directory")
                os.replace(target, old)
            try:
                os.replace(unpack, target)
            except OSError:
                if old.exists():
                    os.replace(old, target)
                raise
            return target
