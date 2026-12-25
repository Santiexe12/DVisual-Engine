"""Nombres de huesos humanoides y su equivalencia semántica. Sin dependencias: lo usan el núcleo y el worker."""
import re

_SIDED = {  # semántica: (Mixamo, Unity/VRM, variantes de Unreal, MakeHuman y otros)
    "clavicle": ("Shoulder", "Shoulder", "clavicle", "collar"),
    "upper_arm": ("Arm", "UpperArm", "upperarm", "upperarm01"),
    "forearm": ("ForeArm", "LowerArm", "lowerarm", "lowerarm01"),
    "hand": ("Hand", "Hand", "hand", "wrist"),
    "thigh": ("UpLeg", "UpperLeg", "thigh", "upperleg01"),
    "shin": ("Leg", "LowerLeg", "calf", "lowerleg01", "shin"),
    "foot": ("Foot", "Foot", "foot"),
    "toes": ("ToeBase", "Toes", "ball", "toe", "toe11")}
_CENTER = {"hips": ("Hips", "pelvis"), "spine": ("Spine", "spine01", "spine05"), "chest": ("Spine2", "UpperChest",
           "Chest", "spine03", "spine02"), "neck": ("Neck", "neck01"), "head": ("Head",)}
for _number, _finger in enumerate(("thumb", "index", "middle", "ring", "pinky"), 1):
    for _joint in (1, 2, 3):
        _title = _finger.capitalize()
        _SIDED[f"{_finger}.{_joint}"] = (f"Hand{_title}{_joint}", f"{_title}{('Proximal', 'Intermediate', 'Distal')[_joint - 1]}",
                                         f"{_finger}0{_joint}", f"finger{_number}{_joint}", f"{_finger}{_joint}")
REQUIRED = ["hips", "spine", "neck", "head"] + [f"{k}.{s}" for k in (
    "clavicle", "upper_arm", "forearm", "hand", "thigh", "shin", "foot") for s in "LR"]


def plain(name):
    """'mixamorig:LeftArm' -> 'leftarm'; 'J_Bip_L_UpperArm' -> 'lupperarm'."""
    short = str(name).split(":")[-1]
    short = re.sub(r"^(mixamorig\d*|j_bip_c|j_bip|bip0*1|def|org)[_\- .]*", "", short, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", short.lower())


def mixamo(semantic):
    base, _, side = semantic.rpartition(".") if semantic[-2:] in (".L", ".R") else (semantic, "", "")
    if side:
        return ("Left" if side == "L" else "Right") + _SIDED[base][0] if base in _SIDED else None
    return _CENTER[semantic][0] if semantic in _CENTER else None


def map_bones(names):
    """{semántica: hueso} solo con equivalencias exactas y sin ambigüedad."""
    by_name = {}
    for name in names:
        by_name.setdefault(plain(name), []).append(name)
    found = {}

    def look(semantic, options):
        for option in options:
            if len(matches := by_name.get(option, [])) == 1 and matches[0] not in found.values():
                found[semantic] = matches[0]
                return
    for key, options in _CENTER.items():
        look(key, [o.lower() for o in options])
    for key, options in _SIDED.items():
        for side, words in (("L", ("left", "l")), ("R", ("right", "r"))):
            look(f"{key}.{side}", [text for o in options for w in words for text in (w + o.lower(), o.lower() + w)])
    return found
