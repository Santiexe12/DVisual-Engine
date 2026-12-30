# SPDX-License-Identifier: GPL-3.0-or-later
"""Binary FBX 7.x: preserve opaque geometry and append an XYZ rotation take."""

import struct
import numpy as np
from ..reconstruction.skeleton import NAMES, PARENTS
from ..reconstruction.orientation import axis_angle
from .formats import match, retarget, euler

MAGIC = b"Kaydara FBX Binary  \0\x1a\0"
TICKS = 46186158000


def prop(x):
    if isinstance(x, bytes):
        return x
    if isinstance(x, str):
        b = x.encode()
        return b"S" + struct.pack("<I", len(b)) + b
    if isinstance(x, float):
        return b"D" + struct.pack("<d", x)
    if isinstance(x, int):
        return b"I" + struct.pack("<i", x)
    k = {"int64": b"l", "int32": b"i", "float32": b"f"}[x.dtype.name]
    return k + struct.pack("<III", len(x), 0, x.nbytes) + x.tobytes()


def long(x):
    return b"L" + struct.pack("<q", x)


class Node:
    def __init__(self, name, *args, children=()):
        self.name = name
        self.raw = b"".join(map(prop, args))
        self.count = len(args)
        self.children = list(children)
        self.block = bool(children)

    def get(self, name):
        return next((c for c in self.children if c.name == name), None)

    def values(self):
        out = []
        i = 0
        for _ in range(self.count):
            kind = chr(self.raw[i])
            i += 1
            if kind in "SR":
                n = struct.unpack_from("<I", self.raw, i)[0]
                i += 4
                if n > len(self.raw) - i:
                    raise ValueError("Propiedad FBX inválida")
                out.append(self.raw[i : i + n].decode("utf8", "replace").split("\0")[0])
                i += n
            else:
                fmt = (
                    "<"
                    + {"I": "i", "L": "q", "D": "d", "F": "f", "Y": "h", "C": "?"}[kind]
                )
                out.append(struct.unpack_from(fmt, self.raw, i)[0])
                i += struct.calcsize(fmt)
        return out

    def props(self):
        section = self.get("Properties70")
        return (
            {
                row.values()[0]: row.values()[4:]
                for row in section.children
                if row.name == "P"
            }
            if section
            else {}
        )


def read(path):
    src = path.read_bytes()
    if not src.startswith(MAGIC):
        raise ValueError("Se necesita un FBX binario 7.x.")
    version = struct.unpack_from("<I", src, 23)[0]
    if not 7100 <= version < 8000:
        raise ValueError("Versión FBX no compatible")
    head = struct.Struct("<QQQB" if version >= 7500 else "<IIIB")
    budget = 200000

    def parse(i, end, depth):
        nonlocal budget
        result = []
        while i + head.size <= end:
            stop, count, size, n = head.unpack_from(src, i)
            i += head.size
            if stop == 0:
                break
            budget -= 1
            if (
                stop > end
                or stop < i + n + size
                or depth > 100
                or budget < 0
                or count > 100000
            ):
                raise ValueError("Estructura de FBX inválida o demasiado grande")
            node = Node(src[i : i + n].decode("utf8", "replace"))
            i += n
            node.raw = src[i : i + size]
            i += size
            node.count = count
            node.block = i < stop
            if node.block:
                node.children = parse(i, stop, depth + 1)
            result.append(node)
            i = stop
        return result

    return version, Node("", children=parse(27, len(src), 0))


def encode(version, root):
    buf = bytearray(MAGIC + struct.pack("<I", version))
    head = struct.Struct("<QQQB" if version >= 7500 else "<IIIB")

    def emit(n):
        start = len(buf)
        key = n.name.encode()
        buf.extend(bytes(head.size) + key + n.raw)
        for c in n.children:
            emit(c)
        if n.block or n.children:
            buf.extend(bytes(head.size))
        head.pack_into(buf, start, len(buf), n.count, len(n.raw), len(key))

    for node in root.children:
        emit(node)
    buf.extend(bytes(head.size))
    buf.extend(bytes.fromhex("fabcab09d0c8d466b176fb831cf7267e"))
    buf.extend(bytes(16 - len(buf) % 16))
    buf.extend(
        struct.pack("<II", 0, version)
        + bytes(120)
        + bytes.fromhex("f85a8c6adef5d97eece90ce3758f290b")
    )
    return bytes(buf)


def xyz(v):
    x, y, z = np.radians(v)
    return (
        axis_angle([0, 0, 1], z) @ axis_angle([0, 1, 0], y) @ axis_angle([1, 0, 0], x)
    )


def rig(root):
    if not root.get("Objects") or not root.get("Connections"):
        raise ValueError("FBX sin objetos o conexiones")
    settings = root.get("GlobalSettings")
    if settings and settings.props().get("UpAxis", [1])[0] != 1:
        raise ValueError("Usa un FBX con eje vertical Y.")
    names = {}
    pre = {}
    post = {}
    local = {}
    parents = {}
    for n in root.get("Objects").children:
        if n.name != "Model":
            continue
        i, name, kind = n.values()[:3]
        p = n.props()
        if kind in ("LimbNode", "Root", "Null"):
            names[i] = name
        if p.get("RotationOrder", [0])[0] != 0 and kind == "LimbNode":
            raise ValueError("Se necesita el orden de rotación XYZ.")
        pre[i] = xyz(p.get("PreRotation", [0] * 3))
        post[i] = xyz(p.get("PostRotation", [0] * 3))
        local[i] = pre[i] @ xyz(p.get("Lcl Rotation", [0] * 3)) @ post[i].T
    for n in root.get("Connections").children:
        if n.name == "C":
            kind, i, parent = n.values()[:3]
            if kind == "OO" and parent in local and i in local:
                parents[i] = parent
    return match(names), parents, local, pre, post


def props(*items):
    return Node("Properties70", children=items)


def p(key, kind, *v):
    return Node(
        "P",
        key,
        kind,
        {"double": "Number", "int": "Integer", "KTime": "Time"}.get(kind, ""),
        "A" if kind.startswith("Lcl ") else "",
        *v,
    )


def label(name, kind):
    return name + "\0\1" + kind


def blank(data):
    objects = Node("Objects")
    connections = Node("Connections")
    root = Node(
        "",
        children=[
            Node(
                "FBXHeaderExtension",
                children=[
                    Node("FBXHeaderVersion", 1003),
                    Node("FBXVersion", 7400),
                    Node("Creator", "DVisual Motion"),
                ],
            ),
            Node(
                "GlobalSettings",
                children=[
                    Node("Version", 1000),
                    props(
                        p("UpAxis", "int", 1),
                        p("UpAxisSign", "int", 1),
                        p("FrontAxis", "int", 2),
                        p("FrontAxisSign", "int", -1),
                        p("CoordAxis", "int", 0),
                        p("CoordAxisSign", "int", 1),
                        p("UnitScaleFactor", "double", 1.0),
                        p("TimeMode", "enum", 6),
                        p("TimeSpanStart", "KTime", long(0)),
                        p(
                            "TimeSpanStop",
                            "KTime",
                            long(round(data["times_s"][-1] * TICKS)),
                        ),
                    ),
                ],
            ),
            Node(
                "Documents",
                children=[
                    Node("Count", 1),
                    Node(
                        "Document",
                        long(1),
                        label("Scene", "Scene"),
                        "Scene",
                        children=[Node("RootNode", long(0))],
                    ),
                ],
            ),
            Node("References"),
            Node("Definitions", children=[Node("Version", 100)]),
            objects,
            connections,
        ],
    )
    for j, name in enumerate(NAMES):
        off = (data["rest_offsets_m"][j] if j else data["root_position_m"][0]) * 100
        objects.children.append(
            Node(
                "Model",
                long(j + 100),
                label(name, "Model"),
                "LimbNode",
                children=[
                    Node("Version", 232),
                    props(
                        p("Lcl Translation", "Lcl Translation", *map(float, off)),
                        p("Lcl Rotation", "Lcl Rotation", 0.0, 0.0, 0.0),
                        p("Lcl Scaling", "Lcl Scaling", 1.0, 1.0, 1.0),
                    ),
                    Node("Shading", b"C\1"),
                    Node("Culling", "CullingOff"),
                ],
            )
        )
        objects.children.append(
            Node(
                "NodeAttribute",
                long(j + 300),
                label(name, "NodeAttribute"),
                "LimbNode",
                children=[
                    Node("TypeFlags", "Skeleton"),
                    props(p("Size", "double", 1.0)),
                ],
            )
        )
        connections.children.extend(
            [
                Node("C", "OO", long(j + 100), long(PARENTS[j] + 100 if j else 0)),
                Node("C", "OO", long(j + 300), long(j + 100)),
            ]
        )
    return 7400, root


def write(data, path=None):
    version, root = read(path) if path else blank(data)
    links, parents, local, pre, post = rig(root)
    objects = root.get("Objects").children
    connections = root.get("Connections").children
    used = {struct.unpack_from("<q", n.raw, 1)[0] for n in objects if n.raw[:1] == b"L"}
    ident = 1000000

    def add(kind, name, children):
        nonlocal ident
        ident += 1
        while ident in used:
            ident += 1
        objects.append(
            Node(
                kind,
                long(ident),
                label(name, kind.replace("Animation", "Anim", 1)),
                "",
                children=children,
            )
        )
        return long(ident)

    times = np.rint(data["times_s"] * TICKS).astype("<i8")
    stack = add(
        "AnimationStack",
        "DVisual Motion",
        [
            props(
                *[
                    p(k, "KTime", long(int(times[-1]) if k.endswith("Stop") else 0))
                    for k in [
                        "LocalStart",
                        "LocalStop",
                        "ReferenceStart",
                        "ReferenceStop",
                    ]
                ]
            )
        ],
    )
    layer = add("AnimationLayer", "DVisual", [props()])
    connections.append(Node("C", "OO", layer, stack))

    def curves(i, prop, xyz_values):
        node = add(
            "AnimationCurveNode",
            prop.split()[1][0],
            [
                props(
                    *[
                        p("d|" + k, "Number", float(v))
                        for k, v in zip("XYZ", xyz_values[0])
                    ]
                )
            ],
        )
        connections.extend(
            [Node("C", "OO", node, layer), Node("C", "OP", node, long(i), prop)]
        )
        for axis, values in zip("XYZ", xyz_values.T):
            curve = add(
                "AnimationCurve",
                "",
                [
                    Node("Default", float(values[0])),
                    Node("KeyVer", 4008),
                    Node("KeyTime", times),
                    Node("KeyValueFloat", values.astype("<f4")),
                    Node("KeyAttrFlags", np.array([4], "<i4")),
                    Node("KeyAttrDataFloat", np.zeros(4, "<f4")),
                    Node("KeyAttrRefCount", np.array([len(times)], "<i4")),
                ],
            )
            connections.append(Node("C", "OP", curve, node, "d|" + axis))

    for i, r in retarget(data, links, parents, local):
        curves(i, "Lcl Rotation", euler(pre[i].T @ r @ post[i]))
    if not path:
        curves(links["hips"], "Lcl Translation", data["root_position_m"] * 100)
    defs = root.get("Definitions")
    if defs:
        from collections import Counter

        counts = Counter(n.name for n in objects)
        defs.children = [n for n in defs.children if n.name != "Count"]
        defs.children.insert(1, Node("Count", len(objects)))
        for n in defs.children:
            if n.name == "ObjectType":
                name = n.values()[0]
                if name in counts:
                    n.children = [Node("Count", counts.pop(name))] + [
                        c for c in n.children if c.name != "Count"
                    ]
        for name, count in counts.items():
            defs.children.append(
                Node("ObjectType", name, children=[Node("Count", count)])
            )
    return encode(version, root)
