# SPDX-License-Identifier: GPL-3.0-or-later
"""Se ejecuta dentro de Blender (o de un intérprete con `bpy`). Usa los servicios de MPFB2.

Uso: <blender o python> ... -- <request.json>
Escribe el resultado en request["result"]; la salida estándar solo sirve para progreso y diagnóstico.
"""
import hashlib
import json
import os
import sys
import traceback
from pathlib import Path

sys.path.append(str(Path(__file__).parent))  # al final: no puede suplantar módulos de Blender ni estándar

import assets  # noqa: E402
import exporting  # noqa: E402
import external  # noqa: E402
import optimize as optimizer  # noqa: E402
import parts  # noqa: E402
import preview as previews  # noqa: E402
import rigging  # noqa: E402
from common import (Failure, body_shape, coordinates, enable_mpfb, master_shape, only_modifiers,  # noqa: E402
                    progress, service)

SKIN_STOPS = ((0.0, (0.85, 0.62, 0.50)), (0.35, (0.63, 0.38, 0.27)), (0.65, (0.34, 0.17, 0.09)),
              (1.0, (0.09, 0.045, 0.03)))


def describe(obj):
    """Mediciones e invariantes del cuerpo (sin prendas ni pose) y de la malla maestra."""
    import numpy as np
    body, faces, triangles = body_shape(obj)
    mesh = obj.data
    if not np.isfinite(body).all() or not len(body):
        raise Failure("GENERATION_FAILED", "Geometría vacía o no finita")
    if not mesh.uv_layers:
        raise Failure("GENERATION_FAILED", "La malla no tiene UV")
    topology = hashlib.sha256()
    for polygon in mesh.polygons:
        topology.update(np.asarray(polygon.vertices, np.int32).tobytes() + b"|")
    uv = np.empty(len(mesh.uv_layers.active.data) * 2, np.float32)
    mesh.uv_layers.active.data.foreach_get("uv", uv)
    if not np.isfinite(uv).all():
        raise Failure("GENERATION_FAILED", "UV no finitas")
    low, high = body.min(axis=0), body.max(axis=0)
    size = high - low
    return body, {
        "measurements": {"height_m": round(float(size[2]), 5), "width_m": round(float(size[0]), 5),
                         "depth_m": round(float(size[1]), 5), "min_z_m": round(float(low[2]), 6),
                         "pose": "de referencia del motor, sin ropa, cabello ni calzado"},
        "bounding_box_m": {"min": [float(v) for v in low], "max": [float(v) for v in high]},
        "geometry": {"object": obj.name, "master_vertices": len(mesh.vertices), "master_polygons": len(mesh.polygons),
                     "body_vertices": len(body), "body_polygons": len(faces), "body_triangles": triangles,
                     "uv_layers": [u.name for u in mesh.uv_layers], "topology_sha256": topology.hexdigest(),
                     "uv_sha256": hashlib.sha256(np.round(uv, 6).tobytes()).hexdigest()},
        "axes": {"up": "+Z", "front": "-Y", "handedness": "right", "unit": "m"},
    }


def solve_height(obj, macro, target):
    """Búsqueda acotada sobre el control de estatura del motor; no escala ni edita vértices."""
    targets = service("services.targetservice", "TargetService")
    properties = service("entities.objectproperties", "HumanObjectProperties")

    def measure(value):
        properties.set_value("height", value, entity_reference=obj)
        targets.reapply_macro_details(obj)
        z = body_shape(obj)[0][:, 2]
        return float(z.max() - z.min())

    low, high, low_h, high_h = 0.0, 1.0, measure(0.0), measure(1.0)
    value, achieved, steps = None, None, 2
    if not low_h < target < high_h:
        value = 0.0 if target <= low_h else 1.0
        achieved = measure(value)
    else:
        for steps in range(3, 15):
            value = low + (high - low) * (target - low_h) / (high_h - low_h)
            achieved = measure(value)
            if abs(achieved - target) <= 0.005:
                break
            if achieved < target:
                low, low_h = value, achieved
            else:
                high, high_h = value, achieved
            # bisección cada tres pasos para no estancarse en curvas no lineales
            if steps % 3 == 0:
                middle = (low + high) / 2
                middle_h = measure(middle)
                low, low_h, high, high_h = (middle, middle_h, high, high_h) if middle_h < target \
                    else (low, low_h, middle, middle_h)
    macro["height"] = value
    return {"target_m": target, "achieved_m": round(achieved, 5), "control_value": round(value, 6),
            "converged": abs(achieved - target) <= 0.01, "iterations": steps,
            "tolerance_m": 0.01, "method": "control de estatura del motor (sin escalado uniforme)"}


def skin_color(values):
    tone, warmth = values["skin_tone"], values["skin_warmth"]
    for (a, ca), (b, cb) in zip(SKIN_STOPS, SKIN_STOPS[1:]):
        if a <= tone <= b:
            mix = (tone - a) / (b - a)
            color = [x + (y - x) * mix for x, y in zip(ca, cb)]
    shift = (warmth - 0.5) * 0.3
    color = [color[0] * (1 + shift), color[1], color[2] * (1 - shift)]
    return [min(1.0, c) for c in color]


def prepare_assignments(recipe):
    """Añade la ruta de cada mapa; las rutas llegan resueltas y verificadas desde el núcleo."""
    chosen = {}
    for item in recipe["materials"]:
        if item["spec"]:
            for described in item["spec"]["maps"].values():
                described["path"] = str(Path(item["folder"]) / described["file"])
        chosen[item["part_id"]] = item
    return chosen


def dress(everything, defaults, recipe, frame, data):
    """Regiones manuales, evidencia, materiales y comprobación de lo que quedó asignado."""
    created, resolved = parts.regions_of(everything, recipe["regions"])
    everything += created
    described = [parts.describe(p, frame) for p in everything]
    assignments = prepare_assignments(recipe)
    unknown = set(assignments) - {p.id for p in everything}
    if unknown:
        raise Failure("PART_NOT_FOUND", f"Piezas inexistentes: {', '.join(sorted(unknown))}")
    for part, item in zip(everything, described):  # material de partida de las piezas importadas
        if part.id in defaults or part.data.get("role") or recipe["kind"] == "native" and part.kind != "instance":
            continue
        try:
            spec = parts.inherited(part, everything, defaults, parts.mesh_arrays(part.obj)[3])
            item["original_spec"] = {**{k: v for k, v in spec.items() if k != "maps"}, "maps": {k: {} for k in spec["maps"]}}
        except Failure as exc:
            item["original_error"] = str(exc)
    reports = parts.apply_materials(everything, assignments, defaults)
    parts.purge()
    checked = parts.face_counts({p.obj.name: p.obj for p in everything}.values())
    for part_id, report in reports.items():
        report["faces"] = checked.get(part_id, {}).get("faces", 0)  # 0: la cubren por completo sus subpiezas
    data["part_evidence"], data["materials"], data["regions"] = described, reports, resolved
    return {f"faces_{p.id}": p.faces for p in everything if p.kind != "body"}


def load_targets(obj, root, items, prefix=""):
    targets = service("services.targetservice", "TargetService")
    for relative, weight in items:
        path = (root / relative).resolve()
        if root not in path.parents or not path.is_file():
            raise Failure("BACKEND_INCOMPATIBLE", f"El motor no tiene el objetivo {relative}")
        name = prefix + Path(relative).name.split(".")[0] + "_" + Path(relative).parent.name if prefix else None
        targets.load_target(obj, str(path), weight=weight, name=name)


def build_geometry(recipe, root, target_loader=load_targets):
    """Cuerpo, forma, esqueleto y prendas ajustadas: la parte cara, reutilizable entre revisiones."""
    human = service("services.humanservice", "HumanService")
    progress(0.25, "job.creating_human", "Creando el cuerpo")
    obj = human.create_human(macro_detail_dict=recipe["macro"])
    progress(0.4, "job.applying_shape", "Aplicando la forma")
    target_loader(obj, root, recipe["targets"])
    height = None
    if recipe["height_target_m"]:
        height = solve_height(obj, recipe["macro"], recipe["height_target_m"])
    # los pies al suelo moviendo el objeto, sin tocar vértices
    obj.location.z -= float(body_shape(obj)[0][:, 2].min())
    body, data = describe(obj)
    data["height_solution"] = height
    obj["character_core"] = "body"
    rig = None
    if recipe["rig_profile"]:
        progress(0.55, "job.rigging", "Creando el esqueleto")
        rig = rigging.add_rig(obj, recipe["rig_profile"])
    if recipe["assets"]:
        progress(0.65, "job.fitting_clothes", "Ajustando ropa y accesorios")
    objects, data["assets"] = assets.attach_all(obj, rig, recipe["semantic"], recipe["assets"])
    return obj, rig, objects, body, data


def save_stage(stage, data):
    import bpy
    stage.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.file.pack_all()
    temporary = stage.with_suffix(".tmp.blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(temporary), compress=True, relative_remap=False, copy=True)
    os.replace(temporary, stage)
    meta = {"sha256": hashlib.sha256(stage.read_bytes()).hexdigest(), "assets": data["assets"],
            "height_solution": data["height_solution"]}
    stage.with_suffix(".json").write_text(json.dumps(meta, allow_nan=False), "utf-8")


def load_stage(stage, recipe):
    """Devuelve None si no hay copia válida; una copia dañada se ignora y se reconstruye."""
    import bpy
    try:
        meta = json.loads(stage.with_suffix(".json").read_text("utf-8"))
        if hashlib.sha256(stage.read_bytes()).hexdigest() != meta["sha256"]:
            return None
    except (OSError, ValueError, KeyError):
        return None
    progress(0.4, "job.reusing_geometry", "Reutilizando cuerpo y ropa")
    bpy.ops.wm.open_mainfile(filepath=str(stage), load_ui=False, use_scripts=False)
    stage.touch()  # recién usado: el último en salir de la caché
    bodies = [o for o in bpy.data.objects if o.get("character_core") == "body"]
    rigs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    found = {o["character_core_instance"]: o for o in bpy.data.objects if o.get("character_core_instance")}
    wanted = [item["instance_id"] for item in recipe["assets"]]
    if len(bodies) != 1 or set(found) != set(wanted):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        enable_mpfb()
        return None
    solved = meta["height_solution"]
    if solved:
        recipe["macro"]["height"] = solved["control_value"]
    return (bodies[0], rigs[0] if rigs else None, {k: found[k] for k in wanted},
            {"assets": meta["assets"], "height_solution": solved})


def finish_scene(obj, objects, body, data, recipe, root, body_regions):
    """Acabado compartido con el worker interactivo; no escribe la revisión."""
    progress(0.72, "job.applying_materials", "Piezas y materiales")
    defaults = {"p-body": {"category": "skin", "base_color": skin_color(recipe["skin"]), "roughness": 0.6,
                           "metallic": 0.0, "alpha_mode": "OPAQUE", "uv_mode": "custom", "maps": {}}}
    for item in recipe["assets"]:
        if item["material_spec"]:
            for described in item["material_spec"]["maps"].values():
                described["path"] = str(Path(item["folder"]) / described["file"])
            defaults[f"p-{item['instance_id'][2:]}"] = item["material_spec"]
    everything = parts.native_parts(obj, objects, recipe["assets"], body_regions)
    top = float(body[:, 2].max())
    frame = {"source": "native", "project": lambda p: p[:, 2] / top, "side": lambda p: p[:, 0]}
    faces = dress(everything, defaults, recipe, frame, data)
    for instance, report in data["assets"].items():
        report["material"] = data["materials"].get(f"p-{instance[2:]}", {}).get("material_id", "original")
    if recipe["expression"]:
        load_targets(obj, root, recipe["expression"], prefix="expr_")
    return faces


def build(request):
    import bpy
    import numpy as np
    bpy.ops.wm.read_factory_settings(use_empty=True)
    progress(0.08, "job.loading_backend", "Cargando el motor humano")
    enable_mpfb()
    recipe, out = request["recipe"], Path(request["out_dir"])
    root = Path(service("services.locationservice", "LocationService").get_mpfb_data("targets")).resolve()
    profile, semantic = recipe["rig_profile"], recipe["semantic"]
    stage = Path(request["stage_cache"]) if request.get("stage_cache") else None
    reused = load_stage(stage, recipe) if stage else None
    if reused:
        obj, rig, objects, data = reused
        body, described = describe(obj)
        data = {**described, **data}
    else:
        obj, rig, objects, body, data = build_geometry(recipe, root)
        if stage:
            save_stage(stage, data)
    faces = finish_scene(obj, objects, body, data, recipe, root, request["body_regions"])
    if rig:
        data["rig"] = rigging.describe(rig, profile, semantic, obj, assets.visible_indices(obj))
    progress(0.8, "job.measuring", "Midiendo")
    arrays = {"body": body, "master": master_shape(obj)}
    with only_modifiers(obj, lambda m: m.type in ("MASK", "ARMATURE")):
        rest = {k: coordinates(o)[0] for k, o in objects.items()}
        if rig and recipe["pose"]:
            before = body_shape(obj)[0]
            rigging.apply_pose(rig, semantic, recipe["pose"])
            with only_modifiers(obj, lambda m: m.type == "ARMATURE" or m.name == "Hide helpers"):
                posed = coordinates(obj)[0]
            moved = np.linalg.norm(posed - before, axis=1)
            data["pose"] = {"moved_vertices": int((moved > 0.005).sum()), "max_displacement_m": float(moved.max())}
            arrays["posed_body"] = posed
            arrays.update({f"posed_{k}": coordinates(o)[0] for k, o in objects.items()})
    arrays.update({f"asset_{k}": v for k, v in rest.items()})
    save(out, arrays, faces, data)
    data["cache"] = {"geometry": "reused" if reused else "built"}
    return data


def save(out, arrays, faces, data):
    import bpy
    import numpy as np
    with open(out / "mesh.npz", "wb") as fh:
        np.savez_compressed(fh, **{k: v.astype(np.float32) for k, v in arrays.items()},
                            **{k: v.astype(np.int32) for k, v in faces.items()})
    progress(0.9, "job.saving", "Guardando")
    bpy.ops.file.pack_all()  # texturas dentro del .blend: la revisión es portable
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "character.blend"), compress=True, relative_remap=False)
    data["backend"] = {"blender": bpy.app.version_string}


def build_external(request):
    """Reimporta siempre el original intacto y aplica encima regiones y materiales."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    recipe, out, data = request["recipe"], Path(request["out_dir"]), {}
    progress(0.2, "job.importing_model", "Importando el personaje")
    meshes = external.load(request["source"], recipe["source"]["unit"], recipe["source"]["up"])
    rig, rig_report = external.describe_rig()
    points = external.all_points(meshes)
    frame, frame_report = external.body_frame(rig, points)
    data.update(external.summary(meshes, rig_report, frame_report, points))
    progress(0.5, "job.analyzing_parts", "Analizando piezas")
    everything = external.split(meshes)
    faces = dress(everything, {}, recipe, frame, data)
    for item in data["part_evidence"]:
        item["evidence"]["whole_model"] = len(meshes) == 1 and item["kind"] == "object"
    save(out, {f"object_{o['character_core_object']}": coordinates(o)[0] for o in meshes}, faces, data)
    return data


def inspect(request):
    """Reabre una instantánea propia (hash ya verificado) y vuelve a medirla."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    enable_mpfb()
    bpy.ops.wm.open_mainfile(filepath=request["blend"], load_ui=False, use_scripts=False)
    missing = [i.name for i in bpy.data.images if i.source == "FILE" and not i.packed_file]
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    assigned = parts.face_counts(meshes)
    if request["kind"] == "external":
        rig, rig_report = external.describe_rig()
        points = external.all_points(meshes)
        data = external.summary(meshes, rig_report, external.body_frame(rig, points)[1], points)
        return {**data, "bones": rig_report["bones"], "instances": {}, "missing_images": missing, "materials": assigned}
    found = [o for o in bpy.data.objects if o.get("character_core") == "body"]
    if len(found) != 1:
        raise Failure("PROJECT_CORRUPT", "La instantánea no contiene el cuerpo")
    body = found[0]
    for key in body.data.shape_keys.key_blocks:
        if key.name.startswith("expr_"):
            key.value = 0.0
    rigs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    data = describe(body)[1]
    data["bones"] = len(rigs[0].data.bones) if rigs else 0
    data["instances"] = {o["character_core_instance"]: len(o.data.vertices)
                         for o in bpy.data.objects if o.get("character_core_instance")}
    data["missing_images"], data["materials"] = missing, assigned
    return data


def preview(request):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.open_mainfile(filepath=request["blend"], load_ui=False, use_scripts=False)
    progress(0.4, "job.building_preview", "Preparando la vista previa")
    objects = previews.bake_scene(request["max_texture"])
    if request["glb"]:
        previews.export(objects, request["glb"])
    if request["image"]:
        progress(0.7, "job.rendering", "Dibujando la imagen")
        previews.render(objects, request["image"], request["view"], *request["size"])
    return {"triangles": sum(len(p.vertices) - 2 for o in objects for p in o.data.polygons),
            "nodes": {o.name: o["parts"].split(",") for o in objects}}


def optimize(request):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if request["expressions"]:
        enable_mpfb()
    bpy.ops.wm.open_mainfile(filepath=request["blend"], load_ui=False, use_scripts=False)
    progress(0.1, "job.auditing", "Midiendo el original")

    def load(body, items):
        root = Path(service("services.locationservice", "LocationService").get_mpfb_data("targets")).resolve()
        load_targets(body, root, items, prefix="ccx_")
    return optimizer.run(request, load)


def inspect_mesh(request):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = assets.import_mesh(request["path"], request["unit"], request["up"])
    co = coordinates(obj)[0]
    return {"vertices": len(obj.data.vertices), "polygons": len(obj.data.polygons),
            "min": co.min(axis=0).tolist(), "max": co.max(axis=0).tolist()}


def probe(request):
    import bpy
    enable_mpfb()
    obj = service("services.humanservice", "HumanService").create_human()
    return {"blender": bpy.app.version_string, "vertices": len(obj.data.vertices)}


def main():
    request = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text("utf-8"))
    operations = {"build": build, "build_external": build_external, "preview": preview, "optimize": optimize,
                  "export": exporting.run, "roundtrip": exporting.roundtrip, "inspect": inspect,
                  "inspect_mesh": inspect_mesh, "probe": probe}
    if request.get("threads"):  # con el módulo bpy limita el render; con el ejecutable ya va --threads
        os.environ["OMP_NUM_THREADS"] = str(request["threads"])
    try:
        result = {"ok": True, "data": operations[request["op"]](request)}
    except Failure as exc:
        result = {"ok": False, "error": {"code": exc.code, "message": str(exc), "detail": traceback.format_exc()}}
    except Exception as exc:  # límite del proceso: siempre hay resultado estructurado
        result = {"ok": False, "error": {"code": "GENERATION_FAILED", "message": f"{type(exc).__name__}: {exc}",
                                         "detail": traceback.format_exc()}}
    temporary = request["result"] + ".tmp"
    Path(temporary).write_text(json.dumps(result, allow_nan=False), "utf-8")
    os.replace(temporary, request["result"])
    sys.stdout.flush()
    sys.stderr.flush()
    # Con MPFB activo, el cierre normal del módulo `bpy` se queda colgado (observado en 4.5.18).
    os._exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
