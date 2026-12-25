"""Lector mínimo de FBX binario (el formato que descarga Mixamo), sin librerías externas.

Saca lo que hace falta para elegir animaciones:
  - duración de la animación (segundos)
  - si trae malla ("With Skin") o solo esqueleto
  - cuánto avanza la cadera en horizontal (0 = "In Place")
  - nombres de los huesos (para saber si es un esqueleto de Mixamo)
Si el archivo no se puede leer (FBX de texto, dañado...), devuelve None y se elige solo por el nombre.
"""

import struct
import zlib

KTIME_PER_SECOND = 46186158000
_ARRAY_TYPES = {"f": ("f", 4), "d": ("d", 8), "l": ("q", 8), "i": ("i", 4), "b": ("?", 1)}


class Node:
    __slots__ = ("name", "props", "children")

    def __init__(self, name: str, props: list, children: list):
        self.name = name
        self.props = props
        self.children = children

    def child(self, name: str) -> "Node | None":
        for node in self.children:
            if node.name == name:
                return node
        return None

    def all(self, name: str) -> list:
        return [node for node in self.children if node.name == name]


def _read_props(data: bytes, pos: int, count: int) -> tuple[list, int]:
    props = []
    for _ in range(count):
        kind = chr(data[pos])
        pos += 1
        if kind == "Y":
            props.append(struct.unpack_from("<h", data, pos)[0]); pos += 2
        elif kind == "C":
            props.append(bool(data[pos])); pos += 1
        elif kind == "I":
            props.append(struct.unpack_from("<i", data, pos)[0]); pos += 4
        elif kind == "F":
            props.append(struct.unpack_from("<f", data, pos)[0]); pos += 4
        elif kind == "D":
            props.append(struct.unpack_from("<d", data, pos)[0]); pos += 8
        elif kind == "L":
            props.append(struct.unpack_from("<q", data, pos)[0]); pos += 8
        elif kind in _ARRAY_TYPES:
            length, encoding, size = struct.unpack_from("<III", data, pos)
            pos += 12
            raw = data[pos:pos + size]
            pos += size
            code, width = _ARRAY_TYPES[kind]
            if length > 4000000 or length * width > 32000000: raise ValueError("array FBX demasiado grande")
            if encoding == 1:
                decoder = zlib.decompressobj()
                raw = decoder.decompress(raw, length * width + 1)
                if not decoder.eof or len(raw) != length * width: raise ValueError("array FBX inválido")
            props.append(list(struct.unpack_from("<%d%s" % (length, code), raw[:length * width])))
        elif kind in ("S", "R"):
            size = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            raw = data[pos:pos + size]
            pos += size
            props.append(raw.decode("utf-8", "replace") if kind == "S" else raw)
        else:
            raise ValueError("tipo de propiedad desconocido: %r" % kind)
    return props, pos


def _read_node(data: bytes, pos: int, wide: bool) -> tuple["Node | None", int]:
    if wide:
        end, count, _length = struct.unpack_from("<QQQ", data, pos)
        pos += 24
    else:
        end, count, _length = struct.unpack_from("<III", data, pos)
        pos += 12
    name_length = data[pos]
    pos += 1
    if end == 0:
        return None, pos
    if end <= pos or end > len(data) or count > 100000: raise ValueError("nodo FBX inválido")
    name = data[pos:pos + name_length].decode("ascii", "replace")
    pos += name_length
    props, pos = _read_props(data, pos, count)
    children = []
    while pos < end:
        old = pos
        child, pos = _read_node(data, pos, wide)
        if pos <= old: raise ValueError("nodo FBX sin avance")
        if child is None:
            break   # registro vacío: fin de los hijos
        children.append(child)
    return Node(name, props, children), end


def parse(data: bytes) -> list:
    """Nodos de primer nivel de un FBX binario."""
    if not data.startswith(b"Kaydara FBX Binary"):
        raise ValueError("no es un FBX binario")
    version = struct.unpack_from("<I", data, 23)[0]
    wide = version >= 7500
    pos = 27
    nodes = []
    while pos < len(data):
        node, pos = _read_node(data, pos, wide)
        if node is None:
            break
        nodes.append(node)
    return nodes


def _property70(node: Node, key: str):
    props = node.child("Properties70")
    if props is None:
        return None
    for entry in props.all("P"):
        if entry.props and entry.props[0] == key:
            return entry.props[4:] if len(entry.props) > 4 else None
    return None


def _clean(name: str) -> str:
    """'mixamorig:Hips\\x00\\x01Model' -> 'mixamorig:Hips'"""
    return name.split("\x00")[0]


def analyze(data: bytes) -> "dict | None":
    """{'duration', 'has_mesh', 'travel', 'bones', 'mixamo'} o None si no se puede leer."""
    try:
        top = parse(data)
    except Exception:  # noqa: BLE001 - cualquier archivo raro: se elige solo por el nombre
        return None
    objects = next((node for node in top if node.name == "Objects"), None)
    connections = next((node for node in top if node.name == "Connections"), None)
    if objects is None:
        return None
    duration = 0.0
    has_mesh = False
    models = {}
    curve_nodes = {}
    curves = {}
    for node in objects.children:
        if node.name == "AnimationStack":
            stop = _property70(node, "LocalStop") or _property70(node, "ReferenceStop")
            start = _property70(node, "LocalStart") or _property70(node, "ReferenceStart")
            if stop:
                begin = float(start[0]) if start else 0.0
                duration = max(duration, (float(stop[0]) - begin) / KTIME_PER_SECOND)
        elif node.name == "Geometry" and len(node.props) > 2 and node.props[2] == "Mesh":
            if node.child("Vertices") is not None:
                has_mesh = True
        elif node.name == "Model" and len(node.props) > 1:
            models[node.props[0]] = _clean(str(node.props[1]))
        elif node.name == "AnimationCurveNode" and len(node.props) > 1:
            curve_nodes[node.props[0]] = _clean(str(node.props[1]))
        elif node.name == "AnimationCurve" and node.props:
            values = node.child("KeyValueFloat")
            if values is not None and values.props:
                curves[node.props[0]] = values.props[0]
    # Conexiones: curva -> nodo de curvas (eje X/Y/Z) -> hueso (Lcl Translation).
    node_to_model = {}
    curve_to_node = {}
    if connections is not None:
        for link in connections.all("C"):
            if len(link.props) < 3:
                continue
            child, parent = link.props[1], link.props[2]
            label = link.props[3] if len(link.props) > 3 else ""
            if child in curve_nodes and parent in models and label == "Lcl Translation":
                node_to_model[child] = parent
            elif child in curves and parent in curve_nodes:
                curve_to_node[child] = (parent, str(label))
    travel = 0.0
    hips_axes = {}
    for curve_id, (node_id, axis) in curve_to_node.items():
        model_id = node_to_model.get(node_id)
        if model_id is None or "hips" not in models[model_id].lower():
            continue
        hips_axes[axis[-1:].upper()] = curves[curve_id]
    if "X" in hips_axes or "Z" in hips_axes:
        x_values = hips_axes.get("X", [0.0])
        z_values = hips_axes.get("Z", [0.0])
        # Mixamo trabaja en centímetros.
        dx = (max(x_values) - min(x_values)) / 100.0
        dz = (max(z_values) - min(z_values)) / 100.0
        travel = (dx * dx + dz * dz) ** 0.5
    bones = sorted(set(models.values()))
    return {"duration": round(duration, 3), "has_mesh": has_mesh, "travel": round(travel, 3),
            "bones": len(bones), "mixamo": any(name.startswith("mixamorig") for name in bones)}


def geometry(data: bytes) -> "dict | None":
    """Datos de la malla de un FBX (para la biblioteca de assets):
    {'size': [x, y, z] en metros o None, 'tris', 'skinned', 'names', 'materials', 'has_mesh'}."""
    try:
        top = parse(data)
    except Exception:  # noqa: BLE001
        return None
    objects = next((node for node in top if node.name == "Objects"), None)
    if objects is None:
        return None
    unit = 1.0   # centímetros por unidad (Mixamo y casi todos: 1 = 1 cm)
    settings = next((node for node in top if node.name == "GlobalSettings"), None)
    if settings is not None:
        found = _property70(settings, "UnitScaleFactor")
        if found:
            try:
                unit = float(found[0])
            except (TypeError, ValueError):
                unit = 1.0
    low = [float("inf")] * 3
    high = [float("-inf")] * 3
    tris = 0
    skinned = False
    has_mesh = False
    names: list[str] = []
    materials: list[str] = []
    for node in objects.children:
        if node.name == "Geometry" and len(node.props) > 2 and node.props[2] == "Mesh":
            vertices = node.child("Vertices")
            if vertices is not None and vertices.props and isinstance(vertices.props[0], list):
                has_mesh = True
                values = vertices.props[0]
                for i in range(0, len(values) - 2, 3):
                    for axis in range(3):
                        value = values[i + axis]
                        if value < low[axis]:
                            low[axis] = value
                        if value > high[axis]:
                            high[axis] = value
            index = node.child("PolygonVertexIndex")
            if index is not None and index.props and isinstance(index.props[0], list):
                corners = 0
                for value in index.props[0]:
                    corners += 1
                    if value < 0:
                        tris += max(corners - 2, 1)
                        corners = 0
        elif node.name == "Deformer" and len(node.props) > 2 and node.props[2] == "Skin":
            skinned = True
        elif node.name == "Model" and len(node.props) > 1:
            names.append(_clean(str(node.props[1])))
        elif node.name == "Material" and len(node.props) > 1:
            materials.append(_clean(str(node.props[1])))
    size = None
    if has_mesh and low[0] != float("inf"):
        size = [round((high[a] - low[a]) * unit / 100.0, 3) for a in range(3)]
    return {"size": size, "tris": tris, "skinned": skinned, "names": names[:40],
            "materials": materials[:20], "has_mesh": has_mesh}
