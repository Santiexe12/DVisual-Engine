"""Etapa de instrumento: anotaciones + perfil -> esqueleto corregido, sin tocar la reconstrucción."""
from __future__ import annotations

import numpy as np

from .. import SCHEMA_VERSION
from ..errors import MocapError
from ..paths import atomic_open, read_json, sha256_file, sha256_json, write_json
from ..reconstruction.orientation import to_matrix, to_quat
from ..reconstruction.skeleton import INDEX, pack
from ..tracking.association import SIDES
from . import annotations as notes
from . import contact
from .geometry import Instrument, pose_from_axes


def _err(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="instrument", recoverable=True, context=context)


def _pose_keys(events, instrument, cams_loader, to_canonical, cfg) -> tuple[list[dict], list[dict]]:
    from . import markers  # only camera/marker reconstruction requires OpenCV
    keys, sources, cams = [], [], None
    for i, event in enumerate(events):
        if event["type"] != "instrument_pose":
            continue
        given = [k for k in ("matrix_from", "points", "observations") if k in event]
        if len(given) != 1:
            raise _err("ANNOTATION_INVALID", f"Evento {i}: use solo uno de matrix_from, points u observations")
        parent, residual = event.get("parent", "world"), None
        if "matrix_from" in event:
            spec = event["matrix_from"]
            matrix, method = pose_from_axes(spec["nut"], spec["bridge"], spec["normal"], instrument), "manual"
        elif "points" in event:
            names = list(event["points"])
            matrix, residual = markers.rigid_fit(names, np.array([event["points"][n] for n in names], float),
                                                 instrument, cfg["max_rigid_residual_m"])
            method = "manual_points"
        else:
            if cams is None:
                cams = cams_loader()
            matrix, residual = markers.from_observations(event["observations"], cams, to_canonical, instrument,
                                                         cfg["max_rigid_residual_m"])
            method, parent = "triangulated_points", "world"
        keys.append({"t": event["time_s"], "parent": parent, "matrix": matrix, "attach": event.get("attach")})
        sources.append({"event": i, "method": method, "residual_mm": None if residual is None else round(residual * 1000, 2)})
    return sorted(keys, key=lambda k: k["t"]), sources


def _attach(keys, times, parents) -> None:
    """attach: fija al torso o pelvis una pose dada en el mundo, tomando ese cuadro como referencia."""
    for key in keys:
        if key["attach"] and key["parent"] == "world":
            f = int(np.argmin(np.abs(times / 1e9 - key["t"])))
            glob, pos = parents[key["attach"]]
            inverse = np.eye(4)
            inverse[:3, :3], inverse[:3, 3] = glob[f].T, -glob[f].T @ pos[f]
            key["matrix"], key["parent"] = inverse @ key["matrix"], key["attach"]


def _windows(events, profile, instrument, t, cfg) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {"left": [], "right": []}
    blend, clear = cfg["blend_s"], cfg["clearance_m"]
    for i, event in enumerate(events):
        if event["type"] == "chord_hold":
            weight = contact.ramp(t, event["start_s"], event["end_s"], blend)
            check = (t >= event["start_s"]) & (t < event["end_s"])
            for other in events:  # la transición de un acorde nunca invade la ventana de otro
                if other is not event and other["type"] == "chord_hold":
                    inside = (t >= other["start_s"]) & (t < other["end_s"]) & ~check
                    weight = np.where(inside, 0.0, weight)
            for c in notes.contacts_of(event, profile):
                if "barre_strings" in c:
                    far, near = max(c["barre_strings"]), min(c["barre_strings"])
                    point = instrument.press_point(far, c["fret"])
                    knuckle = instrument.press_point(near, c["fret"]) + [0, 0, 0.006]
                    label = {"finger": c["finger"], "barre_strings": [far, near], "fret": c["fret"]}
                else:
                    point, knuckle = instrument.press_point(c["string"], c["fret"]), None
                    label = {"finger": c["finger"], "string": c["string"], "fret": c["fret"]}
                out[c["hand"]].append({"event": i, "contact": {"type": "press", "hand": c["hand"], **label},
                                       "finger": c["finger"], "weight": weight, "check": check, "mode": "press",
                                       "target": lambda f, p=point: p, "place": lambda f, p=point: p,
                                       "knuckle": None if knuckle is None else tuple(knuckle)})
        elif event["type"] == "pluck":
            at, x = event["time_s"], instrument.pluck_x
            point = instrument.string_point(event["string"], x)
            # el pulgar empuja hacia las agudas; los demás dedos, hacia las graves
            across = instrument.sign * (1 if event["finger"] == "thumb" else -1)

            def move(f, p=point, at=at, across=across):
                d = t[f] - at
                before, after = np.clip(-d / 0.10, 0, 1), np.clip(d / 0.06, 0, 1)
                return p + np.array([0, across * 0.006 * after, clear * before + clear * max(0.0, 2 * after - 1)])

            nearest = np.zeros(len(t), bool)
            nearest[int(np.argmin(np.abs(t - at)))] = True
            out[event["hand"]].append({"event": i, "contact": {"type": "pluck", "hand": event["hand"], "string": event["string"],
                                                               "finger": event["finger"]},
                                       "finger": event["finger"], "weight": contact.ramp(t, at - 0.10, at + 0.12, blend),
                                       "check": nearest, "mode": "pluck", "target": move, "place": lambda f, p=point: p})
        elif event["type"] == "strum":
            strings, finger = event["strings"], event.get("finger", "index")
            start, duration = event["time_s"], event.get("duration_s", 0.12)
            x = instrument.pluck_x
            first, last = (instrument.string_y(strings[k], x) for k in (0, -1))
            margin = np.sign(last - first) * 0.012 if last != first else 0.012
            down = event["direction"] == "down"
            if len(strings) > 1 and (strings[0] > strings[-1]) != down:
                raise _err("ANNOTATION_INVALID", f"Evento {i}: 'down' recorre de graves (6) a agudas (1), 'up' al revés")

            def sweep(f, a=first, b=last, m=margin, start=start, duration=duration):
                u = (t[f] - start) / duration
                y = a - m + (b - a + 2 * m) * np.clip((u + 0.15) / 1.3, 0, 1)
                lift = clear * np.clip(max(-u, u - 1) / 0.5, 0, 1)
                return instrument.nut + np.array([x, y, lift])

            out[event.get("hand", "right" if profile["handedness"] == "right" else "left")].append({
                "event": i, "contact": {"type": "strum", "direction": event["direction"], "strings": strings, "finger": finger},
                "finger": finger, "weight": contact.ramp(t, start - 0.05, start + duration + 0.05, blend),
                "check": (t >= start) & (t <= start + duration), "mode": "strum", "target": sweep, "place": sweep})
    return out


def attacks(events: list[dict]) -> list[dict]:
    """Instantes de contacto por cuerda declarados en las anotaciones (no detectados)."""
    out = []
    for i, e in enumerate(events):
        if e["type"] == "pluck":
            out.append({"event": i, "time_s": e["time_s"], "string": e["string"], "kind": "pluck"})
        elif e["type"] == "strum":
            n = len(e["strings"])
            duration = e.get("duration_s", 0.12)
            out += [{"event": i, "time_s": round(e["time_s"] + duration * k / max(1, n - 1), 4), "string": s,
                     "kind": f"strum_{e['direction']}"} for k, s in enumerate(e["strings"])]
    return sorted(out, key=lambda a: a["time_s"])


def solve_contacts(local, root, offsets, state, poses, known, t, events, profile, instrument, cfg, cancelled,
                   available=lambda hand, finger: True, skipped: list | None = None) -> list[dict]:
    """Corrige `local` y `state` en su sitio. Sirve para el esqueleto del actor y para el de un rig."""
    windows, records = _windows(events, profile, instrument, t, cfg), []
    for side, hand in enumerate(SIDES):
        items = [w for w in windows[hand] if available(hand, w["finger"])]
        if skipped is not None:
            skipped += [f"{hand}_{w['finger']}" for w in windows[hand] if not available(hand, w["finger"])]
        if not items:
            continue
        needed = np.max([w["weight"] for w in items], axis=0) > 1e-3
        if (needed & ~known).any():
            raise _err("INSTRUMENT_POSE_MISSING", "Falta la pose del instrumento: anote instrument_pose, use marcadores o "
                       "defina default_pose en el perfil. La reconstrucción sigue siendo utilizable sin contactos")
        before, before_state = local.copy(), state.copy()

        def solve(guided=frozenset()):
            local[:], state[:] = before, before_state
            for w in items:
                w["guided"] = w["event"] in guided
            return contact.solve_hand(local, root, offsets, state, side, items, poses, instrument, t, cfg, cancelled)

        def score(found, event):
            mine = [r for r in found if r["event"] == event]
            return (sum(r["satisfied"] for r in mine), -sum(r["residual_mm"]["p95"] for r in mine if r["residual_mm"]))

        found = solve()
        missed = frozenset(r["event"] for r in found if r["type"] == "press" and r["frames"] and not r["satisfied"])
        if missed and not cancelled():
            # segundo intento: orientar la mano como para tocar, dentro de hand_rotation_max_deg
            again = solve(missed)
            better = frozenset(e for e in missed if score(again, e) > score(found, e))
            found = again if better == missed else solve(better)
            found = [{**r, "guided_orientation": r["event"] in better} for r in found]
        records += found
    return records


def run_instrument(session, data: dict, profile: dict, cfg: dict, cams_loader, job) -> dict:
    from . import markers
    if not session.outputs_valid("reconstruction"):
        raise _err("STAGE_NOT_READY", "Reconstruya la sesión antes de aplicar contactos")
    instrument = Instrument(profile)
    notes.check(data, profile)
    skeleton_path = session.dir / "reconstruction" / "skeleton.npz"
    fingerprint = sha256_json({"v": "instrument-1", "skeleton": sha256_file(skeleton_path), "profile": profile,
                               "annotations": data, "cfg": cfg})
    folder = session.dir / "instrument"
    if session.stages.get("instrument", {}).get("fingerprint") == fingerprint and session.outputs_valid("instrument"):
        job.emit("job.progress", "CACHE_HIT", "Contactos vigentes reutilizados")
        return read_json(folder / "report.json")
    session.invalidate("instrument")
    folder.mkdir(exist_ok=True)
    quality = read_json(session.dir / "reconstruction" / "quality.json")
    to_canonical = np.array(quality["frame"]["reconstruction_to_canonical"])
    with np.load(skeleton_path, allow_pickle=False) as archive:
        sk = {k: archive[k] for k in archive.files}
    times, t = sk["times_ns"], sk["times_ns"] / 1e9
    events = data["events"]
    glob = to_matrix(sk["global_quat_xyzw"])
    parents = {n: (glob[:, INDEX[n]], sk["positions_m"][:, INDEX[n]]) for n in ("hips", "chest")}

    keys, sources = _pose_keys(events, instrument, cams_loader, to_canonical, cfg)
    _attach(keys, times, parents)
    pose_state = "annotated"
    if not keys:
        fallback = markers.default_pose(instrument)
        if fallback:
            keys, pose_state = [fallback], "profile_default"
    poses = markers.trajectory(times, keys, parents) if keys else np.full((len(t), 4, 4), np.nan)
    tracked = np.zeros(len(t), bool)
    if profile["marker_layout"] and quality["mode"] == "multi_calibrated":
        meta = read_json(session.dir / "tracking" / "metadata.json")["cameras"]
        with np.load(session.dir / "sync" / "pairs.npz", allow_pickle=False) as archive:
            pairs = {k: archive[k] for k in archive.files}
        found = markers.track_markers(session, instrument, cams_loader(), pairs, {c: m["mirrored"] for c, m in meta.items()},
                                      times, to_canonical, cfg["max_rigid_residual_m"], job)
        for row, matrix in found.items():
            poses[row], tracked[row] = matrix, True
    known = np.isfinite(poses).all(axis=(1, 2))
    local, state = to_matrix(sk["local_quat_xyzw"]), sk["joint_state"].copy()
    records = solve_contacts(local, sk["root_position_m"], sk["rest_offsets_m"], state, poses, known, t, events, profile,
                             instrument, cfg, job.cancel_event.is_set)
    if job.cancel_event.is_set():
        raise _err("CANCELLED", "Cancelado")
    result = pack(local, sk["root_position_m"], sk["rest_offsets_m"], state)
    unmet = [r for r in records if not r["satisfied"]]
    pose_quat = np.where(known[:, None], to_quat(np.where(known[:, None, None], poses[:, :3, :3], np.eye(3))), np.nan)
    with atomic_open(folder / "skeleton.npz", "wb") as fh:
        np.savez_compressed(fh, times_ns=times, **result)
    with atomic_open(folder / "contacts.npz", "wb") as fh:
        np.savez_compressed(fh, times_ns=times, instrument_position_m=poses[:, :3, 3], instrument_quat_xyzw=pose_quat,
                            instrument_known=known, instrument_tracked=tracked,
                            corrected=((state & contact.CONTACT) > 0).any(axis=1))
    write_json(folder / "profile.json", profile)
    write_json(folder / "annotations.json", data)
    report = {"schema_version": SCHEMA_VERSION, "instrument_pose": {
                  "state": pose_state if keys else ("tracked" if tracked.any() else "none"), "keyframes": sources,
                  "tracked_fraction": round(float(tracked.mean()), 4),
                  "note": "Solo 'tracked' y 'triangulated_points' son medidas; el resto es una pose anclada o declarada"},
              "contacts": records, "unreachable": len(unmet), "attacks": attacks(events), "warnings": instrument.warnings,
              "provenance": "contact_estimate: corrección por anotación, no evidencia de qué cuerda sonó"}
    write_json(folder / "report.json", report)
    session.publish_stage("instrument", "succeeded", [f"instrument/{n}" for n in (
        "skeleton.npz", "contacts.npz", "profile.json", "annotations.json", "report.json")], fingerprint=fingerprint, parameters=cfg)
    for message in instrument.warnings:
        job.warn("INSTRUMENT_UNMEASURED", message)
    for r in unmet:
        job.warn("CONTACT_UNREACHABLE", f"Evento {r['event']}: {r.get('finger')} no alcanza su contacto; se relajó", contact=r)
    return report
