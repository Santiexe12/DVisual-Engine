# SPDX-License-Identifier: GPL-3.0-or-later
"""Standalone GLB/VRM/glTF animation, BVH and shared rig matching."""

import base64, json, re, struct, uuid
from datetime import datetime
from pathlib import Path
import numpy as np
from ..reconstruction.skeleton import NAMES, PARENTS, INDEX
from ..reconstruction.orientation import continuous, to_quat, to_matrix, slerp
from ..paths import atomic_open
from .models import outputs


def norm(name):
    return re.sub("[^a-z0-9]", "", name.lower().split(":")[-1]).removeprefix(
        "mixamorig"
    )


def aliases():
    source = Path(__file__).resolve().parents[3] / "configs" / "retarget_mixamo.json"
    mapping = json.loads(source.read_text("utf8"))["bones"]
    result = {}
    for n in NAMES:
        for alias in [n] + mapping.get(n, [])[:1]:
            result[norm(alias)] = n
    for side in ("left", "right"):
        for suffix, canonical in [
            ("upperarm", "arm"),
            ("lowerarm", "forearm"),
            ("upperleg", "upleg"),
            ("lowerleg", "leg"),
            ("thigh", "upleg"),
            ("calf", "leg"),
            ("toes", "toe"),
        ]:
            result[side + suffix] = side + "_" + canonical
        for digit in ("thumb", "index", "middle", "ring", "little"):
            for i, part in enumerate(("proximal", "intermediate", "distal"), 1):
                result[side + digit + part] = (
                    side
                    + "_"
                    + ("pinky" if digit == "little" else digit)
                    + "_"
                    + str(i)
                )
    result.update(pelvis="hips", spine1="chest", upperchest="chest")
    # Common Blender and VRM names (UpperArm.L, J_Bip_L_UpperArm ...).
    for bone, canonical in list(result.items()):
        for side in ("left", "right"):
            if bone.startswith(side):
                part = bone[len(side) :]
                result[part + side[0]] = canonical
                result["jbip" + side[0] + part] = canonical
    return result


def match(names, explicit=None):
    lookup = aliases()
    pairs = {}
    for idx, name in names.items():
        bone = lookup.get(norm(name))
        if bone:
            pairs.setdefault(bone, []).append(idx)
    result = {bone: ids[0] for bone, ids in pairs.items() if len(ids) == 1}
    for bone, idx in (explicit or {}).items():
        name = lookup.get(norm(bone))
        if name and idx in names:
            result[name] = idx
    if len(result) < 4:
        raise ValueError(
            "No se reconoció el esqueleto. Usa huesos humanoides con nombres Mixamo o VRM."
        )
    return result


def retarget(data, links, parents, local):
    # Transfer global rest-relative rotations, preserving intermediate bones.
    rest = {}
    active = set()

    def accum(i):
        if i is None:
            return np.eye(3)
        if i in active or len(active) > 200:
            raise ValueError("Jerarquía inválida")
        if i not in rest:
            active.add(i)
            rest[i] = accum(parents.get(i)) @ local[i]
            active.remove(i)
        return rest[i]

    for i in links.values():
        accum(i)
    glob = to_matrix(data["global_quat_xyzw"])
    mapped = {i: glob[:, INDEX[n]] for n, i in links.items()}
    for i in mapped:
        ancestor = parents.get(i)
        while ancestor is not None and ancestor not in mapped:
            ancestor = parents.get(ancestor)
        parent_delta = mapped[ancestor] if ancestor is not None else np.eye(3)
        yield (
            i,
            accum(parents.get(i)).T
            @ parent_delta.swapaxes(-1, -2)
            @ mapped[i]
            @ rest[i],
        )


def euler(m):
    # Intrinsic ZYX (FBX XYZ extrinsic), degrees, continuous phase.
    y = np.arcsin(np.clip(-m[:, 2, 0], -1, 1))
    x = np.arctan2(m[:, 2, 1], m[:, 2, 2])
    z = np.arctan2(m[:, 1, 0], m[:, 0, 0])
    return np.degrees(np.unwrap(np.stack([x, y, z], axis=1), axis=0))


def bvh(d):
    lines = ["HIERARCHY"]
    order = []

    def node(i, level):
        order.append(i)
        indent = "  " * level
        off = d["rest_offsets_m"][i] * 100
        lines.extend(
            [
                indent + ("JOINT " if i else "ROOT ") + NAMES[i],
                indent + "{",
                indent + "  OFFSET " + " ".join("%.7f" % x for x in off),
                indent
                + "  CHANNELS "
                + ("3 " if i else "6 Xposition Yposition Zposition ")
                + "Zrotation Yrotation Xrotation",
            ]
        )
        children = [j for j, p in enumerate(PARENTS) if p == i]
        for j in children:
            node(j, level + 1)
        if not children:
            lines.extend(
                [
                    indent + "  End Site",
                    indent + "  {",
                    indent + "    OFFSET 0 1 0",
                    indent + "  }",
                ]
            )
        lines.append(indent + "}")

    node(0, 0)
    t = d["times_s"]
    grid = np.linspace(0, t[-1], min(36000, max(2, round(30 * t[-1]) + 1)))
    lines.extend(["MOTION", f"Frames: {len(grid)}", f"Frame Time: {grid[1]:.10f}"])
    j = np.searchsorted(t, grid).clip(1, len(t) - 1)
    frac = (grid - t[j - 1]) / (t[j] - t[j - 1])
    q = d["local_quat_xyzw"]
    rot = [euler(to_matrix(slerp(q[j - 1, k], q[j, k], frac)))[:, ::-1] for k in order]
    pos = np.column_stack([np.interp(grid, t, x) for x in d["root_position_m"].T]) * 100
    for row in np.column_stack([pos, *rot]):
        lines.append(" ".join("%.6f" % x for x in row))
    return ("\n".join(lines) + "\n").encode()


def read_gltf(path):
    if path.stat().st_size > 128 * 1024**2:
        raise ValueError("El personaje supera 128 MB.")
    raw = path.read_bytes()
    binary = b""
    if raw[:4] == b"glTF":
        ver, total = struct.unpack_from("<II", raw, 4)
        if ver != 2 or len(raw) != total:
            raise ValueError("GLB inválido")
        i = 12
        doc = None
        while i < total:
            size, tag = struct.unpack_from("<I4s", raw, i)
            i += 8
            if size > total - i:
                raise ValueError("Bloque GLB incompleto")
            if tag == b"JSON":
                doc = json.loads(raw[i : i + size])
            elif tag == b"BIN\0":
                binary = raw[i : i + size]
            i += size
    else:
        doc = json.loads(raw)

    def read_uri(uri):
        if uri.startswith("data:"):
            return base64.b64decode(uri.split(",", 1)[1], validate=True)
        from urllib.parse import unquote

        name = unquote(uri)
        if Path(name).suffix.lower() not in (".bin", ".png", ".jpeg", ".jpg", ".webp"):
            raise ValueError("Recurso glTF no compatible.")
        if ":" in name or name.startswith(("\\", "/")):
            raise ValueError("Se necesitan recursos locales junto al glTF.")
        resource = (path.parent / name).resolve()
        if (
            not resource.is_relative_to(path.parent.resolve())
            or resource.stat().st_size > 128 * 1024**2
        ):
            raise ValueError("Recurso glTF fuera de la carpeta o demasiado grande")
        return resource.read_bytes()

    if doc["asset"]["version"] != "2.0":
        raise ValueError("Se requiere glTF 2.0")
    buffers = doc.get("buffers", [])
    if len(buffers) > 1:
        raise ValueError("Elige un GLB o un glTF con un único buffer.")
    if buffers and "uri" in buffers[0]:
        binary = read_uri(buffers[0]["uri"])
    if buffers and len(binary) < buffers[0]["byteLength"]:
        raise ValueError("Buffer glTF incompleto")
    for image in doc.get("images", []):
        if "uri" in image:
            uri = image.pop("uri")
            mime = (
                uri.split(";")[0][5:]
                if uri.startswith("data:")
                else {
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                    ".png": "image/png",
                    ".webp": "image/webp",
                }.get(Path(uri).suffix.lower())
            )
            if mime not in ("image/jpeg", "image/png", "image/webp"):
                raise ValueError("Textura no compatible.")
            blob = read_uri(uri)
            if len(binary) + len(blob) > 160 * 1024**2:
                raise ValueError("Texturas demasiado grandes")
            binary += b"\0" * (-len(binary) % 4)
            image.update(
                mimeType=mime, bufferView=len(doc.setdefault("bufferViews", []))
            )
            doc["bufferViews"].append(
                dict(buffer=0, byteOffset=len(binary), byteLength=len(blob))
            )
            binary += blob
    return doc, binary


def gltf_rig(doc):
    nodes = doc["nodes"]
    ext = doc.get("extensions", {})
    vrm = ext.get("VRMC_vrm", {}).get("humanoid", {}).get("humanBones", {})
    explicit = {k: v["node"] for k, v in vrm.items()}
    for b in ext.get("VRM", {}).get("humanoid", {}).get("humanBones", []):
        explicit[b["bone"]] = b["node"]
    joints = {j for skin in doc.get("skins", []) for j in skin["joints"]}
    return match(
        {
            i: n.get("name", "")
            for i, n in enumerate(nodes)
            if not joints or i in joints
        },
        explicit,
    )


def facial_weights(names, source, base, n):
    if not source:
        return None
    lookup = {norm(k): v for k, v in source.items()}
    aliases = {
        "smile": ["mouthsmileleft", "mouthsmileright"],
        "blink": ["eyeblinkleft", "eyeblinkright"],
        "mouthopen": ["jawopen"],
        "frown": ["mouthfrownleft", "mouthfrownright"],
        "surprise": ["browinnerup"],
    }
    out = np.tile(np.array(base, float), (n, 1))
    found = False
    for i, name in enumerate(names):
        k = norm(name)
        values = [lookup[x] for x in aliases.get(k, [k]) if x in lookup]
        if values:
            out[:, i] = np.mean(values, axis=0)
            found = True
    return out.ravel() if found else None


def mesh_weights(doc, node_index, source, count, n):
    """Shared named morph and VRM 0.x/1.0 bind mapping for preview/export.
    VRM material and texture-transform binds are intentionally not animated.
    """
    node=doc["nodes"][node_index]
    mesh=doc["meshes"][node["mesh"]]
    base=node.get("weights",mesh.get("weights",[0.]*count))
    if len(base)!=count or not np.isfinite(base).all():
        raise ValueError("Invalid morph defaults")
    names=mesh.get("extras",{}).get("targetNames",[])
    direct=facial_weights(names,source,base,n) if len(names)==count else None
    if not source:return None
    values=np.reshape(direct,(n,count)) if direct is not None else np.tile(base,(n,1)).astype(float)
    channels={norm(k):v for k,v in source.items()}
    groups={
        "blink":("eyeblinkleft","eyeblinkright"),"blinkleft":("eyeblinkleft",),
        "blinkright":("eyeblinkright",),"aa":("jawopen",),"a":("jawopen",),
        "happy":("mouthsmileleft","mouthsmileright"),"joy":("mouthsmileleft","mouthsmileright"),
        "sad":("mouthfrownleft","mouthfrownright"),"sorrow":("mouthfrownleft","mouthfrownright"),
        "ou":("mouthpucker",),"u":("mouthpucker",),"surprised":("browinnerup",)
    }
    found=direct is not None
    ext=doc.get("extensions",{})
    def apply(name,binding,legacy,binary):
        nonlocal found
        key=norm(name)
        parts=[channels[k] for k in groups.get(key,(key,)) if k in channels]
        if not parts:return
        target=binding.get("mesh" if legacy else "node")
        idx=binding.get("index")
        if target!=(node["mesh"] if legacy else node_index) or not isinstance(idx,int) or not 0<=idx<count:return
        weight=float(binding.get("weight",100 if legacy else 1))/(100 if legacy else 1)
        if not np.isfinite(weight):return
        signal=np.mean(parts,axis=0)
        if binary:signal=(signal>=.5).astype(float)
        values[:,idx]=np.clip(signal*weight,0,1)
        found=True
    for group in ext.get("VRM",{}).get("blendShapeMaster",{}).get("blendShapeGroups",[]):
        for b in group.get("binds",[]):
            apply(group.get("presetName") or group.get("name",""),b,True,group.get("isBinary",False))
    expressions=ext.get("VRMC_vrm",{}).get("expressions",{})
    for family in ("preset","custom"):
        for name,group in expressions.get(family,{}).items():
            for b in group.get("morphTargetBinds",[]):
                apply(name,b,False,group.get("isBinary",False))
    return values.ravel() if found else None


def glb(d, path=None, as_text=False):
    if path:
        doc, raw = read_gltf(path)
    else:
        raw = b""
        doc = dict(
            asset={"version": "2.0", "generator": "DVisual Motion"},
            scene=0,
            scenes=[{"nodes": [0]}],
            nodes=[
                dict(name=n, translation=v.tolist())
                for n, v in zip(NAMES, d["rest_offsets_m"])
            ],
        )
        for i, p in enumerate(PARENTS):
            if p >= 0:
                doc["nodes"][p].setdefault("children", []).append(i)
    buf = bytearray(raw)
    nodes = doc["nodes"]

    def accessor(value, kind, component=5126, bounds=False):
        a = np.asarray(value, dtype={5126: "<f4", 5123: "<u2"}[component])
        if not np.isfinite(a).all():
            raise ValueError("Movimiento inválido")
        buf.extend(b"\0" * (-len(buf) % 4))
        views = doc.setdefault("bufferViews", [])
        acc = doc.setdefault("accessors", [])
        views.append(dict(buffer=0, byteOffset=len(buf), byteLength=a.nbytes))
        buf.extend(a.tobytes())
        acc.append(
            dict(
                bufferView=len(views) - 1,
                componentType=component,
                type=kind,
                count=len(a),
            )
        )
        if bounds:
            acc[-1].update(
                min=np.atleast_1d(a.min(axis=0)).tolist(),
                max=np.atleast_1d(a.max(axis=0)).tolist(),
            )
        return len(acc) - 1

    time = accessor(d["times_s"], "SCALAR", bounds=True)
    anim = dict(name="DVisual Motion", samplers=[], channels=[])

    def channel(i, prop, values, kind):
        out = accessor(values, kind)
        anim["channels"].append(
            dict(sampler=len(anim["samplers"]), target=dict(node=i, path=prop))
        )
        anim["samplers"].append(dict(input=time, output=out, interpolation="LINEAR"))

    if not path:
        # Rigid segments bound to a real skin, with a neutral inverse bind pose.
        pos = []
        verts = []
        joints = []
        tri = []
        for i, p in enumerate(PARENTS):
            v = d["rest_offsets_m"][i]
            pos.append(pos[p] + v if p >= 0 else d["root_position_m"][0])
        nodes[0]["translation"] = pos[0].tolist()

        def segment(a, b, j, r):
            v = b - a
            length = np.linalg.norm(v)
            if length < 1e-6:
                return
            x = v / length
            y = np.cross(x, np.eye(3)[np.argmin(abs(x))])
            y = y / np.linalg.norm(y) * r
            z = np.cross(x, y)
            c = a + 0.38 * v
            ix = len(verts)
            verts.extend([a, b, c + y, c + z, c - y, c - z])
            joints.extend([[j, 0, 0, 0]] * 6)
            for k in range(4):
                u, w = ix + 2 + k, ix + 2 + (k + 1) % 4
                tri.extend([ix, w, u, ix + 1, u, w])

        for i, p in enumerate(PARENTS):
            if p >= 0:
                segment(
                    pos[p],
                    pos[i],
                    p,
                    min(0.065, max(0.005, np.linalg.norm(pos[p] - pos[i]) * 0.18)),
                )
        h = INDEX["head"]
        segment(pos[h] - [0, 0.05, 0], pos[h] + [0, 0.2, 0], h, 0.105)
        ibm = np.tile(np.eye(4), (len(pos), 1, 1))
        ibm[:, :3, 3] = -np.array(pos)
        doc["skins"] = [
            dict(
                joints=list(range(len(pos))),
                inverseBindMatrices=accessor(
                    ibm.transpose(0, 2, 1).reshape(-1, 16), "MAT4"
                ),
                skeleton=0,
            )
        ]
        attrs = dict(
            POSITION=accessor(verts, "VEC3", bounds=True),
            JOINTS_0=accessor(joints, "VEC4", 5123),
            WEIGHTS_0=accessor([[1, 0, 0, 0]] * len(verts), "VEC4"),
        )
        doc["materials"] = [
            dict(
                doubleSided=True,
                pbrMetallicRoughness={
                    "baseColorFactor": [0.13, 0.62, 0.82, 1],
                    "metallicFactor": 0,
                },
            )
        ]
        doc["meshes"] = [
            dict(
                primitives=[
                    dict(
                        attributes=attrs,
                        indices=accessor(tri, "SCALAR", 5123),
                        material=0,
                    )
                ]
            )
        ]
        doc["scenes"][0]["nodes"].append(len(nodes))
        nodes.append(dict(name="DVisual", skin=0, mesh=0))
        channel(0, "translation", d["root_position_m"], "VEC3")
        if d.get("face"):
            # Head-local facial features on the default mannequin.
            shapes = [
                "eyeBlinkLeft",
                "eyeBlinkRight",
                "jawOpen",
                "mouthSmileLeft",
                "mouthSmileRight",
                "browInnerUp",
            ]
            face = []
            inds = []

            def panel(x, y, w, h):
                j = len(face)
                face.extend(
                    [
                        (x - w, y - h, 0.112),
                        (x + w, y - h, 0.112),
                        (x + w, y + h, 0.112),
                        (x - w, y + h, 0.112),
                    ]
                )
                inds.extend([j, j + 1, j + 2, j, j + 2, j + 3])

            for sign in (1, -1):
                panel(sign * 0.031, 0.067, 0.014, 0.009)
            panel(0, 0.016, 0.03, 0.003)
            for sign in (1, -1):
                panel(sign * 0.031, 0.092, 0.018, 0.003)
            delta = np.zeros((len(shapes), len(face), 3))
            for j in range(2):
                delta[j, j * 4 : j * 4 + 4, 1] = [0.008, 0.008, -0.008, -0.008]
            delta[2, 8:10, 1] = -0.032
            delta[3, [9, 10], 1] = 0.014
            delta[4, [8, 11], 1] = 0.014
            delta[5, 12:, 1] = 0.012
            doc["materials"].append(
                dict(
                    doubleSided=True,
                    pbrMetallicRoughness={
                        "baseColorFactor": [0.018, 0.048, 0.072, 1],
                        "metallicFactor": 0,
                    },
                )
            )
            prim = dict(
                attributes={"POSITION": accessor(face, "VEC3", bounds=True)},
                indices=accessor(inds, "SCALAR", 5123),
                material=1,
                targets=[{"POSITION": accessor(m, "VEC3", bounds=True)} for m in delta],
            )
            doc["meshes"].append(
                dict(
                    primitives=[prim],
                    weights=[0.0] * len(shapes),
                    extras={"targetNames": shapes},
                )
            )
            nodes[h].setdefault("children", []).append(len(nodes))
            nodes.append(dict(name="Expresiones", mesh=1))
    links = gltf_rig(doc)
    parents = {j: i for i, n in enumerate(nodes) for j in n.get("children", [])}
    local = {}
    for i, node in enumerate(nodes):
        if "matrix" in node:
            m = np.array(node["matrix"], float).reshape(4, 4).T
            scales = np.linalg.norm(m[:3, :3], axis=0)
            r = m[:3, :3] / scales
            if i in links.values():
                if (
                    not np.allclose(r.T @ r, np.eye(3), atol=0.001)
                    or np.linalg.det(r) < 0
                ):
                    raise ValueError("Transformación de hueso no compatible")
                node.pop("matrix")
                node.update(
                    translation=m[:3, 3].tolist(),
                    scale=scales.tolist(),
                    rotation=to_quat(r).tolist(),
                )
            local[i] = r
        else:
            local[i] = to_matrix(node.get("rotation", [0, 0, 0, 1]))
    if path:
        from .preview import node_transforms, root_track
        transforms, hierarchy, world, _, _ = node_transforms(doc)
        motion = root_track(d, links, transforms, world, hierarchy)
        if motion is not None:
            i, translations = motion
            channel(i, "translation", translations, "VEC3")
    for i, r in retarget(d, links, parents, local):
        channel(i, "rotation", continuous(to_quat(r)), "VEC4")
    for i, node in enumerate(nodes):
        if "mesh" not in node:
            continue
        mesh = doc["meshes"][node["mesh"]]
        counts={len(p.get("targets",[])) for p in mesh["primitives"]}
        if len(counts)!=1 or not next(iter(counts)):
            continue
        weights = mesh_weights(doc,i,d.get("face"),next(iter(counts)),len(d["times_s"]))
        if weights is not None:
            channel(i, "weights", weights, "SCALAR")
    doc.setdefault("animations", []).append(anim)
    doc["buffers"] = [dict(byteLength=len(buf))]
    if as_text:
        doc["buffers"][0]["uri"] = (
            "data:application/octet-stream;base64," + base64.b64encode(buf).decode()
        )
        return json.dumps(doc, allow_nan=False, separators=(",", ":")).encode()
    js = json.dumps(doc, allow_nan=False, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    buf.extend(b"\0" * (-len(buf) % 4))
    return (
        struct.pack("<4sIIII", b"glTF", 2, 28 + len(js) + len(buf), len(js), 0x4E4F534A)
        + js
        + struct.pack("<I4s", len(buf), b"BIN\0")
        + buf
    )


def inspect(path):
    from . import fbx

    if path.stat().st_size > 128 * 1024**2:
        raise ValueError("El personaje supera 128 MB.")
    if path.suffix.lower() == ".fbx":
        return len(fbx.rig(fbx.read(path)[1])[0])
    return len(gltf_rig(read_gltf(path)[0]))


def export(data, fmt="GLB", target=None):
    from . import fbx

    if target and target.stat().st_size > 128 * 1024**2:
        raise ValueError("El personaje supera 128 MB.")
    if target and (target.suffix.lower() == ".fbx") != (fmt == "FBX") and fmt != "BVH":
        raise ValueError(
            "Para conservar el personaje, exporta FBX a FBX o glTF/VRM a GLB o glTF."
        )
    if fmt == "BVH":
        result = bvh(data)
    elif fmt == "FBX":
        result = fbx.write(data, target)
    elif fmt in ("GLB", "glTF"):
        result = glb(data, target, fmt == "glTF")
    else:
        raise ValueError("Formato no disponible")
    out = outputs() / (
        "Toma-"
        + datetime.now().strftime("%Y%m%d-%H%M%S")
        + "-"
        + uuid.uuid4().hex[:6]
        + "."
        + fmt.lower()
    )
    if fmt == "GLB":
        magic, version, total = struct.unpack_from("<4sII", result)
        if magic != b"glTF" or version != 2 or total != len(result):
            raise ValueError("Invalid GLB export")
        size = struct.unpack_from("<I", result, 12)[0]
        doc = json.loads(result[20:20+size])
        if not doc.get("animations") or not doc["animations"][-1]["channels"]:
            raise ValueError("Animation missing from GLB")
    elif fmt == "glTF":
        doc=json.loads(result)
        if not doc.get("animations") or not doc["animations"][-1]["channels"]:
            raise ValueError("Animation missing from glTF")
    elif fmt == "BVH" and b"MOTION" not in result:
        raise ValueError("BVH motion missing")
    with atomic_open(out, "wb") as f:
        f.write(result)
    if not out.is_file() or out.stat().st_size != len(result):
        raise OSError("Export incomplete")
    return out
