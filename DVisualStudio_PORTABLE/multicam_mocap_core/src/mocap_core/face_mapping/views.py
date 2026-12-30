"""Progressive slots. Angles are in degrees, positive pitch down."""
import hashlib,io
from pathlib import Path
import numpy as np
from PIL import Image,ImageOps
from .gestures import automatic,ANCHORS
from ..facial.contracts import require

SLOTS={"front":(0,0),"left":(-80,0),"right":(80,0),"threeLeft":(-40,0),
       "threeRight":(40,0),"down":(0,15),"nearLeft":(-20,0),"nearRight":(20,0),
       "farLeft":(-60,0),"farRight":(60,0),"upLeft":(-40,-15),"upRight":(40,-15),
       "up":(0,-15),"validation":(0,0),"smile":(0,0),"open":(0,0),"pucker":(0,0),
       "brows":(0,0),"blink":(0,0),"frown":(0,0)}

def slots(session):
    return list(SLOTS)[:session.meta["profile"]]

def role(slot):
    return "holdout" if slot=="validation" else "expression" if list(SLOTS).index(slot)>=14 else "neutral"

def upgrade(session,n):
    require(n in (3,6,20) and n>=session.meta["profile"],"Invalid upgrade")
    if n!=session.meta["profile"]:
        session.meta["profile"]=n
        session.touch()

def decode(path):
    path=Path(path)
    require(0<path.stat().st_size<=32*1024**2,"RESOURCE_LIMIT")
    with Image.open(path,formats=["JPEG","PNG","WEBP"]) as im:
        require(im.width*im.height<=20000000 and not getattr(im,"is_animated",False),"RESOURCE_LIMIT")
        require(im.format=={".jpg":"JPEG",".jpeg":"JPEG",".webp":"WEBP",".png":"PNG"}.get(path.suffix.lower()),"Type mismatch")
        angle=im.getexif().get(274,1)
        im=ImageOps.exif_transpose(im)
        factor=min(1,(2000000/(im.width*im.height))**.5)
        im.thumbnail((max(1,int(im.width*factor)),max(1,int(im.height*factor))))
        return np.array(im.convert("RGB")),angle

def digest(rgb):
    return hashlib.sha256(str(rgb.shape).encode()+rgb.tobytes()).hexdigest()

def assess(session,slot,rgb,packet=None,manual_pose=None,orientation=1,low=False):
    import cv2
    require(slot in slots(session) and rgb.dtype==np.uint8 and rgb.ndim==3 and rgb.shape[2]==3,"Invalid view")
    h,w=rgb.shape[:2]
    require(0<w*h<=2000000,"RESOURCE_LIMIT")
    issues=[]
    sha=digest(rgb)
    if any(v["sha256"]==sha for k,v in session.views.items() if k!=slot):issues.append("duplicate")
    pts={}
    pose=manual_pose
    roi=rgb
    if packet is not None:
        require(packet.rgb is rgb or np.array_equal(packet.rgb,rgb),"Frame mismatch")
        if packet.hands:issues.append("hands")
        if packet.count>1:issues.append("multiple_faces")
        if packet.count==1:
            pose=packet.angles if packet.quat is not None else manual_pose
            pts=automatic(packet.face)
            lo,hi=packet.face[:,:2].min(0).astype(int),packet.face[:,:2].max(0).astype(int)
            if (packet.face[:, :2] < 0).any() or hi[0]>=w or hi[1]>=h:issues.append("outside")
            else:roi=rgb[lo[1]:hi[1]+1,lo[0]:hi[0]+1]
            if role(slot)!="expression" and any(packet.scores.get(c,0)>.48 for c in
                 ("eyeBlinkLeft","eyeBlinkRight","jawOpen","mouthSmileLeft","mouthSmileRight","mouthPucker")):
                issues.append("neutral")
            if pose and abs(pose[0])>=55:
                side=".L" if pose[0]>0 else ".R"
                pts={k:v for k,v in pts.items() if not k.endswith(side)}
    if pose is None:issues.append("pose_unknown")
    else:
        require(np.shape(pose)==(2,) and np.isfinite(pose).all(),"Pose invalid")
        target=SLOTS[slot]
        if any(abs(a-b)>(8 if b==0 else 10) for a,b in zip(pose,target)):issues.append("pose")
        if role(slot)=="neutral" and any(k!=slot and role(k)=="neutral" and
              np.linalg.norm(np.subtract(v["estimated_pose_deg"],pose))<6 for k,v in session.views.items()):
            issues.append("repeat_pose")
    if roi.shape[1]<(180 if low or abs(SLOTS[slot][0])>60 else 240):issues.append("small")
    gray=cv2.cvtColor(cv2.resize(roi,(200,200),interpolation=cv2.INTER_AREA),cv2.COLOR_RGB2GRAY)
    sharp=float(cv2.Laplacian(gray,cv2.CV_32F).var()/(1+gray.var()))
    clipped=float(np.mean((gray<5)|(gray>250)))
    if sharp<.015:issues.append("blur")
    if gray.mean()<40 or gray.mean()>220 or clipped>.25:issues.append("light")
    result = dict(slot_id=slot,role=role(slot),width=w,height=h,sha256=sha,orientation=orientation,
                intended_pose_deg=SLOTS[slot],estimated_pose_deg=pose,manual_pose=not pts,
                quality=dict(sharpness=sharp,clipping=clipped,luma=float(gray.mean())),issues=issues,
                accepted=not issues,automatic=pts,relative_path=None,
                timestamp_ns=packet.t_ns if packet else None,annotation_refs=list(pts))

    if pts and (not issues or issues == ["neutral"]):
        from .surface import samples
        result["surface_xy"] = samples(packet.face).tolist()
    return result

def accept(session,view,rgb):
    require(view["accepted"] and not view["issues"] and digest(rgb)==view["sha256"],"Invalid slot")
    slot=view["slot_id"]
    require(slot in slots(session),"Invalid profile")
    session.views[slot]=view
    session.frames[slot]=rgb
    session.touch()
