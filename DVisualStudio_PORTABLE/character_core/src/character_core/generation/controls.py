"""Controles cotidianos respaldados por macros, targets y materiales reales."""
from __future__ import annotations

import math

from ..errors import CoreError

# (id, categoría, es, en, explicación)
_MACROS = [
    ("body_shape", "gender", "body", "Forma corporal (femenina–masculina)", "Body shape (feminine–masculine)", 0.0, 1.0, 0.5),
    ("apparent_age", "age", "appearance", "Edad aparente (adulto)", "Apparent age (adult)", 0.5, 1.0, 0.5),
    ("height", "height", "body", "Estatura (relativa)", "Height (relative)", 0.0, 1.0, 0.5),
    ("build", "weight", "body", "Complexión", "Build", 0.0, 1.0, 0.5),
    ("muscle", "muscle", "body", "Musculatura", "Muscle", 0.0, 1.0, 0.5),
    ("proportions", "proportions", "body", "Proporciones", "Proportions", 0.0, 1.0, 0.5),
    ("shape_african", "race.african", "head", "Mezcla de forma base: africana", "Base shape mix: African", 0.0, 1.0, 0.33),
    ("shape_asian", "race.asian", "head", "Mezcla de forma base: asiática", "Base shape mix: Asian", 0.0, 1.0, 0.33),
    ("shape_caucasian", "race.caucasian", "head", "Mezcla de forma base: caucásica", "Base shape mix: Caucasian", 0.0, 1.0, 0.33),
]
# (id, categoría, es, en, carpeta, [nombres base]); -1..1 usa los targets -decr / -incr
_PAIRS = [
    ("shoulder_width", "body", "Anchura de hombros", "Shoulder width", "torso", ["measure-shoulder-dist"]),
    ("waist", "body", "Cintura", "Waist", "torso", ["measure-waist-circ"]),
    ("hips", "body", "Caderas", "Hips", "torso", ["measure-hips-circ"]),
    ("upper_arm_length", "body", "Largo del brazo", "Upper arm length", "arms", ["measure-upperarm-length"]),
    ("forearm_length", "body", "Largo del antebrazo", "Forearm length", "arms", ["measure-lowerarm-length"]),
    ("thigh_length", "body", "Largo del muslo", "Thigh length", "legs", ["measure-upperleg-height"]),
    ("shin_length", "body", "Largo de la pierna", "Shin length", "legs", ["measure-lowerleg-height"]),
    ("neck_length", "head", "Largo del cuello", "Neck length", "neck", ["measure-neck-height"]),
    ("head_width", "head", "Anchura de cabeza", "Head width", "head", ["head-scale-horiz"]),
    ("forehead_height", "head", "Altura de la frente", "Forehead height", "forehead", ["forehead-scale-vert"]),
    ("chin_height", "head", "Altura de la barbilla", "Chin height", "chin", ["chin-height"]),
    ("chin_prominence", "head", "Barbilla saliente", "Chin prominence", "chin", ["chin-prominent"]),
    ("chin_width", "head", "Anchura de la barbilla", "Chin width", "chin", ["chin-width"]),
    ("cheek_volume", "head", "Volumen de mejillas", "Cheek volume", "cheek", ["l-cheek-volume", "r-cheek-volume"]),
    ("nose_size", "face", "Tamaño de la nariz", "Nose size", "nose", ["nose-volume"]),
    ("nose_width", "face", "Anchura de la nariz", "Nose width", "nose", ["nose-scale-horiz"]),
    ("mouth_width", "face", "Anchura de la boca", "Mouth width", "mouth", ["mouth-scale-horiz"]),
    ("eye_size", "face", "Tamaño de los ojos", "Eye size", "eyes", ["l-eye-scale", "r-eye-scale"]),
    ("ear_size", "face", "Tamaño de las orejas", "Ear size", "ears", ["l-ear-scale", "r-ear-scale"]),
    ("jaw_drop", "head", "Mandíbula baja", "Jaw drop", "chin", ["chin-jaw-drop"]),
    ("jaw_bones", "head", "Mandíbula marcada", "Jaw bones", "chin", ["chin-bones"]),
    ("head_height", "head", "Altura de la cabeza", "Head height", "head", ["head-scale-vert"]),
]
# (id, es, en, objetivo negativo, objetivo positivo)
_OPPOSITES = [
    ("brow_height", "Altura de las cejas", "Eyebrow height", "eyebrows/eyebrows-trans-down", "eyebrows/eyebrows-trans-up"),
    ("brow_angle", "Inclinación de las cejas", "Eyebrow angle", "eyebrows/eyebrows-angle-down",
     "eyebrows/eyebrows-angle-up"),
]
# 0..1, un solo target
_SINGLE = [("head_oval", "Cabeza ovalada", "Oval head", "head/head-oval"),
           ("head_round", "Cabeza redonda", "Round head", "head/head-round"),
           ("head_square", "Cabeza cuadrada", "Square head", "head/head-square"),
           ("head_diamond", "Cabeza en diamante", "Diamond head", "head/head-diamond"),
           ("head_triangular", "Cabeza triangular", "Triangular head", "head/head-triangular"),
           ("head_rectangular", "Cabeza rectangular", "Rectangular head", "head/head-rectangular")]
# materiales, no geometría
_APPEARANCE = [("skin_tone", "Tono de piel (claro–oscuro)", "Skin tone (light–dark)", 0.35),
               ("skin_warmth", "Calidez de la piel", "Skin warmth", 0.5)]


def _control(cid, category, es, en, low, high, default, backend, explanation):
    return {"id": cid, "label_key": f"control.{cid}", "labels": {"es": es, "en": en}, "category": category,
            "type": "float", "min": low, "max": high, "default": default, "unit": "relative", "available": True,
            "depends_on": [], "explanation": explanation, "backend": backend}


CONTROLS: dict[str, dict] = {}
for _id, _macro, _cat, _es, _en, _lo, _hi, _def in _MACROS:
    _text = "Valor relativo del motor; la medida real se consulta con measure."
    if _id.startswith("shape_"):
        _text = "Peso de una forma base del motor; los tres se normalizan para sumar 1."
    CONTROLS[_id] = _control(_id, _cat, _es, _en, _lo, _hi, _def, {"macro": _macro}, _text)
for _id, _cat, _es, _en, _folder, _names in _PAIRS:
    CONTROLS[_id] = _control(_id, _cat, _es, _en, -1.0, 1.0, 0.0, {"pairs": [f"{_folder}/{n}" for n in _names]},
                             "Negativo reduce, positivo aumenta; 0 deja la forma original.")
for _id, _es, _en, _target in _SINGLE:
    CONTROLS[_id] = _control(_id, "head", _es, _en, 0.0, 1.0, 0.0, {"target": _target}, "Intensidad de la forma.")


for _id, _es, _en, _neg, _pos in _OPPOSITES:
    CONTROLS[_id] = _control(_id, "face", _es, _en, -1.0, 1.0, 0.0, {"opposites": [_neg, _pos]},
                             "Negativo reduce, positivo aumenta; 0 deja la forma original.")
for _id, _es, _en, _def in _APPEARANCE:
    CONTROLS[_id] = _control(_id, "appearance", _es, _en, 0.0, 1.0, _def, {"material": _id},
                             "Color de material plano; no modifica la geometría.")

# Face Map v1. Optional, neutral on existing recipes. Only use checked MPFB pairs.
FACE_MAP_V1 = {"nose_depth": ("Profundidad nasal","Nose depth",{"pairs":["nose/nose-scale-depth"]})}
for _side,_letter,_es_side,_en_side in (("left","l","izq.","left"),("right","r","der.","right")):
    for _key,_es,_en,_path,_neg,_pos in (
        ("eye_vertical","Altura ojo","Eye height","eyes/{}-eye-trans","down","up"),
        ("eye_spacing","Separación ojo","Eye spacing","eyes/{}-eye-trans","in","out"),
        ("ear_vertical","Altura oreja","Ear height","ears/{}-ear-trans","down","up")):
        _stem=_path.format(_letter)
        FACE_MAP_V1[_key+"_"+_side]=(f"{_es} {_es_side}",f"{_en} {_en_side}",
            {"opposites":[_stem+"-"+_neg,_stem+"-"+_pos]})
for _id,(_es,_en,_backend) in FACE_MAP_V1.items():
    CONTROLS[_id]=_control(_id,"face",_es,_en,-1.,1.,0.,_backend,"Face Map v1 · MPFB2 hm08")
    CONTROLS[_id]["catalog_version"]=1

GROUPS = sorted({c["category"] for c in CONTROLS.values()})


def defaults() -> dict:
    return {cid: c["default"] for cid, c in CONTROLS.items()}


def merge(current: dict, changes: dict) -> dict:
    """Valida sin recortar en silencio. None restablece el control."""
    if not isinstance(changes, dict):
        raise CoreError("INVALID_INPUT", "Los cambios deben ser un objeto {control: valor}")
    result = dict(current)
    for cid, value in changes.items():
        control = CONTROLS.get(cid)
        if control is None:
            raise CoreError("CONTROL_INVALID", f"Control desconocido: {cid}", "Consulte list_controls")
        if value is None:
            value = control["default"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                or not control["min"] <= value <= control["max"]:
            raise CoreError("CONTROL_INVALID", f"{cid} debe estar entre {control['min']} y {control['max']}")
        result[cid] = float(value)
    return result


def recipe(values: dict) -> dict:
    """Traduce los controles a los parámetros efectivos del motor (se guardan con cada revisión)."""
    macro: dict = {"cupsize": 0.5, "firmness": 0.5, "race": {}}
    targets: list[list] = []
    for cid, control in CONTROLS.items():
        if cid in FACE_MAP_V1 and cid not in values:continue
        value, backend = values[cid], control["backend"]
        if "macro" in backend:
            name = backend["macro"]
            if name.startswith("race."):
                macro["race"][name[5:]] = value
            else:
                macro[name] = value
        elif "pairs" in backend and value:
            targets += [[f"{base}-{'incr' if value > 0 else 'decr'}.target.gz", abs(value)] for base in backend["pairs"]]
        elif "opposites" in backend and value:
            targets.append([f"{backend['opposites'][value > 0]}.target.gz", abs(value)])
        elif "target" in backend and value:
            targets.append([f"{backend['target']}.target.gz", value])
    total = sum(macro["race"].values())
    if total <= 0:
        raise CoreError("CONTROL_INVALID", "Las tres mezclas de forma base no pueden ser cero a la vez")
    macro["race"] = {k: v / total for k, v in macro["race"].items()}
    return {"macro": macro, "targets": targets,
            "skin": {k: values[k] for k, c in CONTROLS.items() if "material" in c["backend"]}}
