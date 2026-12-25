# SPDX-License-Identifier: GPL-3.0-or-later
"""Exportación con los exportadores de Blender y comprobación reimportando cada archivo en una escena limpia."""
import re
from pathlib import Path

import bpy
import numpy as np

import audit
import external
import optimize
import parts
import rigging
import shading
from common import Failure, progress


def open_copy(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    parts._SHAPES.clear()


def clean_properties(info):
    """Deja solo los datos útiles para quien reciba el archivo; nada del motor ni rutas."""
    for block in (*bpy.data.objects, *bpy.data.meshes, *bpy.data.materials, *bpy.data.armatures, *bpy.data.scenes):
        keep = {}
        if isinstance(block, bpy.types.Object) and block.type == "MESH":
            keep = {"part_id": block["cc_part"], "role": block["cc_role"], "lod": block["cc_level"]}
        elif isinstance(block, bpy.types.Material):
            keep = {"parts": block.get("cc_parts", block.get("character_core_part", block.name))}
        elif isinstance(block, bpy.types.Scene):
            keep = info
        for key in list(block.keys()):
            del block[key]
        for key, value in keep.items():
            block[key] = value
    for registered in [n for n in dir(bpy.types.Object) if n.startswith("MPFB")]:
        for obj in bpy.data.objects:
            obj.property_unset(registered)


def pose_clips(rig, semantic, poses):
    """Un clip corto por pose: reposo en el fotograma 1 y pose en el 25."""
    bpy.context.scene.render.fps = 24
    names = []
    rig.animation_data_create()
    for name, pose in poses.items():
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        rig.animation_data.action = action
        optimize_rest(rig)
        for bone in rig.pose.bones:
            bone.rotation_mode = "QUATERNION"
            bone.keyframe_insert("rotation_quaternion", frame=1)
        rigging.apply_pose(rig, semantic, pose)
        bpy.context.view_layer.update()
        for bone in rig.pose.bones:
            bone.keyframe_insert("rotation_quaternion", frame=25)
        track = rig.animation_data.nla_tracks.new()
        track.name = name
        track.strips.new(name, 1, action)
        track.mute = True
        names.append(name)
    rig.animation_data.action = None
    optimize_rest(rig)
    return names


def optimize_rest(rig):
    from mathutils import Matrix
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()


def simple_materials(objects, folder):
    """FBX y OBJ solo entienden un Principled con imágenes directas: el resto se hornea o se deja como mapa aparte."""
    folder.mkdir(parents=True, exist_ok=True)
    mapping, report = {}, []
    for material in optimize.used_materials(objects):
        try:
            spec = shading.spec_from(material)
        except Failure as exc:
            report.append({"material": material.name, "maps": {}, "lost": [str(exc)]})
            continue
        new = bpy.data.materials.new(material.name + "_simple")
        new.use_nodes = True
        tree = new.node_tree
        shader = shading.principled(new)
        name, files, lost = optimize.safe_name(material.name), {}, []

        def node_for(image, kind, color_space):
            packed = image.packed_file
            suffix = ".jpg" if packed and packed.data[:2] == b"\xff\xd8" else ".png"
            path = folder / f"{name}_{kind}{suffix}"
            if packed:
                path.write_bytes(packed.data)
                loaded = bpy.data.images.load(str(path), check_existing=True)
            else:
                loaded, path = optimize.write_image(shading.pixels(image), path)
            loaded.colorspace_settings.name = color_space
            files[kind] = path.name
            node = tree.nodes.new("ShaderNodeTexImage")
            node.image = loaded
            return node
        maps = spec["maps"]
        if "base_color" in maps:
            image, factor = maps["base_color"]["image"], spec.get("base_color_factor", [1, 1, 1])
            if max(abs(f - 1) for f in factor) > 1e-3:
                data = shading.pixels(image).copy()
                data[..., :3] = shading.to_srgb(shading.to_linear(data[..., :3]) * np.array(factor))
                image = shading.new_image(f"{name}_tinted", data, "sRGB")
                lost.append("el tinte quedó horneado en la textura de color")
            node = node_for(image, "color", "sRGB")
            tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
            if spec["alpha_mode"] != "OPAQUE":
                tree.links.new(node.outputs["Alpha"], shader.inputs["Alpha"])
        else:
            shader.inputs["Base Color"].default_value = (*spec["base_color"], 1)
        if "normal" in maps:
            node = tree.nodes.new("ShaderNodeNormalMap")
            node.inputs["Strength"].default_value = spec.get("normal_factor", 1.0)
            tree.links.new(node_for(maps["normal"]["image"], "normal", "Non-Color").outputs["Color"], node.inputs["Color"])
            tree.links.new(node.outputs["Normal"], shader.inputs["Normal"])
        for kind in ("roughness", "metallic"):
            value = spec[kind]
            if kind in maps:
                value = float(shading.pixels(maps[kind]["image"])[..., maps[kind]["channel"]].mean())
            shader.inputs[kind.capitalize()].default_value = value
        if data_map := maps.get("roughness") or maps.get("metallic") or maps.get("ao"):
            node = node_for(data_map["image"], "orm", "Non-Color")
            tree.nodes.remove(node)
            lost.append("rugosidad y metal van como valor medio; el mapa ORM (R oclusión, G rugosidad, B metal) se entrega aparte")
        for key in material.keys():
            new[key] = material[key]
        mapping[material] = new
        report.append({"material": material.name, "maps": files, "lost": lost})
    optimize.replace_materials(objects, mapping)
    for old, new in mapping.items():
        name = old.name
        bpy.data.materials.remove(old)
        new.name = name
    return report


def select(objects, rig):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in [*objects, *([rig] if rig else [])]:
        obj.hide_set(False)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = rig or objects[0]


def write_glb(path, objects, rig, options, separate=False):
    select(objects, rig)
    limit = options["max_influences"]
    many = max([audit.audit(objects)["skin"]["max_influences"], 1])
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLTF_SEPARATE" if separate else "GLB", use_selection=True,
        export_texture_dir="textures" if separate else "", export_yup=True, export_apply=False, export_extras=True,
        export_skins=True, export_def_bones=False, export_rest_position_armature=True, export_morph=True,
        export_morph_normal=True, export_influence_nb=max(4, limit or many), export_animations=bool(options["clips"]),
        **({"export_animation_mode": "NLA_TRACKS"} if options["clips"] else {}), export_image_format="AUTO",
        export_copyright=options["copyright"])


def write_fbx(path, objects, rig, options):
    select(objects, rig)
    for track in rig.animation_data.nla_tracks if options["clips"] else []:
        track.mute = False  # el exportador FBX omite las pistas silenciadas
    bpy.ops.export_scene.fbx(
        filepath=str(path), use_selection=True, object_types={"ARMATURE", "MESH"}, axis_forward="-Z", axis_up="Y",
        apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS", use_mesh_modifiers=False, mesh_smooth_type="FACE",
        add_leaf_bones=False, use_armature_deform_only=False, bake_anim=bool(options["clips"]),
        bake_anim_use_all_actions=False, bake_anim_use_nla_strips=bool(options["clips"]), path_mode="COPY",
        embed_textures=True, use_custom_props=True)
    hide_paths(path, [Path(bpy.data.filepath).parent, path.parent])


def hide_paths(path, folders):
    """El exportador FBX anota rutas absolutas del equipo. Se cambian por "./" repetido, de igual longitud, para no
    alterar la estructura del archivo; la reimportación posterior lo comprueba."""
    data = path.read_bytes()
    for folder in folders:
        for text in {str(folder), folder.as_posix(), str(folder).replace("/", "\\")}:
            for separator in ("/", "\\"):
                old = (text + separator).encode("utf-8")
                data = data.replace(old, (b"./" * len(old))[:len(old) - 1] + b"/" if len(old) % 2 else b"./" * (len(old) // 2))
    path.write_bytes(data)


def write_obj(path, objects):
    select(objects, None)
    for obj in objects:
        for modifier in list(obj.modifiers):
            obj.modifiers.remove(modifier)
    bpy.ops.wm.obj_export(filepath=str(path), export_selected_objects=True, export_materials=True, path_mode="RELATIVE",
                          up_axis="Y", forward_axis="NEGATIVE_Z", export_triangulated_mesh=True, apply_modifiers=True)


def run(request):
    out, formats, results = Path(request["out_dir"]), request["formats"], []
    options = dict(request["options"])
    for step, kind in enumerate(formats):
        progress(0.1 + 0.8 * step / len(formats), "job.exporting", f"Exportando {kind.upper()}")
        try:
            if kind == "blend":
                results.append(editable(request["blend"], out / "character_editable.blend"))
                continue
            open_copy(request["optimized"])
            meshes = [o for o in bpy.data.objects if o.type == "MESH"]
            rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
            if rig:
                rig.name = rig.data.name = "Armature"
            options["clips"] = pose_clips(rig, request["semantic"], request["poses"]) \
                if options["pose_clips"] and rig and kind != "obj" else []
            clean_properties(request["info"])
            folder = {"glb": out, "gltf": out / "gltf", "fbx": out / "fbx", "obj": out / "obj"}[kind]
            folder.mkdir(exist_ok=True)
            materials = None
            if kind in ("fbx", "obj"):
                materials = simple_materials(meshes, folder / "textures")
            levels = sorted({o["lod"] for o in meshes})
            if kind == "obj":
                levels = [0]
            groups = [(None, meshes)] if options["lod_layout"] == "nodes" and kind != "obj" else \
                [(n, [o for o in meshes if o["lod"] == n]) for n in levels]
            for level, objects in groups:
                changed = {}
                if level:  # en archivos separados cada malla conserva su nombre de siempre
                    for obj in objects:
                        changed[obj] = obj.name
                        base = obj.name.rsplit("_LOD", 1)[0]
                        if other := bpy.data.objects.get(base):
                            changed[other], other.name = other.name, base + "__other"
                        obj.name = base
                path = folder / f"character{f'_LOD{level}' if level else ''}.{kind}"
                if kind in ("glb", "gltf"):
                    write_glb(path, objects, rig, options, kind == "gltf")
                elif kind == "fbx":
                    write_fbx(path, objects, rig, options)
                else:
                    write_obj(path, objects)
                if not path.is_file():
                    raise Failure("EXPORT_INVALID", f"Blender no escribió {path.name}")
                results.append({"format": kind, "level": level, "path": path.relative_to(out).as_posix(),
                                "status": "written", "clips": options["clips"], "objects": [o.name for o in objects],
                                "materials": materials})
                for obj, name in reversed(list(changed.items())):
                    obj.name = "cc_tmp"
                    obj.name = name
        except (Failure, RuntimeError, OSError) as exc:
            results.append({"format": kind, "level": None, "path": None, "status": "failed",
                            "error": f"{type(exc).__name__}: {exc}"})
    return {"files": results, "exporter": f"Blender {bpy.app.version_string}"}


def editable(source, target):
    """La revisión tal cual, con las texturas dentro y sin rutas del equipo donde se creó."""
    open_copy(source)
    bpy.ops.file.pack_all()
    for image in bpy.data.images:
        if image.source == "FILE":
            name = Path(image.filepath.replace("\\", "/")).name or image.name
            image.filepath = image.filepath_raw = "//" + name
            for packed in image.packed_files:
                packed.filepath = "//" + name
    bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True, relative_remap=False)
    return {"format": "blend", "level": None, "path": target.name, "status": "written", "clips": [], "objects": [],
            "materials": None}


# --- roundtrip ------------------------------------------------------------------
def bone_map(rig):
    matrix = np.array(rig.matrix_world)
    return {b.name: (b.parent.name if b.parent else None, matrix[:3, :3] @ np.array(b.head_local) + matrix[:3, 3])
            for b in rig.data.bones}


def compare(points, box, objects):
    surfaces = [optimize.world_surface(o) for o in objects]
    offset, co, tris = 0, [], []
    for a, b in surfaces:
        co.append(a)
        tris.append(b + offset)
        offset += len(a)
    whole = (np.concatenate(co), np.concatenate(tris))
    away = optimize.distances(points, optimize.tree_of(whole))
    size, wanted = np.ptp(whole[0], axis=0), box[1] - box[0]
    tolerance = np.maximum(0.001, 0.001 * wanted)
    return {"dimensions_m": [round(float(v), 5) for v in size],
            "dimension_error_m": round(float(np.abs(size - wanted).max()), 6),
            "position_error_m": round(float(np.abs(whole[0].min(axis=0) - box[0]).max()), 6),
            "within_tolerance": bool((np.abs(size - wanted) <= tolerance).all()
                                     and (np.abs(whole[0].min(axis=0) - box[0]) <= tolerance).all()),
            "surface_p95_m": round(float(np.percentile(away, 95)), 6), "surface_max_m": round(float(away.max()), 6)}


def roundtrip(request):
    """Reimporta cada archivo una vez y lo compara con la copia optimizada."""
    base, results = Path(request["folder"]), {}
    open_copy(request["optimized"])
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    bones = bone_map(rig) if rig else {}
    with np.load(request["expected"]) as data:
        expected = {k: data[k].astype(np.float64) for k in data.files}
    originals = {}
    for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
        _, deltas = optimize.read_keys(obj)
        originals[obj.name] = {"triangles": audit.triangles_of(obj.data), "level": obj["cc_level"], "morphs": {
            k: float(np.linalg.norm(d, axis=1).max()) for k, d in deltas.items()}}
    for step, item in enumerate(request["files"]):
        progress(0.1 + 0.8 * step / len(request["files"]), "job.validating", f"Comprobando {item['path']}")
        problems, report = [], {}
        try:
            bpy.ops.wm.read_factory_settings(use_empty=True)
            path = base / item["path"]
            if path.suffix == ".blend":
                bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
                missing = [i.name for i in bpy.data.images if i.source == "FILE" and not i.packed_file]
                results[item["path"]] = {"valid": not missing, "problems": [f"sin empaquetar: {m}" for m in missing],
                                         "objects": len(bpy.data.objects)}
                continue
            meshes = external.load(path, "m", "Y")
            found = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
            level = item["level"] or 0
            wanted = {k: v for k, v in originals.items() if item["level"] is None or v["level"] == level}
            triangles = sum(audit.triangles_of(o.data) for o in meshes)
            report = {"triangles": triangles, "objects": sorted(o.name for o in meshes),
                      "materials": len({m.name for o in meshes for m in o.data.materials if m}),
                      "images": len([i for i in bpy.data.images if i.size[0] and i.source in ("FILE", "GENERATED")]),
                      "bones": len(found.data.bones) if found else 0, "actions": sorted(a.name for a in bpy.data.actions)}
            if triangles != sum(v["triangles"] for v in wanted.values()):
                problems.append(f"triángulos: {triangles}, se esperaban {sum(v['triangles'] for v in wanted.values())}")
            if len(meshes) != len(wanted):
                problems.append(f"mallas: {len(meshes)}, se esperaban {len(wanted)}")
            empty = [i.name for i in bpy.data.images if i.source == "FILE" and not i.size[0]]
            if empty:
                problems.append(f"texturas ilegibles: {empty}")
            shown = [o for o in meshes if item["level"] is not None or not re.search(r"_LOD\d+$", o.name)]
            if len(report["actions"]) < len(item["clips"]):
                problems.append(f"clips: {len(report['actions'])}, se esperaban {len(item['clips'])}")
            if found and item["clips"] and item["format"] in ("glb", "gltf"):
                for track in found.animation_data.nla_tracks if found.animation_data else []:
                    if track.name in request["poses"] and f"{level}_{track.name}" in expected:
                        found.animation_data.action = None
                        track.is_solo = True
                        bpy.context.scene.frame_set(int(track.strips[0].frame_end))
                        played = compare(expected[f"{level}_{track.name}"], expected[f"{level}_{track.name}_box"], shown)
                        report[f"clip_{track.name}"] = played
                        track.is_solo = False
                        if played["surface_max_m"] > 0.003:
                            problems.append(f"el clip {track.name} no llega a su pose")
                bpy.context.scene.frame_set(1)
            if found:
                found.animation_data_clear()
                optimize_rest(found)
            for obj in meshes:
                if obj.data.shape_keys:
                    obj.data.shape_keys.animation_data_clear()
                    for key in obj.data.shape_keys.key_blocks:
                        key.value = 0
            report["rest"] = compare(expected[f"{level}_rest"], expected[f"{level}_rest_box"], shown)
            if not report["rest"]["within_tolerance"]:
                problems.append("las dimensiones o la posición cambian más de lo tolerado")
            if item["format"] != "obj":
                if bones:
                    now = bone_map(found) if found else {}
                    report["bone_error_m"] = round(max([float(np.abs(now[n][1] - bones[n][1]).max())
                                                       for n in bones if n in now], default=0.0), 6)
                    if absent := sorted(set(bones) - set(now)):
                        problems.append(f"huesos perdidos: {absent[:5]}")
                    if any(now[n][0] != bones[n][0] for n in bones if n in now):
                        problems.append("la jerarquía del esqueleto cambió")
                    if report["bone_error_m"] > 0.001:
                        problems.append("los huesos cambiaron de posición")
                    if any(not audit.armature_of(o) for o in shown if item["skinned"].get(o.name, False)):
                        problems.append("una malla perdió su esqueleto")
                    for pose, definition in request["poses"].items():
                        if f"{level}_{pose}" in expected and found:
                            optimize_rest(found)
                            rigging.apply_pose(found, request["semantic"], definition)
                            bpy.context.view_layer.update()
                            report[pose] = compare(expected[f"{level}_{pose}"], expected[f"{level}_{pose}_box"], shown)
                            if report[pose]["surface_max_m"] > 0.003:
                                problems.append(f"la pose {pose} deforma distinto")
                    if found:
                        optimize_rest(found)
                report["morphs"] = {}
                for obj in meshes:
                    _, deltas = optimize.read_keys(obj)
                    scale = max(obj.matrix_world.to_scale())
                    if deltas:
                        report["morphs"][obj.name] = {k: round(float(np.linalg.norm(d, axis=1).max()) * scale, 5)
                                                      for k, d in deltas.items()}
                for name, original in wanted.items():
                    key = name if item["level"] is None else name.rsplit("_LOD", 1)[0]
                    now = report["morphs"].get(key, {})
                    if set(now) != set(original["morphs"]) or any(
                            abs(now[k] - v) > max(1e-3, 0.05 * v) for k, v in original["morphs"].items() if k in now):
                        problems.append(f"los morphs de {key} no coinciden")
        except (Failure, RuntimeError, KeyError) as exc:
            problems.append(f"{type(exc).__name__}: {exc}")
        results[item["path"]] = {"valid": not problems, "problems": problems, **report}
    return results
