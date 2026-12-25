"""Lectura crítica de un rig: validación, correspondencia semántica y rig de prueba generado."""
from __future__ import annotations

import re

import numpy as np

from ..errors import MocapError
from ..reconstruction.orientation import basis, unit
from ..reconstruction.skeleton import FINGERS, INDEX, NAMES, SIDES, X, Y, Z, side_sign, thumb_rest
from ..reconstruction.skeleton import PARENTS as _PARENTS
from ..schema import validate

REQUIRED = ["hips", "chest", "head"] + [f"{s}_{j}" for s in SIDES for j in ("arm", "forearm", "hand")]


def _err(code: str, message: str, **context) -> MocapError:
    return MocapError(code, message, stage="retarget", recoverable=True, context=context)


def normalize(name: str) -> str:
    """'personaje:mixamorig1:LeftArm' -> 'leftarm'. Solo quita espacios de nombres y el prefijo de Mixamo."""
    name = re.split(r"[:|]", name)[-1]
    return re.sub(r"^mixamorig\d*[_.]?", "", name, flags=re.IGNORECASE).lower()


def resolve(rig: dict, profile: dict) -> tuple[dict[str, str], list[str]]:
    """articulación canónica -> hueso. Coincidencia exacta tras normalizar; una ambigüedad es un error."""
    validate(profile, "rig_profile")
    names = [b["name"] for b in rig["bones"]]
    groups: dict[str, list[str]] = {}
    for name in names:
        groups.setdefault(normalize(name), []).append(name)
    mapping, conflicts, warnings = {}, [], []
    for joint, candidates in profile["bones"].items():
        if joint not in INDEX:
            raise _err("RIG_PROFILE_INVALID", f"Articulación desconocida en el perfil: {joint}")
        if joint in profile["overrides"]:
            continue
        for candidate in candidates:
            found = groups.get(normalize(candidate), [])
            if len(found) > 1:
                conflicts.append(f"{joint}: {found}")
            if found:
                mapping[joint] = found[0]
                break
    for joint, name in profile["overrides"].items():
        if joint not in INDEX or (name is not None and name not in names):
            raise _err("RIG_PROFILE_INVALID", f"Override no válido: {joint} -> {name}")
        mapping.pop(joint, None)
        if name is not None:
            mapping[joint] = name
    if mapping.get("spine") == mapping.get("chest"):
        mapping.pop("spine", None)  # columna de un solo hueso
    if conflicts:
        raise _err("RIG_AMBIGUOUS", "Varios huesos coinciden; elija con overrides: " + "; ".join(conflicts))
    used: dict[str, str] = {}
    for joint, name in mapping.items():
        if name in used:
            raise _err("RIG_AMBIGUOUS", f"'{name}' corresponde a {used[name]} y a {joint}")
        used[name] = joint
    missing = [j for j in REQUIRED if j not in mapping]
    if missing:
        raise _err("RIG_MISSING_BONES", f"Faltan huesos imprescindibles: {', '.join(missing)}", missing=missing)
    parent = {b["name"]: b["parent"] for b in rig["bones"]}

    def ancestors(name):
        while (name := parent[name]) is not None:
            yield name

    for joint, name in mapping.items():  # la jerarquía real debe respetar la canónica
        above = INDEX[joint]
        while (above := _PARENTS[above]) >= 0:
            if NAMES[above] in mapping:
                if mapping[NAMES[above]] not in ancestors(name):
                    raise _err("RIG_HIERARCHY", f"{name} no desciende de {mapping[NAMES[above]]}")
                break
    absent = [j for j in NAMES if j not in mapping and not j.endswith(("_tip", "_toe")) and j not in ("spine", "neck")]
    fingers = [j for j in absent if any(f"_{f}_" in j for f in FINGERS)]
    if fingers:
        warnings.append(f"El rig no tiene {len(fingers)} de 30 falanges: esa parte de la captura no se aplica")
    if others := [j for j in absent if j not in fingers]:
        warnings.append(f"Sin equivalente en el rig: {', '.join(others)}")
    return mapping, warnings





def check(rig: dict) -> list[str]:
    """Rechaza transformaciones que falsearían la animación."""
    world = np.array(rig["matrix_world"])
    scale = np.linalg.norm(world[:3, :3], axis=0)
    if np.linalg.det(world[:3, :3]) <= 0:
        raise _err("RIG_INVALID", "El objeto del esqueleto tiene escala negativa o nula")
    if np.ptp(scale) > 1e-3 * scale.max():
        raise _err("RIG_INVALID", f"El objeto del esqueleto tiene escala no uniforme {np.round(scale, 5).tolist()}")
    warnings = []
    for bone in rig["bones"]:
        r = np.array(bone["matrix_local"])[:3, :3]
        if not np.allclose(r @ r.T, np.eye(3), atol=1e-3) or np.linalg.det(r) < 0.99:
            raise _err("RIG_INVALID", f"Matriz de reposo singular o con escala en {bone['name']}")
        if not bone["use_inherit_rotation"]:
            raise _err("RIG_INVALID", f"{bone['name']} no hereda rotación: no admitido")
    if rig["initial_pose_differs_from_rest"]:
        warnings.append("El archivo trae una pose distinta del reposo; se usa el reposo")
    if rig["constrained_bones"]:
        warnings.append("Las restricciones del rig se ignoran en la copia exportada")
    for mesh in rig["meshes"]:
        if mesh["groups_without_bone"]:
            warnings.append(f"{mesh['name']}: {len(mesh['groups_without_bone'])} grupos de vértices sin hueso")
    return warnings


class Target:
    """Relación entre el reposo canónico (T, rotaciones identidad) y el reposo real del rig."""

    def __init__(self, rig: dict, mapping: dict[str, str]):
        self.rig, self.mapping = rig, mapping
        self.world = np.array(rig["matrix_world"])
        self.scale = float(np.linalg.norm(self.world[:3, 0]))
        self.rw = self.world[:3, :3] / self.scale
        self.names = [b["name"] for b in rig["bones"]]
        order, placed = [], set()
        while len(order) < len(self.names):  # padres antes que hijos
            for i, b in enumerate(rig["bones"]):
                if i not in placed and (b["parent"] is None or b["parent"] in {self.names[k] for k in placed}):
                    order.append(i)
                    placed.add(i)
        self.order = order
        self.parent = [self.names.index(b["parent"]) if b["parent"] else -1 for b in rig["bones"]]
        self.rest = np.array([b["matrix_local"] for b in rig["bones"]])
        to_world = lambda p: self.world[:3, :3] @ np.asarray(p) + self.world[:3, 3]
        self.head = {b["name"]: to_world(b["head"]) for b in rig["bones"]}
        self.tail = {b["name"]: to_world(b["tail"]) for b in rig["bones"]}
        self.point = {j: self.head[n] for j, n in mapping.items()}
        self._tips()
        self.axes = self._axes()
        self.align = {j: self._align(j) for j in mapping}
        self.offsets, self.present = self._offsets()

    def _tips(self) -> None:
        for s in SIDES:
            for f in FINGERS:
                last = self.mapping.get(f"{s}_{f}_3")
                if last and f"{s}_{f}_tip" not in self.point:
                    self.point[f"{s}_{f}_tip"] = self.tail[last]

    def _axes(self) -> np.ndarray:
        """Ejes canónicos (izquierda, arriba, frente) en el mundo de Blender, deducidos de la geometría."""
        p = self.point
        left, up = p["left_arm"] - p["right_arm"], p["head"] - p["hips"]
        frame = basis(up, left)  # arriba, izquierda, arriba×izquierda = -frente
        if not np.isfinite(frame).all():
            raise _err("RIG_INVALID", "No se puede deducir la orientación del rig")
        frame = np.stack([frame[:, 1], frame[:, 0], -frame[:, 2]], axis=1)
        snapped = np.round(frame)
        # una ligera inclinación de la espalda no debe inclinar toda la animación
        if np.allclose(snapped @ snapped.T, np.eye(3)) and np.degrees(np.arccos(np.clip((np.trace(snapped.T @ frame) - 1) / 2, -1, 1))) < 20:
            frame = snapped
        for side in SIDES:
            if f"{side}_foot" in p and f"{side}_toe" in p and (p[f"{side}_toe"] - p[f"{side}_foot"]) @ frame[:, 2] < 0:
                raise _err("RIG_INVALID", "Izquierda y derecha parecen intercambiadas: los pies apuntan hacia atrás")
        return frame

    def _align(self, joint: str) -> np.ndarray:
        """Rotación (mundo) que lleva el reposo del rig al reposo canónico en T."""
        p, a = self.point, self.axes
        side = next((k for k, s in enumerate(SIDES) if joint.startswith(s + "_")), None)
        if side is None:
            return np.eye(3)
        name, s = SIDES[side], side_sign(side)
        part = joint[len(name) + 1:]
        spread = p[f"{name}_index_1"] - p[f"{name}_pinky_1"] if {f"{name}_index_1", f"{name}_pinky_1"} <= set(p) else None

        def match(direction, secondary, rest, rest_secondary):
            return (
                a @ basis(np.asarray(rest, float), np.asarray(rest_secondary, float)) @ basis(direction, secondary).T)

        def shortest(direction, rest):
            u, v = unit(direction), a @ unit(np.asarray(rest, float))
            axis = np.cross(u, v)
            if np.linalg.norm(axis) < 1e-8:
                if u @ v > 0:
                    return np.eye(3)
                raise _err("RIG_INVALID", f"{joint} apunta en sentido contrario al esperado")
            return basis(v, np.cross(axis, v)) @ basis(u, np.cross(axis, u)).T

        if part == "arm":
            return shortest(p[f"{name}_forearm"] - p[joint], X * s)
        if part == "forearm":
            direction = p[f"{name}_hand"] - p[joint]
            return shortest(direction, X * s) if spread is None else match(direction, spread, X * s, Z)
        if part == "hand":
            middle = p.get(f"{name}_middle_1", self.tail[self.mapping[joint]])
            return shortest(middle - p[joint], X * s) if spread is None else match(middle - p[joint], spread, X * s, Z)
        if part in ("upleg", "leg"):
            child = p.get(f"{name}_{'leg' if part == 'upleg' else 'foot'}", self.tail[self.mapping[joint]])
            return match(child - p[joint], a[:, 0], -Y, X)
        if part == "foot":
            child = p.get(f"{name}_toe", self.tail[self.mapping[joint]])
            # el esqueleto canónico inclina el pie 21,8° hacia abajo en reposo, como la línea tobillo-punta
            return match(child - p[joint], a[:, 0], [0, -0.4, 1.0], X)
        match_finger = re.match(r"(\w+)_([123])$", part)
        if match_finger:
            finger, k = match_finger.group(1), int(match_finger.group(2))
            following = f"{name}_{finger}_{'tip' if k == 3 else k + 1}"
            child = p.get(following, self.tail[self.mapping[joint]])
            hand = self.align[f"{name}_hand"] if hasattr(self, "align") else self._align(f"{name}_hand")
            if finger == "thumb":
                return match(child - p[joint], hand.T @ a[:, 1], thumb_rest(side), Y)
            return match(child - p[joint], hand.T @ a[:, 2], X * s, Z)
        return np.eye(3)  # hombro y punta del pie conservan su reposo

    def _offsets(self) -> tuple[np.ndarray, np.ndarray]:
        """Desplazamientos (m) del rig en convención canónica. Sin hueso, la articulación coincide con su padre."""
        offsets, present = np.zeros((len(NAMES), 3)), np.zeros(len(NAMES), bool)
        for j, name in enumerate(NAMES):
            present[j] = name in self.mapping
            if _PARENTS[j] < 0 or name not in self.point:
                continue
            q = _PARENTS[j]
            while NAMES[q] not in self.mapping:
                q = _PARENTS[q]
            owner = NAMES[q]
            offsets[j] = self.axes.T @ self.align[owner] @ (self.point[name] - self.point[owner])
        return offsets, present


# --- rig de prueba -------------------------------------------------------------
def test_rig(prefix: str = "mixamorig:", height: float = 1.0, arm_drop_deg: float = 0.0, fingers: bool = True,
             object_scale: float = 0.01) -> dict:
    """Humanoide de 65 huesos con nombres de Mixamo, en T o en A, con giros de hueso no triviales.

    Unidades y ejes como un FBX de Mixamo importado: objeto a escala 0,01 girado 90° en X, datos en cm e Y arriba.
    """
    p: dict[str, tuple] = {"Hips": (None, (0, 1.0, 0)), "Spine": ("Hips", (0, 1.10, -0.01)), "Spine1": ("Spine", (0, 1.22, -0.015)),
                           "Spine2": ("Spine1", (0, 1.34, -0.01)), "Neck": ("Spine2", (0, 1.50, 0)), "Head": ("Neck", (0, 1.60, 0.02)),
                           "HeadTop_End": ("Head", (0, 1.80, 0.05))}
    drop = np.radians(arm_drop_deg)
    for side, s in (("Left", 1), ("Right", -1)):
        shoulder = np.array([0.17 * s, 1.45, -0.02])
        turn = np.array([[np.cos(drop), s * np.sin(drop), 0], [-s * np.sin(drop), np.cos(drop), 0], [0, 0, 1]])
        at = lambda x, y, z: tuple(shoulder + turn @ np.array([x * s, y, z]))
        p[f"{side}Shoulder"] = ("Spine2", (0.05 * s, 1.44, -0.01))
        p[f"{side}Arm"] = (f"{side}Shoulder", tuple(shoulder))
        p[f"{side}ForeArm"] = (f"{side}Arm", at(0.27, 0, -0.005))
        p[f"{side}Hand"] = (f"{side}ForeArm", at(0.53, 0, 0))
        if fingers:
            for finger, x, z, sizes in (("Thumb", 0.555, 0.035, None), ("Index", 0.62, 0.028, (.04, .027, .022)), ("Middle", 0.625, 0.003, (.044, .029, .024)),
                                        ("Ring", 0.617, -0.02, (.04, .027, .022)), ("Pinky", 0.605, -0.041, (.032, .021, .019))):
                point, parent = np.array([x, -0.004, z]), f"{side}Hand"
                for k in range(4):
                    if finger == "Thumb" and k:
                        point = point + np.array([0.026, -0.006, 0.02]) * (1, 1, 0.85)[k - 1]
                    elif k:
                        point = point + [sizes[k - 1], -0.001 * k, 0]
                    p[f"{side}Hand{finger}{k + 1}"] = (parent, at(*point))
                    parent = f"{side}Hand{finger}{k + 1}"
        for name, parent, xyz in (("UpLeg", "Hips", (0.09 * s, 0.95, 0)), ("Leg", f"{side}UpLeg", (0.095 * s, 0.52, 0.01)),
                                  ("Foot", f"{side}Leg", (0.095 * s, 0.09, -0.02)), ("ToeBase", f"{side}Foot", (0.10 * s, 0.02, 0.10)),
                                  ("Toe_End", f"{side}ToeBase", (0.10 * s, 0.02, 0.17))):
            p[f"{side}{name}"] = (parent, xyz)
    unit_scale = height / object_scale
    children: dict[str, str] = {}
    for name, (parent, _) in p.items():
        children.setdefault(parent, name)
    children.update({f"{s}Hand": f"{s}HandMiddle1" for s in ("Left", "Right") if fingers})
    bones = []
    for i, (name, (parent, xyz)) in enumerate(p.items()):
        head = np.array(xyz)
        if name in children:
            tail = np.array(p[children[name]][1])
        else:
            back = head - np.array(p[parent][1])
            tail = head + unit(back) * 0.03
        bones.append({"name": prefix + name, "parent": prefix + parent if parent else None, "head": (head * unit_scale).tolist(),
                      "tail": (tail * unit_scale).tolist(), "roll": ((i * 37) % 90 - 45) / 57.3})
    matrix = np.eye(4)
    matrix[:3, :3] = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]]) * object_scale
    return {"bones": bones, "matrix_world": matrix.tolist()}
