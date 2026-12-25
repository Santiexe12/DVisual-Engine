"""Optional MPFB2 2.0.18 native-copy preparation. No edits to Character or MPFB."""
from __future__ import annotations
import hashlib
import tempfile
from pathlib import Path
from ..paths import sha256_file, write_json
from ..export import blender_runner
from .contracts import require,read_json
from .project import Job

TREE_SHA="96cd588c45e47c94a47ea7fbdd15f9fe4efdd5615953956cc7cfd8338c85df4c"
BASE_SHA="8e761e6624b8f54536409135d1636da63b32486a90d4897f84e121d144f6fb4c"
UNITS={
    "eyeBlinkLeft":{"eye-left-closure":1.}, "eyeBlinkRight":{"eye-right-closure":1.},
    "eyeWideLeft":{"eye-left-opened-up":1.}, "eyeWideRight":{"eye-right-opened-up":1.},
    "eyeSquintLeft":{"eye-left-slit":1.}, "eyeSquintRight":{"eye-right-slit":1.},
    "browDownLeft":{"eyebrows-left-down":1.}, "browDownRight":{"eyebrows-right-down":1.},
    "browOuterUpLeft":{"eyebrows-left-extern-up":1.}, "browOuterUpRight":{"eyebrows-right-extern-up":1.},
    "browInnerUp":{"eyebrows-left-inner-up":1.,"eyebrows-right-inner-up":1.},
    "jawOpen":{"mouth-open":1.}, "smile":{"mouth-corner-puller":1.},
    "frown":{"mouth-depression":1.}, "mouthPucker":{"mouth-pursing":1.},
}

def prepare_native(revision,mpfb_root,destination,*,job=None,blender=""):
    """Create verified, helper-masked native .blend copy + GLB and profile evidence."""
    job=job or Job();revision=Path(revision).resolve();root=Path(mpfb_root).resolve();dst=Path(destination).resolve()
    require(not dst.exists() and dst.parent.is_dir() and not dst.is_relative_to(revision),"Destino nuevo y fuera de revisión")
    source=revision/"character.blend";state_path=revision/"state.json"
    state=read_json(state_path);require(state.get("effective",{}).get("kind")=="native" and state["recipe"]["expression"]["id"]=="neutral"
                                      and state["recipe"]["pose"]=="rest","Use revisión nativa Character neutral y en reposo")
    race=state["effective"]["macro"]["race"]
    require(set(race)=={"african","asian","caucasian"} and all(type(x) in (int,float) and 0<=x<=1 for x in race.values()) and
            abs(sum(race.values())-1)<1e-5,"Mezcla de forma base no válida")
    # Same fingerprint as Character's upstream.lock.json; no external Python executed.
    paths=sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix!=".pyc")
    require(len(paths)==2422,"Instalación MPFB2 2.0.18 no coincide con archivo fijado")
    digest=hashlib.sha256()
    for i,name in enumerate(paths):
        p=root/name;require(not p.is_symlink(),"MPFB con enlaces no admitido")
        digest.update(name.encode()+b"\0"+bytes.fromhex(sha256_file(p)))
        if i%100==0:job.update("native_verify",i,len(paths))
    require(digest.hexdigest()==TREE_SHA,"Instalación MPFB2 no coincide con el hash fijado")
    base=root/"data/3dobjs/base.obj";require(sha256_file(base)==BASE_SHA,"Topología base alterada")
    channels={}
    for channel,units in UNITS.items():
        rows=[]
        for origin,share in race.items():
            if share<=1e-8: continue
            for unit,weight in units.items():
                path=root/"data/targets/expression/units"/origin/(unit+".target.gz")
                require(path.is_file(),f"Unidad auténtica ausente: {unit}")
                rows.append({"path":str(path),"relative":path.relative_to(root).as_posix(),
                             "weight":share*weight,"sha256":sha256_file(path)})
        channels[channel]=rows
    original=sha256_file(source);state_sha=sha256_file(state_path)
    exe,version=blender_runner.require(blender)
    with tempfile.TemporaryDirectory(prefix=".facial_native_",dir=dst.parent) as d:
        stage=Path(d)/"result";stage.mkdir()
        reply=blender_runner.run("facial_native.py",{"source":str(source),"base":str(base),"race":race,
                "channels":channels,"blend":str(stage/"facial_native.blend"),"glb":str(stage/"facial_native.glb")},
                exe,stage/"blender.log",job.cancelled)
        require(sha256_file(source)==original and sha256_file(state_path)==state_sha,"Revisión fuente cambió")
        report={**reply,"mpfb_version":"2.0.18","base_sha256":BASE_SHA,"tree_sha256":TREE_SHA,"source_sha256":original,
                "state_sha256":state_sha,"blender_version":version,"race_shape_mix":race,
                "targets":{k:[{x:y for x,y in v.items() if x!="path"} for v in vs] for k,vs in channels.items()},
                "license":"MPFB2 assets CC0-1.0; upstream code GPL-3.0-or-later; assets not redistributed",
                "limits":"Smile/frown combined. No independently verified viseme asset pack; use third-party rig for phonetic cues."}
        write_json(stage/"native_profile.json",report);job.check();require(not dst.exists(),"Destino ocupado")
        stage.rename(dst)
    return report
