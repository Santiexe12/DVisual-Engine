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
    from ..paths import session_lock
    child(child(root,"logs"),"session.lock")
    with session_lock(root):
        _save(s,root,photos)

def _save(s,root,photos):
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
            views[k]=dict(v,relative_path=name,anchor_status=s.status(k))
        write_json(tmp/"face_session.json",dict(s.meta,consent_scope="photos" if photos else "geometry",asset_refs=list(views)))
        write_json(tmp/"views.json",dict(schema_version=1,views=views))
        import json
        with (tmp/"anchors.json").open("w", encoding="utf-8") as f:
            json.dump(dict(schema_version=1, edits=s.edits, cursor=s.cursor, ids=list(ANCHORS)),
                      f, allow_nan=False, separators=(",", ":"))
        require((tmp/"anchors.json").stat().st_size <= 16*1024**2, "RESOURCE_LIMIT")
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


def load(root):
    head=read_json(child(root,"face.json"))
    import re
    require(re.fullmatch("rev-[a-f0-9]{32}",head["revision"]) and
            str(uuid.UUID(head["session_id"]))==head["session_id"],"Invalid revision")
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
    views_doc=read_json(file("views.json"))
    require(views_doc["schema_version"]==1,"Invalid version")
    s.views=views_doc["views"]
    require(set(s.views)==set(meta["asset_refs"]) and len({v["sha256"] for v in s.views.values()})==len(s.views),"Invalid views")
    for k,v in s.views.items():
        require(k in slots(s) and k==v["slot_id"] and v["role"]==role(k) and v["accepted"] and
                0<v["width"]*v["height"]<=2000000 and v["width"]>0 and v["height"]>0 and
                np.shape(v["estimated_pose_deg"])==(2,) and np.isfinite(v["estimated_pose_deg"]).all()
                and re.fullmatch("[0-9a-f]{64}",v["sha256"]) and not v["issues"],"Invalid view")
        if "surface_xy" in v:
            from .surface import SAMPLES
            xy = np.asarray(v["surface_xy"], float)
            require(xy.shape == (len(SAMPLES), 2) and np.isfinite(xy).all() and
                    np.all(xy >= 0) and np.all(xy < [v["width"], v["height"]]), "Invalid surface")
        for key,p in v["automatic"].items():
            require(key in ANCHORS and np.shape(p)==(2,) and np.isfinite(p).all() and 0<=p[0]<v["width"] and 0<=p[1]<v["height"],"Invalid anchor")
        if v["relative_path"]:
            require(v["relative_path"]==k+".png","Invalid reference")
            rgb,_=decode(file(k+".png"))
            require(digest(rgb)==v["sha256"],"Photo mismatch")
            s.frames[k]=rgb
    a=read_json(file("anchors.json"))
    require(a["schema_version"]==1 and a["ids"]==list(ANCHORS) and 0<=a["cursor"]<=len(a["edits"])<=10000,"Invalid history")
    from .paint import validate, MAX_STROKES, COLORS
    counts={}
    for e in a["edits"]:
        require(e["slot"] in s.views and e["source"] in ("finger","manual"),"Invalid edit")
        require(len({"paint","forehead_limit","clear_region","paint_fit"} & e.keys()) <= 1, "Mixed paint operations")
        if "paint_fit" in e:
            from .gestures import REGION
            require(e["paint_fit"] in COLORS and e["points"] and
                    all(REGION.get(k)==e["paint_fit"] for k in e["points"]), "Invalid correction")
        if "clear_region" in e:
            require(e["clear_region"] in COLORS and not e["points"], "Invalid region")
            if e["sha256"] == s.views[e["slot"]]["sha256"]:
                counts[e["slot"],e["clear_region"]] = 0
        if "forehead_limit" in e:
            xy=np.asarray(e["forehead_limit"],float)
            view=s.views[e["slot"]]
            require(xy.shape==(2,) and np.isfinite(xy).all() and not e["points"] and
                    (e["sha256"]!=view["sha256"] or (np.all(xy>=0) and
                     np.all(xy<[view["width"],view["height"]]))), "Invalid edge")
        if "paint" in e:
            view=s.views[e["slot"]]
            if e["sha256"]==view["sha256"]:
                validate(e,view)
                key=e["slot"],e["paint"]["region"]
                counts[key]=counts.get(key,0)+1
                require(sum(counts.get((e["slot"],r),0) for r in COLORS)<=MAX_STROKES,"Too many strokes")
        for k,p in e["points"].items():
            require(k in ANCHORS and (p is None or (np.shape(p)==(2,) and np.isfinite(p).all())),"Invalid point")
    s.cursor,s.edits,s.meta=a["cursor"],a["edits"],meta
    verify_arrays(file("observations.npz"),observations(s))
    for name in ("fit","calibration"):
        if name+".json" in head["files"]:setattr(s,name,read_json(file(name+".json")))
    if s.fit:
        from .fit import CONTROLS
        require(s.fit["schema_version"]==1 and s.fit["source_revision"]==s.meta["neutral_revision"]
            and s.fit["parameters"].keys()<=set(CONTROLS)
            and all(type(v) in (int,float) and -1<=v<=1 for v in s.fit["parameters"].values())
            and s.fit["poses"].keys()<=s.views.keys() and all(np.shape(p)==(6,) and np.isfinite(p).all()
            for p in s.fit["poses"].values()),"Invalid fit")
    if s.calibration:
        require(s.calibration["schema_version"]==1 and s.calibration["calibration_id"]==s.meta["calibration_id"],"RIG_MISMATCH")
    return s

def motion_source(path):
    """Check NPY sizes before loading user-selected Motion data."""
    import math
    from ..animation.data import load_npz
    with zipfile.ZipFile(path) as z:
        files=z.infolist()
        require(0<len(files)<=100 and len(set(z.namelist()))==len(files)
            and sum(x.file_size for x in files)<=256*1024**2,"RESOURCE_LIMIT")
        for entry in files:
            with z.open(entry) as f:
                version=np.lib.format.read_magic(f)
                require(version in ((1,0),(2,0)),"Invalid NPY")
                reader=np.lib.format.read_array_header_1_0 if version==(1,0) else np.lib.format.read_array_header_2_0
                shape,_,dtype=reader(f,max_header_size=8192)
                require(not dtype.hasobject and len(shape)<=4 and dtype.kind in "fiubU" and
                        math.prod(shape)*dtype.itemsize==entry.file_size-f.tell(),"Invalid array")
    return load_npz(path)
