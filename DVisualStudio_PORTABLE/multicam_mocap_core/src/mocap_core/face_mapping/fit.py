"""Relative hm08 model fit. Target deltas are read once from the pinned installation."""
import gzip,hashlib,json,time,zipfile
from pathlib import Path
import numpy as np
from ..facial.contracts import require,read_json
from ..paths import sha256_file
from .gestures import REGION
from .views import slots,role

CAT=Path(__file__).with_name("hm08.json")
VERTICES=read_json(CAT)
NAMES=list(VERTICES)
IDS=np.array(list(VERTICES.values()))
CONTROLS=("head_width","head_height","nose_width","nose_size","eye_size","mouth_width",
          "brow_height","chin_width","chin_height","chin_prominence","jaw_bones","cheek_volume","ear_size",
          "nose_depth","eye_vertical_left","eye_spacing_left","ear_vertical_left",
          "eye_vertical_right","eye_spacing_right","ear_vertical_right")

class Basis:
    def __init__(self,root,master=None,values=None):
        from character_core.generation.controls import recipe,defaults
        from character_core.backend.discovery import LOCK
        root=Path(root)/"data"
        obj=root/"3dobjs/base.obj"
        self.sha=sha256_file(obj)
        require(self.sha==LOCK["mpfb"]["base_obj_sha256"],"RIG_MISMATCH")
        if master is None:
            with obj.open() as stream:
                master=np.array([line.split()[1:4] for line in stream if line.startswith("v ")],float)
        require(master.shape==(19158,3) and np.isfinite(master).all(),"RIG_MISMATCH")
        self.master=master
        self.base=master[IDS]-master[IDS].mean(0)
        self.start=np.array([(values or {}).get(k,0.) for k in CONTROLS])
        self.targets={}
        self.missing=[]
        self.delta=np.zeros((2,len(CONTROLS),len(IDS),3))
        lookup={v:i for i,v in enumerate(IDS)}
        for j,key in enumerate(CONTROLS):
            for sign in (-1,1):
                for name,_ in recipe({**defaults(),key:sign})["targets"]:
                    path=root/"targets"/name
                    if not path.is_file():
                        self.missing.append(key)
                        continue
                    self.targets[name]=sha256_file(path)
                    with gzip.open(path,"rt") as f:
                        for line in f:
                            if not line.strip() or line.startswith("#"):continue
                            idx,*xyz=line.split()
                            if int(idx) in lookup:self.delta[int(sign>0),j,lookup[int(idx)]]+=np.array(xyz,float)
        require(np.isfinite(self.delta).all(),"Invalid targets")
        self.base-=self.change(self.start)

    def change(self,x):
        return np.einsum("ij,ijkl->kl",np.stack([np.maximum(-x,0),np.maximum(x,0)]),self.delta)

    def shape(self,x):
        return self.base+self.change(x)

def camera(v):
    f=1.25*max(v["width"],v["height"])
    return np.array(v.get("K",[[f,0,v["width"]/2],[0,f,v["height"]/2],[0,0,1]]),float)

def projection(points,x,K):
    import cv2
    r=cv2.Rodrigues(x[:3])[0]
    q=(points@r.T+x[3:])@K.T
    require(q[:,2].min()>0,"FIT_UNDERCONSTRAINED")
    return q[:,:2]/q[:,2:]

def measure(session,basis,partial=False,cancel=lambda:False,progress=lambda n:None):
    import cv2
    begin=time.monotonic()
    require(partial or all(k in session.views for k in slots(session)),"INSUFFICIENT_VIEWS")
    records=[]
    omitted=[]
    for slot,v in session.views.items():
        if role(slot)=="expression":continue
        points=session.points(slot)
        indices=np.array([i for i,k in enumerate(NAMES) if k in points],int)
        if len(indices)<6:
            omitted.append(slot)
            continue
        screen=np.array([points[NAMES[i]] for i in indices],float)
        width=np.ptp(screen[:,0])
        if width<20 or np.linalg.matrix_rank(screen-screen.mean(0))<2:
            omitted.append(slot)
            continue
        K=camera(v)
        ok,r,t,inliers=cv2.solvePnPRansac(basis.shape(basis.start)[indices],screen,K,None,
            flags=cv2.SOLVEPNP_EPNP,reprojectionError=max(4,.07*width),iterationsCount=80)
        if not ok or inliers is None or len(inliers)<6 or t[2,0]<=0:
            omitted.append(slot)
            continue
        wt=np.array([.75 if points[NAMES[i]]==v["automatic"].get(NAMES[i]) else 1. for i in indices])
        records.append((slot,indices,screen,width,K,np.r_[r.ravel(),t.ravel()],wt))
    train=[r for r in records if role(r[0])=="neutral"]
    require(len(train)>=2 and (partial or not omitted),"FIT_UNDERCONSTRAINED")
    yaw=[session.views[r[0]]["estimated_pose_deg"][0] for r in train]
    require(np.ptp(yaw)>=15,"FIT_UNDERCONSTRAINED")
    seen=np.unique(np.concatenate([r[1] for r in train]))
    active=[i for i,k in enumerate(CONTROLS) if k not in basis.missing and np.any(basis.delta[:,i,seen])]
    if np.ptp(yaw)<35:
        active=[i for i in active if CONTROLS[i] not in ("nose_depth","chin_prominence")]
    require(active,"TARGET_MISSING")
    x=basis.start.copy()
    def residual(xx,rows):
        shape=basis.shape(xx)
        return [(projection(shape[idx],pose,K)-screen)/width for _,idx,screen,width,K,pose,w in rows]
    def pose_fit(xx,rows):
        shape=basis.shape(xx)
        for _,idx,screen,width,K,pose,w in rows:
            pred=projection(shape[idx],pose,K)
            good=np.linalg.norm(pred-screen,axis=1)<width*.1
            if good.sum()<6:continue
            r,t=cv2.solvePnPRefineLM(shape[idx[good]],screen[good],K,None,pose[:3].copy(),pose[3:].copy())
            if t.ravel()[2]>0:pose[:]=np.r_[r.ravel(),t.ravel()]
    def stats(rows):
        errors={}
        for row,d in zip(rows,residual(x,rows)):
            groups={}
            for i,e in zip(row[1],np.linalg.norm(d,axis=1)):
                groups.setdefault(REGION[NAMES[i]],[]).append(float(e))
            errors[row[0]]={name:dict(median=float(np.median(a)),p95=float(np.percentile(a,95)),n=len(a))
                            for name,a in groups.items()}
        return errors
    pose_fit(x,records)
    initial=stats(records)
    it=0
    converged=False
    for stage,limit in enumerate((2,7,len(x),len(x))):
        use=[i for i in active if i<limit]
        if not use:continue
        def vector(xx):
            return np.concatenate([(d*r[-1][:,None]).ravel() for d,r in zip(residual(xx,train),train)])
        converged=False
        for n in range(30):
            if cancel():raise ValueError("CANCELLED")
            it+=1
            progress((stage+n/30)/4)
            pose_fit(x,train)
            d=vector(x)
            J=np.stack([(vector(x+e*.001)-vector(x-e*.001))/.002 for e in np.eye(len(x))[use]],axis=1)
            weights=np.minimum(1,.018/np.maximum(abs(d),1e-9))
            reg=2e-5
            step=np.linalg.solve(J.T@(weights[:,None]*J)+np.eye(len(use))*(reg+1e-6),
                                 -J.T@(weights*d)-reg*(x[use]-basis.start[use]))
            def cost(xx):
                e=abs(vector(xx))
                return np.where(e<.018,e**2,.036*e-.018**2).sum()+reg*np.sum((xx-basis.start)**2)
            before=cost(x)
            # MPFB uses distinct positive and negative shapes. Search across the
            # kink at zero before accepting a one-sided local minimum.
            if n in (0,5,15):
                for i in use:
                    candidate=x.copy()
                    sign=-1 if x[i]>0 else 1
                    candidate[i]=0
                    zero=vector(candidate)
                    candidate[i]=sign
                    direction=vector(candidate)-zero
                    candidate[i]=sign*np.clip(-(zero@direction)/(direction@direction+reg),0,1)
                    if cost(candidate)<before:
                        x=candidate
                        before=cost(x)
                continue
            for amount in (1,.5,.25,.125,.0625):
                new=x.copy()
                new[use]=np.clip(x[use]+amount*step,-1,1)
                if cost(new)<before:break
            else:
                converged=np.linalg.norm(step)<.01 or np.allclose(new,x)
                break
            change=np.linalg.norm(new-x)
            x=new
            if change<.001 or before-cost(x)<1e-9:
                converged=True
                break
    pose_fit(x,records)
    result=stats(records)
    def score(report,group):
        a=[v["median"] for k,z in report.items() if role(k)==group for v in z.values()]
        return float(np.median(a)) if a else None
    warn=["TARGET_MISSING "+k for k in set(basis.missing)]
    if omitted or len(session.views)<session.meta["profile"]:warn.append("Partial coverage")
    approved=converged
    for group in ("neutral","holdout"):
        old,new=score(initial,group),score(result,group)
        if new is not None and (new>old+.001 or new>.08):
            warn.append("Check "+group)
            approved=False
    return dict(schema_version=1,base_mesh_sha256=basis.sha,catalog_sha256=sha256_file(CAT),
        target_refs=basis.targets,parameters={CONTROLS[i]:float(x[i]) for i in active},
        bounds=[-1,1],before=initial,view_residuals=result,coverage={k:session.coverage(k) for k in session.views},
        nme=score(result,"neutral"),holdout_nme=score(result,"holdout"),
        poses={k:pose.tolist() for k,idx,screen,width,K,pose,w in records},
        iterations=it,duration_ms=round((time.monotonic()-begin)*1000),omitted=omitted,
        scale_status="relative",warnings=warn,fit_status="review" if approved else "unresolved",
        source_revision=session.meta["neutral_revision"],result_revision=None)

def wait(core,job,cancel=lambda:False):
    while True:
        info=core.wait_job(job,.2)
        if info["state"]=="succeeded":return info
        if info["state"] in ("failed","cancelled"):raise RuntimeError(str(info["error"] or "CANCELLED"))
        if cancel():core.cancel_job(job)

def character_basis(core,ref):
    from character_core.backend.discovery import check_mpfb,mpfb_dir
    from character_core.project import Project
    require(check_mpfb(full=True)["status"]=="ok","TARGET_MISSING")
    doc=core.open_project(ref)
    require(doc["expression"]["id"]=="neutral" and doc["pose"]=="rest","Use a neutral character")
    path=Project.open(Path(doc["path"])).revision_files(doc["revision"])["mesh.npz"]
    with zipfile.ZipFile(path) as z:
        require(z.getinfo("master.npy").file_size<1024**2,"RESOURCE_LIMIT")
        with z.open("master.npy") as f:
            require(np.lib.format.read_magic(f)==(1,0),"Invalid mesh")
            shape,_,dtype=np.lib.format.read_array_header_1_0(f)
            require(shape==(19158,3) and dtype==np.float32,"RIG_MISMATCH")
    with np.load(path,allow_pickle=False) as mesh:
        master=mesh["master"][:,[0,2,1]]*[10,10,-10]
    return Basis(mpfb_dir(),master,doc["controls"]),doc

def fit_character(session,core,ref,partial=False,cancel=lambda:False,progress=lambda n:None):
    basis,doc=character_basis(core,ref)
    report=measure(session,basis,partial,cancel,progress)
    from .mesh import prepare
    from character_core.backend.discovery import mpfb_dir
    basis.preview=prepare(mpfb_dir(),basis.master,basis.start)
    report.update(character_id=doc["project_id"],expected_revision=doc["revision"])
    session.fit=report
    session.meta.update(state="review",topology_fingerprint=basis.sha)
    return basis

def apply(session,core,ref,cancel=lambda:False):
    result=session.fit
    doc=core.open_project(ref)
    require(result and result["fit_status"]=="review" and result["source_revision"]==session.meta["neutral_revision"]
            and result["character_id"]==doc["project_id"] and result["expected_revision"]==doc["revision"],"PROJECT_CONFLICT")
    changes=result["parameters"]
    allowed={c["id"] for c in core.list_controls(ref) if c["available"]} & set(CONTROLS)
    require(changes and changes.keys()<=allowed and result["catalog_sha256"]==sha256_file(CAT),"TARGET_MISSING")
    if cancel():raise ValueError("CANCELLED")
    wait(core,core.set_controls(ref,changes,doc["revision"]),cancel)
    after=core.open_project(ref)
    require(after["revision"]==doc["revision"]+1,"PROJECT_CONFLICT")
    result.update(result_revision=after["revision"],fit_status="applied")
    session.calibration=None
    session.meta.update(state="applied",calibration_id=None)
    return after
