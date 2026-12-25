"""Auditoría, optimización y exportación. Todo ocurre en copias: ninguna operación crea revisiones."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from pathlib import Path

from . import __version__
from .backend.discovery import LOCK
from .backend.runner import run_worker
from .errors import CoreError
from .export import gltf_check, profiles, rig_contract
from .generation import expressions, rig
from .parts_api import BODY_REGIONS, is_external
from .paths import project_lock, read_json, sha256_file, write_json
from .project import Project, utc_now

CHECK_POSES = ("arm_flex", "knee_bend")
MIN_EXPORT_BYTES = 300_000_000
OPTIMIZER_VERSION = 1  # cambia si el resultado de la optimización deja de ser comparable
COMPATIBILITY = [
    "glTF/GLB: +Y arriba, metros, normales OpenGL (+Y), oclusión-rugosidad-metal en R, G y B",
    "FBX: +Y arriba, -Z al frente, unidades corregidas por el exportador",
    "Los nombres _LOD1 y los archivos por nivel no activan LOD automático por sí solos: configúrelo en el motor"]


def object_names(parts: list[dict], external: bool) -> dict:
    """Nombre estable y legible por malla: body, hair, footwear… o el original del modelo importado."""
    names, used = {}, set()
    for part in parts:
        if part["kind"] not in ("body", "instance", "object"):
            continue
        if part["kind"] == "body":
            key, base = "body", "body"
        elif part["kind"] == "instance":
            key, base = "i-" + part["part_id"][2:], part["evidence"][0]["value"]
        else:
            key = part["geometry_ref"]["object_id"]
            base = re.sub(r"_LOD(?=\d)", "_lod", part["source_name"])[:50]
        name, number = base, 2
        while name in used:
            name, number = f"{base}_{number}", number + 1
        used.add(name)
        names[key] = {"name": name, "part_id": part["part_id"], "role": part["role"]}
    return names


def credits(project: Project) -> list[dict]:
    """Licencia y autoría de todo lo que acaba dentro del archivo exportado."""
    data, found = project.data, []
    if is_external(data):
        source = data["source"]
        found.append({"id": source["file"], "kind": "model", "license": source["license"], "author": source.get("author"),
                      "redistributable": source["license"] in ("CC0-1.0", "CC-BY-4.0", "CC-BY-3.0")})
    else:
        found.append({"id": "makehuman-base-mesh", "kind": "base", "license": LOCK["mpfb"]["license_assets"],
                      "author": "MakeHuman Community", "redistributable": True})
    used = {i["asset_id"]: "asset.json" for i in data["asset_instances"]}
    used |= {a["material_id"]: "material.json" for a in data["material_assignments"].values()}
    for name, manifest in sorted(used.items()):
        path = project.dir / "assets" / name / manifest
        if path.is_file():
            record = read_json(path, "ASSET_CORRUPT")
            found.append({"id": name, "kind": manifest.split(".")[0], "license": record["license"],
                          "author": record.get("author"), "source": record.get("source_url") or record.get("source"),
                          "redistributable": record["redistributable"]})
    return found


class ExportMixin:
    def list_export_profiles(self, locale: str = "es") -> dict:
        return profiles.describe(locale)

    # --- preparación ------------------------------------------------------------
    def _optimize_request(self, project: Project, profile: dict | None) -> dict:
        data, state = project.data, project.state()
        external = is_external(data)
        listed = self.list_parts(project.dir)["parts"]
        request = {"op": "optimize", "blend": str(project.revision_files(state["revision"])["character.blend"]),
                   "only_audit": profile is None, "profile": profile, "names": object_names(listed, external),
                   "roles": {p["part_id"]: p["role"] for p in listed}, "body_regions": BODY_REGIONS,
                   "rig_profile": "imported" if external else data["rig_profile"], "semantic": None, "poses": {},
                   "expressions": {}}
        if not external:
            race = state["effective"]["macro"]["race"]
            request["semantic"] = rig.SEMANTIC.get(data["rig_profile"], {})
            if profile and profile["morphs"]:
                request["expressions"] = {k: expressions.resolve({"id": k}, race) for k in expressions.EXPRESSIONS
                                          if k != "neutral"}
        request["poses"] = {k: rig.POSES[k] for k in CHECK_POSES}
        return request

    def _optimized(self, project: Project, profile: dict, runtime: dict, job) -> tuple[Path, dict]:
        """Copia optimizada de la revisión actual, reutilizada si nada cambió."""
        request = self._optimize_request(project, profile)
        revision = project.data["revision"]
        blend_hash = sha256_file(Path(request["blend"]))
        content = {k: v for k, v in request.items() if k != "blend"}
        content["profile"] = {k: v for k, v in profile.items() if k != "strict_budget"}
        key = hashlib.sha256(json.dumps([blend_hash, content, OPTIMIZER_VERSION, __version__, runtime["version"]],
                                        sort_keys=True).encode()).hexdigest()[:16]
        folder = project.dir / "cache" / "optimized" / f"{revision}-{key}"
        if not (folder / "optimization_report.json").is_file():
            work = project.dir / "cache" / f"optimize-{job.id}"
            work.mkdir(parents=True)
            try:
                result = run_worker(runtime, {**request, "out_dir": str(work)}, work, self.config["backend"]["timeout_s"],
                                    job.cancelled, job.step, project.dir / "reports" / "jobs" / f"{job.id}.log")
                if not (work / "optimized.blend").is_file() or not result.get("levels"):
                    raise CoreError("GENERATION_FAILED", "El worker no produjo la copia optimizada")
                if sha256_file(Path(request["blend"])) != blend_hash:
                    raise CoreError("INTERNAL_ERROR", "La revisión de origen cambió durante la optimización")
                result["names"] = {v["name"]: v for v in request["names"].values()}
                result["revision"], result["profile"] = revision, content["profile"]
                for extra in ("request.json", "result.json"):
                    (work / extra).unlink(missing_ok=True)
                shutil.rmtree(work / "textures", ignore_errors=True)  # ya van dentro de optimized.blend
                write_json(work / "optimization_report.json", result)
                folder.parent.mkdir(parents=True, exist_ok=True)
                shutil.rmtree(folder, ignore_errors=True)
                work.rename(folder)
            finally:
                shutil.rmtree(work, ignore_errors=True)
        return folder, read_json(folder / "optimization_report.json")

    @staticmethod
    def _summary(report: dict, profile: dict) -> dict:
        """Antes y después con las mismas métricas, y las metas del perfil."""
        keys = ("objects", "triangles", "vertices", "export_vertices_estimate", "materials", "primitives",
                "texture_stored_bytes", "texture_gpu_bytes_estimate", "morph_targets")
        lod0 = report["levels"][0]["audit"]
        checks = profiles.budget(profile, lod0)
        warnings = list(report["warnings"])
        warnings += [f"{c['item']}: {c['value']} supera la meta de {c['limit']}" for c in checks if not c["met"]]
        return {"profile": profile["id"], "revision": report["revision"],
                "before": {k: report["before"][k] for k in keys}, "after": {k: lod0[k] for k in keys},
                "lods": [{"level": item["level"], "triangles": item["audit"]["triangles"],
                          "morph_targets": item["audit"]["morph_targets"],
                          "suggested_screen_height": [1.0, 0.4, 0.15, 0.08, 0.04][item["level"]],
                          "worst_p95_m": {pose: max(v["p95_m"] for v in values.values())
                                          for pose, values in item["deviation"].items()}} for item in report["levels"]],
                "budget": checks, "budget_met": all(c["met"] for c in checks), "warnings": warnings}

    # --- operaciones ------------------------------------------------------------
    def analyze_character(self, project_ref, profile: str | None = None) -> str:
        """Métricas de la revisión actual sin modificarla; con profile, comparadas con sus metas."""
        chosen = profiles.resolve(profile) if profile else None
        project = self._project(project_ref)
        request, runtime = self._optimize_request(project, None), self._backend()
        revision = project.data["revision"]

        def target(job):
            work = project.dir / "cache" / f"audit-{job.id}"
            work.mkdir(parents=True)
            try:
                result = run_worker(runtime, {**request, "out_dir": str(work)}, work, self.config["backend"]["timeout_s"],
                                    job.cancelled, job.step)["before"]
            finally:
                shutil.rmtree(work, ignore_errors=True)
            report = {"revision": revision, "audit": result, "profile": profile,
                      "budget": profiles.budget(chosen, result) if chosen else None}
            write_json(project.dir / "reports" / f"audit-{revision}.json", report)
            job.result = report
            return [{"type": "audit_report", "path": f"reports/audit-{revision}.json"}]
        return self.queue.submit(project.dir, "analyze_character", revision, target)

    def optimize_character(self, project_ref, profile: str = "mobile_balanced", options: dict | None = None) -> str:
        """Prepara la copia optimizada y sus métricas. export_character la reutiliza."""
        chosen = profiles.resolve(profile, options)
        project = self._project(project_ref)
        project.state()
        runtime, revision = self._backend(), project.data["revision"]

        def target(job):
            folder, report = self._optimized(project, chosen, runtime, job)
            job.result = {**self._summary(report, chosen), "folder": str(folder)}
            self._check_budget(job.result, chosen)
            relative = folder.relative_to(project.dir).as_posix()
            return [{"type": "optimization_report", "path": f"{relative}/optimization_report.json"}]
        return self.queue.submit(project.dir, "optimize_character", revision, target)

    @staticmethod
    def _check_budget(summary: dict, profile: dict) -> None:
        if profile["strict_budget"] and not summary["budget_met"]:
            missed = [f"{c['item']} {c['value']} > {c['limit']}" for c in summary["budget"] if not c["met"]]
            raise CoreError("BUDGET_NOT_MET", f"No cumple el perfil: {'; '.join(missed)}",
                            "Quite ropa, cambie las metas o desactive strict_budget",
                            json.dumps(summary["warnings"], ensure_ascii=False))

    def export_character(self, project_ref, formats="glb", destination=None, profile: str = "mobile_balanced",
                         options: dict | None = None, *, expected_revision: int | None = None) -> str:
        """formats: uno o varios de glb, gltf, fbx, obj, blend. options: las del perfil más lod_layout, pose_clips
        y overwrite."""
        formats = [formats] if isinstance(formats, str) else list(dict.fromkeys(formats))
        for name in formats:
            if name in profiles.UNAVAILABLE:
                raise CoreError("INVALID_INPUT", f"{name}: {profiles.UNAVAILABLE[name]}")
        if not formats or set(formats) - set(profiles.FORMATS):
            raise CoreError("INVALID_INPUT", f"Formatos: {', '.join(profiles.FORMATS)}")
        options = dict(options or {})
        extra = {k: options.pop(k, v) for k, v in profiles.EXPORT_DEFAULTS.items()}
        if extra["lod_layout"] not in ("files", "nodes") or not isinstance(extra["pose_clips"], bool) \
                or not isinstance(extra["overwrite"], bool):
            raise CoreError("INVALID_INPUT", "lod_layout: files o nodes; pose_clips y overwrite: sí o no")
        chosen = profiles.resolve(profile, options)
        project = self._project(project_ref)
        revision = project.data["revision"]
        if expected_revision is not None and expected_revision != revision:
            raise CoreError("REVISION_CONFLICT","La revisión cambió antes de exportar")
        state = read_json(project.revision_files(revision)["state.json"])
        if destination is None:
            number = 1
            while (final := project.dir / "exports" / f"{revision}-{profile}-{number}").exists():
                number += 1
        else:
            final = Path(destination).resolve()
            if final.exists() and (not final.is_dir() or any(final.iterdir())):
                if not extra["overwrite"]:
                    raise CoreError("EXPORT_EXISTS", "El destino ya existe y no se sobrescribe", "Use overwrite u otra ruta")
                if not (final / "export_report.json").is_file():
                    raise CoreError("EXPORT_EXISTS", "Solo se reemplaza una carpeta creada por una exportación anterior")
        runtime = self._backend()
        if shutil.disk_usage(project.dir).free < MIN_EXPORT_BYTES:
            raise CoreError("DISK_FULL", "Se necesitan al menos 300 MB libres para exportar")

        def target(job):
            def step(low, high):
                return lambda item: job.step({**item, "progress": low + (high - low) * item["progress"]})
            holder = type("Stage", (), {"id": job.id, "cancelled": staticmethod(job.cancelled),
                                        "step": staticmethod(step(0.0, 0.5))})
            if project.data["revision"] != revision:
                raise CoreError("REVISION_CONFLICT","La revisión cambió antes de optimizar")
            folder, report = self._optimized(project, chosen, runtime, holder)
            if report["revision"] != revision or project.data["revision"] != revision:
                raise CoreError("REVISION_CONFLICT","La revisión cambió durante la optimización")
            summary = self._summary(report, chosen)
            self._check_budget(summary, chosen)
            final.parent.mkdir(parents=True, exist_ok=True)
            staging = final.parent / f".export-{uuid.uuid4().hex[:8]}"
            work = project.dir / "cache" / f"export-{job.id}"
            staging.mkdir()
            work.mkdir(parents=True)
            try:
                described = report.get("rig")
                semantic = described["semantic"] if described else {}
                usable = {k: p for k, p in rig.POSES.items() if k != "rest" and set(p["rotations"]) <= set(semantic)
                          and (not p.get("curl") or all(f"{f}.{j}.{s}" in semantic for s in "LR" for j in (1, 2, 3)
                                                        for f in ("index", "middle", "ring", "pinky", "thumb")))}
                used = credits(project)
                info = {"generator": f"character_core {__version__}", "project_id": project.data["project_id"],
                        "revision": revision, "profile": profile, "unit": "m"}
                written = run_worker(runtime, {
                    "op": "export", "optimized": str(folder / "optimized.blend"),
                    "blend": str(project.revision_files(revision)["character.blend"]), "out_dir": str(staging),
                    "formats": formats, "semantic": semantic, "poses": usable, "info": info,
                    "options": {**extra, "max_influences": chosen["max_influences"], "copyright": "; ".join(
                        sorted({f"{c['license']}: {c['author'] or 'autor no declarado'}" for c in used}))[:500]}},
                    work, self.config["backend"]["timeout_s"], job.cancelled, step(0.5, 0.7),
                    project.dir / "reports" / "jobs" / f"{job.id}.log")
                files = [f for f in written["files"] if f["status"] == "written"]
                checks = self._validate_export(folder, staging, files, report, semantic, usable, runtime, work, job, step)
                failed = [f for f in written["files"] if f["status"] == "failed"]
                bad = {f["format"] for f in files if not checks[f["path"]]["valid"]}
                broken = sorted(bad | {f["format"] for f in failed})
                good = [f for f in files if f["format"] not in broken]
                if "glb" in broken or not good:
                    raise CoreError("EXPORT_INVALID", f"La exportación no superó la comprobación: {', '.join(broken)}",
                                    "Revise el detalle", json.dumps({**{f["format"]: f.get("error") for f in failed},
                                                                     **{k: v["problems"] for k, v in checks.items()}},
                                                                    ensure_ascii=False))
                for name in broken:  # lo que no se pudo comprobar no se entrega
                    if name == "blend":
                        (staging / "character_editable.blend").unlink(missing_ok=True)
                    else:
                        shutil.rmtree(staging / name, ignore_errors=True)
                result = self._finish_export(project, staging, report, summary, good, checks, broken, failed, used,
                                             chosen, extra, written["exporter"], info, state)
                if job.cancelled():
                    raise CoreError("CANCELLED", "Cancelado antes de confirmar")
                with project_lock(project.dir):
                    if project.data["revision"] != revision:
                        raise CoreError("REVISION_CONFLICT","La revisión cambió durante la exportación")
                    old = None
                    if final.exists():
                        old = final.parent / f".old-{uuid.uuid4().hex[:8]}"
                        final.rename(old)
                    staging.rename(final)
                    if old:
                        shutil.rmtree(old, ignore_errors=True)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
                shutil.rmtree(work, ignore_errors=True)
            job.result = {**result, "folder": str(final)}
            for text in result["warnings"]:
                job.emit("warning", "warning.export", text, code="EXPORT_WARNING")
            return [{"type": f"export_{f['format']}", "path": f["path"]} for f in good] + \
                [{"type": "export_report", "path": "export_report.json"}]
        return self.queue.submit(project.dir, "export_character", revision, target)

    def _validate_export(self, folder, staging, files, report, semantic, poses, runtime, work, job, step) -> dict:
        """Tres comprobaciones por archivo: estructura propia, validador de Khronos si lo hay y reimportación."""
        checks = {}
        items = []
        skinned = set(report.get("weights", {}))
        for item in files:
            items.append({**item, "skinned": {name: name in skinned for name in item["objects"]}})
            checks[item["path"]] = {"valid": True, "problems": []}
        back = run_worker(runtime, {
            "op": "roundtrip", "folder": str(staging), "optimized": str(folder / "optimized.blend"),
            "expected": str(folder / "expected.npz"), "files": items, "semantic": semantic,
            "poses": {k: v for k, v in poses.items() if k in CHECK_POSES}}, work, self.config["backend"]["timeout_s"],
            job.cancelled, step(0.7, 0.95))
        for item in files:
            path, entry = staging / item["path"], checks[item["path"]]
            entry["roundtrip"] = back[item["path"]]
            entry["problems"] += back[item["path"]]["problems"]
            if item["format"] in ("glb", "gltf"):
                entry["structure"] = gltf_check.check(path)
                entry["problems"] += entry["structure"]["problems"]
                entry["khronos"] = gltf_check.khronos(path)
                if entry["khronos"]["status"] == "errors":
                    entry["problems"].append(f"validador de Khronos: {entry['khronos']['codes']}")
            entry["valid"] = not entry["problems"]
        return checks

    def _finish_export(self, project, staging, report, summary, good, checks, broken, failed, used, chosen, extra,
                       exporter, info, state) -> dict:
        gltf = next((staging / f["path"] for f in good if f["format"] in ("glb", "gltf") and not f["level"]), None)
        clips = next((f["clips"] for f in good if f["clips"]), [])
        if report.get("rig"):
            morphs = {o["object"]: o["morphs"] for o in report["levels"][0]["audit"]["by_object"] if o["morphs"]}
            write_json(staging / "rig.json", rig_contract.build(
                report["rig"], morphs, clips, gltf_check.joint_transforms(gltf) if gltf else None))
        lines = ["# Créditos y licencias", "", "Contenido incluido en esta exportación:", ""]
        lines += [f"- {c['id']} ({c['kind']}): {c['license']}, {c['author'] or 'autor no declarado'}"
                  + (f", {c['source']}" if c.get("source") else "") for c in used]
        (staging / "CREDITS.md").write_text("\n".join(lines) + "\n", "utf-8")
        warnings = list(summary["warnings"])
        if private := [c["id"] for c in used if not c["redistributable"]]:
            warnings.append(f"sin permiso de redistribución comprobado: {', '.join(private)}")
        if project.data["pose"] != "rest":
            warnings.append("se exporta en reposo; para llevar las poses use pose_clips")
        if project.data["expression"]["id"] != "neutral":
            warnings.append("la expresión actual va como morph sin activar")
        for item in good:
            for material in item["materials"] or []:
                warnings += [f"{item['format']}, {material['material']}: {text}" for text in material["lost"]]
        if any(c.get("khronos", {}).get("status") == "not_available" for c in checks.values()):
            warnings.append("validador oficial de Khronos no instalado: solo se usaron las comprobaciones propias")
        files = {p.relative_to(staging).as_posix(): {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
                 for p in sorted(staging.rglob("*")) if p.is_file()}
        result = {
            "schema_version": "1.0", "status": "partial" if broken else "complete", **info, "created_utc": utc_now(),
            "exporter": exporter, "backend": {"mpfb": LOCK["mpfb"]["version"], "blender": state["backend"]["blender"]},
            "axes": {"glb": "+Y arriba", "fbx": "+Y arriba, -Z al frente", "obj": "+Y arriba"},
            "parameters": {"profile": chosen, **extra}, "metrics": summary,
            "optimization": {k: report.get(k) for k in ("morphs", "hidden_body", "baked_tiling", "atlas", "textures",
                                                        "merged_materials", "weights", "deviation_method")},
            "nodes": report["names"], "validation": {f["path"]: checks[f["path"]] for f in good},
            "failed_formats": {**{f["format"]: f["error"] for f in failed},
                               **{k: [p for f, c in checks.items() for p in c["problems"]
                                      if Path(f).suffix[1:] == k] for k in broken
                                  if k not in {f["format"] for f in failed}}},
            "licenses": used, "compatibility": COMPATIBILITY, "warnings": list(dict.fromkeys(warnings)), "files": files}
        write_json(staging / "export_report.json", result)
        return {k: result[k] for k in ("status", "metrics", "warnings", "failed_formats", "files")} | {
            "validation": {k: v["valid"] for k, v in result["validation"].items()}}

    def get_rig(self, project_ref) -> dict:
        """rig.json de la revisión. En modelos importados, usar optimize_character o export_character."""
        project = self._project(project_ref)
        state = project.state()
        if state.get("rig"):
            described = {**state["rig"], "semantic": rig.SEMANTIC[state["rig"]["profile"]]}
            return {**state["rig"], **{k: v for k, v in rig_contract.build(described, {}, [], None).items()
                                       if k in ("reference_pose", "external_mapping", "missing", "bones")}}
        raise CoreError("RIG_INCOMPLETE", "La revisión actual no tiene un esqueleto propio",
                        "Use set_rig; el de un modelo importado se entrega en rig.json al exportar")
