# SPDX-License-Identifier: GPL-3.0-or-later
"""Durable local takes and one capture state machine; no Qt or camera dependencies."""
from __future__ import annotations

from enum import Enum
from pathlib import Path
from datetime import datetime, timezone
from threading import RLock
import uuid
import numpy as np

from ..animation.data import canonical, load_npz, save_npz, identifier
from ..paths import read_json, write_json
from ..errors import MocapError
from .models import outputs

MAX_ROWS = 4800
MAX_SECONDS = 300
CHUNK = 48


class State(str, Enum):
    IDLE = "IDLE"
    PREPARING = "PREPARING"
    READY = "READY"
    LIVE = "LIVE"
    RECORDING = "RECORDING"
    PAUSED = "PAUSED"
    FINALIZING = "FINALIZING"
    REVIEW = "REVIEW"
    EXPORTING = "EXPORTING"
    ERROR = "ERROR"


def checked(data):
    result = canonical(data)
    n = len(result["times_s"])
    face = {}
    if len(data.get("face", {})) > 64:
        raise ValueError("Face channel limit")
    for name, values in data.get("face", {}).items():
        identifier(name)
        a = np.asarray(values, dtype=np.float32)
        if a.shape != (n,) or not np.isfinite(a).all() or np.any((a < 0) | (a > 1)):
            raise ValueError("Invalid facial channel")
        face[name] = a
    result["face"] = face
    return result


def save_motion(path, data):
    d = checked(data)
    face = d.pop("face")
    d.update({"face_" + name: a for name, a in face.items()})
    save_npz(path, d)


def load_motion(path):
    d = load_npz(path)
    d["face"] = {k[5:]: d.pop(k) for k in list(d) if k.startswith("face_")}
    return checked(d)


def slice_motion(data, a, b):
    if not 0 <= a < b < len(data["times_s"]):
        raise ValueError("Select a range of at least two frames.")
    d = {k: (v[a:b+1].copy() if k in {"times_s", "positions_m", "root_position_m",
         "local_quat_xyzw", "global_quat_xyzw", "joint_state", "manual_mask"} else v)
         for k, v in data.items()}
    d["face"] = {k: v[a:b+1].copy() for k, v in data.get("face", {}).items()}
    return checked(d)


class TakeStore:
    def __init__(self, root=None):
        self.root = Path(root) if root is not None else outputs() / "MotionStudio"
        self.root.mkdir(parents=True, exist_ok=True)
        self.manifest = self.root / "project.json"
        if not self.manifest.exists():
            write_json(self.manifest, {"schema_version": 1, "id": uuid.uuid4().hex})
        project = read_json(self.manifest)
        if project.get("schema_version") != 1:
            raise ValueError("Unsupported Motion project version")
        self.project_id = identifier(project["id"])

    def directory(self, key):
        path=self.root / identifier(key)
        if path.is_symlink():raise ValueError("Unsafe take reference")
        return path

    def begin(self, source, avatar=None):
        key = uuid.uuid4().hex
        folder = self.directory(key)
        folder.mkdir()
        write_json(folder / "take.json", dict(schema_version=1, id=key,
            project_id=self.project_id, source=source, avatar=avatar,
            created=datetime.now(timezone.utc).isoformat(), state="writing"))
        return Journal(folder)

    def metadata(self, key):
        meta = read_json(self.directory(key) / "take.json")
        if meta.get("id") != key or meta.get("project_id") != self.project_id or meta.get("schema_version") != 1:
            raise ValueError("Invalid take reference")
        return meta

    def entries(self):
        result = []
        for folder in self.root.iterdir():
            if not folder.is_dir() or folder.is_symlink() or not (folder/"take.json").is_file():
                continue
            try:
                meta = self.metadata(folder.name)
                if meta["state"] == "ready" and not (folder / "motion.npz").is_file():
                    meta["state"] = "missing"
                result.append(meta)
            except (OSError, ValueError, KeyError, MocapError):
                continue
        return sorted(result, key=lambda x: x["created"], reverse=True)

    def publish(self, journal, data, **extra):
        d = checked(data)
        path = journal.folder / "motion.npz"
        save_motion(path, d)
        load_motion(path)
        meta = self.metadata(journal.folder.name)
        meta.update(extra, state="ready", frames=len(d["times_s"]),
                    duration_s=float(d["times_s"][-1]))
        write_json(journal.folder / "take.json", meta)
        # Keep checkpoint files until publication is durable; then remove only owned chunks.
        for p in journal.folder.glob("part-*.npz"):
            p.unlink(missing_ok=True)
        return meta["id"]

    def load(self, key):
        if self.metadata(key)["state"] != "ready":
            raise ValueError("Take is not ready")
        return load_motion(self.directory(key) / "motion.npz")

    def derive(self, data, source, avatar=None, **extra):
        return self.publish(self.begin(source, avatar), data, **extra)

    def recover(self, key):
        from .capture import solve
        meta = self.metadata(key)
        if meta["state"] not in ("writing", "failed"):
            raise ValueError("Not a recoverable take")
        journal = Journal(self.directory(key))
        final = journal.folder / "motion.npz"
        data = load_motion(final) if final.is_file() else solve(journal.read())
        return self.publish(journal, data, recovered=True)

    def fail(self, journal, reason):
        meta = self.metadata(journal.folder.name)
        meta.update(state="failed", reason=str(reason)[:200])
        write_json(journal.folder / "take.json", meta)


class Journal:
    """Small atomic numeric checkpoints. Camera RGB and audio never written."""
    def __init__(self, folder):
        self.folder = folder
        self.pending = []
        self.count = len(list(folder.glob("part-*.npz")))

    def append(self, row):
        self.pending.append(row)
        if len(self.pending) >= CHUNK:
            self.flush()

    def flush(self):
        rows = self.pending
        if not rows:
            return
        names = sorted(set().union(*(r[2] or {} for r in rows)))
        scores = np.array([[(r[2] or {}).get(k, np.nan) for k in names] for r in rows])
        quats = np.array([r[3] if r[3] is not None else [np.nan]*4 for r in rows])
        save_npz(self.folder / f"part-{self.count:06d}.npz",
                 dict(times=np.array([r[0] for r in rows]), points=np.stack([r[1] for r in rows]),
                      names=np.array(names, dtype="U64"), scores=scores, quats=quats))
        self.pending = []
        self.count += 1

    def read(self):
        rows = []
        self.flush()
        for path in sorted(self.folder.glob("part-*.npz")):
            chunk = load_npz(path)
            for t, pts, f, q in zip(chunk["times"], chunk["points"], chunk["scores"], chunk["quats"]):
                rows.append((float(t), pts, {str(k): float(v) for k,v in zip(chunk["names"], f)
                            if np.isfinite(v)}, q if np.isfinite(q).all() else None))
            if len(rows) > MAX_ROWS:
                raise ValueError("Capture limit")
        return rows


class SessionController:
    """Commands are atomic; only the capture worker touches the source/journal."""
    def __init__(self, store):
        self.store = store
        self.lock = RLock()
        self.state = State.IDLE
        self.intent = None
        self.rows = []
        self.journal = None
        self.key = None
        self.avatar = None
        self.source = None
        self.reference = None
        self.elapsed = 0.
        self.last = None

    def set(self, state):
        with self.lock:
            self.state = State(state)

    def start_source(self, source, avatar=None):
        with self.lock:
            if self.state not in (State.IDLE, State.REVIEW, State.ERROR, State.READY):
                return False
            self.source, self.avatar = source, avatar
            self.state = State.PREPARING
            self.intent = None
            self.reference = None
            return True

    def ready(self, video=False):
        with self.lock:
            if self.state != State.PREPARING:
                return
            self.state = State.LIVE
            if video:
                self.record()

    def record(self):
        with self.lock:
            if self.state != State.LIVE or self.intent:
                return False
            self.intent = "record"
            self.state = State.RECORDING
            self.elapsed = 0.
            return True

    def pause(self):
        with self.lock:
            if self.state not in (State.RECORDING, State.PAUSED):
                return False
            self.state = State.PAUSED if self.state == State.RECORDING else State.RECORDING
            self.last = None
            return True

    def stop(self):
        with self.lock:
            if self.state not in (State.RECORDING, State.PAUSED):
                return False
            self.state = State.FINALIZING
            self.intent = "finalize"
            return True

    def consume(self, row):
        """Worker calls once for each valid sample. Paused capture does not advance the take."""
        with self.lock:
            if self.intent == "record":
                self.journal = self.store.begin(self.source, self.avatar)
                self.rows, self.last, self.intent = [], None, None
            if self.state != State.RECORDING or self.journal is None:
                return
            t = row[0]
            if self.last is not None:
                self.elapsed += max(1e-6, t - self.last)
            elif self.rows:
                self.elapsed += 1/15
            self.last = t
            r = (self.elapsed, *row[1:])
            self.rows.append(r)
            self.journal.append(r)
            if self.elapsed >= MAX_SECONDS or len(self.rows) >= MAX_ROWS:
                self.stop()

    def request_reference(self, profile, slot):
        with self.lock:
            if self.state not in (State.LIVE,State.RECORDING,State.PAUSED) or self.source!="camera":
                return False
            self.reference=(profile,slot)
            return True

    def pop_reference(self):
        with self.lock:
            value,self.reference=self.reference,None
            return value

    def save_reference(self,ref,packet):
        from ..face_mapping.gestures import Session
        from ..face_mapping.views import assess,accept,upgrade
        from ..face_mapping.project import save,load
        if packet.count!=1 or packet.face is None:
            raise ValueError("One visible face required")
        profile,slot=ref
        root=self.store.root/"face-map"
        s=load(root) if (root/"face.json").is_file() else Session(profile)
        if profile>s.meta["profile"]:upgrade(s,profile)
        view=assess(s,slot,packet.rgb,packet=packet,low=True)
        if not view["accepted"]:
            raise ValueError(", ".join(view["issues"]))
        accept(s,view,packet.rgb)
        save(s,root,photos=False)
        return f"Face Map: {slot} · {len(s.views)}/{s.meta['profile']}"

    def finalize(self):
        from .capture import solve
        with self.lock:
            j, rows = self.journal, self.rows
            self.journal, self.rows, self.intent = None, [], None
            self.state = State.FINALIZING
        if j is None:
            self.set(State.IDLE)
            return None
        try:
            j.flush()
            key = self.store.publish(j, solve(rows))
        except Exception as exc:
            self.store.fail(j, exc)
            self.set(State.ERROR)
            raise
        self.key = key
        self.set(State.REVIEW)
        return key
