# SPDX-License-Identifier: GPL-3.0-or-later
"""Material PBR canónico: Principled BSDF con los nodos que el exportador glTF sabe trasladar."""
from pathlib import Path

from common import Failure

MAX_DERIVED = 2048


def load_image(path):
    import bpy
    if not Path(path).is_file():
        raise Failure("MATERIAL_MAP_MISSING", f"Falta la textura {Path(path).name}")
    image = bpy.data.images.load(str(path), check_existing=True)
    if not image.has_data and not image.pixels:
        raise Failure("ASSET_CORRUPT", f"Textura ilegible: {Path(path).name}")
    return image


def pixels(image, size=None):
    """RGBA float32 tal como está guardado (sin convertir el color)."""
    import numpy as np
    if size and tuple(image.size) != tuple(size):
        image = image.copy()
        image.scale(*size)
    width, height = image.size
    if not width or not height:
        raise Failure("ASSET_CORRUPT", f"Textura vacía: {image.name}")
    data = np.empty(width * height * 4, np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(height, width, 4)


def new_image(name, data, color_space):
    import bpy
    import numpy as np
    height, width = data.shape[:2]
    image = bpy.data.images.new(name, width, height, alpha=True)
    image.colorspace_settings.name = color_space
    image.alpha_mode = "CHANNEL_PACKED"
    image.pixels.foreach_set(np.clip(data, 0, 1).astype(np.float32).ravel())
    image.update()
    image.pack()
    return image


def working_size(images):
    width = max(i.size[0] for i in images)
    height = max(i.size[1] for i in images)
    factor = min(1.0, MAX_DERIVED / max(width, height))
    return max(1, int(width * factor)), max(1, int(height * factor))


def to_linear(values):
    import numpy as np
    return np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)


def to_srgb(values):
    import numpy as np
    return np.where(values <= 0.0031308, values * 12.92, 1.055 * np.maximum(values, 0) ** (1 / 2.4) - 0.055)


def gltf_output(tree):
    """Grupo que el exportador glTF de Blender reconoce para la oclusión ambiental."""
    import bpy
    name = "glTF Material Output"
    group = bpy.data.node_groups.get(name)
    if group is None:
        group = bpy.data.node_groups.new(name, "ShaderNodeTree")
        group.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
        group.nodes.new("NodeGroupInput")
    node = tree.nodes.new("ShaderNodeGroup")
    node.node_tree = group
    return node


def build(name, spec, wanted, repeat=1.0, uv_layer=None):
    """spec: maps {tipo: {image, channel?, invert?, convention?}} y valores base. Devuelve (material, informe)."""
    import bpy
    import numpy as np
    maps, notes = dict(spec["maps"]), []
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    mapping = None
    if maps:
        uv = tree.nodes.new("ShaderNodeUVMap")
        uv.uv_map = uv_layer or ""
        mapping = tree.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (repeat, repeat, 1.0)
        tree.links.new(uv.outputs[0], mapping.inputs["Vector"])

    def texture(image, color_space):
        if image.colorspace_settings.name != color_space:
            if image.packed_file is None or image.users > 0:
                image = image.copy()
            image.colorspace_settings.name = color_space
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        tree.links.new(mapping.outputs[0], node.inputs["Vector"])
        return node

    # --- color y alfa ---
    alpha_mode = wanted["alpha_mode"] or spec["alpha_mode"]
    opacity = wanted["opacity"]
    if opacity < 1:
        alpha_mode = "BLEND"
    base, factor = maps.get("base_color"), list(spec["base_color"])
    alpha_node = None
    if base:
        factor = list(spec.get("base_color_factor", (1.0, 1.0, 1.0)))
        image = base["image"]
        recolor = wanted["color"] is not None and wanted["color_mode"] == "recolor"
        if recolor or "opacity" in maps:
            size = working_size([image] + ([maps["opacity"]["image"]] if "opacity" in maps else []))
            data = pixels(image, size).copy()
            if recolor:
                light = to_linear(data[..., :3]) @ np.array([0.2126, 0.7152, 0.0722])
                mean = max(float(light.mean()), 1e-4)
                data[..., :3] = to_srgb(np.clip((light / mean)[..., None] * np.array(wanted["color"]), 0, 1))
                factor = [1.0, 1.0, 1.0]
                notes.append("color sustituido conservando la luminosidad relativa de la textura")
            if "opacity" in maps:
                data[..., 3] = pixels(maps["opacity"]["image"], size)[..., maps["opacity"].get("channel", 0)]
                notes.append("opacidad unida al canal alfa del color")
            image = new_image(f"{name}_color", data, "sRGB")
        if wanted["color"] is not None and not recolor:
            factor = [a * b for a, b in zip(factor, wanted["color"])]
        node = alpha_node = texture(image, "sRGB")
        mix = tree.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs[0].default_value = 1.0
        tree.links.new(node.outputs["Color"], mix.inputs[6])
        mix.inputs[7].default_value = (*factor, 1.0)
        tree.links.new(mix.outputs[2], shader.inputs["Base Color"])
    else:
        if wanted["color"] is not None:
            factor = list(wanted["color"])
        shader.inputs["Base Color"].default_value = (*factor, 1.0)
    if alpha_mode != "OPAQUE" and alpha_node is not None:
        source = alpha_node.outputs["Alpha"]
        if alpha_mode == "MASK":  # 1 - (alfa < 0.5): forma que el exportador traduce a alphaMode MASK
            less = tree.nodes.new("ShaderNodeMath")
            less.operation, less.inputs[1].default_value = "LESS_THAN", 0.5
            tree.links.new(source, less.inputs[0])
            invert = tree.nodes.new("ShaderNodeMath")
            invert.operation, invert.inputs[0].default_value = "SUBTRACT", 1.0
            tree.links.new(less.outputs[0], invert.inputs[1])
            source = invert.outputs[0]
        elif opacity < 1:
            scale = tree.nodes.new("ShaderNodeMath")
            scale.operation, scale.inputs[1].default_value = "MULTIPLY", opacity
            tree.links.new(source, scale.inputs[0])
            source = scale.outputs[0]
        tree.links.new(source, shader.inputs["Alpha"])
    elif opacity < 1:
        shader.inputs["Alpha"].default_value = opacity
    elif alpha_mode != "OPAQUE":
        alpha_mode = "OPAQUE"

    # --- rugosidad, metal y oclusión: una sola textura (R = oclusión, G = rugosidad, B = metal) ---
    rough_map, metal_map, ao_map = (maps.get(k) for k in ("roughness", "metallic", "ao"))
    roughness = spec["roughness"] if wanted["roughness_target"] is None else wanted["roughness_target"]
    metallic = spec["metallic"] if wanted["metallic"] is None else wanted["metallic"]
    if rough_map or metal_map or ao_map:
        images = [m["image"] for m in (rough_map, metal_map, ao_map) if m]
        size = working_size(images)
        data = np.ones((size[1], size[0], 4), np.float32)
        if ao_map:
            data[..., 0] = pixels(ao_map["image"], size)[..., ao_map.get("channel", 0)]
        if rough_map:
            values = pixels(rough_map["image"], size)[..., rough_map.get("channel", 0)]
            if rough_map.get("invert"):
                values = 1.0 - values
                notes.append("brillo convertido a rugosidad (1 - brillo), confirmado al importar")
            values = values * spec.get("roughness_factor", 1.0)
            if wanted["roughness_target"] is not None:
                values = np.clip(values + wanted["roughness_target"] - values.mean(), *wanted["roughness_range"])
                notes.append("rugosidad desplazada conservando su detalle")
            data[..., 1] = values
        else:
            data[..., 1] = roughness
        data[..., 2] = pixels(metal_map["image"], size)[..., metal_map.get("channel", 0)] \
            * spec.get("metallic_factor", 1.0) if metal_map else metallic
        roughness, metallic = float(data[..., 1].mean()), float(data[..., 2].mean())
        node = texture(new_image(f"{name}_orm", data, "Non-Color"), "Non-Color")
        split = tree.nodes.new("ShaderNodeSeparateColor")
        tree.links.new(node.outputs["Color"], split.inputs[0])
        tree.links.new(split.outputs[1], shader.inputs["Roughness"])
        tree.links.new(split.outputs[2], shader.inputs["Metallic"])
        if ao_map:
            tree.links.new(split.outputs[0], gltf_output(tree).inputs["Occlusion"])
            notes.append("la oclusión se guarda para glTF; el render de Blender no la usa")
    else:
        shader.inputs["Roughness"].default_value = roughness
        shader.inputs["Metallic"].default_value = metallic

    # --- normales ---
    strength = None
    if normal := maps.get("normal"):
        image = normal["image"]
        if normal.get("convention") == "directx_minus_y":
            data = pixels(image, working_size([image])).copy()
            data[..., 1] = 1.0 - data[..., 1]
            image = new_image(f"{name}_normal", data, "Non-Color")
            notes.append("canal Y de las normales invertido (DirectX a OpenGL)")
        strength = wanted["normal_strength"] * spec.get("normal_factor", 1.0)
        node = tree.nodes.new("ShaderNodeNormalMap")
        node.uv_map = uv_layer or ""
        node.inputs["Strength"].default_value = strength
        tree.links.new(texture(image, "Non-Color").outputs["Color"], node.inputs["Color"])
        tree.links.new(node.outputs["Normal"], shader.inputs["Normal"])
    material.diffuse_color = (*factor, 1.0)
    material.use_backface_culling = False
    if hasattr(material, "surface_render_method"):
        material.surface_render_method = "BLENDED" if alpha_mode == "BLEND" else "DITHERED"
    return material, {"alpha_mode": alpha_mode, "transforms": notes, "repeat": round(repeat, 4),
                      "dropped": spec.get("dropped", []), "maps": sorted(maps), "uv_layer": uv_layer, "roughness_mean": round(roughness, 4),
                      "metallic_mean": round(metallic, 4), "normal_strength": strength, **read(material)}


def _image_behind(socket):
    """Sigue los nodos sencillos hasta la imagen: (imagen, canal, factor) o None si el grafo no se reconoce."""
    if not socket.is_linked:
        return None
    link, factor, channel = socket.links[0], 1.0, 0
    for _ in range(8):
        node, output = link.from_node, link.from_socket
        if node.type == "TEX_IMAGE":
            return (node, 3 if output.name == "Alpha" else channel, factor) if node.image else None
        if node.type in ("SEPARATE_COLOR", "SEPRGB"):
            channel = list(node.outputs).index(output)
            following = node.inputs[0]
        elif node.type == "MIX" and node.data_type == "RGBA" and node.blend_type == "MULTIPLY":
            linked = [i for i in (node.inputs[6], node.inputs[7]) if i.is_linked]
            if len(linked) != 1:
                return None
            other = node.inputs[7] if linked[0] == node.inputs[6] else node.inputs[6]
            factor, following = list(other.default_value)[:3], linked[0]
        elif node.type == "MATH" and node.operation in ("MULTIPLY", "SUBTRACT", "LESS_THAN"):
            linked = [i for i in node.inputs[:2] if i.is_linked]
            if len(linked) != 1:
                return None
            if node.operation == "MULTIPLY":
                factor = (node.inputs[1] if linked[0] == node.inputs[0] else node.inputs[0]).default_value
            following = linked[0]
        elif node.type == "NORMAL_MAP":
            factor, following = node.inputs["Strength"].default_value, node.inputs["Color"]
        else:
            return None
        if not following.is_linked:
            return None
        link = following.links[0]
    return None


def principled(material):
    if not material or not material.use_nodes:
        return None
    return next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def read(material):
    """Valores efectivos leídos de los nodos, también al reabrir una instantánea."""
    shader = principled(material)
    if shader is None:
        return {"nodes": None}
    result = {}
    for key, name in (("base_color", "Base Color"), ("roughness", "Roughness"), ("metallic", "Metallic"),
                      ("normal", "Normal"), ("alpha", "Alpha")):
        socket = shader.inputs[name]
        found = _image_behind(socket)
        if found:
            node, channel, factor = found
            entry = {"color_space": node.image.colorspace_settings.name, "size": list(node.image.size),
                     "channel": channel, "factor": [round(f, 5) for f in factor] if isinstance(factor, list)
                     else round(factor, 5)}
            if node.inputs["Vector"].is_linked and node.inputs["Vector"].links[0].from_node.type == "MAPPING":
                entry["repeat"] = round(node.inputs["Vector"].links[0].from_node.inputs["Scale"].default_value[0], 4)
            result[key] = entry
        elif socket.is_linked:
            result[key] = {"unrecognized": True}
        elif key == "base_color":
            result[key] = {"value": [round(v, 5) for v in socket.default_value][:3]}
        elif key != "normal":
            result[key] = {"value": round(socket.default_value, 5)}
    return {"nodes": result}


def spec_from(material, category="other"):
    """Especificación canónica de un material importado. Falla si su grafo no se puede reproducir."""
    spec = {"category": category, "base_color": [0.8, 0.8, 0.8], "roughness": 0.8, "metallic": 0.0,
            "alpha_mode": "OPAQUE", "maps": {}, "uv_mode": "custom"}
    shader = principled(material)
    if shader is None:
        return spec
    lost = []
    for kind, name in (("base_color", "Base Color"), ("roughness", "Roughness"), ("metallic", "Metallic"),
                       ("normal", "Normal")):
        socket = shader.inputs[name]
        if found := _image_behind(socket):
            node, channel, factor = found
            spec["maps"][kind] = {"image": node.image, "channel": channel}
            spec[f"{kind}_factor"] = factor if isinstance(factor, (int, float)) == (kind != "base_color") \
                else [1.0, 1.0, 1.0] if kind == "base_color" else 1.0
        elif socket.is_linked:
            first = socket.links[0].from_node  # el importador FBX deja un nodo de normales vacío
            if not (first.type == "NORMAL_MAP" and not first.inputs["Color"].is_linked):
                lost.append(name)
        elif kind == "base_color":
            spec["base_color"] = list(socket.default_value)[:3]
        elif kind != "normal":
            spec[kind] = socket.default_value
    if lost:
        raise Failure("MATERIAL_UNSUPPORTED", f"El material {material.name} usa nodos no reconocidos en: "
                                              f"{', '.join(lost)}")
    for group in (n for n in material.node_tree.nodes if n.type == "GROUP" and "Occlusion" in n.inputs):
        if found := _image_behind(group.inputs["Occlusion"]):
            spec["maps"]["ao"] = {"image": found[0].image, "channel": found[1]}
    spec["dropped"] = [label for name, label in (
        ("Coat Weight", "barniz"), ("Subsurface Weight", "dispersión bajo la piel"), ("Sheen Weight", "pelusa"),
        ("Transmission Weight", "transmisión"), ("Emission Strength", "emisión"))
        if name in shader.inputs and (shader.inputs[name].is_linked or shader.inputs[name].default_value > 0)
        and (name != "Emission Strength" or shader.inputs["Emission Color"].is_linked
             or max(shader.inputs["Emission Color"].default_value[:3]) > 0)]
    if shader.inputs["Alpha"].is_linked:
        first = shader.inputs["Alpha"].links[0].from_node
        spec["alpha_mode"] = "MASK" if first.type == "MATH" and first.operation != "MULTIPLY" else "BLEND"
    return spec
