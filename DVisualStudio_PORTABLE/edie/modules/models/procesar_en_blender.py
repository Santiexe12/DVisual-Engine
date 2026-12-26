"""Procesa un grupo de modelos dentro de Blender y comunica el resultado al lanzador."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import sys
import traceback

import bpy

PREFIX = "ZOMBO_MODELOS "


def report(**data):
    print(PREFIX + json.dumps(data, ensure_ascii=True), flush=True)


def load_model(source):
    source_path = str(source)
    extension = source.suffix.lower()
    if extension == ".fbx":
        result = bpy.ops.import_scene.fbx(filepath=source_path)
    elif extension in {".glb", ".gltf"}:
        result = bpy.ops.import_scene.gltf(filepath=source_path)
    else:
        result = bpy.ops.wm.obj_import(filepath=source_path)
    if "FINISHED" not in result:
        raise ValueError("Blender no pudo importar el modelo.")


def triangle_count(mesh):
    return sum(max(0, len(face.vertices) - 2) for face in mesh.polygons)


def simplify(meshes, target):
    editable = []
    protected = 0
    for obj in meshes:
        # Las mallas con piel o deformaciones pueden depender de sus vértices originales.
        if obj.data.shape_keys or obj.find_armature() or obj.modifiers or obj.vertex_groups:
            protected += 1
            continue
        triangles = triangle_count(obj.data)
        if triangles >= 128:
            editable.append((obj, triangles))

    editable_count = sum(triangles for _, triangles in editable)
    total = sum(triangle_count(obj.data) for obj in meshes)
    if not editable_count or total <= target:
        return protected
    budget = max(0, target - (total - editable_count))
    for obj, triangles in editable:
        ratio = max(64, budget * triangles / editable_count) / triangles
        if ratio >= 1.0:
            continue
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        modifier = obj.modifiers.new("Reducción de triángulos", "DECIMATE")
        modifier.ratio = ratio
        with bpy.context.temp_override(active_object=obj, object=obj):
            bpy.ops.object.modifier_apply(modifier=modifier.name)
    return protected


def resize_images(max_side, folder):
    resized = 0
    warnings = []
    for index, image in enumerate(bpy.data.images):
        if image.source not in {"FILE", "GENERATED"}:
            continue
        width, height = image.size
        if not width or not height:
            if image.source == "FILE":
                warnings.append(f"Textura sin datos: {image.name}")
            continue
        if max(width, height) <= max_side:
            continue
        if image.is_float:
            warnings.append(f"Textura HDR conservada: {image.name}")
            continue
        scale = max_side / max(width, height)
        image.scale(max(1, round(width * scale)), max(1, round(height * scale)))
        image.file_format = "PNG"
        image.filepath_raw = str(folder / f"texture_{index:03d}.png")
        image.save()
        image.pack()
        resized += 1
    return resized, warnings


def export_model(destination):
    if destination.suffix == ".fbx":
        result = bpy.ops.export_scene.fbx(
            filepath=str(destination), check_existing=False, path_mode="COPY",
            embed_textures=True, use_mesh_modifiers=False, add_leaf_bones=False,
            object_types={"MESH", "EMPTY", "ARMATURE"}, bake_anim=True,
        )
    else:
        result = bpy.ops.export_scene.gltf(
            filepath=str(destination), export_format="GLB",
            export_animations=True, export_cameras=False, export_lights=False,
        )
    if "FINISHED" not in result or not destination.is_file() or not destination.stat().st_size:
        raise ValueError("Blender no pudo exportar el modelo.")


def process(source, destination, max_side, target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    load_model(source)
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise ValueError("El archivo no contiene mallas.")
    before = sum(triangle_count(obj.data) for obj in meshes)
    protected = simplify(meshes, target) if target else 0
    after = sum(triangle_count(obj.data) for obj in meshes)
    with TemporaryDirectory(prefix="zombodiac_modelo_") as scratch:
        folder = Path(scratch)
        resized, warnings = resize_images(max_side, folder)
        output = folder / destination.name
        export_model(output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with output.open("rb") as data:
            with destination.open("xb") as finished:
                try:
                    shutil.copyfileobj(data, finished)
                except OSError:
                    finished.close()
                    destination.unlink(missing_ok=True)
                    raise
    return dict(before_bytes=source.stat().st_size, after_bytes=destination.stat().st_size,
                before_triangles=before, after_triangles=after, textures=resized,
                protected=protected, warnings=warnings)


def main():
    arguments = sys.argv[sys.argv.index("--") + 1:]
    job = json.loads(Path(arguments[0]).read_text(encoding="utf-8"))
    for source_path, destination_path in job["files"]:
        source = Path(source_path)
        destination = Path(destination_path)
        if destination.exists():
            report(state="skipped", file=source.name, detail="La copia de salida ya existe.")
            continue
        try:
            result = process(source, destination, job["max_side"], job["triangles"])
            report(state="ok", file=source.name, output=str(destination), **result)
        except Exception as error:
            traceback.print_exc()
            report(state="error", file=source.name, detail=str(error))
    report(state="done")


if __name__ == "__main__":
    main()
