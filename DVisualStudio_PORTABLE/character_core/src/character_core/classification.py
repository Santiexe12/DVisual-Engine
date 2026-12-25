"""Clasificación explicable de piezas. Los pesos son heurísticos de arranque, no probabilidades calibradas."""
from __future__ import annotations

from .errors import CoreError
from .workers.naming import tokens

ROLES = {
    "body_skin": ("Piel del cuerpo", "Body skin"), "head_skin": ("Piel de la cabeza", "Head skin"),
    "hands": ("Manos", "Hands"), "eyes": ("Ojos", "Eyes"), "teeth": ("Dientes", "Teeth"),
    "tongue": ("Lengua", "Tongue"), "hair": ("Cabello", "Hair"), "eyebrows": ("Cejas", "Eyebrows"),
    "upper_clothes": ("Ropa superior", "Upper clothes"), "outerwear": ("Abrigo", "Outerwear"),
    "lower_clothes": ("Ropa inferior", "Lower clothes"), "full_body_clothes": ("Traje completo", "Full-body clothes"),
    "footwear": ("Calzado", "Footwear"), "headwear": ("Sombrero o casco", "Headwear"), "gloves": ("Guantes", "Gloves"),
    "armor": ("Armadura", "Armor"), "jewelry": ("Joyería", "Jewelry"), "accessory": ("Accesorio", "Accessory"),
    "skeleton": ("Esqueleto", "Skeleton"), "unknown": ("Sin identificar", "Unknown")}
SKIN_ROLES = {"body_skin", "head_skin", "hands"}
SLOT_ROLES = {"hair": "hair", "eyes": "eyes", "eyebrows": "eyebrows", "eyelashes": "eyebrows", "teeth": "teeth",
              "tongue": "tongue", "upper": "upper_clothes", "outerwear": "outerwear", "lower": "lower_clothes",
              "full_body": "full_body_clothes", "footwear": "footwear", "headwear": "headwear",
              "accessory": "accessory"}
DEFAULTS = {"min_high_score": 0.85, "min_high_margin": 0.20, "min_medium_score": 0.55}
MIN_MARGIN = 0.10  # por debajo, dos candidatos empatan y el papel queda sin decidir

WORDS = {
    "body_skin": "body skin cuerpo piel", "head_skin": "head face cabeza cara rostro", "hands": "hand hands mano manos",
    "eyes": "eye eyes eyeball iris cornea ojo ojos", "teeth": "tooth teeth diente dientes dentadura",
    "tongue": "tongue lengua", "hair": "hair cabello pelo ponytail wig peluca beard barba",
    "eyebrows": "eyebrow eyebrows brow brows ceja cejas eyelash eyelashes lashes pestanas",
    "upper_clothes": "shirt tshirt blouse sweater hoodie camisa camiseta blusa jersey sueter",
    "outerwear": "jacket coat vest cardigan chaqueta abrigo chaleco gabardina",
    "lower_clothes": "pants trousers jeans shorts skirt leggings pantalon pantalones vaqueros falda",
    "full_body_clothes": "dress jumpsuit overall overalls robe suit vestido mono tunica traje",
    "footwear": "shoe shoes boot boots sneaker sneakers sandal sandals sock socks zapato zapatos bota botas zapatilla "
                "zapatillas calcetin calcetines",
    "headwear": "hat cap helmet hood fedora beanie sombrero gorra gorro casco capucha",
    "gloves": "glove gloves gauntlet guante guantes", "armor": "armor armour cuirass breastplate armadura coraza",
    "jewelry": "ring necklace earring earrings bracelet anillo collar pendiente pendientes pulsera",
    "accessory": "glasses belt bag backpack watch scarf gafas cinturon bolso mochila reloj bufanda"}
_ROLE_OF = {word: role for role, words in WORDS.items() for word in words.split()}
WEAK = {"body", "cuerpo", "ring", "suit", "hood", "cap", "traje", "collar", "mono"}  # palabras con otros usos
DETAILS = set("button buttons zipper zip buckle lace laces strap sole pocket collar cuff seam stitch logo "
              "boton botones cremallera hebilla cordon cordones correa suela bolsillo puno costura".split())
# regiones del esqueleto donde cada papel es plausible
WHERE = {"head_skin": {"head"}, "hands": {"hands"}, "eyes": {"head"}, "teeth": {"head"}, "tongue": {"head"},
         "hair": {"head", "torso"}, "eyebrows": {"head"}, "headwear": {"head"}, "gloves": {"hands", "arms"},
         "upper_clothes": {"torso", "arms", "pelvis"}, "outerwear": {"torso", "arms", "pelvis", "legs"},
         "lower_clothes": {"pelvis", "legs"}, "footwear": {"feet", "legs"}}
GARMENTS = {"upper_clothes", "outerwear", "lower_clothes", "footwear", "headwear", "gloves"}


def label(role: str, locale: str = "es") -> str:
    return ROLES[role][0 if locale == "es" else 1]


def check_role(role: str) -> str:
    if role not in ROLES or role in ("skeleton", "unknown"):
        raise CoreError("INVALID_INPUT", f"Papel desconocido: {role}",
                        ", ".join(r for r in ROLES if r not in ("skeleton", "unknown")))
    return role


def _by_region(share: dict) -> dict:
    """Candidatos por reparto de pesos en el esqueleto. Nunca bastan solos para decidir."""
    s = {k: share.get(k, 0.0) for k in ("head", "torso", "pelvis", "arms", "hands", "legs", "feet")}
    upper, lower = s["torso"] + s["arms"], s["pelvis"] + s["legs"]
    if s["head"] > 0.02 and s["torso"] > 0.05 and s["legs"] > 0.05 and s["hands"] > 0.02:
        return {"body_skin": 0.45, "full_body_clothes": 0.2}
    if s["head"] >= 0.8:
        return {"hair": 0.4, "headwear": 0.35, "head_skin": 0.3, "accessory": 0.2}
    if s["feet"] >= 0.3 and s["feet"] + s["legs"] >= 0.9:  # la caña cubre parte de la pierna
        return {"footwear": 0.5, "body_skin": 0.2}
    if s["hands"] >= 0.7:
        return {"hands": 0.45, "gloves": 0.4}
    if upper >= 0.2 and s["legs"] >= 0.2:
        return {"full_body_clothes": 0.45, "body_skin": 0.3, "outerwear": 0.3}
    if lower >= 0.7:
        return {"lower_clothes": 0.5, "body_skin": 0.3}
    if upper >= 0.6:
        return {"upper_clothes": 0.5, "outerwear": 0.4, "body_skin": 0.3, "armor": 0.25}
    return {}


def _by_position(box: dict) -> dict:
    """box: extremos normalizados (0 = suelo, 1 = coronilla) sobre el eje vertical del cuerpo."""
    low, high = box["low"], box["high"]
    if low < 0.08 and high > 0.92:
        return {"body_skin": 0.3, "full_body_clothes": 0.2}
    if high < 0.25 and low < 0.05:
        return {"footwear": 0.35}
    if low > 0.8:
        return {"hair": 0.25, "headwear": 0.25, "head_skin": 0.25}
    if low < 0.2 and high < 0.68:
        return {"lower_clothes": 0.35}
    if low > 0.35 and high < 0.92:
        return {"upper_clothes": 0.35, "outerwear": 0.3}
    return {}


def _by_name(words: list[str], strong: float) -> tuple[dict, list[str], bool]:
    detail = [w for w in words if w in DETAILS]
    found, used = {}, []
    for word in words:
        if role := _ROLE_OF.get(word):
            weight = 0.3 if detail and word not in DETAILS else strong - (0.2 if word in WEAK else 0.0)
            found[role] = max(found.get(role, 0.0), weight)
            used.append(word)
    if detail:
        found["accessory"] = max(found.get("accessory", 0.0), 0.5)
        used += detail
    return found, used, bool(detail)


def classify(evidence: dict, thresholds: dict | None = None, parent_role: str | None = None) -> dict:
    """evidence: object_name, material_names, regions (o None), position (o None), whole_model."""
    limits = {**DEFAULTS, **(thresholds or {})}
    signals, notes = [], []
    name, words, detail = _by_name(tokens(evidence.get("object_name", "")), 0.75)
    if evidence.get("name_is_shared"):  # el nombre es del objeto completo, no de este componente
        name = {}
    if name:
        signals.append(("name", name))
        notes += [{"type": "name_token", "value": w, **({"effect": "detalle, no pieza"} if w in DETAILS else {})}
                  for w in words]
    material, material_words, _ = _by_name(
        [t for m in evidence.get("material_names", []) for t in tokens(m) if t not in words], 0.6)
    if material:
        signals.append(("material_name", material))
        notes += [{"type": "material_token", "value": w} for w in dict.fromkeys(material_words)]
    regions, position = evidence.get("regions"), evidence.get("position")
    if regions:
        top = max(regions, key=regions.get)
        notes.append({"type": "rig_region", "value": top, "share": round(regions[top], 3)})
        if found := _by_region(regions):
            signals.append(("rig", found))
    elif position:
        notes.append({"type": "position", "value": [round(position["low"], 3), round(position["high"], 3)],
                      "frame": position["frame"]})
        if found := _by_position(position):
            signals.append(("position", found))
    if layer := evidence.get("layer"):
        notes.append({"type": "layer", "value": layer})
        signals.append(("layer", {"outerwear" if layer == "encloses_another" else "upper_clothes": 0.5}))
    if parent_role:
        notes.append({"type": "parent_role", "value": parent_role})
        signals.append(("parent", {role: 0.45 for role in GARMENTS}))
    scores: dict[str, float] = {}
    for role in {r for _, found in signals for r in found}:
        if parent_role and role not in GARMENTS:
            continue
        # el padre solo restringe: no aporta un papel por sí mismo
        if parent_role and not any(role in found for kind, found in signals if kind not in ("parent", "layer")):
            continue
        missing = 1.0
        for _, found in signals:
            missing *= 1.0 - found.get(role, 0.0)
        score = 1.0 - missing
        if regions and role in WHERE and sum(regions.get(r, 0.0) for r in WHERE[role]) < 0.3:
            score *= 0.4
            notes.append({"type": "conflict", "value": role, "detail": "el esqueleto la sitúa en otra zona"})
        scores[role] = round(score, 3)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    role, score = ranked[0] if ranked else ("unknown", 0.0)
    margin = score - (ranked[1][1] if len(ranked) > 1 else 0.0)
    supporting = {kind for kind, found in signals if found.get(role)}
    independent = bool(supporting & {"name", "material_name"}) and bool(supporting & {"rig", "position"})
    fused = bool(evidence.get("whole_model"))
    if fused:
        notes.append({"type": "fused_mesh", "value": "una sola pieza cubre todo el modelo"})
    if score < limits["min_medium_score"] or margin < MIN_MARGIN or fused:
        role, level = "unknown", "low"
    elif score >= limits["min_high_score"] and margin >= limits["min_high_margin"] and independent:
        level = "high"
    else:
        level = "medium"
    return {"role": role, "source": "heuristic", "score": score, "confidence": level,
            "candidates": [{"role": r, "score": s} for r, s in ranked[:3]], "evidence": notes,
            "requires_review": level != "high"}


def mark_layers(items: list[dict]) -> None:
    """Entre componentes de torso de una misma prenda, distingue la capa que envuelve a otra."""
    torso = [i for i in items if (r := i["evidence"]["regions"])
             and r.get("torso", 0) + r.get("arms", 0) >= 0.6 and r.get("legs", 0) < 0.2]

    def around(a: dict, b: dict) -> bool:
        (alow, ahigh), (blow, bhigh) = a["bounds_m"], b["bounds_m"]
        return all(alow[k] <= blow[k] and ahigh[k] >= bhigh[k] for k in (0, 1)) and ahigh[2] > blow[2] < bhigh[2] > alow[2]
    for item in torso:
        wraps = any(around(item, other) for other in torso if other is not item)
        item["evidence"]["layer"] = "encloses_another" if wraps else "inner_or_single"


def known(role: str, evidence: list[dict]) -> dict:
    """Papel declarado por el propio sistema o por el recurso: no lleva puntuación inferida."""
    return {"role": role, "source": "known_metadata", "score": None, "confidence": "known_metadata",
            "candidates": [], "evidence": evidence, "requires_review": False}


def assess_model(model: dict, parts: list[dict]) -> dict:
    named = {e["value"] for p in parts for e in p["evidence"] if e["type"] in ("name_token", "material_token")}
    if model["rig"]["recognized"]:
        return {"status": "human_candidate", "reason": "esqueleto humanoide reconocido"}
    if len(named) >= 2 and model["frame"]["source"]:
        return {"status": "human_candidate", "reason": "nombres de piezas y proporciones compatibles"}
    if named or model["frame"]["source"]:
        return {"status": "undetermined", "reason": "indicios insuficientes de que sea humano"}
    return {"status": "not_human_candidate", "reason": "sin esqueleto, nombres ni proporciones humanas"}
