"""API pública sin interfaz. Una sola lógica para la CLI y para la futura interfaz."""
from __future__ import annotations

import copy
import os
import shutil
import tempfile
import uuid
from pathlib import Path

import numpy as np

from . import cache
from . import capabilities as caps
from .backend.discovery import check_mpfb, find_runtime
from .backend.runner import run_worker
from .config import load_config
from .errors import CoreError
from . import classification
from .generation import expressions, rig, variation, wardrobe
from .generation.controls import CONTROLS, GROUPS, defaults, merge, recipe
from .generation.presets import PRESETS, load_preset, save_preset
from .materials.library import mhmat_spec
from .jobs import TERMINAL, JobQueue, stored_status
from .export_api import ExportMixin
from .safety import LIMITS
from .tools_api import ToolsMixin
from .parts_api import (BODY_REGIONS, EXTERNAL_CHANGES, PartsMixin, build_parts, is_external, model_capabilities,
                        prune, thresholds)
from .paths import project_lock, read_json, sha256_file, write_json
from .project import Project, utc_now
from . import __version__

MIN_FREE_BYTES = 200_000_000
RECIPE_KEYS = ("controls", "preset", "seed", "rig_profile", "height_target_m", "expression", "pose",
               "asset_instances", "part_regions", "classification", "material_assignments")


def _recipe_of(data: dict) -> dict:
    return copy.deepcopy({k: data[k] for k in RECIPE_KEYS})


class CharacterCore(PartsMixin, ExportMixin, ToolsMixin):
    def __init__(self, config: str | Path | dict | None = None):
        self.config = config if isinstance(config, dict) else load_config(config)
        LIMITS.update(self.config.get("limits", {}))  # límites del proceso, no por instancia
        self.queue = JobQueue()
        self._projects: dict[str, Path] = {}
        self._runtime: dict | None = None

    # --- entorno --------------------------------------------------------------
    def doctor(self, probe: bool = True) -> dict:
        return caps.doctor(self.config, probe)

    def get_capabilities(self) -> dict:
        return caps.doctor(self.config, probe=False)

    def subscribe(self, callback) -> None:
        self.queue.subscribers.append(callback)

    def _backend(self) -> dict:
        if self._runtime is None:
            runtime = find_runtime(self.config)
            if runtime["status"] != "ok":
                code = "DEPENDENCY_MISSING" if runtime["status"] == "not_installed" else "BACKEND_INCOMPATIBLE"
                raise CoreError(code, f"Blender: {runtime['status']}", "Ejecute `character-core doctor`")
            self._runtime = {**runtime, "threads": self.config["backend"].get("threads", 0)}
        status = check_mpfb()["status"]
        if status != "ok":
            raise CoreError("DEPENDENCY_MISSING", "MPFB2 no está instalado", "Ejecute `character-core setup`")
        return self._runtime

    # --- proyectos ------------------------------------------------------------
    def _project(self, ref: str | Path) -> Project:
        """Acepta un project_id ya conocido (o bajo output_root) o la ruta del proyecto."""
        text = str(ref)
        if text in self._projects:
            return Project.open(self._projects[text])
        path = Path(text)
        if not (path / "project.json").is_file() and text.startswith("char-") and os.sep not in text:
            path = Path(self.config["project"]["output_root"]) / text
        project = Project.open(path)
        self._projects[project.data["project_id"]] = project.dir
        return project

    def create_project(self, path: str | Path | None = None, preset: str | None = None,
                       seed: int | None = None) -> dict:
        if preset is not None and preset not in PRESETS:
            raise CoreError("INVALID_INPUT", f"Preset desconocido: {preset}", f"Disponibles: {', '.join(PRESETS)}")
        seed = self.config["generation"]["seed"] if seed is None else seed
        if path is None:
            root = Path(self.config["project"]["output_root"])
            root.mkdir(parents=True, exist_ok=True)
            temporary = Path(tempfile.mkdtemp(prefix=".new-", dir=root))
            try:
                project = Project.create(temporary, seed, preset)
                final = root / project.data["project_id"]
                temporary.rename(final)
            finally:
                shutil.rmtree(temporary, ignore_errors=True)  # ya no existe si el renombrado funcionó
            project = Project.open(final)
        else:
            project = Project.create(Path(path), seed, preset)
        self._projects[project.data["project_id"]] = project.dir
        return self.open_project(project.dir)

    def open_project(self, ref: str | Path) -> dict:
        project = self._project(ref)
        data = project.data
        model = project.state().get("model") if data["revision"] and is_external(data) else None
        return {**data, "path": str(project.dir), "model_capabilities": model_capabilities(data, model),
                **({"model": model} if model else {})}

    def list_presets(self, locale: str = "es") -> list[dict]:
        return [{"id": k, "label": v["labels"].get(locale, v["labels"]["en"]), "values": v["values"]}
                for k, v in PRESETS.items()]

    def list_controls(self, project_ref: str | Path | None = None, locale: str = "es") -> list[dict]:
        values = self._project(project_ref).data["controls"] if project_ref else defaults()
        return [{**{k: v for k, v in c.items() if k != "backend"}, "label": c["labels"].get(locale, c["labels"]["en"]),
                 "value": values.get(cid,c["default"])} for cid, c in CONTROLS.items()]

    def measure_character(self, project_ref: str | Path) -> dict:
        project = self._project(project_ref)
        state = project.state()
        return {"project_id": project.data["project_id"], "revision": state["revision"],
                **{k: state[k] for k in ("measurements", "bounding_box_m", "geometry", "axes")}}

    # --- cambios del personaje (todos reconstruyen desde la receta y crean una revisión) ----
    def create_human(self, project_ref: str | Path, preset: str | None = None, values: dict | None = None) -> str:
        """Parte de los valores por defecto + preset + values. Sustituye la forma en una revisión nueva."""
        project = self._project(project_ref)
        data = project.data
        self._parametric(data, "create_human")
        preset = preset or data["preset"] or "neutral"
        if preset not in PRESETS:
            raise CoreError("INVALID_INPUT", f"Preset desconocido: {preset}")
        state = {**_recipe_of(data), "preset": preset, "height_target_m": None,
                 "controls": merge(merge(defaults(), PRESETS[preset]["values"]), values or {})}
        return self._submit(project, "create_human", state, data["revision"])

    @staticmethod
    def _parametric(data: dict, kind: str) -> None:
        if is_external(data) and kind not in EXTERNAL_CHANGES:
            raise CoreError("MODEL_NOT_PARAMETRIC", "Un personaje importado no admite esta edición",
                            "Consulte model_capabilities; piezas y materiales sí se pueden editar")

    def _change(self, project_ref, kind: str, mutate, expected_revision: int | None, first: bool = False) -> str:
        project = self._project(project_ref)
        data = project.data
        if expected_revision is not None and data["revision"] != expected_revision:
            raise CoreError("REVISION_CONFLICT", f"La revisión actual es {data['revision']}, no {expected_revision}",
                            "Vuelva a abrir el proyecto")
        self._parametric(data, kind)
        if not data["revision"] and not first:
            raise CoreError("NOTHING_GENERATED", "Primero genere el personaje", "Use create_human")
        state = _recipe_of(data)
        mutate(state, project)
        return self._submit(project, kind, state, data["revision"])

    def set_controls(self, project_ref: str | Path, changes: dict, expected_revision: int) -> str:
        """Varios cambios forman una sola transacción y una sola revisión."""
        def mutate(state, project):
            state["controls"] = merge(state["controls"], changes)
            if "height" in changes:  # el control relativo sustituye a la estatura en metros
                state["height_target_m"] = None
        return self._change(project_ref, "set_controls", mutate, expected_revision)

    def set_height(self, project_ref, meters: float | None, expected_revision: int | None = None) -> str:
        """Busca la estatura con el control del motor (tolerancia 1 cm). Se mantiene en cambios posteriores."""
        if meters is not None and (isinstance(meters, bool) or not isinstance(meters, (int, float))
                                   or not 1.2 <= meters <= 2.2):
            raise CoreError("CONTROL_INVALID", "La estatura debe estar entre 1.2 y 2.2 m")

        def mutate(state, project):
            state["height_target_m"] = meters
        return self._change(project_ref, "set_height", mutate, expected_revision)

    def randomize(self, project_ref, seed: int, strength: float = 0.6, groups: list[str] | None = None,
                  expected_revision: int | None = None) -> str:
        def mutate(state, project):
            state["controls"] = merge(state["controls"], variation.randomize(state["controls"], seed, strength, groups))
            state["seed"] = seed
            if not groups or "height" in groups:
                state["height_target_m"] = None
        return self._change(project_ref, "randomize", mutate, expected_revision)

    def reset(self, project_ref, names: list[str], expected_revision: int | None = None) -> str:
        """names: ids de control o de grupo (categoría)."""
        chosen = {cid for cid, c in CONTROLS.items() if cid in names or c["category"] in names}
        unknown = [n for n in names if n not in CONTROLS and n not in GROUPS]
        if unknown or not chosen:
            raise CoreError("CONTROL_INVALID", f"Control o grupo desconocido: {unknown}", f"Grupos: {GROUPS}")

        def mutate(state, project):
            state["controls"] = merge(state["controls"], {cid: None for cid in chosen})
            if "height" in chosen:
                state["height_target_m"] = None
        return self._change(project_ref, "reset", mutate, expected_revision)

    def revert(self, project_ref, revision: int, expected_revision: int | None = None) -> str:
        """Crea una revisión nueva con la receta de una anterior (deshacer/rehacer sin borrar historial)."""
        def mutate(state, project):
            old = read_json(project.revision_files(revision)["state.json"])
            state.update({k: old["recipe"][k] for k in state if k in old.get("recipe", {})})
            if "part_regions" not in old.get("recipe", {}):  # revisión de las tandas A o B
                state.update(part_regions=[], material_assignments={})
            if "recipe" not in old:  # revisión de la tanda A
                state.update(controls={**defaults(), **old["controls"]}, preset=old["preset"], rig_profile=None,
                             asset_instances=[], height_target_m=None, pose="rest",
                             expression={"id": "neutral", "intensity": 1.0})
        return self._change(project_ref, "revert", mutate, expected_revision)

    def set_rig(self, project_ref, profile: str | None, expected_revision: int | None = None) -> str:
        if profile is not None and profile not in rig.PROFILES:
            raise CoreError("INVALID_INPUT", f"Perfiles: {', '.join(rig.PROFILES)}")

        def mutate(state, project):
            state["rig_profile"] = profile
            if profile is None:
                state["pose"] = "rest"
        return self._change(project_ref, "set_rig", mutate, expected_revision)

    def set_expression(self, project_ref, expression: str, intensity: float = 1.0,
                       expected_revision: int | None = None) -> str:
        chosen = {"id": expression, "intensity": intensity}
        expressions.resolve(chosen, {"caucasian": 1.0})  # valida

        def mutate(state, project):
            state["expression"] = chosen
        return self._change(project_ref, "set_expression", mutate, expected_revision)

    def set_pose(self, project_ref, pose_id: str, expected_revision: int | None = None) -> str:
        if pose_id not in rig.POSES:
            raise CoreError("INVALID_INPUT", f"Poses: {', '.join(rig.POSES)}")

        def mutate(state, project):
            if pose_id != "rest" and not state["rig_profile"]:
                raise CoreError("RIG_INCOMPLETE", "Las poses requieren esqueleto", "Use set_rig")
            state["pose"] = pose_id
        return self._change(project_ref, "set_pose", mutate, expected_revision)

    # --- ropa y accesorios ----------------------------------------------------
    def list_assets(self, query: str = "", filters: dict | None = None, page: int = 1) -> dict:
        return wardrobe.list_assets(query, filters, page)

    def import_asset_pack(self, path, private: bool = False) -> dict:
        return wardrobe.import_pack(Path(path), private=private)

    def import_asset(self, path, slot: str | None = None, *, private: bool = False, unit: str | None = None,
                     up: str = "Y", license_id: str | None = None, author: str | None = None) -> dict:
        """.mhclo (con su OBJ/material) o malla externa OBJ/GLB/FBX. Devuelve el recurso y avisos."""
        path = Path(path)
        if not path.is_file():
            raise CoreError("INVALID_INPUT", "El archivo no existe")
        if path.suffix.lower() == ".mhclo":
            return {"asset": wardrobe.import_mhclo(path, slot=slot, private=private), "warnings": []}
        suffix = path.suffix.lower()
        if suffix not in wardrobe.MESH_FORMATS:
            raise CoreError("ASSET_CORRUPT", "Formatos: .mhclo, .obj, .glb, .fbx")
        if suffix == ".obj" and unit not in ("m", "dm", "cm", "mm"):
            raise CoreError("INVALID_INPUT", "OBJ no declara unidades: indique unit = m, dm, cm o mm")
        if up not in ("Y", "Z"):
            raise CoreError("INVALID_INPUT", "up debe ser Y o Z")
        if slot not in wardrobe.SLOTS:
            raise CoreError("INVALID_INPUT", f"Indique slot: {', '.join(wardrobe.SLOTS)}")
        license_id = wardrobe.check_license(license_id, author, private)
        if path.stat().st_size > wardrobe.MAX_FILE:
            raise CoreError("ASSET_CORRUPT", "Archivo demasiado grande")
        if suffix == ".glb" and path.read_bytes()[:4] != b"glTF":
            raise CoreError("ASSET_CORRUPT", "No es un GLB")
        runtime = self._backend()
        with tempfile.TemporaryDirectory(prefix="cc_mesh_") as tmp:
            copy = Path(tmp) / f"mesh{suffix}"  # aislado: sin archivos vecinos que el importador pueda seguir
            shutil.copyfile(path, copy)
            info = run_worker(runtime, {"op": "inspect_mesh", "path": str(copy), "unit": unit, "up": up},
                              Path(tmp), self.config["backend"]["timeout_s"])
            record = wardrobe.store([copy], {
                "name": path.stem, "kind": "mesh", "slot": slot, "category": "external", "license": license_id,
                "author": author, "source": "importación del usuario", "mesh": copy.name, "mhclo": None,
                "material": None, "thumbnail": None, "unit": unit if suffix == ".obj" else "m", "up": up,
                "bounds": {"min": info["min"], "max": info["max"]}, "polygons": info["polygons"]})
        size = max(b - a for a, b in zip(info["min"], info["max"]))
        warnings = ["Malla externa: no hay ajuste automático; alinéela con las opciones de transformación",
                    "No se importan materiales ni armaduras del archivo de origen"
                    if suffix == ".obj" else "Las armaduras del archivo se descartan"]
        if not 0.005 <= size <= 3.0:
            warnings.append(f"Tamaño sospechoso ({size:.3f} m): revise la unidad")
        return {"asset": record, "warnings": warnings}

    def attach_asset(self, project_ref, asset_id: str, slot: str | None = None, options: dict | None = None,
                     expected_revision: int | None = None) -> str:
        """options: color "#rrggbb", offset, rotation_deg, scale, bind (static|weights|bone:<id>), hide_body."""
        options = dict(options or {})
        unknown = set(options) - {"color", "offset", "rotation_deg", "scale", "bind", "hide_body"}
        if unknown:
            raise CoreError("INVALID_INPUT", f"Opciones desconocidas: {sorted(unknown)}")

        def mutate(state, project):
            record = wardrobe.copy_to_project(asset_id, project.dir)
            chosen = slot or record["slot"]
            if chosen not in wardrobe.SLOTS:
                raise CoreError("INVALID_INPUT", f"Slot desconocido: {chosen}")
            external = record["kind"] == "mesh"
            if not external and set(options) - {"color"}:
                raise CoreError("INVALID_INPUT", "Una prenda .mhclo se ajusta sola: solo admite color")
            clash = {chosen} | ({"upper", "lower"} if chosen == "full_body" else set())
            if chosen in ("upper", "lower"):
                clash.add("full_body")
            kept = [i for i in state["asset_instances"]
                    if not (i["slot"] in clash and (chosen in wardrobe.EXCLUSIVE or i["slot"] in wardrobe.EXCLUSIVE))]
            kept.append({"instance_id": f"i-{uuid.uuid4().hex[:8]}", "asset_id": asset_id, "slot": chosen,
                         "color": options.get("color"), "hide_body": options.get("hide_body", False),
                         "bind": options.get("bind", "static") if external else "fit",
                         "unit": record.get("unit"), "up": record.get("up", "Y"),
                         "transform": {"offset": options.get("offset", [0, 0, 0]),
                                       "rotation_deg": options.get("rotation_deg", [0, 0, 0]),
                                       "scale": options.get("scale", 1.0)}})
            state["asset_instances"] = kept
        return self._change(project_ref, "attach_asset", mutate, expected_revision)

    def remove_asset(self, project_ref, instance_id: str, expected_revision: int | None = None) -> str:
        def mutate(state, project):
            kept = [i for i in state["asset_instances"] if i["instance_id"] != instance_id]
            if len(kept) == len(state["asset_instances"]):
                raise CoreError("INVALID_INPUT", f"No existe la instancia {instance_id}")
            state["asset_instances"] = kept
        return self._change(project_ref, "remove_asset", mutate, expected_revision)

    # --- presets portables ----------------------------------------------------
    def save_preset(self, project_ref, path, name: str) -> dict:
        return save_preset(Path(path), name, self._project(project_ref).data)

    def apply_preset(self, project_ref, path, expected_revision: int | None = None) -> str:
        preset = load_preset(Path(path))

        def mutate(state, project):
            state.update(controls=preset["controls"], height_target_m=preset["height_target_m"], seed=preset["seed"])
        return self._change(project_ref, "apply_preset", mutate, expected_revision, first=True)

    def get_options(self) -> dict:
        """Identificadores admitidos, con etiquetas."""
        return {"rig_profiles": rig.PROFILES,
                "expressions": {k: {"labels": v["labels"], "type": "shape_key"}
                                for k, v in expressions.EXPRESSIONS.items()},
                "poses": {k: {"labels": v["labels"]} for k, v in rig.POSES.items()},
                "slots": list(wardrobe.SLOTS), "control_groups": GROUPS}

    # --- ejecución ------------------------------------------------------------
    def _prepare_build(self, project: Project, state: dict, runtime: dict):
        """Receta común de la revisión y de la vista de borrador."""
        external = is_external(project.data)
        prune(state, external)
        limits = thresholds(state["classification"], self.config["classification"])
        extra = {"regions": state["part_regions"], "materials": self._material_jobs(project, state)}
        if external:
            source = project.data["source"]
            for name, digest in source["files"].items():
                if sha256_file(project.dir / "source" / name) != digest:
                    raise CoreError("PROJECT_CORRUPT", f"El original importado fue modificado: {name}")
            effective = {"kind": "external", "source": source, **extra}
            request = {"op": "build_external", "source": str(project.dir / "source" / source["file"])}
            return effective, limits, request
        effective = {**recipe(state["controls"]), "kind": "native", **extra}
        race = effective["macro"]["race"]
        effective.update(
            height_target_m=state["height_target_m"], rig_profile=state["rig_profile"],
            semantic=rig.SEMANTIC.get(state["rig_profile"], {}),
            expression=expressions.resolve(state["expression"], race),
            pose=rig.POSES[state["pose"]] if state["pose"] != "rest" else None, assets=[])
        for item in state["asset_instances"]:
            record = wardrobe.copy_to_project(item["asset_id"], project.dir)
            folder = project.dir / "assets" / item["asset_id"]
            spec = mhmat_spec(folder, record["material"], item["slot"]) if record["kind"] == "mhclo" else None
            effective["assets"].append({**item, "material_spec": spec, "kind": record["kind"], "mhclo": record["mhclo"],
                                        "material": record["material"], "mesh": record["mesh"],
                                        "folder": str(folder)})
        key = cache.stage_key(effective, runtime["version"], __version__)
        request = {"op": "build", "body_regions": BODY_REGIONS,
                   "stage_cache": str(project.dir / "cache" / "stage" / key / "stage.blend")}
        return effective, limits, request

    def _submit(self, project: Project, kind: str, state: dict, base: int) -> str:
        runtime = self._backend()
        effective, limits, request = self._prepare_build(project, state, runtime)
        return self.queue.submit(project.dir, kind, base, lambda job: self._build(
            project, job, runtime, state, effective, base, limits, request))

    def prepare_live(self, project_ref, changes, expected_revision, *, height_changed=False, height=None):
        """Prepara un borrador sin escribir project.json ni crear una revisión."""
        project = self._project(project_ref)
        data = project.data
        if data["revision"] != expected_revision:
            raise CoreError("REVISION_CONFLICT", "La revisión base cambió")
        self._parametric(data, "set_controls")
        state = _recipe_of(data)
        self._live_mutation(state, changes, height_changed, height)
        effective, _, request = self._prepare_build(project, state, self._backend())
        return {"recipe": effective, "body_regions": request["body_regions"]}

    @staticmethod
    def _live_mutation(state, changes, height_changed, height):
        state["controls"] = merge(state["controls"], changes)
        if "height" in changes:
            state["height_target_m"] = None
        if height_changed:
            if height is not None and (isinstance(height, bool) or not isinstance(height, (int, float))
                                       or not 1.2 <= height <= 2.2):
                raise CoreError("CONTROL_INVALID", "La estatura debe estar entre 1.2 y 2.2 m")
            state["height_target_m"] = height
        recipe(state["controls"])  # valida también la mezcla macro

    def commit_live(self, project_ref, changes, expected_revision, *, height_changed=False, height=None):
        """Una única transacción para un gesto, incluida altura absoluta."""
        return self._change(project_ref, "set_controls",
                            lambda state, _: self._live_mutation(state, changes, height_changed, height),
                            expected_revision)

    def live_snapshot(self, project_ref, revision):
        project = self._project(project_ref)
        return str(project.revision_files(revision)["character.blend"])

    def _build(self, project, job, runtime, state_in, effective, base, limits, request) -> list[dict]:
        with project_lock(project.dir):
            data = project.data
            if data["revision"] != base:
                raise CoreError("REVISION_CONFLICT", "Otro trabajo creó una revisión; reintente")
            if shutil.disk_usage(project.dir).free < MIN_FREE_BYTES:
                raise CoreError("DISK_FULL", "Se necesitan al menos 200 MB libres")
            for stale in (project.dir / "cache").glob("job-*"):  # restos de un cierre forzado
                shutil.rmtree(stale, ignore_errors=True)
            work = project.dir / "cache" / f"job-{job.id}"
            out = work / "revision"
            out.mkdir(parents=True)
            try:
                result = run_worker(runtime, {**request, "recipe": effective, "out_dir": str(out)}, work,
                                    self.config["backend"]["timeout_s"], job.cancelled, job.step,
                                    project.dir / "reports" / "jobs" / f"{job.id}.log")
                self._validate(out, result, project, base)
                if result.get("height_solution"):
                    state_in["controls"]["height"] = result["height_solution"]["control_value"]
                for region in state_in["part_regions"]:  # la caja queda fijada a caras concretas
                    if done := result["regions"].get(region["region_id"]):
                        region.update(faces=done["faces"], topology_sha256=done["topology_sha256"])
                instances = {i["instance_id"]: i for i in effective.get("assets", [])}
                result["parts"] = build_parts(result, {**state_in, "asset_instances": list(instances.values())}, limits)
                del result["part_evidence"], result["regions"]
                if result.get("model"):
                    result["model_assessment"] = classification.assess_model(result["model"], result["parts"])
                number = base + 1
                cache_info = result.pop("cache", None)
                state = {"schema_version": "1.2", "revision": number, "preset": state_in["preset"],
                         "controls": state_in["controls"], "recipe": state_in, "effective": effective, **result}
                state["effective"] = {**effective, **{key: [{k: v for k, v in a.items() if k != "folder"}
                                                            for a in effective.get(key, [])]
                                                      for key in ("assets", "materials")}}
                write_json(out / "state.json", state)
                files = {name: sha256_file(out / name) for name in ("character.blend", "mesh.npz", "state.json")}
                if result.get("rig"):
                    write_json(out / "rig.json", result["rig"])
                    files["rig.json"] = sha256_file(out / "rig.json")
                if job.cancelled():
                    raise CoreError("CANCELLED", "Cancelado antes de confirmar")
                final = project.dir / "revisions" / str(number)
                if final.exists():  # carpeta no referenciada de un intento interrumpido
                    shutil.rmtree(final)
                out.rename(final)
                data.update(state_in, revision=number, active_snapshot=f"revisions/{number}/character.blend",
                            history=data["history"] + [{"revision": number, "files": files, "utc": utc_now()}])
                project.save(data)  # punto de confirmación
                job.revision = number
                job.result = {"revision": number, "measurements": state["measurements"],
                              "geometry": state["geometry"], "height_solution": result.get("height_solution"),
                              "assets": result.get("assets", {}), "pose": result.get("pose"),
                              "parts": {p["part_id"]: p["role"] for p in result["parts"]},
                              "materials": result["materials"], "model": result.get("model"),
                              "model_assessment": result.get("model_assessment"), "cache": cache_info}
                if (result.get("model") or {}).get("scale_warning"):
                    job.emit("warning", "warning.scale", result["model"]["scale_warning"], code="SCALE_SUSPICIOUS")
                for part_id, report in result["materials"].items():
                    if report["dropped"]:
                        job.emit("warning", "warning.material_simplified",
                                 f"El material no conserva: {', '.join(report['dropped'])}",
                                 code="MATERIAL_SIMPLIFIED", part_id=part_id)
                for instance, report in result.get("assets", {}).items():
                    if report["delete_mask"] and not report["delete_mask"]["applied"]:
                        job.emit("warning", "warning.asset_mask_rejected",
                                 "La prenda intenta ocultar piel lejos de ella; no se aplicó su máscara",
                                 code="ASSET_MASK_REJECTED", part_id=instance)
                    if (report["fit"] or {}).get("status") == "detached_warning":
                        job.emit("warning", "warning.cloth_detached", "La prenda está separada del cuerpo",
                                 code="CLOTH_DETACHED", part_id=instance)
                    if (report["fit"] or {}).get("status") == "intersection_warning":
                        job.emit("warning", "warning.cloth_intersection", "La prenda atraviesa la piel en una zona",
                                 code="CLOTH_INTERSECTION", part_id=instance)
                if (result.get("height_solution") or {}).get("converged") is False:
                    job.emit("warning", "warning.height_not_reached", "No se alcanzó la estatura pedida",
                             code="HEIGHT_NOT_REACHED")
            finally:
                shutil.rmtree(work, ignore_errors=True)
            cache.prune(project.dir, self.config.get("cache", {}).get("max_mb", 1024))
        return [{"type": "project_snapshot", "path": f"revisions/{number}/character.blend"},
                {"type": "character_state", "path": f"revisions/{number}/state.json"}]

    def _validate(self, out: Path, result: dict, project: Project, base: int) -> None:
        try:
            with np.load(out / "mesh.npz", allow_pickle=False) as mesh:
                arrays = {k: mesh[k] for k in mesh.files}
        except (OSError, ValueError, KeyError) as exc:
            raise CoreError("GENERATION_FAILED", "El worker no produjo la geometría", detail=str(exc)) from exc
        geometry = result["geometry"]
        external = "body_vertices" not in geometry
        counted = sum(len(v) for k, v in arrays.items() if k.startswith("object_")) == geometry["vertices"] \
            if external else len(arrays.get("body", ())) == geometry["body_vertices"] \
            and len(arrays.get("master", ())) == geometry["master_vertices"]
        if not (out / "character.blend").is_file() or not counted or not all(np.isfinite(a).all() for a in arrays.values()):
            raise CoreError("GENERATION_FAILED", "Resultado incompleto o no válido")
        if result.get("rig"):
            rig.validate_rig(result["rig"], result["rig"]["profile"])
        if base:
            previous = project.state()["geometry"]
            for key in ("topology_sha256",) if external else ("topology_sha256", "uv_sha256", "master_vertices"):
                if previous[key] != geometry[key]:
                    raise CoreError("GENERATION_FAILED", f"La topología maestra cambió ({key}); se descarta")

    def verify_project(self, project_ref: str | Path) -> dict:
        """Reabre la instantánea en Blender y compara con lo registrado."""
        project = self._project(project_ref)
        runtime = self._backend()
        files = project.revision_files(project.data["revision"])
        state = project.state()
        with tempfile.TemporaryDirectory(prefix="cc_verify_") as tmp:
            again = run_worker(runtime, {"op": "inspect", "kind": "external" if is_external(project.data) else "native",
                                         "blend": str(files["character.blend"])}, Path(tmp),
                               self.config["backend"]["timeout_s"])
        problems = [f"{key} difiere" for key in ("topology_sha256", "uv_sha256", "body_vertices", "master_vertices",
                                                     "vertices", "polygons")
                    if again["geometry"].get(key) != state["geometry"].get(key)]
        problems += [f"{key} difiere" for key in ("height_m", "width_m", "depth_m")
                     if abs(again["measurements"][key] - state["measurements"][key]) > 1e-4]
        if again["instances"] != {k: v["vertices"] for k, v in state.get("assets", {}).items()}:
            problems.append("las prendas difieren")
        bones = len(state["rig"]["bones"]) if state.get("rig") else state.get("model", {}).get("rig", {}).get("bones", 0)
        if again["bones"] != bones:
            problems.append("el esqueleto difiere")
        for part_id, report in state.get("materials", {}).items():
            found = again["materials"].get(part_id, {"faces": 0, "nodes": report["nodes"]})
            if found["faces"] != report["faces"] or found["nodes"] != report["nodes"]:
                problems.append(f"el material de {part_id} difiere")
        if again["missing_images"]:
            problems.append(f"texturas sin empaquetar: {again['missing_images']}")
        return {"valid": not problems, "revision": state["revision"], "problems": problems}

    def job_status(self, job_id: str, project_ref: str | Path | None = None) -> dict:
        if job_id in self.queue.jobs:
            return self.queue.jobs[job_id].status()
        if project_ref is None:
            raise CoreError("JOB_NOT_FOUND", "Indique el proyecto del trabajo")
        return stored_status(self._project(project_ref).dir, job_id)

    def cancel_job(self, job_id: str, project_ref: str | Path | None = None) -> dict:
        """Si el resultado ya se confirmó, informa su estado real."""
        status = self.job_status(job_id, project_ref)
        if status["state"] in TERMINAL:
            return status
        if job_id in self.queue.jobs:
            self.queue.jobs[job_id].cancel_event.set()
        else:
            (self._project(project_ref).dir / "reports" / "jobs" / f"{job_id}.cancel").write_text("cancel")
        return self.job_status(job_id, project_ref)

    def wait_job(self, job_id: str, timeout_s: float | None = None) -> dict:
        job = self.queue.jobs.get(job_id)
        if job is None:
            raise CoreError("JOB_NOT_FOUND", "Trabajo desconocido en este proceso")
        if timeout_s is None:
            while not job.done.wait(0.2):
                pass
        else:
            job.done.wait(timeout_s)
        return job.status()
