"""Operaciones de piezas, materiales, personajes externos y vista previa. Se mezclan en CharacterCore."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import struct
import tempfile
import uuid
from pathlib import Path

from . import classification
from .backend.runner import run_worker
from .errors import CoreError
from .materials import controls as material_controls
from .materials import library as materials
from .model_import import copy_model
from .paths import project_lock, read_json, sha256_file, write_json
from .project import Project

BODY_REGIONS = read_json(Path(__file__).parent / "hm08_regions.json")
# lo que se puede hacer con un modelo importado, que no tiene controles paramétricos
EXTERNAL_CHANGES = {"classify_parts", "define_region", "remove_region", "apply_material", "remove_material", "revert",
                    "import_character"}
BODY_PARTS = ("p-body", "p-head", "p-hands")
SKIN_SPEC = {"category": "skin", "base_color": [0.63, 0.38, 0.27], "roughness": 0.6, "metallic": 0.0,
             "alpha_mode": "OPAQUE", "uv_mode": "custom", "maps": {}}


def thresholds(options: dict | None, base: dict) -> dict:
    result = {**base, **(options or {})}
    if set(result) - set(classification.DEFAULTS) or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in result.values()):
        raise CoreError("INVALID_INPUT", f"Umbrales entre 0 y 1: {', '.join(classification.DEFAULTS)}")
    return result


def is_external(data: dict) -> bool:
    return data["source"]["kind"] == "external_model"


def model_capabilities(data: dict, model: dict | None) -> dict:
    if not is_external(data):
        return {k: {"available": True} for k in ("body_morphs", "face_morphs", "rig_edit", "material_edit",
                                                 "wardrobe_fit")}
    reason = "la malla importada no comparte la topología de MakeHuman"
    morphs = sum(len(v) for v in (model or {}).get("morphs", {}).values())
    return {"body_morphs": {"available": False, "reason": reason},
            "face_morphs": {"available": False, "detected": morphs,
                            "reason": "se conservan, pero no se editan desde aquí" if morphs else "no tiene morphs"},
            "rig_edit": {"available": False, "detected": (model or {}).get("rig", {}).get("bones", 0),
                         "reason": "el esqueleto se conserva; su mapeo llega en la tanda D"},
            "material_edit": {"available": True}, "wardrobe_fit": {"available": False, "reason": reason}}


def prune(state: dict, external: bool) -> None:
    """Olvida regiones y materiales de prendas que ya no están."""
    present = {i["instance_id"][2:] for i in state["asset_instances"]}

    def alive(part_id: str) -> bool:
        found = re.fullmatch(r"p-([0-9a-f]{8})(-c\d+)?", part_id)
        return external or not found or found[1] in present
    state["part_regions"] = [r for r in state["part_regions"] if alive(r["parent"])]
    regions = {f"p-{r['region_id']}" for r in state["part_regions"]}
    state["material_assignments"] = {k: v for k, v in state["material_assignments"].items()
                                     if alive(k) and (not k.startswith("p-r") or k in regions)}


def build_parts(result: dict, state: dict, limits: dict) -> list[dict]:
    """Une la evidencia del worker con los metadatos propios o con el clasificador."""
    instances = {f"p-{i['instance_id'][2:]}": i for i in state["asset_instances"]}
    regions = {f"p-{r['region_id']}": r for r in state["part_regions"]}
    parts, roles, specs = [], {}, {}
    for instance_part in instances:
        classification.mark_layers([i for i in result["part_evidence"]
                                    if i["parent_id"] == instance_part and i["kind"] == "component"])
    for item in result["part_evidence"]:
        part_id, evidence, parent = item["part_id"], item.pop("evidence"), item["parent_id"]
        subrole, declared_uv = None, None
        if part_id in BODY_PARTS:
            role = {"p-body": "body_skin", "p-head": "head_skin", "p-hands": "hands"}[part_id]
            found = classification.known(role, [{"type": "base_mesh", "value": BODY_REGIONS["base_mesh"]}])
            specs[part_id] = SKIN_SPEC
        elif part_id in instances:
            instance = instances[part_id]
            found = classification.known(classification.SLOT_ROLES[instance["slot"]],
                                         [{"type": "slot", "value": instance["slot"]},
                                          {"type": "asset", "value": instance["asset_id"]}])
            subrole = "eyelashes" if instance["slot"] == "eyelashes" else None
            specs[part_id] = instance["material_spec"] or item.pop("original_spec", None)
            declared_uv = "eye_uv" if instance["slot"] == "eyes" and instance["bind"] == "fit" else None
        elif part_id in regions:
            found = classification.known(regions[part_id]["role"], [{"type": "manual_region", "value": "usuario"}])
            found["source"] = "user_override"
            specs[part_id] = item.pop("original_spec", None) or specs.get(parent)
        else:
            known_parent = roles.get(parent) if parent in instances else None
            found = classification.classify(evidence, limits, known_parent)
            specs[part_id] = item.pop("original_spec", None) or specs.get(parent)
        roles[part_id] = found["role"]
        parts.append({"part_id": part_id, "kind": item["kind"], "parent_id": parent, "subrole": subrole,
                      "declared_uv": declared_uv, **found, "laterality": item.get("laterality", "unknown"),
                      "source_name": item["source_name"], "faces": item["faces"], "vertices": item["vertices"],
                      "bounds_m": item["bounds_m"], "uv": item["uv"], "components_total": item["components_total"],
                      "geometry_ref": {"object_id": item["object_id"], "material_slot": item["material_slot"],
                                       "component": item["component"], "topology_sha256": item["topology_sha256"],
                                       "faces_array": f"faces_{part_id}"},
                      "original_spec": specs.get(part_id), "original_error": item.get("original_error")})
    if result.get("rig"):
        parts.append({"part_id": "p-skeleton", "kind": "skeleton", "parent_id": None, "subrole": None,
                      "declared_uv": None, **classification.known("skeleton", [{"type": "rig_profile",
                                                                              "value": result["rig"]["profile"]}]),
                      "laterality": "center", "source_name": result["rig"]["profile"], "faces": 0, "vertices": 0,
                      "bounds_m": None, "uv": None, "components_total": None, "geometry_ref": None,
                      "original_spec": None, "original_error": None})
    return parts


def glb_summary(path: Path) -> dict:
    """Lee la cabecera y el JSON del GLB para comprobar que contiene lo anunciado."""
    data = Path(path).read_bytes()
    if data[:4] != b"glTF" or struct.unpack("<I", data[8:12])[0] != len(data):
        raise CoreError("GENERATION_FAILED", "El GLB de vista previa está incompleto")
    length = struct.unpack("<I", data[12:16])[0]
    scene = json.loads(data[20:20 + length])
    return {"bytes": len(data), "meshes": len(scene.get("meshes", [])), "images": len(scene.get("images", [])),
            "extensions": scene.get("extensionsUsed", []),
            "materials": {m["name"]: {"alpha_mode": m.get("alphaMode", "OPAQUE"),
                                      "textures": sorted(k for k in ("normalTexture", "occlusionTexture") if k in m)
                                      + sorted(k for k in ("baseColorTexture", "metallicRoughnessTexture")
                                               if k in m.get("pbrMetallicRoughness", {}))}
                          for m in scene.get("materials", [])}}


class PartsMixin:
    # --- piezas ---------------------------------------------------------------
    def _parts(self, project: Project) -> list[dict]:
        state = project.state()
        if "parts" not in state:
            raise CoreError("PARTS_NOT_CLASSIFIED", "Esta revisión es anterior al análisis de piezas",
                            "Ejecute classify_parts")
        return state["parts"]

    def _part(self, project: Project, part_id: str) -> dict:
        found = next((p for p in self._parts(project) if p["part_id"] == part_id), None)
        if found is None:
            raise CoreError("PART_NOT_FOUND", f"No existe la pieza {part_id}", "Consulte list_parts")
        return found

    def list_parts(self, project_ref, locale: str = "es") -> dict:
        project = self._project(project_ref)
        data, state = project.data, project.state()
        overrides, stale, result = data["part_overrides"], [], []
        parts = self._parts(project)
        for part in parts:
            part = dict(part)
            spec, error = part.pop("original_spec"), part.pop("original_error")
            chosen = overrides.get(part["part_id"])
            part["user_override"] = None
            if chosen and part["geometry_ref"] and \
                    chosen["topology_sha256"] == part["geometry_ref"]["topology_sha256"]:
                part.update(role=chosen["role"], source="user_override", confidence="user", requires_review=False,
                            user_override=chosen["role"], inferred_role=part["role"])
            elif chosen:
                stale.append(part["part_id"])
            region = next((r for r in data["part_regions"] if f"p-{r['region_id']}" == part["part_id"]), {})
            part["label"] = region.get("label") or classification.label(part["role"], locale)
            assigned = data["material_assignments"].get(part["part_id"])
            if assigned and assigned["material_id"] != material_controls.ORIGINAL:
                record = read_json(project.dir / "assets" / assigned["material_id"] / "material.json", "ASSET_CORRUPT") \
                    if assigned["material_id"] not in materials.parametric() \
                    else materials.parametric()[assigned["material_id"]]
                spec = materials.spec_of(record)
            part["material"] = {"material_id": assigned["material_id"] if assigned else material_controls.ORIGINAL,
                                "values": assigned["controls"] if assigned else {},
                                "applied": state["materials"].get(part["part_id"]),
                                "controls": material_controls.describe(spec, locale) if spec else [],
                                **({"reason": error} if error and not assigned else {})}
            result.append(part)
        ids = {p["part_id"] for p in parts}
        # una prenda retirada o una malla distinta deja la corrección sin efecto, y se dice
        stale += [k for k in overrides if k not in ids]
        regions = [r["region_id"] for r in data["part_regions"] if f"p-{r['region_id']}" not in ids]
        return {"project_id": data["project_id"], "revision": state["revision"], "parts": result,
                "stale_overrides": sorted(stale), "stale_regions": regions, "model": state.get("model_assessment")}

    def list_roles(self, locale: str = "es") -> list[dict]:
        return [{"id": r, "label": classification.label(r, locale)} for r in classification.ROLES]

    def classify_parts(self, project_ref, options: dict | None = None, expected_revision: int | None = None) -> str:
        limits = thresholds(options, self.config["classification"])

        def mutate(state, project):
            state["classification"] = limits
        return self._change(project_ref, "classify_parts", mutate, expected_revision)

    def set_part_override(self, project_ref, part_id: str, role: str | None,
                          expected_revision: int | None = None) -> dict:
        """Corrección inmediata: no reconstruye el personaje. role=None la quita."""
        project = self._project(project_ref)
        if role is not None:
            classification.check_role(role)
        with project_lock(project.dir):
            data = project.data
            if expected_revision is not None and data["revision"] != expected_revision:
                raise CoreError("REVISION_CONFLICT", f"La revisión actual es {data['revision']}")
            if role is None:
                data["part_overrides"].pop(part_id, None)
            else:
                part = self._part(project, part_id)
                if not part["geometry_ref"]:
                    raise CoreError("INVALID_INPUT", "El esqueleto no se reclasifica")
                data["part_overrides"][part_id] = {"role": role,
                                                   "topology_sha256": part["geometry_ref"]["topology_sha256"]}
            project.save(data)
        return next((p for p in self.list_parts(project.dir)["parts"] if p["part_id"] == part_id), {"part_id": part_id})

    def define_region(self, project_ref, parent_id: str, role: str, *, faces: list | None = None,
                      box: list | None = None, label: str | None = None, expected_revision: int | None = None) -> str:
        """Región manual: caras [[inicio, cantidad], …] o caja [x0,y0,z0,x1,y1,z1] en metros. No corta la malla."""
        classification.check_role(role)
        if (faces is None) == (box is None):
            raise CoreError("INVALID_INPUT", "Indique faces o box, no ambos")
        try:
            if box is not None:
                box = [float(v) for v in box]
                valid = len(box) == 6 and all(a < b for a, b in zip(box[:3], box[3:]))
            else:
                faces = [[int(s), int(n)] for s, n in faces]
                valid = 0 < len(faces) <= 20000 and all(s >= 0 and n > 0 for s, n in faces)
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise CoreError("INVALID_INPUT", "Región mal definida")

        def mutate(state, project):
            parent = self._part(project, parent_id)
            if parent["kind"] in ("region", "skeleton"):
                raise CoreError("INVALID_INPUT", "La región debe salir de una pieza con malla propia")
            state["part_regions"].append({
                "region_id": f"r{uuid.uuid4().hex[:8]}", "parent": parent_id, "role": role, "label": label,
                "faces": faces, "box": box, "topology_sha256": parent["geometry_ref"]["topology_sha256"]})
        return self._change(project_ref, "define_region", mutate, expected_revision)

    def remove_region(self, project_ref, part_id: str, expected_revision: int | None = None) -> str:
        def mutate(state, project):
            kept = [r for r in state["part_regions"] if f"p-{r['region_id']}" != part_id]
            if len(kept) == len(state["part_regions"]):
                raise CoreError("PART_NOT_FOUND", f"No existe la región {part_id}")
            state["part_regions"] = kept
        return self._change(project_ref, "remove_region", mutate, expected_revision)

    # --- materiales -----------------------------------------------------------
    def list_materials(self, query: str = "", filters: dict | None = None, page: int = 1, locale: str = "es") -> dict:
        return materials.list_materials(query, filters, page, locale=locale)

    def import_material(self, path, **options) -> dict:
        return materials.import_material(Path(path), **options)

    def install_pack(self, pack_id: str, source=None) -> dict:
        """Descarga pedida por el usuario; verifica tamaño y SHA-256 fijados."""
        return materials.install_pack(pack_id, Path(source) if source else None)

    def apply_material(self, project_ref, part_id: str, material_id: str, controls: dict | None = None,
                       generate_uv: bool = False, expected_revision: int | None = None) -> str:
        """material_id del catálogo u "original" (el propio de la pieza). controls sustituye los anteriores."""
        def mutate(state, project):
            part = self._part(project, part_id)
            if part["kind"] == "skeleton":
                raise CoreError("INVALID_INPUT", "El esqueleto no lleva material")
            effective = next(p for p in self.list_parts(project.dir)["parts"] if p["part_id"] == part_id)
            if material_id == material_controls.ORIGINAL:
                spec = part["original_spec"]
                if spec is None:
                    raise CoreError("MATERIAL_UNSUPPORTED", part["original_error"] or "Material no reconocido",
                                    "Asigne un material del catálogo")
            else:
                record, _ = materials.copy_to_project(material_id, project.dir)
                spec = materials.spec_of(record)
                material_controls.check_uv(spec, effective, not is_external(project.data))
                if spec["maps"] and not part["uv"]["usable"] and not generate_uv:
                    raise CoreError("UV_INCOMPATIBLE", "La pieza no tiene UV utilizables",
                                    "Repita con generate_uv o use un material paramétrico")
            if generate_uv and (part_id in BODY_PARTS or part["parent_id"] in BODY_PARTS or part["uv"]["present"]):
                raise CoreError("UV_INCOMPATIBLE", "La pieza ya tiene UV propias; no se sustituyen")
            values = material_controls.validate(spec, controls or {})
            state["material_assignments"][part_id] = {"material_id": material_id, "controls": values,
                                                      "generate_uv": generate_uv, "category": spec["category"]}
        return self._change(project_ref, "apply_material", mutate, expected_revision)

    def remove_material(self, project_ref, part_id: str, expected_revision: int | None = None) -> str:
        def mutate(state, project):
            if state["material_assignments"].pop(part_id, None) is None:
                raise CoreError("PART_NOT_FOUND", f"{part_id} no tiene un material asignado")
        return self._change(project_ref, "remove_material", mutate, expected_revision)

    def _material_jobs(self, project: Project, state: dict) -> list[dict]:
        """Asignaciones resueltas para el worker: especificación, valores físicos y carpeta verificada."""
        assignments = dict(state["material_assignments"])
        for item in state["asset_instances"]:  # el color pedido al vestir es un control más
            part_id = f"p-{item['instance_id'][2:]}"
            if item["color"] and part_id not in assignments:
                assignments[part_id] = {"material_id": material_controls.ORIGINAL, "controls": {"color": item["color"]},
                                        "generate_uv": False, "category": "other"}
        jobs = []
        for part_id, item in assignments.items():
            if item["material_id"] == material_controls.ORIGINAL:
                spec, folder = None, None
                base = {"category": item["category"]}
            else:
                record, folder = materials.copy_to_project(item["material_id"], project.dir)
                base = spec = materials.spec_of(record)
            jobs.append({"part_id": part_id, **item, "spec": spec, "folder": str(folder) if folder else None,
                         "wanted": material_controls.resolve(base, item["controls"])})
        return jobs

    # --- personajes externos --------------------------------------------------
    def import_character(self, model, path=None, *, unit: str | None = None, up: str = "Y",
                         license_id: str | None = None, author: str | None = None) -> dict:
        """Crea un proyecto a partir de GLB, glTF, FBX u OBJ. Devuelve {project, job_id, missing_files}."""
        model = Path(model)
        if model.suffix.lower() == ".obj" and unit not in ("m", "dm", "cm", "mm"):
            raise CoreError("INVALID_INPUT", "OBJ no declara unidades: indique unit = m, dm, cm o mm")
        if up not in ("Y", "Z"):
            raise CoreError("INVALID_INPUT", "up debe ser Y o Z")
        with tempfile.TemporaryDirectory(prefix="cc_model_") as tmp:
            copied = copy_model(model, Path(tmp))
            self._backend()
            project = self.create_project(path)
            handle = Project.open(Path(project["path"]))
            shutil.copytree(tmp, handle.dir / "source", dirs_exist_ok=True)
        with project_lock(handle.dir):
            data = handle.data
            data["source"] = {"kind": "external_model", "base_mesh_id": None, "file": copied["file"],
                              "files": {n: sha256_file(handle.dir / "source" / n) for n in copied["files"]},
                              "unit": unit or "m", "up": up, "license": license_id or "user-private", "author": author}
            data["rig_profile"] = None
            handle.save(data)
        job = self._change(handle.dir, "import_character", lambda state, project: None, None, first=True)
        return {"project_id": data["project_id"], "path": str(handle.dir), "job_id": job,
                "missing_files": copied["missing"]}

    # --- vista previa ---------------------------------------------------------
    def get_preview(self, project_ref, options: dict | None = None) -> str:
        """GLB ligero de la revisión actual y, con image=True, una imagen PNG. No crea una revisión."""
        chosen = {"glb": True, "max_texture": 512, "image": False, "view": "body", "width": 480, "height": 640,
                  **(options or {})}
        if set(chosen) != {"glb", "max_texture", "image", "view", "width", "height"} \
                or chosen["view"] not in ("body", "head") or not (chosen["glb"] or chosen["image"]) \
                or not all(type(chosen[k]) is int and low <= chosen[k] <= high for k, low, high in
                           (("max_texture", 64, 2048), ("width", 64, 1920), ("height", 64, 1920))):
            raise CoreError("INVALID_INPUT", "Opciones: glb, image, view (body|head), max_texture 64-2048, "
                                             "width y height 64-1920")
        project = self._project(project_ref)
        revision = project.data["revision"]
        blend = project.revision_files(revision)["character.blend"]
        runtime = self._backend()
        key = hashlib.sha256((sha256_file(blend) + json.dumps(chosen, sort_keys=True)).encode()).hexdigest()[:16]
        folder = project.dir / "cache" / "preview" / f"{revision}-{key}"

        self._cancel_stale_previews(project.dir)

        def target(job):
            if not (folder / "preview.json").is_file():
                work = project.dir / "cache" / f"preview-{job.id}"
                work.mkdir(parents=True)
                try:
                    glb = work / "character.glb" if chosen["glb"] else None
                    image = work / "preview.png" if chosen["image"] else None
                    info = run_worker(runtime, {
                        "op": "preview", "blend": str(blend), "max_texture": chosen["max_texture"],
                        "glb": str(glb) if glb else None, "image": str(image) if image else None,
                        "view": chosen["view"], "size": [chosen["width"], chosen["height"]]}, work,
                        self.config["backend"]["timeout_s"], job.cancelled, job.step)
                    if (glb and not glb.is_file()) or (image and not image.is_file()):
                        raise CoreError("GENERATION_FAILED", "Blender no produjo la vista previa")
                    report = {"revision": revision, "options": chosen, **info,
                              "glb": glb_summary(glb) if glb else None, "limits": [
                                  "malla estática en la pose actual, texturas reducidas",
                                  "la imagen usa Cycles; otro motor se verá distinto"]}
                    for extra in ("request.json", "result.json"):
                        (work / extra).unlink(missing_ok=True)
                    write_json(work / "preview.json", report)
                    folder.parent.mkdir(parents=True, exist_ok=True)
                    shutil.rmtree(folder, ignore_errors=True)
                    work.rename(folder)
                finally:
                    shutil.rmtree(work, ignore_errors=True)
            job.result = {**read_json(folder / "preview.json"), "folder": str(folder)}
            relative = folder.relative_to(project.dir).as_posix()
            return [{"type": kind, "path": f"{relative}/{name}"} for kind, name in
                    (("preview_glb", "character.glb"), ("preview_image", "preview.png")) if (folder / name).is_file()]
        return self.queue.submit(project.dir, "get_preview", revision, target)
