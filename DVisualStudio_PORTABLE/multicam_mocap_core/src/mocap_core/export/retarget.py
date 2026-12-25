"""Transferencia de rotaciones al rig: huesos de longitud intacta y poses relativas a su reposo."""
from __future__ import annotations

import numpy as np

from ..reconstruction.orientation import continuous, to_quat
from ..reconstruction.skeleton import INDEX, NAMES, PARENTS, forward_kinematics
from .rig import Target


def adapt(local: np.ndarray, target: Target) -> np.ndarray:
    """Esqueleto canónico con las proporciones del rig. Una articulación que el rig no tiene se funde con
    su padre, y sus hijas conservan la orientación global."""
    glob, _ = forward_kinematics(local, np.zeros((len(local), 3)), np.zeros((len(NAMES), 3)))
    for j, p in enumerate(PARENTS):
        if p >= 0 and not target.present[j]:
            glob[:, j] = glob[:, p]
    out = glob.copy()
    for j, p in enumerate(PARENTS):
        if p >= 0:
            out[:, j] = np.swapaxes(glob[:, p], 1, 2) @ glob[:, j]
    return out


def apply(local: np.ndarray, root: np.ndarray, target: Target) -> dict:
    """local: esqueleto ya adaptado; root: desplazamiento de la pelvis (m, canónico) desde su reposo.

    pose_mundo(hueso) = A · D(articulación) · Aᵀ · alineación(hueso) · reposo_mundo(hueso)
    """
    frames, a = len(local), target.axes
    glob, _ = forward_kinematics(local, root, target.offsets)
    joint_of = {n: j for j, n in target.mapping.items() if not j.endswith("_toe")}
    pose = np.tile(np.eye(4), (frames, len(target.names), 1, 1))
    basis = np.empty_like(pose)
    inverse_world = np.linalg.inv(target.world)
    for i in target.order:
        p = target.parent[i]
        rest = target.rest[i] if p < 0 else np.linalg.inv(target.rest[p]) @ target.rest[i]
        neutral = np.broadcast_to(rest, pose[:, i].shape) if p < 0 else pose[:, p] @ rest
        pose[:, i] = neutral
        joint = joint_of.get(target.names[i])
        if joint:
            world = a @ glob[:, INDEX[joint]] @ a.T @ target.align[joint] @ target.rw @ target.rest[i][:3, :3]
            pose[:, i, :3, :3] = target.rw.T @ world
            if joint == "hips":
                position = target.point["hips"] + root @ a.T
                pose[:, i, :3, 3] = position @ inverse_world[:3, :3].T + inverse_world[:3, 3]
        basis[:, i] = np.linalg.inv(neutral) @ pose[:, i]
    quat = continuous(to_quat(basis[..., :3, :3]))
    heads = pose[..., :3, 3] @ target.world[:3, :3].T + target.world[:3, 3]
    hips = target.names.index(target.mapping["hips"])
    return {"basis_wxyz": quat[..., [3, 0, 1, 2]], "root_location": basis[:, hips, :3, 3], "heads_world": heads,
            "rotations_world": target.rw @ pose[..., :3, :3], "driven": sorted(joint_of, key=target.names.index)}


def body_ratio(target: Target, offsets: np.ndarray) -> float:
    """Tamaño del torso del rig respecto al del actor."""
    def torso(o):
        return np.linalg.norm(o[INDEX["spine"]] + o[INDEX["chest"]] + o[INDEX["neck"]])
    own, actor = torso(target.offsets), torso(offsets)
    if not target.offsets[INDEX["neck"]].any():
        own, actor = np.linalg.norm(target.offsets[[INDEX["left_forearm"], INDEX["left_hand"]]], axis=1).sum(), \
            np.linalg.norm(offsets[[INDEX["left_forearm"], INDEX["left_hand"]]], axis=1).sum()
    return float(own / actor)
