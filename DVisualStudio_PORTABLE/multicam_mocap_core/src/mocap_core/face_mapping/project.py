"""Immutable revision directories and an atomic current pointer. Explicit saves only."""
import json,os,shutil,uuid,zipfile
from pathlib import Path
import numpy as np
from PIL import Image
from ..facial.contracts import require,read_json
from ..paths import write_json,sha256_file
from .gestures import Session,ANCHORS
from .views import slots,role,decode,digest

def child(root,name):
    p=Path(root)/name
    require(p.parent==Path(root) and p.name==name and not p.is_symlink() and name not in (".",".."),"Unsafe path")
    return p

def observations(s):
    ids=list(s.views)
    xy=np.zeros((len(ids),len(ANCHORS),2),np.float32)
    source=np.zeros(xy.shape[:2],np.uint8)
    for i,slot in enumerate(ids):
        pts=s.points(slot)
        for j,k in enumerate(ANCHORS):
            if k in pts:
                xy[i,j]=pts[k]
                source[i,j]=1
                for e in s.edits[:s.cursor]:
                    if e["slot"]==slot and e["sha256"]==s.views[slot]["sha256"] and k in e["points"]:
                        source[i,j]=2 if e["source"]=="finger" else 3
    return dict(view_ids=np.array(ids,dtype="U24"),face_xy=xy,source=source,
                valid=source>0,quality=np.choose(source,[0,.65,.8,1]).astype(np.float32))

def verify_arrays(path,expected):
    with zipfile.ZipFile(path) as z:
        require(len(z.infolist())==len(expected) and sum(f.file_size for f in z.infolist())<=256*1024**2,"RESOURCE_LIMIT")
        for k,a in expected.items():
            with z.open(k+".npy") as f:
                require(np.lib.format.read_magic(f)==(1,0),"Bad NPZ")
                shape,order,dtype=np.lib.format.read_array_header_1_0(f)
                require(not order and dtype==a.dtype and shape==a.shape and not dtype.hasobject,"Invalid array")
    with np.load(path,allow_pickle=False) as data:
        for k,a in expected.items():require(np.array_equal(data[k],a),"Inconsistent observations")

def save(s,root,photos=False):
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    lock=child(root,".face.lock")
    try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:raise ValueError("PROJECT_CONFLICT")
    tmp=child(root,"tmp-"+uuid.uuid4().hex)
    try:
        head=child(root,"face.json")
        prev=read_json(head) if head.exists() else {"version":0,"session_id":s.meta["session_id"]}
        require(prev["version"]==s.version and prev["session_id"]==s.meta["session_id"],"PROJECT_CONFLICT")
        tmp.mkdir(mode=0o700)
        views={}
        for k,v in s.views.items():
            require(k in slots(s),"Bad slot")
            name=k+".png" if photos and k in s.frames else None
            if name:Image.fromarray(s.frames[k]).save(tmp/name)
            views[k]=dict(v,relative_path=name)
        write_json(tmp/"face_session.json",dict(s.meta,consent_scope="photos" if photos else "geometry",asset_refs=list(views)))
        write_json(tmp/"views.json",dict(schema_version=1,views=views))
        write_json(tmp/"anchors.json",dict(schema_version=1,edits=s.edits,cursor=s.cursor,ids=list(ANCHORS)))
        np.savez_compressed(tmp/"observations.npz",**observations(s))
        for name,obj in (("fit",s.fit),("calibration",s.calibration)):
            if obj is not None:write_json(tmp/(name+".json"),obj)
        rev="rev-"+uuid.uuid4().hex
        hashes={p.name:sha256_file(p) for p in tmp.iterdir()}
        tmp.rename(root/rev)
        write_json(head,dict(schema_version=1,session_id=s.meta["session_id"],version=s.version+1,revision=rev,files=hashes))
        s.version+=1
    finally:
        if tmp.exists():shutil.rmtree(tmp)
        os.close(fd)
        lock.unlink()

def load(root):
    head=read_json(child(root,"face.json"))
    folder=child(root,head["revision"])
    require(head["schema_version"]==1 and folder.is_dir(),"Invalid project")
    def file(name):
        path=child(folder,name)
        require(path.is_file() and path.stat().st_size<=32*1024**2 and sha256_file(path)==head["files"][name],"Corrupt revision")
        return path
    meta=read_json(file("face_session.json"))
    require(meta["schema_version"]==1 and meta["session_id"]==head["session_id"],"Schema mismatch")
    s=Session(meta["profile"])
    s.version=head["version"]
    s.views=read_json(file("views.json"))["views"]
    for k,v in s.views.items():
        require(k in slots(s) and k==v["slot_id"] and v["role"]==role(k) and v["accepted"] and
                0<v["width"]*v["height"]<=2000000 and np.shape(v["estimated_pose_deg"])==(2,),"Invalid view")
        for key,p in v["automatic"].items():
            require(key in ANCHORS and np.shape(p)==(2,) and np.isfinite(p).all(),"Invalid anchor")
        if v["relative_path"]:
            require(v["relative_path"]==k+".png","Invalid reference")
            rgb,_=decode(file(k+".png"))
            require(digest(rgb)==v["sha256"],"Photo mismatch")
            s.frames[k]=rgb
    a=read_json(file("anchors.json"))
    require(a["ids"]==list(ANCHORS) and 0<=a["cursor"]<=len(a["edits"])<=10000,"Invalid history")
    for e in a["edits"]:
        require(e["slot"] in s.views and e["source"] in ("finger","manual"),"Invalid edit")
        for k,p in e["points"].items():
            require(k in ANCHORS and (p is None or (np.shape(p)==(2,) and np.isfinite(p).all())),"Invalid point")
    s.cursor,s.edits,s.meta=a["cursor"],a["edits"],meta
    verify_arrays(file("observations.npz"),observations(s))
    for name in ("fit","calibration"):
        if name+".json" in head["files"]:setattr(s,name,read_json(file(name+".json")))
    return s
