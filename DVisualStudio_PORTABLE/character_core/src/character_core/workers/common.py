# SPDX-License-Identifier: GPL-3.0-or-later
"""Utilidades compartidas dentro de Blender."""
import importlib
import json
from pathlib import Path

MODULE = "bl_ext.user_default.mpfb"
MARK = "@@CC@@ "


def progress(value, key, message):
    print(MARK + json.dumps({"progress": value, "message_key": key, "message": message}), flush=True)


class Failure(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def service(path, name):
    return getattr(importlib.import_module(f"{MODULE}.{path}"), name)


def enable_mpfb():
    import addon_utils
    import bpy
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    errors = []
    if not addon_utils.enable(MODULE, default_set=True, handle_error=errors.append):
        raise Failure("BACKEND_INCOMPATIBLE", f"Blender no pudo activar MPFB: {errors[-1] if errors else ''}")


def drop_outside_images(root):
    """Un modelo ajeno (p. ej. FBX) puede nombrar rutas absolutas del equipo: esas imágenes no se cargan."""
    import bpy
    root = Path(root).resolve()
    dropped = []
    for image in list(bpy.data.images):
        if image.source in ("FILE", "SEQUENCE", "MOVIE", "TILED") and not image.packed_file and image.filepath:
            target = Path(bpy.path.abspath(image.filepath)).resolve()
            if root not in target.parents:
                dropped.append(image.name)
                bpy.data.images.remove(image)
    return dropped


def coordinates(obj):
    """Vértices evaluados (metros, mundo), caras y triángulos con los modificadores visibles."""
    import bpy
    import numpy as np
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    co = np.empty(len(mesh.vertices) * 3, np.float64)
    mesh.vertices.foreach_get("co", co)
    matrix = np.array(evaluated.matrix_world)
    co = co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
    faces = [tuple(p.vertices) for p in mesh.polygons]
    triangles = sum(len(f) - 2 for f in faces)
    evaluated.to_mesh_clear()
    return co, faces, triangles


class only_modifiers:
    """Evalúa temporalmente con solo los modificadores que cumplan keep(modifier)."""

    def __init__(self, obj, keep):
        self.hidden = [m for m in obj.modifiers if m.show_viewport and not keep(m)]

    def __enter__(self):
        for modifier in self.hidden:
            modifier.show_viewport = False

    def __exit__(self, *exc):
        for modifier in self.hidden:
            modifier.show_viewport = True


def body_shape(obj):
    """Cuerpo visible sin prendas, pose ni subdivisión: solo se ocultan las mallas auxiliares."""
    with only_modifiers(obj, lambda m: m.type == "MASK" and m.name == "Hide helpers"):
        return coordinates(obj)


def master_shape(obj):
    with only_modifiers(obj, lambda m: False):
        return coordinates(obj)[0]
