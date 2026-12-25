"""Criterios C.9: fórmula de trastes, orden de cuerdas, contactos alcanzables e inalcanzables."""
import json
from pathlib import Path

import numpy as np
import pytest

from mocap_core.errors import MocapError
from mocap_core.instrument import annotations as notes
from mocap_core.instrument.fingering import FINGERINGS, SHAPES
from mocap_core.instrument.geometry import Instrument, pose_from_axes
from mocap_core.reconstruction.skeleton import INDEX
from test_reconstruction import build, run

PROFILE = json.loads((Path(__file__).parents[1] / "configs" / "instrument_example.json").read_text())


def test_frets_strings_and_shapes():
    g = Instrument(PROFILE)
    assert g.fret_x(12) == pytest.approx(0.325) and g.fret_x(0) == 0
    assert g.fret_x(1) == pytest.approx(0.65 * (1 - 2 ** (-1 / 12)))
    p = g.press_point(5, 3)
    assert g.fret_x(2) < p[0] < g.fret_x(3)
    ys = [g.string_y(s, 0.3) for s in (6, 5, 4, 3, 2, 1)]
    assert ys == sorted(ys) and ys[0] == pytest.approx(-ys[-1])  # diestro: 6 en -Y, 1 en +Y (suelo)
    assert Instrument({**PROFILE, "handedness": "left"}).string_y(6, 0.3) > 0
    m = pose_from_axes([0.4, 0.3, 0.3], [-0.2, 0.1, 0.3], [0, 0, 1], g)
    assert np.linalg.det(m[:3, :3]) == pytest.approx(1)
    assert m[1, 1] < 0  # +Y del instrumento mira al suelo
    with pytest.raises(MocapError):
        g.press_point(5, 0)
    for chord, items in FINGERINGS.items():  # la digitación reproduce la forma declarada
        shape = [0] * 6
        for _, string, fret in items:
            for s in range(string[1], string[0] + 1) if isinstance(string, tuple) else [string]:
                shape[6 - s] = max(shape[6 - s], fret)
        assert shape == [v or 0 for v in SHAPES[chord]], chord


def test_annotation_rules():
    hold = {"type": "chord_hold", "start_s": 0.5, "end_s": 1.0, "chord": "C"}
    check = lambda *events: notes.check({"schema_version": "1.0", "events": list(events)}, PROFILE)
    check({**hold, "use_reference": True}, {**hold, "start_s": 1.0, "end_s": 1.5, "use_reference": True})
    for bad in ({**hold}, {**hold, "end_s": 0.2, "use_reference": True},
                {**hold, "finger_contacts": [{"hand": "left", "finger": "index", "string": s, "fret": 1} for s in (1, 2)]},
                {**hold, "finger_contacts": [{"hand": "left", "finger": "index", "string": 7, "fret": 1}]}):
        with pytest.raises(MocapError):
            check(bad)
    with pytest.raises(MocapError):
        check({**hold, "use_reference": True}, {**hold, "start_s": 0.9, "end_s": 1.5, "use_reference": True})


@pytest.fixture
def scene(tmp_path):
    core, session, options = build(tmp_path, offset=False)
    status, _ = run(core, session, "reconstruct", **options)
    assert status["state"] == "succeeded", status
    return core, session


def place(core, session):
    """Mástil donde ya está la mano izquierda, cruzando hacia la derecha del actor."""
    sk = core.get_skeleton(session.dir, corrected=False)
    hand = np.median(sk["positions_m"][:, INDEX["left_middle_1"]], axis=0)
    nut = hand + [0.10, 0.03, 0.05]
    return {"type": "instrument_pose", "time_s": 0.0, "parent": "world",
            "matrix_from": {"nut": nut.tolist(), "bridge": (nut + [-0.63, -0.16, 0]).tolist(), "normal": [0, 0.1, 1]}}


def annotate(core, session, events, **overrides):
    before = core.get_skeleton(session.dir, corrected=False)
    status = core.wait_job(core.start_job(session.dir, "annotate", {
        "annotations": {"schema_version": "1.0", "events": events}, "profile": PROFILE, "overrides": overrides}), 120)
    if status["state"] == "failed":
        return status, before, None, None
    report = json.loads((session.dir / "instrument" / "report.json").read_text())
    return status, before, core.get_skeleton(session.dir), report


def test_contacts_reached_only_inside_windows(scene):
    core, session = scene
    events = [place(core, session), {"type": "chord_hold", "start_s": 1.0, "end_s": 1.6, "chord": "Em", "use_reference": True},
              {"type": "strum", "time_s": 2.2, "direction": "down", "strings": [6, 5, 4, 3, 2, 1]},
              {"type": "pluck", "time_s": 1.3, "hand": "right", "finger": "thumb", "string": 5}]
    status, before, after, report = annotate(core, session, events, max_correction_m=0.6, hand_rotation_max_deg=80)
    print(json.dumps(report["contacts"], indent=0))
    press = [c for c in report["contacts"] if c["type"] == "press"]
    assert len(press) == 2 and all(c["satisfied"] for c in press), status
    t = before["times_ns"] / 1e9
    quiet = t < 0.8
    assert np.allclose(before["positions_m"][quiet], after["positions_m"][quiet], atol=1e-6)
    assert (after["joint_state"][(t > 1.1) & (t < 1.5)][:, INDEX["left_middle_3"]] & 64).all()
    for a, b in (("left_arm", "left_forearm"), ("left_forearm", "left_hand"), ("left_index_1", "left_index_2")):
        d = np.linalg.norm(after["positions_m"][:, INDEX[a]] - after["positions_m"][:, INDEX[b]], axis=1)
        assert np.ptp(d) < 1e-6  # nada se estira
    attacks = [a for a in report["attacks"] if a["kind"] == "strum_down"]
    assert [a["string"] for a in attacks] == [6, 5, 4, 3, 2, 1] and attacks[0]["time_s"] < attacks[-1]["time_s"]
    assert core.validate_session(session.dir)["problems"] == ["cam0: vídeo=0, sidecar=90, sesión=90",
                                                              "cam1: vídeo=0, sidecar=90, sesión=90"]  # vídeos ficticios


def test_unreachable_contact_is_reported_and_pose_required(scene):
    core, session = scene
    far = place(core, session)
    for k in ("nut", "bridge"):
        far["matrix_from"][k] = (np.array(far["matrix_from"][k]) + [0, 0, 1.0]).tolist()
    hold = {"type": "chord_hold", "start_s": 1.0, "end_s": 1.4, "chord": "Em", "use_reference": True}
    status, _, after, report = annotate(core, session, [far, hold])
    assert status["state"] == "partial" and report["unreachable"] == 2 and np.isfinite(after["positions_m"]).all()
    assert any("CONTACT_UNREACHABLE" in w for w in status["warnings"])
    bare = {k: v for k, v in PROFILE.items() if k != "default_pose"}
    status = core.wait_job(core.start_job(session.dir, "annotate", {
        "annotations": {"schema_version": "1.0", "events": [hold]}, "profile": bare}), 60)
    assert status["error"]["code"] == "INSTRUMENT_POSE_MISSING"
    assert core.get_skeleton(session.dir)["positions_m"].shape[1] == 61  # la reconstrucción sigue disponible


def test_every_reference_chord_is_reachable(scene):
    core, session = scene
    events, t = [], 0.2  # postura de tocar de configs/instrument_example.json
    for chord in FINGERINGS:
        events.append({"type": "chord_hold", "start_s": round(t, 2), "end_s": round(t + 0.3, 2), "chord": chord, "use_reference": True})
        t += 0.4
    status, _, _, report = annotate(core, session, events, max_correction_m=0.6, hand_rotation_max_deg=180)
    for c in report["contacts"]:
        print(events[c["event"]]["chord"], c["finger"], c.get("string", c.get("barre_strings")), c["residual_mm"]["p95"])
    assert status["state"] == "succeeded" and len(report["contacts"]) == sum(map(len, FINGERINGS.values()))


def test_instrument_pose_from_marked_pixels_and_attachment(scene):
    from mocap_core.instrument.markers import local_points
    from synthetic import cameras
    core, session = scene
    g = Instrument(PROFILE)
    quality = json.loads((session.dir / "reconstruction" / "quality.json").read_text())
    to_canonical = np.array(quality["frame"]["reconstruction_to_canonical"])
    event = place(core, session)
    spec = event["matrix_from"]
    truth = pose_from_axes(spec["nut"], spec["bridge"], spec["normal"], g)
    names = ("nut_string_6", "nut_string_1", "bridge_string_6", "bridge_string_1")
    seen, ref = [], cameras()["cam0"]
    for cid, cam in cameras().items():
        for name in names:
            world = truth[:3, :3] @ local_points(g)[name] + truth[:3, 3]
            inner = to_canonical[:3, :3].T @ (world - to_canonical[:3, 3])  # espacio de cam0
            px = cam.project((ref.R.T @ (inner - ref.t))[None])[0]
            seen.append({"camera_id": cid, "point": name, "px": px.tolist()})
    status, _, _, report = annotate(core, session, [{"type": "instrument_pose", "time_s": 0.0, "observations": seen, "attach": "chest"}])
    assert status["state"] == "succeeded", status
    assert report["instrument_pose"]["keyframes"][0]["residual_mm"] < 0.5
    with np.load(session.dir / "instrument" / "contacts.npz") as z:
        assert np.allclose(z["instrument_position_m"][0], truth[:3, 3], atol=1e-3)
        assert z["instrument_known"].all() and not z["instrument_tracked"].any()
    seen[0]["px"][0] += 80  # un punto mal marcado no produce una pose
    status, *_ = annotate(core, session, [{"type": "instrument_pose", "time_s": 0.0, "observations": seen}])
    assert status["error"]["code"] == "INSTRUMENT_POSE_INVALID"


def test_physical_markers_track_a_moving_instrument(tmp_path):
    import cv2
    from mocap_core.reconstruction.orientation import axis_angle
    from synthetic import SIZE, cameras, render_board
    core, session, options = build(tmp_path, offset=False)
    run(core, session, "reconstruct", **options)
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    sheet = np.full((400, 400), 255, np.uint8)
    sheet[100:300, 100:300] = cv2.aruco.generateImageMarker(dictionary, 7, 200)
    fake = {"square_length_m": 0.10, "square_px": 200}  # marcador de 10 cm; el origen de render está a medio cuadro
    ref = cameras()["cam0"]
    motion = [(axis_angle(np.array([0, 1.0, 0]), 0.2 + 0.02 * f) @ np.diag([1.0, -1, -1]), np.array([-0.05 + 0.01 * f, 0.2, 0.3])) for f in range(6)]
    for cid, cam in cameras().items():
        writer = cv2.VideoWriter(str(session.dir / "capture" / f"{cid}.avi"), cv2.VideoWriter_fourcc(*"MJPG"), 30, SIZE)
        for r, t in motion:
            writer.write(cv2.cvtColor(render_board(sheet, fake, r, t, cam, SIZE), cv2.COLOR_GRAY2BGR))
        writer.release()
    # esquinas del marcador en el mismo plano local: 0..10 cm desde el origen de render
    profile = {**PROFILE, "marker_layout": [{"dictionary": "DICT_4X4_50", "id": 7, "corners_local":
                                              [[0, 0, 0], [0.1, 0, 0], [0.1, 0.1, 0], [0, 0.1, 0]]}]}
    status = core.wait_job(core.start_job(session.dir, "annotate", {"annotations": {"schema_version": "1.0", "events": []},
                                                                     "profile": profile}), 60)
    assert status["state"] == "succeeded", status
    quality = json.loads((session.dir / "reconstruction" / "quality.json").read_text())
    m = np.array(quality["frame"]["reconstruction_to_canonical"])
    with np.load(session.dir / "instrument" / "contacts.npz") as z:
        assert z["instrument_tracked"][:6].all() and not z["instrument_tracked"][6:].any()
        for f, (_, t) in enumerate(motion):
            expected = m[:3, :3] @ (ref.R @ t + ref.t) + m[:3, 3]
            d = np.linalg.norm(z["instrument_position_m"][f] - expected)
            print("marcador mm", d * 1000)
            assert d < 0.006
