"""Optional editable hm08 UV layer. Non-observed pixels are transparent."""
import numpy as np
from PIL import Image
from ..facial.contracts import require
from .fit import projection,camera,IDS
from .views import role

def layer(session,core,ref,path,size=1024,cancel=lambda:False):
    import cv2
    from character_core.backend.discovery import mpfb_dir
    from character_core.project import Project
    from .fit import character_basis
    require(size in (1024,2048) and not path.exists(),"Invalid output")
    report=session.fit
    require(session.meta["profile"]==20 and report and report["fit_status"]=="applied","Apply detailed fit first")
    _,doc=character_basis(core,ref)
    require(doc["project_id"]==report["character_id"] and doc["revision"]==report["result_revision"],"PROJECT_CONFLICT")
    with np.load(Project.open(ref).revision_files(doc["revision"])["mesh.npz"],allow_pickle=False) as z:
        mesh=z["master"][:,[0,2,1]]*[10,10,-10]
    mesh-=mesh[IDS].mean(0)
    uv=[]
    faces=[]
    body=False
    with (mpfb_dir()/"data/3dobjs/base.obj").open() as f:
        for line in f:
            if line.startswith("vt "):
                u,v=map(float,line.split()[1:3])
                uv.append((u*(size-1),(1-v)*(size-1)))
            elif line.startswith("g "):body=line.strip()=="g body"
            elif line.startswith("f ") and body:
                face=[tuple(int(a)-1 for a in p.split("/")[:2]) for p in line.split()[1:]]
                for j in range(1,len(face)-1):faces.append([face[0],face[j],face[j+1]])
    vi,ti=np.array(faces).transpose(2,0,1)
    tris=mesh[vi]
    centers=tris.mean(1)
    # Conservative front skin; remove scalp, neck and back of head.
    m=(np.abs(centers[:,0])<.72)&(centers[:,1]>-.98)&(centers[:,1]<.78)&(centers[:,2]>-.22)
    vi,ti=vi[m],ti[m]
    samples=[]
    for ids,tex in zip(vi,np.array(uv)[ti]):
        if cancel():raise ValueError("CANCELLED")
        x,y=np.floor(tex.min(0)).astype(int)
        a,b=np.ceil(tex.max(0)).astype(int)
        matrix=np.vstack([tex.T,np.ones(3)])
        if abs(np.linalg.det(matrix))<1e-5 or (a-x)*(b-y)>size*size//100:continue
        yy,xx=np.mgrid[y:b+1,x:a+1]
        ij=np.vstack([xx.ravel(),yy.ravel(),np.ones(xx.size)])
        weights=np.linalg.solve(matrix,ij)
        inside=(weights>=-1e-6).all(0)
        xyz=weights[:,inside].T@mesh[ids]
        normal=np.cross(mesh[ids[1]]-mesh[ids[0]],mesh[ids[2]]-mesh[ids[0]])
        normal/=max(np.linalg.norm(normal),1e-8)
        samples.append(np.c_[ij[:2,inside].T,xyz,np.broadcast_to(normal,xyz.shape)])
    require(samples,"No UV samples")
    values=np.concatenate(samples)
    xy=values[:,:2].astype(int)
    color=np.zeros((len(xy),3))
    summed=np.zeros(len(xy))
    reference=None
    for k,pose in report["poses"].items():
        if cancel():raise ValueError("CANCELLED")
        if k not in session.frames or role(k)!="neutral":continue
        view=session.views[k]
        pts=session.points(k)
        if not all(p in pts for p in ("outerEye.L","outerEye.R","corner.L","corner.R","chin","forehead","cheek.L","cheek.R")):continue
        rgb=session.frames[k]
        mask=np.zeros(rgb.shape[:2],np.uint8)
        width=np.linalg.norm(np.subtract(pts["cheek.L"],pts["cheek.R"]))
        hull=cv2.convexHull(np.array([p for a,p in pts.items() if not a.startswith(("ear","hair"))],np.int32))
        cv2.fillConvexPoly(mask,hull,255)
        for names in (("outerEye.L","innerEye.L"),("outerEye.R","innerEye.R"),("corner.L","corner.R")):
            if not all(p in pts for p in names):
                mask[:]=0
                break
            p,q=map(lambda a:np.array(pts[a]),names)
            cv2.ellipse(mask,tuple(((p+q)/2).astype(int)),(int(np.linalg.norm(p-q)*.7),int(width*.09)),0,0,360,0,-1)
        if not mask.any():continue
        fade=cv2.distanceTransform(mask,cv2.DIST_L2,3)
        uv_xy=projection(values[:,2:5],np.array(pose),camera(view)).astype(np.float32)
        px=np.rint(uv_xy).astype(int)
        x=np.clip(px[:,0],0,rgb.shape[1]-1)
        y=np.clip(px[:,1],0,rgb.shape[0]-1)
        w=np.clip(fade[y,x]/max(1,width*.04),0,1)
        w*=np.clip(-(values[:,5:]@cv2.Rodrigues(np.array(pose[:3]))[0][2]),0,1)**3
        w[(px[:,0]!=x)|(px[:,1]!=y)]=0
        sample=rgb[y,x].astype(float)
        if not (w>.25).any():continue
        white=np.median(sample[w>.25],axis=0)
        if reference is None:reference=white
        color+=w[:,None]*sample*np.clip(reference/np.maximum(white,1),.75,1.33)
        summed+=w
    require(summed.max()>.1,"No usable texture views")
    layer=np.zeros((size,size,4),np.uint8)
    layer[xy[:,1],xy[:,0],:3]=np.clip(color/np.maximum(summed[:,None],1e-6),0,255)
    layer[xy[:,1],xy[:,0],3]=np.clip(summed*255,0,255)
    from ..paths import atomic_open
    with atomic_open(path,"wb") as f:Image.fromarray(layer).save(f,"PNG")
    return path
