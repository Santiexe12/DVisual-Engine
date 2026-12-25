# SPDX-License-Identifier: GPL-3.0-or-later
"""Vista previa: GLB ligero con la pose y los materiales asignados y, si se pide, una imagen."""
import math

from common import Failure


def bake_scene(limit):
    """Sustituye la escena por mallas evaluadas estáticas con texturas reducidas. Solo afecta a la copia abierta."""
    import bpy
    graph = bpy.context.evaluated_depsgraph_get()
    nodes = []
    for obj in [o for o in bpy.data.objects if o.type == "MESH" and not o.hide_render]:
        evaluated = obj.evaluated_get(graph)
        mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=graph)
        if not len(mesh.polygons):
            continue
        mesh.transform(obj.matrix_world)
        nodes.append((obj.get("character_core_instance") or obj.get("character_core_object") or
                      obj.get("character_core") or obj.name, mesh))
    if not nodes:
        raise Failure("NOTHING_GENERATED", "No hay geometría visible")
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    created = []
    for name, mesh in nodes:
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        obj["parts"] = ",".join(m.get("character_core_part", m.name) for m in mesh.materials if m)
        created.append(obj)
    for image in bpy.data.images:
        if image.source in ("FILE", "GENERATED") and image.size[0] and max(image.size) > limit:
            factor = limit / max(image.size)
            image.scale(max(1, int(image.size[0] * factor)), max(1, int(image.size[1] * factor)))
            image.update()
            image.pack()
    return created


def export(objects, path):
    import bpy
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_yup=True,
                              export_apply=False, export_extras=True, export_animations=False, export_skins=False,
                              export_morph=False, export_image_format="AUTO")


def _render_filepath(path, blender_version):
    """Escape literal braces for Blender 5+ render path templates only."""
    value = str(path)
    if tuple(blender_version) >= (5, 0, 0):
        value = value.replace("{", "{{").replace("}", "}}")
    return value


def render(objects, path, view, width, height):
    """Imagen con Cycles en CPU; orientativa, no el aspecto en otro motor."""
    import bpy
    from mathutils import Vector
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    # Algunas distribuciones Linux compilan Cycles sin OpenImageDenoise.
    # La vista de compatibilidad debe seguir funcionando sin ese componente.
    import _cycles
    scene.cycles.device, scene.cycles.samples = "CPU", 16
    scene.cycles.use_denoising = bool(getattr(_cycles, "with_openimagedenoise", True))
    scene.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("cc_world")
    scene.world, world.use_nodes = world, True
    background = world.node_tree.nodes["Background"]
    background.inputs[0].default_value, background.inputs[1].default_value = (0.8, 0.8, 0.82, 1), 0.6
    sun = bpy.data.objects.new("cc_sun", bpy.data.lights.new("cc_sun", "SUN"))
    sun.data.energy, sun.rotation_euler = 2.5, (math.radians(55), 0, math.radians(30))
    camera = bpy.data.objects.new("cc_camera", bpy.data.cameras.new("cc_camera"))
    for obj in (sun, camera):
        scene.collection.objects.link(obj)
    corners = [Vector(c) for o in objects for c in o.bound_box]
    low = Vector(min(c[i] for c in corners) for i in range(3))
    high = Vector(max(c[i] for c in corners) for i in range(3))
    size, center = high - low, (low + high) / 2
    span = max(size.z, size.x * height / width) * 1.08
    if view == "head":
        span = size.z * 0.2
        center = Vector((center.x, center.y, high.z - span * 0.48))
    camera.data.type, camera.data.ortho_scale = "ORTHO", span * max(1.0, width / height)
    camera.location = center + Vector((0.5, -1, 0.06)).normalized() * size.length * 2
    camera.data.clip_end = size.length * 10
    camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = width, height, 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = _render_filepath(path, bpy.app.version)
    bpy.ops.render.render(write_still=True)
