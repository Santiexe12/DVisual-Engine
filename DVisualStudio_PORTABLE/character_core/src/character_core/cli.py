"""CLI character-core. stdout: un documento JSON, o JSONL con --events. Mensajes humanos por stderr."""
from __future__ import annotations

import argparse
import json
import signal
import sys

from .api import CharacterCore
from .backend.install import install
from .errors import EXIT_CANCELLED, EXIT_DEPENDENCY, EXIT_FAILED, EXIT_INPUT, EXIT_OK, CoreError


def parse_values(items: list[str]) -> dict:
    result = {}
    for item in items:
        key, sep, value = item.partition("=")
        try:
            result[key] = None if value == "default" else float(value)
        except ValueError:
            sep = ""
        if not sep:
            raise CoreError("INVALID_INPUT", f"Use control=número o control=default, no '{item}'")
    return result


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="TOML (ver configs/defaults.toml)")
    common.add_argument("--json", action="store_true", help="salida JSON (es la predeterminada)")
    parser = argparse.ArgumentParser(prog="character-core")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, help_text):
        return sub.add_parser(name, help=help_text, parents=[common])

    add("doctor", "diagnóstico").add_argument("--no-probe", action="store_true")
    p = add("setup", "instala MPFB2 fijado en el perfil aislado (descarga explícita)")
    p.add_argument("--from", dest="source", help="ZIP de la etiqueta o carpeta src/mpfb (sin red)")
    p.add_argument("--force", action="store_true")
    add("capabilities", "operaciones disponibles")
    add("presets", "lista presets")
    p = add("create", "crea un proyecto")
    p.add_argument("path", nargs="?")
    p.add_argument("--preset")
    p.add_argument("--seed", type=int)
    add("open", "muestra un proyecto").add_argument("project")
    add("controls", "lista controles").add_argument("project", nargs="?")
    for name, text in (("generate", "genera el humano"), ("set", "cambia controles")):
        p = add(name, text)
        p.add_argument("project")
        p.add_argument("values", nargs="*" if name == "generate" else "+", metavar="control=valor")
        p.add_argument("--events", action="store_true", help="progreso JSONL")
        if name == "generate":
            p.add_argument("--preset")
        else:
            p.add_argument("--expected-revision", type=int, required=True)
    add("measure", "mediciones").add_argument("project")
    add("options", "perfiles de rig, expresiones, poses, slots y grupos")
    add("get-rig", "esqueleto de la revisión actual (rig.json)").add_argument("project")

    def change(name, text):
        p = add(name, text)
        p.add_argument("project")
        p.add_argument("--events", action="store_true", help="progreso JSONL")
        p.add_argument("--expected-revision", type=int)
        return p

    change("height", "estatura en metros o 'default'").add_argument("meters")
    p = change("randomize", "variación reproducible")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--strength", type=float, default=0.6)
    p.add_argument("--group", action="append", dest="groups")
    change("reset", "restablece controles o grupos").add_argument("names", nargs="+")
    change("revert", "vuelve a la receta de otra revisión").add_argument("revision", type=int)
    change("rig", "game_engine, default o none").add_argument("profile")
    p = change("expression", "aplica una expresión")
    p.add_argument("expression")
    p.add_argument("--intensity", type=float, default=1.0)
    change("pose", "aplica una pose").add_argument("pose")
    p = change("attach", "viste un recurso del catálogo")
    p.add_argument("asset_id")
    p.add_argument("--slot")
    p.add_argument("--color")
    p.add_argument("--offset", type=float, nargs=3)
    p.add_argument("--rotation", type=float, nargs=3, dest="rotation_deg")
    p.add_argument("--scale", type=float)
    p.add_argument("--bind", help="static, weights o bone:<id semántico>")
    p.add_argument("--hide-body", action="store_true", help="consiente ocultar la piel cubierta")
    change("remove", "quita una instancia").add_argument("instance_id")
    change("preset-apply", "aplica un preset de archivo").add_argument("file")
    p = add("preset-save", "guarda la forma actual como preset portable")
    p.add_argument("project")
    p.add_argument("file")
    p.add_argument("--name", required=True)
    p = add("assets", "catálogo local")
    p.add_argument("--query", default="")
    p.add_argument("--slot")
    p.add_argument("--page", type=int, default=1)
    p = add("asset-import", "importa .mhclo, .obj, .glb o .fbx")
    p.add_argument("file")
    p.add_argument("--slot")
    p.add_argument("--private", action="store_true", help="uso propio; sin permiso de redistribución")
    p.add_argument("--unit", choices=["m", "dm", "cm", "mm"])
    p.add_argument("--up", choices=["Y", "Z"], default="Y")
    p.add_argument("--license", dest="license_id")
    p.add_argument("--author")
    p = add("asset-import-pack", "importa un paquete (ZIP o carpeta) con clothes/, hair/, eyes/")
    p.add_argument("path")
    p.add_argument("--private", action="store_true")
    p = add("import-character", "crea un proyecto desde GLB, glTF, FBX u OBJ")
    p.add_argument("file")
    p.add_argument("project", nargs="?", help="carpeta nueva")
    p.add_argument("--unit", choices=["m", "dm", "cm", "mm"], help="obligatoria en OBJ")
    p.add_argument("--up", choices=["Y", "Z"], default="Y", help="solo OBJ")
    p.add_argument("--license", dest="license_id")
    p.add_argument("--author")
    p.add_argument("--events", action="store_true", help="progreso JSONL")
    add("parts", "piezas, papeles, evidencia y controles de material").add_argument("project")
    add("roles", "papeles admitidos")
    p = add("part-role", "corrige el papel de una pieza ('default' quita la corrección)")
    p.add_argument("project")
    p.add_argument("part_id")
    p.add_argument("role")
    p.add_argument("--expected-revision", type=int)
    p = change("classify", "vuelve a analizar las piezas")
    for name in ("min-high-score", "min-high-margin", "min-medium-score"):
        p.add_argument(f"--{name}", type=float)
    p = change("region", "define una región manual sin cortar la malla")
    p.add_argument("part_id")
    p.add_argument("--role", required=True)
    p.add_argument("--label")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--faces", help="índices de cara: 0-99,120,300-310")
    group.add_argument("--box", type=float, nargs=6, metavar=("X0", "Y0", "Z0", "X1", "Y1", "Z1"), help="metros")
    change("region-remove", "quita una región").add_argument("part_id")
    p = change("material", "aplica un material a una pieza")
    p.add_argument("part_id")
    p.add_argument("material_id", help="ID del catálogo u 'original'")
    p.add_argument("controls", nargs="*", metavar="control=valor", help="p. ej. color=#803020 gloss=40 relief=120")
    p.add_argument("--generate-uv", action="store_true", help="despliega UV automáticas si la pieza no tiene")
    change("material-remove", "vuelve al material propio").add_argument("part_id")
    p = add("materials", "catálogo de materiales")
    p.add_argument("--query", default="")
    p.add_argument("--category")
    p.add_argument("--uv-mode")
    p.add_argument("--installed", action="store_true")
    p.add_argument("--page", type=int, default=1)
    p = add("material-import", "importa una carpeta o ZIP de mapas PBR")
    p.add_argument("path")
    p.add_argument("--name")
    p.add_argument("--category")
    p.add_argument("--uv-mode", default="tileable")
    p.add_argument("--tile-size-m", type=float)
    p.add_argument("--license", dest="license_id")
    p.add_argument("--author")
    p.add_argument("--source-url")
    p.add_argument("--private", action="store_true")
    p.add_argument("--normal-convention", choices=["opengl_plus_y", "directx_minus_y"])
    p.add_argument("--gloss-is-inverse-roughness", action="store_true")
    p = add("pack-install", "descarga y verifica un paquete del índice")
    p.add_argument("pack_id")
    p.add_argument("--from", dest="source", help="ZIP ya descargado")
    p = add("preview", "GLB ligero y, con --image, una imagen")
    p.add_argument("project")
    p.add_argument("--events", action="store_true", help="progreso JSONL")
    p.add_argument("--image", action="store_true")
    p.add_argument("--no-glb", action="store_true")
    p.add_argument("--view", choices=["body", "head"], default="body")
    p.add_argument("--max-texture", type=int, default=512)
    p.add_argument("--size", type=int, nargs=2, default=[480, 640], metavar=("ANCHO", "ALTO"))
    add("export-profiles", "perfiles, metas y formatos")
    p = add("analyze", "métricas de la revisión actual")
    p.add_argument("project")
    p.add_argument("--profile")
    p.add_argument("--events", action="store_true", help="progreso JSONL")
    for name, text in (("optimize", "prepara la copia optimizada y sus métricas"), ("export", "exporta y comprueba")):
        p = add(name, text)
        p.add_argument("project")
        if name == "export":
            p.add_argument("--format", action="append", dest="formats", help="glb, gltf, fbx, obj o blend; repetible")
            p.add_argument("--out", help="carpeta nueva; por defecto, exports/ del proyecto")
        p.add_argument("--profile", default="mobile_balanced")
        p.add_argument("--option", action="append", default=[], metavar="CLAVE=JSON",
                       help="p. ej. max_texture=512, lods=[0.5], pose_clips=true, strict_budget=true")
        p.add_argument("--events", action="store_true", help="progreso JSONL")
    p = add("cache-clean", "borra caché regenerable del proyecto")
    p.add_argument("project")
    p.add_argument("--max-mb", type=float, default=0)
    p = add("package", "copia portable del proyecto con la revisión actual")
    p.add_argument("project")
    p.add_argument("destination")
    p = add("diagnostics", "ZIP local con entorno y registros sin rutas privadas")
    p.add_argument("destination")
    p.add_argument("project", nargs="?")
    add("translations", "claves de traducción").add_argument("--locale", default="es", choices=["es", "en"])
    add("verify", "reabre la instantánea en Blender y compara").add_argument("project")
    for name in ("job-status", "job-cancel"):
        p = add(name, "estado o cancelación de un trabajo")
        p.add_argument("project")
        p.add_argument("job_id")
    return parser


def emit(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), flush=True)


CHANGES = ("height", "randomize", "reset", "revert", "rig", "expression", "pose", "attach", "remove", "preset-apply",
           "classify", "region", "region-remove", "material", "material-remove", "preview", "import-character",
           "analyze", "optimize", "export")


def parse_controls(items: list[str]) -> dict:
    result = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not value:
            raise CoreError("INVALID_INPUT", f"Use control=valor, no '{item}'")
        try:
            result[key] = float(value)
        except ValueError:
            result[key] = value
    return result


def parse_options(items: list[str]) -> dict:
    result = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep:
            raise CoreError("INVALID_INPUT", f"Use clave=valor, no '{item}'")
        try:
            result[key] = json.loads(value)
        except ValueError:
            result[key] = value
    return result


def parse_faces(text: str) -> list[list[int]]:
    try:
        spans = [tuple(int(v) for v in part.split("-")) for part in text.split(",")]
        return [[s[0], s[-1] - s[0] + 1] for s in spans]
    except ValueError as exc:
        raise CoreError("INVALID_INPUT", "Caras: 0-99,120,300-310") from exc


def submit(core: CharacterCore, args) -> str:
    revision = getattr(args, "expected_revision", None)
    if args.command == "generate":
        return core.create_human(args.project, args.preset, parse_values(args.values))
    if args.command == "set":
        return core.set_controls(args.project, parse_values(args.values), revision)
    if args.command == "classify":
        options = {k: getattr(args, k) for k in ("min_high_score", "min_high_margin", "min_medium_score")
                   if getattr(args, k) is not None}
        return core.classify_parts(args.project, options, revision)
    if args.command == "region":
        return core.define_region(args.project, args.part_id, args.role, label=args.label, box=args.box,
                                  faces=parse_faces(args.faces) if args.faces else None, expected_revision=revision)
    if args.command == "region-remove":
        return core.remove_region(args.project, args.part_id, revision)
    if args.command == "material":
        return core.apply_material(args.project, args.part_id, args.material_id, parse_controls(args.controls),
                                   args.generate_uv, revision)
    if args.command == "material-remove":
        return core.remove_material(args.project, args.part_id, revision)
    if args.command == "preview":
        return core.get_preview(args.project, {
            "glb": not args.no_glb, "image": args.image, "view": args.view, "max_texture": args.max_texture,
            "width": args.size[0], "height": args.size[1]})
    if args.command == "analyze":
        return core.analyze_character(args.project, args.profile)
    if args.command == "optimize":
        return core.optimize_character(args.project, args.profile, parse_options(args.option))
    if args.command == "export":
        return core.export_character(args.project, args.formats or ["glb"], args.out, args.profile,
                                     parse_options(args.option))
    if args.command == "import-character":
        created = core.import_character(args.file, args.project, unit=args.unit, up=args.up,
                                        license_id=args.license_id, author=args.author)
        print(json.dumps({k: created[k] for k in ("path", "missing_files")}, ensure_ascii=False), file=sys.stderr)
        return created["job_id"]
    if args.command == "height":
        try:
            meters = None if args.meters == "default" else float(args.meters)
        except ValueError as exc:
            raise CoreError("INVALID_INPUT", "Indique metros (p. ej. 1.75) o default") from exc
        return core.set_height(args.project, meters, revision)
    if args.command == "randomize":
        return core.randomize(args.project, args.seed, args.strength, args.groups, revision)
    if args.command == "reset":
        return core.reset(args.project, args.names, revision)
    if args.command == "revert":
        return core.revert(args.project, args.revision, revision)
    if args.command == "rig":
        return core.set_rig(args.project, None if args.profile == "none" else args.profile, revision)
    if args.command == "expression":
        return core.set_expression(args.project, args.expression, args.intensity, revision)
    if args.command == "pose":
        return core.set_pose(args.project, args.pose, revision)
    if args.command == "attach":
        options = {k: getattr(args, k) for k in ("color", "offset", "rotation_deg", "scale", "bind")
                   if getattr(args, k) is not None}
        if args.hide_body:
            options["hide_body"] = True
        return core.attach_asset(args.project, args.asset_id, args.slot, options, revision)
    if args.command == "remove":
        return core.remove_asset(args.project, args.instance_id, revision)
    return core.apply_preset(args.project, args.file, revision)


def run_job(core: CharacterCore, args) -> int:
    if args.events:
        core.subscribe(lambda e: print(json.dumps(e, ensure_ascii=False), flush=True))
    job_id = submit(core, args)
    job = core.queue.jobs[job_id]
    previous = signal.signal(signal.SIGINT, lambda *_: job.cancel_event.set())
    try:
        status = core.wait_job(job_id)
    finally:
        signal.signal(signal.SIGINT, previous)
    if not args.events:
        emit(status)
    return EXIT_OK if status["state"] == "succeeded" else CoreError(status["error"]["code"], "").exit_code


def run(args) -> int:
    core = CharacterCore(args.config)
    if args.command == "doctor":
        report = core.doctor(not args.no_probe)
        emit(report)
        return EXIT_OK if report["ready"] else EXIT_DEPENDENCY
    if args.command == "setup":
        emit(install(args.source, args.force))
    elif args.command == "capabilities":
        emit(core.get_capabilities()["capabilities"])
    elif args.command == "presets":
        emit(core.list_presets(core.config["project"]["locale"]))
    elif args.command == "create":
        emit(core.create_project(args.path, args.preset, args.seed))
    elif args.command == "open":
        emit(core.open_project(args.project))
    elif args.command == "controls":
        emit(core.list_controls(args.project, core.config["project"]["locale"]))
    elif args.command in ("generate", "set", *CHANGES):
        return run_job(core, args)
    elif args.command == "parts":
        emit(core.list_parts(args.project, core.config["project"]["locale"]))
    elif args.command == "export-profiles":
        emit(core.list_export_profiles(core.config["project"]["locale"]))
    elif args.command == "roles":
        emit(core.list_roles(core.config["project"]["locale"]))
    elif args.command == "part-role":
        emit(core.set_part_override(args.project, args.part_id, None if args.role == "default" else args.role,
                                    args.expected_revision))
    elif args.command == "materials":
        filters = {k: v for k, v in (("category", args.category), ("uv_mode", args.uv_mode)) if v}
        emit(core.list_materials(args.query, {**filters, **({"installed": True} if args.installed else {})}, args.page,
                                 core.config["project"]["locale"]))
    elif args.command == "material-import":
        emit(core.import_material(args.path, **{k: getattr(args, k) for k in (
            "name", "category", "uv_mode", "tile_size_m", "license_id", "author", "source_url", "private",
            "normal_convention", "gloss_is_inverse_roughness")}))
    elif args.command == "pack-install":
        emit(core.install_pack(args.pack_id, args.source))
    elif args.command == "options":
        emit(core.get_options())
    elif args.command == "get-rig":
        emit(core.get_rig(args.project))
    elif args.command == "cache-clean":
        emit(core.clean_cache(args.project, args.max_mb))
    elif args.command == "package":
        emit(core.package_project(args.project, args.destination))
    elif args.command == "diagnostics":
        emit(core.export_diagnostics(args.destination, args.project))
    elif args.command == "translations":
        emit(core.translations(args.locale))
    elif args.command == "preset-save":
        emit(core.save_preset(args.project, args.file, args.name))
    elif args.command == "assets":
        emit(core.list_assets(args.query, {"slot": args.slot} if args.slot else None, args.page))
    elif args.command == "asset-import":
        emit(core.import_asset(args.file, args.slot, private=args.private, unit=args.unit, up=args.up,
                               license_id=args.license_id, author=args.author))
    elif args.command == "asset-import-pack":
        emit(core.import_asset_pack(args.path, args.private))
    elif args.command == "measure":
        emit(core.measure_character(args.project))
    elif args.command == "verify":
        report = core.verify_project(args.project)
        emit(report)
        return EXIT_OK if report["valid"] else EXIT_FAILED
    else:
        method = core.job_status if args.command == "job-status" else core.cancel_job
        emit(method(args.job_id, args.project))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return EXIT_INPUT if exc.code else EXIT_OK
    try:
        return run(args)
    except CoreError as exc:
        print(json.dumps({"error": exc.to_dict()}, ensure_ascii=False), flush=True)
        return exc.exit_code
    except KeyboardInterrupt:
        return EXIT_CANCELLED


if __name__ == "__main__":
    sys.exit(main())
