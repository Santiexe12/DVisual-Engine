"""Recorrido completo solo por la API pública, con tiempos y memoria medidos una vez.

Uso: python end_to_end.py SALIDA [--pack makehuman_system_assets.zip] [--external modelo.glb]
Sin --pack usa el catálogo ya instalado; sin ropa instalada, ese paso se anota como SKIPPED.
"""
import argparse
import json
import os
import platform
import threading
import time
from pathlib import Path

from character_core import __version__, API_VERSION
from character_core.api import CharacterCore
from character_core.errors import CoreError

parser = argparse.ArgumentParser()
parser.add_argument("output")
parser.add_argument("--pack")
parser.add_argument("--external")
parser.add_argument("--set", action="append", default=[], help="control=valor adicional; repetible")
parser.add_argument("--prefer", action="append", default=[], help="inicio del ID de la prenda preferida; repetible")
args = parser.parse_args()
out = Path(args.output).resolve()
out.mkdir(parents=True, exist_ok=True)
steps, peak = [], {"worker_mb": 0.0, "main_mb": 0.0}


def rss(pid):
    try:
        with open(f"/proc/{pid}/status") as fh:
            return next(int(line.split()[1]) / 1024 for line in fh if line.startswith("VmRSS"))
    except (OSError, StopIteration):
        return 0.0


def sample():  # solo Linux; en otros sistemas la memoria queda sin medir
    while Path("/proc").is_dir():
        for task in Path(f"/proc/{os.getpid()}/task").glob("*/children"):
            try:
                for child in task.read_text().split():
                    peak["worker_mb"] = max(peak["worker_mb"], rss(child))
            except OSError:
                pass
        peak["main_mb"] = max(peak["main_mb"], rss(os.getpid()))
        time.sleep(0.05)


threading.Thread(target=sample, daemon=True).start()
core = CharacterCore()


def step(name, action):
    peak["worker_mb"] = 0.0
    start = time.monotonic()
    value = action()
    if isinstance(value, str) and value.startswith("j-"):
        status = core.wait_job(value)
        if status["state"] != "succeeded":
            raise SystemExit(f"{name}: {json.dumps(status['error'], ensure_ascii=False)}")
        value = status["result"]
    steps.append({"step": name, "status": "PASS", "seconds": round(time.monotonic() - start, 2),
                  "worker_peak_mb": round(peak["worker_mb"]) or None})
    print(f"PASS {name} ({steps[-1]['seconds']} s)", flush=True)
    return value


doctor = step("doctor", core.doctor)
if not doctor["ready"]:
    raise SystemExit(json.dumps(doctor["suggestions"], ensure_ascii=False))
if args.pack:
    step("importar pack de recursos", lambda: core.import_asset_pack(args.pack))
project = out / "proyecto"
step("crear proyecto", lambda: core.create_project(project, preset="athletic"))
step("generar humano", lambda: core.create_human(project))
revision = lambda: core.open_project(project)["revision"]
step("cambiar cuerpo y rostro", lambda: core.set_controls(
    project, {"build": 0.6, "shoulder_width": 0.3, "nose_width": -0.4,
              **{k: float(v) for k, v in (item.split("=") for item in args.set)}}, revision()))
step("estatura 1.75 m", lambda: core.set_height(project, 1.75))
worn = []
for slot in ("eyes", "hair", "full_body", "footwear"):
    items = core.list_assets(filters={"slot": slot})["items"]
    if items:
        chosen = next((i for i in items if i["id"].startswith(tuple(args.prefer) or "?")), items[0])
        step(f"añadir {slot}", lambda: core.attach_asset(project, chosen["id"]))
        worn.append(slot)
    else:
        steps.append({"step": f"añadir {slot}", "status": "SKIPPED", "reason": "no hay recurso instalado"})
parts = step("identificar piezas", lambda: core.list_parts(project))["parts"]
target = next((p for p in parts if p["role"] == "footwear"), next(p for p in parts if p["role"] == "eyes"))
leather = core.list_materials(filters={"category": "leather", "installed": True})["items"]
material = leather[0]["id"] if target["role"] == "footwear" and leather else "original"
applied = step("aplicar material PBR", lambda: core.apply_material(project, target["part_id"], material))
assert applied["cache"]["geometry"] == "reused", "un cambio de material no debe reconstruir cuerpo ni ropa"
step("expresión", lambda: core.set_expression(project, "smile", 0.7))
step("pose", lambda: core.set_pose(project, "arm_flex"))
core = CharacterCore()  # reabrir como lo haría otra sesión
step("reabrir y verificar", lambda: core.verify_project(project))
step("analizar", lambda: core.analyze_character(project, "mobile_balanced"))
optimized = step("optimizar", lambda: core.optimize_character(project, "mobile_light"))
exported = step("exportar GLB y .blend con reimportación", lambda: core.export_character(
    project, ["glb", "blend"], out / "export_mobile_light", "mobile_light", {"pose_clips": True}))
assert exported["status"] == "complete", exported
step("volver a reposo", lambda: core.set_pose(project, "rest"))
step("copia portable del proyecto", lambda: core.package_project(project, out / "proyecto_portable"))

external = None
if args.external:
    folder = out / "externo"
    created = core.import_character(args.external, folder, license_id="CC0-1.0", author="D'Visual (dato de prueba)")
    step("importar modelo externo", lambda: created["job_id"])
    listed = core.list_parts(folder)["parts"]
    doubtful = next(p for p in listed if p["requires_review"])
    before = {p["part_id"]: p["role"] for p in listed}
    step("corregir papel a mano", lambda: core.set_part_override(folder, doubtful["part_id"], "upper_clothes"))
    try:
        core.set_controls(folder, {"build": 0.5}, 1)
        raise SystemExit("un modelo externo no debe admitir controles paramétricos")
    except CoreError as error:
        external = {"parts_before": before, "corrected": doubtful["part_id"], "parametric_edit": error.code}
    core = CharacterCore()
    assert next(p for p in core.list_parts(folder)["parts"] if p["part_id"] == doubtful["part_id"])["role"] \
        == "upper_clothes", "la corrección debe sobrevivir a la reapertura"

report = {
    "versions": {"core": __version__, "api": API_VERSION, "blender": doctor["blender"]["version"]},
    "environment": {"os": platform.platform(), "python": platform.python_version(), "cpus": os.cpu_count(),
                    "cpu": next((line.split(":", 1)[1].strip() for line in open("/proc/cpuinfo")
                                 if line.startswith("model name")), None) if Path("/proc/cpuinfo").is_file() else None,
                    "ram_gb": round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30, 1)
                    if hasattr(os, "sysconf") else None, "gpu_used": False},
    "main_process_peak_mb": round(peak["main_mb"]) or None, "worn": worn, "steps": steps,
    "optimization": {k: optimized[k] for k in ("before", "after", "budget_met", "warnings")},
    "export": {"status": exported["status"], "validation": exported["validation"], "warnings": exported["warnings"],
               "files": {k: v["bytes"] for k, v in exported["files"].items()}},
    "external": external,
}
(out / "e2e_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
print("Informe:", out / "e2e_report.json")
