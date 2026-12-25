"""Invariantes de la tanda D que no necesitan Blender."""
import json
import struct
from pathlib import Path

import pytest

from character_core.errors import CoreError
from character_core.export import gltf_check, profiles, rig_contract
from character_core.export_api import object_names
from character_core.generation import rig
from character_core.workers import humanoid

NAMED = Path(__file__).parent / "data" / "models" / "named.glb"


def code_of(function, *args, **kwargs):
    with pytest.raises(CoreError) as info:
        function(*args, **kwargs)
    return info.value.code


def rewrite(target: Path, change) -> Path:
    """Copia de named.glb con el JSON o el binario alterados."""
    scene, (binary,) = gltf_check.load(NAMED)
    binary = bytearray(binary)
    change(scene, binary)
    text = json.dumps(scene).encode()
    text += b" " * (-len(text) % 4)
    body = struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(binary), b"BIN\0") + bytes(binary)
    target.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
    return target


def test_checker_accepts_real_and_rejects_damaged_files(tmp_path):
    good = gltf_check.check(NAMED)
    assert good["valid"] and good["stats"]["joints"] == 53 and good["stats"]["max_influences"] <= 4

    def start(scene, name):
        part = scene["meshes"][0]["primitives"][0]
        item = scene["accessors"][part["indices"] if name == "indices" else part["attributes"][name]]
        return scene["bufferViews"][item["bufferView"]].get("byteOffset", 0) + item.get("byteOffset", 0)
    damages = {
        "índices": lambda s, b: b.__setitem__(slice(start(s, "indices"), start(s, "indices") + 2), b"\xff\xff"),
        "no finitos": lambda s, b: b.__setitem__(slice(start(s, "POSITION"), start(s, "POSITION") + 4),
                                                 struct.pack("<f", float("nan"))),
        "sin normalizar": lambda s, b: b.__setitem__(slice(start(s, "WEIGHTS_0"), start(s, "WEIGHTS_0") + 16), bytes(16)),
        "buffer": lambda s, b: s["accessors"][0].__setitem__("count", 10 ** 7),
        "jerarquía": lambda s, b: s["nodes"][0].__setitem__("children", [9999]),
        "textura": lambda s, b: s["materials"][0].__setitem__("normalTexture", {"index": 5})}
    for text, change in damages.items():
        report = gltf_check.check(rewrite(tmp_path / "x.glb", change))
        assert not report["valid"] and any(text in p for p in report["problems"]), (text, report["problems"])
    (tmp_path / "cut.glb").write_bytes(NAMED.read_bytes()[:-100])
    assert not gltf_check.check(tmp_path / "cut.glb")["valid"]


def test_profiles_and_budget():
    chosen = profiles.resolve("mobile_light", {"triangles": [1000, 2000], "lods": [0.4]})
    assert chosen["triangles"] == [1000, 2000] and chosen["morphs"] and not chosen["strict_budget"]
    for options in ({"triangles": [5, 2]}, {"lods": [0.2, 0.5]}, {"max_texture": 10}, {"atlas": "si"}, {"otra": 1},
                    {"max_influences": True}, {"hidden_body": "hide"}):
        assert code_of(profiles.resolve, "mobile_light", options) == "INVALID_INPUT"
    assert code_of(profiles.resolve, "consola") == "INVALID_INPUT"
    audit = {"triangles": 2500, "materials": 3, "textures": [{"size": [512, 256]}], "skin": {"max_influences": 4}}
    met = {c["item"]: c["met"] for c in profiles.budget(chosen, audit)}
    assert met == {"triangles": False, "materials": True, "max_texture": True, "max_influences": True}
    assert profiles.budget(profiles.resolve("cinematic"), audit) == []


def test_humanoid_names_map_across_conventions():
    mixamo = [f"mixamorig:{humanoid.mixamo(k)}" for k in humanoid.REQUIRED + ["index.1.L", "toes.R", "chest"]]
    found = humanoid.map_bones(mixamo + ["mixamorig:Spine1", "mixamorig:HeadTop_End"])
    assert found["forearm.L"] == "mixamorig:LeftForeArm" and found["thigh.R"] == "mixamorig:RightUpLeg"
    assert found["index.1.L"] == "mixamorig:LeftHandIndex1" and set(humanoid.REQUIRED) <= set(found)
    game = rig.SEMANTIC["game_engine"]
    own = humanoid.map_bones(game.values())
    assert all(own.get(k) == v for k, v in game.items() if k != "root")
    assert humanoid.map_bones(["Bone", "Bone.001", "cola"]) == {}


def test_rig_contract_distinguishes_rest_poses():
    def bone(name, x, z):
        rest = [[1, 0, 0, x], [0, 1, 0, 0], [0, 0, 1, z], [0, 0, 0, 1]]
        return {"name": name, "parent": None, "rest_global": rest, "rest_local": rest, "length": 0.1}
    semantic = {"upper_arm.L": "a", "hand.L": "b"}
    for z, kind in ((1.4, "T"), (1.0, "A"), (0.8, "other")):
        made = rig_contract.build({"profile": "x", "semantic": semantic, "weights": {}, "bones": [
            bone("a", 0.2, 1.4), bone("b", 0.6 if kind != "other" else 0.3, z)]}, {}, [], None)
        assert made["reference_pose"]["kind"] == kind
    assert made["external_mapping"]["mixamo"]["mixamorig:LeftArm"] == "a" and "hips" in made["missing"]


def test_object_names_are_unique():
    part = {"kind": "instance", "role": "accessory", "evidence": [{"type": "slot", "value": "accessory"}]}
    names = object_names([{**part, "part_id": f"p-0000000{i}"} for i in range(3)], False)
    assert [v["name"] for v in names.values()] == ["accessory", "accessory_2", "accessory_3"]
