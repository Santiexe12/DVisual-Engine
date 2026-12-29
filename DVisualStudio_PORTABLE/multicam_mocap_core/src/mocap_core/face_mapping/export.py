"""Append a synchronized performance to a fresh CharacterCore GLB with preserved skins/UVs."""
import json,struct,uuid,tempfile
from pathlib import Path
import numpy as np
from ..facial.contracts import require
from ..facial.rig import CHARACTER, normalized
from ..paths import sha256_json,sha256_file,write_json,atomic_open
from ..reconstruction.orientation import continuous,to_matrix,to_quat,axis_angle,unit
from ..reconstruction.skeleton import FINGERS
from .fit import wait

def bake(source,out,take,rig,head=False):
    require(sha256_json(rig)==take.fingerprint,"RIG_MISMATCH")
    require(source.stat().st_size<256*1024**2 and not out.exists(),"RESOURCE_LIMIT")
    with source.open("rb") as f:
        magic,version,size,n,kind=struct.unpack("<4sIII4s",f.read(20))
        require(magic==b"glTF" and version==2 and kind==b"JSON" and size==source.stat().st_size,"Bad GLB")
        doc=json.loads(f.read(n))
        n,kind=struct.unpack("<I4s",f.read(8))
        blob=bytearray(f.read())
        require(kind==b"BIN\0" and n==len(blob) and len(doc["buffers"])==1,"Invalid buffer")
    nodes=doc["nodes"]
    joints={i for skin in doc["skins"] for i in skin["joints"]}
    semantic={b["semantic_id"]:b for b in rig["bones"] if b.get("semantic_id")}
    animation={"name":"FaceMap","channels":[],"samplers":[]}
    used=set()
    def array(data,kind):
        x=np.asarray(data,dtype="<f4")
        require(np.isfinite(x).all(),"Invalid curve")
        blob.extend(b"\0"*(-len(blob)%4))
        doc["bufferViews"].append(dict(buffer=0,byteOffset=len(blob),byteLength=x.nbytes))
        blob.extend(x.tobytes())
        acc=dict(bufferView=len(doc["bufferViews"])-1,componentType=5126,count=len(x),type=kind)
        if kind=="SCALAR":acc.update(min=[float(x.min())],max=[float(x.max())])
        doc["accessors"].append(acc)
        return len(doc["accessors"])-1
    track=take.track.validate()
    times=(track.times_ns/1e9).astype(np.float32)
    require((np.diff(times)>0).all(),"Invalid GLB time")
    clock=array(times,"SCALAR")
    def curve(i,kind,values):
        sampler=len(animation["samplers"])
        output=array(values,"VEC4" if kind=="rotation" else "SCALAR")
        animation["samplers"].append(dict(input=clock,output=output,interpolation="LINEAR"))
        animation["channels"].append(dict(sampler=sampler,target=dict(node=i,path=kind)))
    for i,node in enumerate(nodes):
        if "mesh" not in node:continue
        mesh=doc["meshes"][node["mesh"]]
        names=mesh.get("extras",{}).get("targetNames",[])
        if not names:continue
        values=np.tile(np.array(node.get("weights",mesh.get("weights",[0.]*len(names))),float),(len(times),1))
        mapped=False
        for j,name in enumerate(names):
            channels=CHARACTER.get(normalized(name),([name],"max"))[0]
            c=[k for k in channels if k in track.channels and not k.startswith("_")]
            if not c:continue
            values[:,j]=track.weights[:,[track.channels.index(k) for k in c]].max(1)
            used.update(c)
            mapped=True
        if mapped:curve(i,"weights",values.ravel())
    bones=[]
    def rotate(key,rotations):
        if key not in semantic:return
        bone=semantic[key]
        matches=[i for i in joints if nodes[i].get("name")==bone["name"]]
        if len(matches)!=1 or "matrix" in nodes[matches[0]]:return
        i=matches[0]
        bind=to_matrix(np.array(nodes[i].get("rotation",[0,0,0,1])))
        basis=np.array(bone["rest_global"])[:3,:3]
        require(np.allclose(basis.T@basis,np.eye(3),atol=.001),"RIG_MISMATCH")
        curve(i,"rotation",continuous(to_quat(bind@basis.T@rotations@basis)))
        bones.append(key)
    if head and track.head_valid.any():
        axes=np.array([[1,0,0],[0,0,-1],[0,1,0]])
        rotate("head",axes@to_matrix(track.head_quat_xyzw)@axes.T)
    for side,suffix in enumerate("LR"):
        if suffix not in take.calibration["hand_sides"]:continue
        def point(name):
            return np.array(semantic[name+"."+suffix]["rest_global"])[:3,3]
        try:
            across=unit(point("pinky.1")-point("index.1"))
            along=unit(point("middle.1")-point("hand"))
            normal=unit(np.cross(across,along))
            if normal@(point("thumb.3")-point("middle.1"))<0:across=-across
        except KeyError:continue
        for f,finger in enumerate(FINGERS):
            for j in range(3):
                flex=take.hands["flexion_rad"][:,side,f,j]
                rotations=np.array([axis_angle(across,a) for a in flex])
                if not j:
                    spread=take.hands["abduction_rad"][:,side,f]
                    rotations=np.array([axis_angle(normal,a) for a in spread])@rotations
                rotate(f"{finger}.{j+1}.{suffix}",rotations)
    require(animation["channels"],"No supported targets")
    doc.setdefault("animations",[]).append(animation)
    doc["buffers"][0]["byteLength"]=len(blob)
    data=json.dumps(doc,allow_nan=False,separators=(",",":")).encode()
    data+=b" "*(-len(data)%4)
    with atomic_open(out,"wb") as f:
        f.write(struct.pack("<4sIII4s",b"glTF",2,len(data)+len(blob)+28,len(data),b"JSON"))
        f.write(data)
        f.write(struct.pack("<I4s",len(blob),b"BIN\0"))
        f.write(blob)
    return dict(schema_version=1,rig_fingerprint=take.fingerprint,revision=take.revision,sha256=sha256_file(out),
                mapped=sorted(used),unsupported=sorted(set(track.channels)-used),bones=bones,
                format="GLB",profile="pc_high",space="Y up, metres, xyzw",frames=len(times))

def export(core,ref,folder,take=None,head=False,cancel=lambda:False):
    doc=core.open_project(ref)
    rig=core.get_rig(ref)
    if take:
        require(take.revision==doc["revision"] and take.fingerprint==sha256_json(rig),"RIG_MISMATCH")
    folder=Path(folder)
    require(not folder.exists(),"Destination exists")
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage=Path(tmp)/"Character"
        wait(core,core.export_character(ref,"glb",stage,"pc_high",expected_revision=doc["revision"]),cancel)
        files=list(stage.rglob("*.glb"))
        require(len(files)==1,"Unexpected GLB count")
        if take:
            report=bake(files[0],stage/"FaceMap.glb",take,rig,head)
            write_json(stage/"performance.json",report)
        if cancel():raise ValueError("CANCELLED")
        stage.rename(folder)
    return folder
