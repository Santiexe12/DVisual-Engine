"""One revision for separate body clip + Character; strict same-rig adapter."""
from pathlib import Path
import tempfile
from ...export import blender_runner
from ...paths import write_json
from .. import api,rig,edits
from ..contracts import Track,require

def attach_body(project,path,clip,job,blender=""):
    state=project.state();a=state["assets"];require("target" in a,"Importe Character primero")
    character=a.get("character_source",a["target"]);body=project.put(path,job)
    exe,_=blender_runner.require(blender)
    with tempfile.TemporaryDirectory(prefix="facial_attach_") as d:
        dest=Path(d)/"attached.blend"
        result=blender_runner.run("facial_attach.py",{"character":str(project.asset(character)),
            "body":str(project.asset(body)),"clip":clip,"output":str(dest)},exe,project.root/"logs"/"facial_attach.log",job.cancelled,timeout_s=240)
        require(dest.is_file(),"No se creó rig derivado")
        a["character_source"]=character;a["body_source"]=body;a["target"]=project.put(dest,job)
        info=result["rig"];chs=Track.load(project.asset(a["track"])).channels if "track" in a else ()
        for k,doc in (("rig",info),("mapping",rig.propose(info,tuple(dict.fromkeys((*chs,*edits.CHANNELS)))))):
            dest=Path(d)/(k+".json");write_json(dest,doc);a[k]=project.put(dest,job)
    state["editor"]={"clip":result["clip"],"body_attachment":{"source_clip":clip,"max_basis_error":result["max_basis_error"]}}
    api.invalidate(state,"evaluated","evaluated_report");project.commit(state,job);return result
