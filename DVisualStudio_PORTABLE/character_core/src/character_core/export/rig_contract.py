"""rig.json de exportación: contrato para retarget con módulos externos."""
from __future__ import annotations

import math

from ..workers import humanoid


def _head(bone: dict) -> list[float]:
    return [row[3] for row in bone["rest_global"][:3]]


def reference_pose(bones: dict, semantic: dict) -> dict:
    """Ángulo del brazo respecto a la horizontal en reposo: distingue pose en T de pose en A."""
    angles = {}
    for side in "LR":
        names = [semantic.get(f"{k}.{side}") for k in ("upper_arm", "hand")]
        if all(names):
            a, b = (_head(bones[n]) for n in names)
            span = [y - x for x, y in zip(a, b)]
            flat = math.hypot(span[0], span[1])
            angles[side] = round(math.degrees(math.atan2(-span[2], flat)), 2)
    if not angles:
        return {"kind": "unknown", "arm_drop_deg": {}}
    drop = sum(angles.values()) / len(angles)
    return {"kind": "T" if abs(drop) < 15 else "A" if 15 <= drop < 70 else "other", "arm_drop_deg": angles,
            "note": "una animación grabada para otra pose de reposo necesita compensar esta diferencia"}


def build(described: dict, morphs: dict, clips: list[str], gltf: dict | None) -> dict:
    """described: descripción del esqueleto exportado que hizo el worker."""
    bones = {b["name"]: b for b in described["bones"]}
    semantic = described["semantic"]
    back = {v: k for k, v in semantic.items()}
    listed = []
    for bone in described["bones"]:
        key = back.get(bone["name"])
        listed.append({**bone, "semantic_id": key, "mixamo_alias": humanoid.mixamo(key) if key else None,
                       "rotation_limits": None, **({"gltf_rest_local": gltf[bone["name"]]}
                                                   if gltf and bone["name"] in gltf else {})})
    return {
        "schema_version": "1.0", "profile": described["profile"], "unit": "m",
        "space": "matrices de reposo en espacio del esqueleto, +Z arriba, diestro; el personaje propio mira a -Y",
        "gltf_space": "gltf_rest_local: +Y arriba, diestro; rotación como cuaternión xyzw",
        "rotation_convention": "matrices 4x4 por filas; eje Y local a lo largo del hueso",
        "reference_pose": reference_pose(bones, semantic), "root_motion": "no incluido; el hueso raíz queda en el origen",
        "bones": listed, "semantic": semantic,
        "external_mapping": {"mixamo": {f"mixamorig:{alias}": bone for key, bone in semantic.items()
                                        if (alias := humanoid.mixamo(key))},
                             "note": "equivalencia de nombres, no de orientación: hay que retargetear"},
        "missing": [k for k in humanoid.REQUIRED if k not in semantic],
        "morph_targets": morphs, "clips": clips, "weights": described["weights"]}
