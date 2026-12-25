"""Criterios D.5 sin Blender: correspondencia, reposos distintos, proporciones y clips."""
import json
from pathlib import Path

import numpy as np
import pytest

from mocap_core.errors import MocapError
from mocap_core.export import clips, retarget
from mocap_core.export.rig import Target, check, resolve, test_rig as build_rig
from mocap_core.reconstruction.orientation import axis_angle, basis, to_matrix, to_quat
from mocap_core.reconstruction.skeleton import INDEX, NAMES, PARENTS, forward_kinematics

PROFILE = json.loads((Path(__file__).parents[1] / "configs" / "retarget_mixamo.json").read_text())


def described(**options):
    """El rig de prueba tal como lo describiría Blender, con ejes de hueso giados arbitrariamente."""
    raw, bones = build_rig(**options), []
    for b in raw["bones"]:
        head, tail = np.array(b["head"]), np.array(b["tail"])
        along = tail - head
        frame = basis(along, np.cross(along, [0.3, 0.2, 0.93]))
        m = np.eye(4)
        m[:3, :3] = np.stack([frame[:, 1], frame[:, 0], -frame[:, 2]], 1) @ axis_angle(np.array([0, 1.0, 0]), b["roll"])
        m[:3, 3] = head
        bones.append({**b, "matrix_local": m.tolist(), "length": float(np.linalg.norm(along)), "use_inherit_rotation": True})
    return {"bones": bones, "matrix_world": raw["matrix_world"], "initial_pose_differs_from_rest": [], "constrained_bones": [], "meshes": []}


def movement(frames=5):
    rng = np.random.default_rng(3)
    local = np.tile(np.eye(3), (frames, len(NAMES), 1, 1))
    for j, name in enumerate(NAMES):
        if name.endswith("_tip") or name.endswith(("_toe", "_shoulder")):
            continue
        for f in range(1, frames):
            axis = rng.normal(size=3)
            local[f, j] = axis_angle(axis / np.linalg.norm(axis), rng.uniform(-0.6, 0.6))
    return local


@pytest.mark.parametrize("options", [{}, {"arm_drop_deg": 45, "height": 0.8, "object_scale": 1.0}, {"prefix": "hero:mixamorig1:"}])
def test_directions_lengths_and_palms_survive_any_rest_pose(options):
    rig = described(**options)
    check(rig)
    mapping, warnings = resolve(rig, PROFILE)
    assert len(mapping) == 61 and not warnings
    target = Target(rig, mapping)
    local = movement()
    out = retarget.apply(retarget.adapt(local, target), np.zeros((5, 3)), target)
    glob, _ = forward_kinematics(local, np.zeros((5, 3)), np.zeros((len(NAMES), 3)))
    heads = {n: out["heads_world"][:, i] for i, n in enumerate(target.names)}
    a = target.axes
    assert np.allclose(a, [[1, 0, 0], [0, 0, -1], [0, 1, 0]])  # mira a -Y, arriba +Z
    from mocap_core.reconstruction.skeleton import thumb_rest
    for side, s in (("left", 1), ("right", -1)):
        rest = {"arm": ("forearm", [s, 0, 0]), "forearm": ("hand", [s, 0, 0]), "hand": ("middle_1", [s, 0, 0]),
                "index_1": ("index_2", [s, 0, 0]), "ring_3": ("ring_tip", [s, 0, 0]), "thumb_1": ("thumb_2", thumb_rest(0 if s > 0 else 1)),
                "upleg": ("leg", [0, -1, 0]), "leg": ("foot", [0, -1, 0])}
        for part, (child, direction) in rest.items():
            joint = f"{side}_{part}"
            got = heads[mapping[f"{side}_{child}"]] - heads[mapping[joint]]
            want = glob[:, INDEX[joint]] @ direction @ a.T
            cosine = (got * want).sum(1) / np.linalg.norm(got, axis=1)
            assert np.degrees(np.arccos(np.clip(cosine, -1, 1))).max() < 0.05, joint
        across = heads[mapping[f"{side}_index_1"]] - heads[mapping[f"{side}_pinky_1"]]
        reach = heads[mapping[f"{side}_middle_1"]] - heads[mapping[f"{side}_hand"]]
        dorsal = np.cross(across, reach) * s
        assert ((dorsal @ a) * glob[:, INDEX[f"{side}_hand"], :, 1]).sum(1).min() > 0.98 * np.linalg.norm(dorsal, axis=1).min()
    for i, p in enumerate(target.parent):  # ningún hueso cambia de longitud
        if p >= 0:
            d = np.linalg.norm(out["heads_world"][:, i] - out["heads_world"][:, p], axis=1)
            assert d == pytest.approx(np.linalg.norm(target.head[target.names[i]] - target.head[target.names[p]]), abs=1e-6)
    # el esqueleto adaptado que usa el solver de contactos coincide con el rig real
    _, pos = forward_kinematics(retarget.adapt(local, target), np.zeros((5, 3)), target.offsets)
    for joint in ("left_index_tip", "right_thumb_tip", "right_hand", "head", "left_foot"):
        assert np.allclose(pos[:, INDEX[joint]] @ a.T + target.point["hips"], heads[mapping[joint]], atol=1e-6), joint


def test_incomplete_ambiguous_and_broken_rigs():
    rig = described(fingers=False)
    mapping, warnings = resolve(rig, PROFILE)
    assert "30 de 30" in warnings[0] and "left_hand" in mapping
    target = Target(rig, mapping)
    out = retarget.apply(retarget.adapt(movement(), target), np.zeros((5, 3)), target)
    assert np.isfinite(out["basis_wxyz"]).all()

    rig = described()
    rig["bones"].append({**rig["bones"][8], "name": "otro:" + rig["bones"][8]["name"].split(":")[1]})
    with pytest.raises(MocapError, match="RIG_AMBIGUOUS"):
        resolve(rig, PROFILE)
    wanted = described()["bones"][8]["name"]
    joint = next(j for j, n in resolve(described(), PROFILE)[0].items() if n == wanted)
    assert resolve(rig, {**PROFILE, "overrides": {joint: wanted}})[0][joint] == wanted

    rig = described()
    rig["bones"] = [b for b in rig["bones"] if "RightForeArm" not in b["name"]]
    with pytest.raises(MocapError, match="RIG_MISSING_BONES.*right_forearm"):
        resolve(rig, PROFILE)
    for column, factor, text in ((0, -1, "negativa"), (1, 2, "no uniforme")):
        rig = described()
        m = np.array(rig["matrix_world"])
        m[:3, column] *= factor
        rig["matrix_world"] = m.tolist()
        with pytest.raises(MocapError, match=text):
            check(rig)


def test_clip_frames_loop_and_validation():
    t = np.arange(121) / 30
    q = np.tile(np.array([0, 0, 0, 1.0]), (121, 2, 1))
    q[:, 1] = to_quat(np.array([axis_angle(np.array([0, 0, 1.0]), 0.5 * np.sin(1.3 * v)) for v in t]))
    sampler = clips.Sampler(t, q, np.zeros((121, 3)), np.ones((121, 2), np.uint8))
    base = {"clip_id": "a", "start_s": 1.0, "end_s": 3.0}
    at, out, *_ = clips.sample(sampler, clips.check(base, 4.0))
    assert len(at) == 61 and at[-1] == pytest.approx(3.0)
    assert len(clips.frame_times(clips.check({**base, "fps": 24}, 4.0))) == 49
    assert np.abs((out[:, 1] * to_quat(np.array([axis_angle(np.array([0, 0, 1.0]), 0.5 * np.sin(1.3 * v)) for v in at]))).sum(1)).min() > 0.99999
    at, out, _, _, info = clips.sample(sampler, clips.check({**base, "loop": True}, 4.0))
    assert len(at) == 60  # sin repetir el cuadro inicial
    step = np.degrees(2 * np.arccos(np.clip(np.abs((out[1:, 1] * out[:-1, 1]).sum(1)), 0, 1))).max()
    assert info["loop_seam_max_deg"] < 1.5 * step
    assert clips.fps_ratio(29.97) == (30, 1.001)
    for bad in ({"clip_id": "../x"}, {"clip_id": "nul"}, {"end_s": 9.0}, {"start_s": 3.0}, {"type": "baile"}, {"fps": 29.5}, {"root_mode": "x"}):
        with pytest.raises(MocapError):
            clips.check({**base, **bad}, 4.0)
    clips.check({**base, "type": "transition_C_Am"}, 4.0)


def test_adapted_skeleton_keeps_global_rotation_without_spine():
    rig = described()
    mapping, _ = resolve(rig, {**PROFILE, "overrides": {"spine": None, "left_shoulder": None}})
    target, local = Target(rig, mapping), movement()
    before, _ = forward_kinematics(local, np.zeros((5, 3)), target.offsets)
    after, _ = forward_kinematics(retarget.adapt(local, target), np.zeros((5, 3)), target.offsets)
    assert np.allclose(before[:, INDEX["left_arm"]], after[:, INDEX["left_arm"]]) and PARENTS[INDEX["spine"]] == 0
    assert np.allclose(to_matrix(to_quat(before)), before)
