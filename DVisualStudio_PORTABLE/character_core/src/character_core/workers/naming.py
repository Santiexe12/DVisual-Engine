"""Tokens de nombres y regiones de huesos. Sin dependencias: lo usan el núcleo y el worker de Blender."""
import re
import unicodedata

REGIONS = ("head", "torso", "pelvis", "arms", "hands", "legs", "feet")
# en orden de prioridad: "LeftHandIndex1" es mano aunque no diga más
_BONES = (("hands", {"hand", "wrist", "finger", "thumb", "index", "middle", "ring", "pinky", "little", "mano", "dedo"}),
          ("feet", {"foot", "feet", "toe", "toes", "toebase", "ball", "ankle", "pie"}),
          ("head", {"head", "neck", "jaw", "eye", "skull", "cabeza", "cuello"}),
          ("legs", {"thigh", "calf", "shin", "leg", "upleg", "upperleg", "lowerleg", "knee", "pierna", "muslo"}),
          ("arms", {"arm", "forearm", "upperarm", "lowerarm", "elbow", "brazo", "antebrazo"}),
          ("torso", {"spine", "chest", "clavicle", "shoulder", "breast", "torso", "upperchest", "columna", "pecho"}),
          ("pelvis", {"hips", "hip", "pelvis", "cadera"}))


def tokens(name):
    """'MetalShirt_Button.001' -> ['metal', 'shirt', 'button']."""
    plain = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    plain = re.sub(r"([a-z])([A-Z])", r"\1 \2", plain)
    plain = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", plain)
    return [t.lower() for t in re.findall(r"[A-Za-z]+", plain)]


def bone_region(name):
    found = set(tokens(name))
    return next((region for region, words in _BONES if found & words), None)
