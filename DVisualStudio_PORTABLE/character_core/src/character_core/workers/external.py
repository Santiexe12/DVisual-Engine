# SPDX-License-Identifier: GPL-3.0-or-later
"""Personajes importados: se conservan jerarquía, materiales, UV, morphs y pesos; no se vuelven paramétricos."""
import hashlib
from pathlib import Path

from assets import UNITS
from common import Failure, coordinates, drop_outside_images
from naming import bone_region
import parts

MAX_VERTICES = 500_000


def load(path, unit, up):
    import bpy
    suffix = Path(path).suffix.lower()
    try:
        if suffix == ".obj":
            bpy.ops.wm.obj_import(filepath=str(path), up_axis=up, global_scale=UNITS[unit],
                                  forward_axis="NEGATIVE_Z" if up == "Y" else "Y")
        elif suffix in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=str(path))
        elif suffix == ".fbx":
            bpy.ops.import_scene.fbx(filepath=str(path))
        else:
            raise Failure("ASSET_CORRUPT", f"Formato no admitido: {suffix}")
    except RuntimeError as exc:
        raise Failure("ASSET_CORRUPT", f"Blender no pudo importar el archivo: {exc}") from exc
    drop_outside_images(Path(path).parent)
    auxiliary = bpy.data.collections.get("glTF_not_exported")  # formas de hueso que añade el importador
    for obj in list(auxiliary.objects) if auxiliary else []:
        bpy.data.objects.remove(obj)
    for obj in [o for o in bpy.data.objects if o.type in ("CAMERA", "LIGHT")]:
        bpy.data.objects.remove(obj)
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and len(o.data.polygons)]
    if not meshes or sum(len(o.data.vertices) for o in meshes) > MAX_VERTICES:
        raise Failure("ASSET_CORRUPT", f"Sin polígonos o con más de {MAX_VERTICES} vértices")
    bpy.context.view_layer.update()
    seen = {}
    for obj in meshes:  # identificador por contenido y orden, no por el nombre de Blender
        base = hashlib.sha256((parts.topology(obj.data) + obj.name.rsplit(".", 1)[0]).encode()).hexdigest()[:8]
        seen[base] = seen.get(base, 0) + 1
        obj["character_core_object"] = f"{base}{seen[base]}"
        obj["character_core_name"] = obj.name
    return meshes


def describe_rig():
    import bpy
    rigs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not rigs:
        return None, {"present": False, "recognized": False, "bones": 0}
    rig = max(rigs, key=lambda o: len(o.data.bones))
    mapping = {b.name: r for b in rig.data.bones if (r := bone_region(b.name))}
    found = set(mapping.values())
    recognized = "head" in found and bool(found & {"torso", "pelvis"}) and "arms" in found and "legs" in found
    return rig if recognized else None, {
        "present": True, "recognized": recognized, "bones": len(rig.data.bones), "armatures": len(rigs),
        "regions": sorted(found), "unmapped_bones": len(rig.data.bones) - len(mapping),
        **({} if recognized else {"reason": "los nombres de hueso no describen un humanoide completo"})}


def body_frame(rig, points):
    """Eje vertical del cuerpo: por el esqueleto reconocido o, si la caja lo permite, supuesto en +Z."""
    import numpy as np
    low, high = points.min(axis=0), points.max(axis=0)
    size = high - low
    if rig:
        places = {}
        for bone in rig.data.bones:
            if region := bone_region(bone.name):
                places.setdefault(region, []).append((bone.name, np.array(rig.matrix_world @ bone.head_local)))
        head = np.mean([p for _, p in places["head"]], axis=0)
        feet = np.mean([p for _, p in places.get("feet") or places["legs"]], axis=0)
        up = head - feet
        if np.linalg.norm(up) < 1e-6:
            return None, {"source": None, "reason": "esqueleto colapsado"}
        axis = int(np.abs(up).argmax())  # eje principal: una pose ligera no inclina el marco
        up = np.eye(3)[axis] * np.sign(up[axis])
        arms = {s: [p for n, p in places["arms"] if s in n.lower().replace("_", " ").replace(".", " ").split()
                    or word in n.lower()] for s, word in (("l", "left"), ("r", "right"))}
        across = np.mean(arms["l"], axis=0) - np.mean(arms["r"], axis=0) if arms["l"] and arms["r"] else None
        if across is not None:
            across = across - up * across.dot(up)
        source = "rig"
    elif size[2] >= 0.8 * size.max() and size[2] >= 2.0 * min(size[0], size[1]):
        up, across, source = np.array([0.0, 0.0, 1.0]), None, "assumed_z_up"
    else:
        return None, {"source": None, "reason": "sin esqueleto y con proporciones que no indican un cuerpo de pie"}
    along = points @ up
    floor, height = float(along.min()), float(np.ptp(along))
    if across is None or np.linalg.norm(across) < 1e-6:
        across, lateral = np.zeros(3), False
    else:
        across, lateral = across / np.linalg.norm(across), True
    middle = float(np.median(points @ across))
    frame = {"source": source, "project": lambda p: (p @ up - floor) / height,
             "side": (lambda p: p @ across - middle) if lateral else (lambda p: np.array([-1.0, 1.0]))}
    return frame, {"source": source, "up": [round(float(v), 3) for v in up], "height_m": round(height, 4),
                   "standing": bool(up[2] > 0.8), "lateral_known": lateral}


def split(meshes):
    """Objetos, materiales y componentes, en ese orden de fiabilidad."""
    import numpy as np
    found = []
    for obj in meshes:
        name = obj["character_core_name"]
        root = parts.Part(f"p-o{obj['character_core_object']}", "object", obj, np.arange(len(obj.data.polygons)),
                          source_name=name)
        found.append(root)
        *_, slots = parts.mesh_arrays(obj)
        used = np.unique(slots)
        if len(used) > 1:
            found += [parts.Part(f"{root.id}-m{int(s)}", "slot", obj, np.flatnonzero(slots == s), parent=root.id,
                                 slot=int(s), source_name=name, name_is_shared=True) for s in used]
        else:
            found += parts.split_components(root)
    return found


def all_points(meshes):
    import numpy as np
    points = np.concatenate([coordinates(o)[0] for o in meshes])
    if not np.isfinite(points).all():
        raise Failure("ASSET_CORRUPT", "El archivo contiene coordenadas no finitas")
    return points


def summary(meshes, rig_report, frame_report, points):
    import bpy
    low, high = points.min(axis=0), points.max(axis=0)
    size = high - low
    height = frame_report.get("height_m") or float(size.max())
    morphs = {o["character_core_name"]: [k.name for k in o.data.shape_keys.key_blocks[1:]]
              for o in meshes if o.data.shape_keys}
    return {
        "measurements": {"height_m": round(float(size[2]), 5), "width_m": round(float(size[0]), 5),
                         "depth_m": round(float(size[1]), 5), "min_z_m": round(float(low[2]), 6),
                         "pose": "la del archivo importado, con todas sus piezas"},
        "bounding_box_m": {"min": [float(v) for v in low], "max": [float(v) for v in high]},
        "geometry": {"objects": len(meshes), "vertices": sum(len(o.data.vertices) for o in meshes),
                     "polygons": sum(len(o.data.polygons) for o in meshes),
                     "topology_sha256": hashlib.sha256("".join(
                         sorted(o["character_core_object"] + parts.topology(o.data) for o in meshes)).encode())
                     .hexdigest()},
        "axes": {"up": "+Z", "front": "no determinado", "handedness": "right", "unit": "m"},
        "model": {"rig": rig_report, "frame": frame_report, "morphs": morphs,
                  "actions": len(bpy.data.actions),
                  "materials": len({m.name for o in meshes for m in o.data.materials if m}),
                  "objects_without_uv": [o["character_core_name"] for o in meshes if not o.data.uv_layers],
                  "scale_warning": None if 0.3 <= height <= 4 else
                  f"altura {height:.3g} m: revise la unidad del archivo"}}
