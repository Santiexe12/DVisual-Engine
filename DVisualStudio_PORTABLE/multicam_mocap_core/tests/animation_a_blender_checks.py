"""Verificación focal con Blender real disponible (>=4.2), sin cámaras ni pytest."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path
import numpy as np

from animation_a_checks import make_pose
from mocap_core.animation import AnimationProject
from mocap_core.animation.data import save_npz
from mocap_core.export import engine, blender_runner
from mocap_core.reconstruction.skeleton import INDEX
from mocap_core.reconstruction.orientation import axis_angle, to_quat


def main():
    exe,version=blender_runner.require()
    with tempfile.TemporaryDirectory(prefix="DVisual A {prueba} ") as folder:
        root=Path(folder)
        source=root/"rig muñeco.fbx"
        engine.make_test_rig(source,blender=exe,arm_drop_deg=25)
        original=hashlib.sha256(source.read_bytes()).hexdigest()
        p=AnimationProject.create(root/"project","a")
        proposal=p.inspect_target(source,blender=exe)
        assert not proposal["blocked"]
        raw=make_pose(16)
        q=raw["local_quat_xyzw"].copy()
        for f in range(len(q)):
            q[f,INDEX["left_arm"]]=to_quat(axis_angle(np.array([0.,0.,1.]),-.25*f/15))
        # Regenera derivados de FK al importar esta fuente sintética.
        raw["local_quat_xyzw"]=q;raw.pop("positions_m");raw.pop("global_quat_xyzw")
        save_npz(root/"take.npz",raw)
        p.import_take("take",root/"take.npz",origin="synthetic")
        p.create_clip("clip","take")
        p.add_operation("clip",{"id":"s","kind":"smooth","strength":.4})
        p.add_marker("clip","inicio",0.)
        evaluated,report=p.evaluate("clip")
        result={"blender":version,"coverage":proposal["coverage"],"exports":{}}
        for fmt in ("fbx","glb"):
            e=p.export("clip",root/"out",fmt,blender=exe)
            assert e["report"]["fingerprint"]==report["fingerprint"]
            result["exports"][fmt]=e["report"]["validation"]
        imported=p.import_rigged_animation("roundtrip",root/"out"/"clip.fbx",blender=exe)
        result["import_error_m"]=imported["max_error_m"]
        result["source_unchanged"]=original==hashlib.sha256(source.read_bytes()).hexdigest()
        assert result["source_unchanged"]
        print(json.dumps(result,indent=2,ensure_ascii=False))

if __name__=="__main__":main()
