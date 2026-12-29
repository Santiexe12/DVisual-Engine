"""CPU preview of the actual hm08 skin in model space, before and after fit."""
import gzip
import numpy as np
from .fit import CONTROLS,IDS

def prepare(root,master,start):
    from character_core.generation.controls import defaults,recipe
    faces=[]
    body=False
    with (root/"data/3dobjs/base.obj").open() as stream:
        for line in stream:
            if line.startswith("g "):body=line.strip()=="g body"
            elif body and line.startswith("f "):
                v=[int(p.split("/")[0])-1 for p in line.split()[1:]]
                faces.extend([[v[0],v[j],v[j+1]] for j in range(1,len(v)-1)])
    centered=master-master[IDS].mean(0)
    faces=np.array(faces)
    faces=faces[np.min(centered[faces,1],axis=1)>-1.12]
    indices,remap=np.unique(faces.ravel(),return_inverse=True)
    deltas=np.zeros((2,len(start),len(indices),3),np.float32)
    lookup={idx:i for i,idx in enumerate(indices)}
    for j,key in enumerate(CONTROLS):
        for sign in (-1,1):
            for name,_ in recipe({**defaults(),key:sign})["targets"]:
                path=root/"data/targets"/name
                if not path.is_file():continue
                with gzip.open(path,"rt") as stream:
                    for line in stream:
                        if not line.strip() or line.startswith("#"):continue
                        idx,*xyz=line.split()
                        if int(idx) in lookup:deltas[int(sign>0),j,lookup[int(idx)]]+=np.array(xyz,float)
    def offset(x):
        return np.einsum("ij,ijkl->kl",np.stack([np.maximum(-x,0),np.maximum(x,0)]),deltas)
    initial=centered[indices]
    base=initial-offset(start)
    return lambda values:(initial,base+offset(values),remap.reshape(-1,3))

def render(mesh,values,angle):
    import cv2
    before,after,faces=mesh(values)
    canvas=np.full((680,800,3),[18,26,36],np.uint8)
    for col,p in enumerate((before,after)):
        for row,deg in enumerate((angle,angle+75)):
            a=np.radians(deg)
            c,s=np.cos(a),np.sin(a)
            v=p@np.array([[c,0,-s],[0,-1,0],[s,0,c]])
            v[:,0]-=(v[:,0].max()+v[:,0].min())*.5
            t=v[faces]
            normal=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
            normal/=np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1e-9)
            lit=np.maximum(normal@np.array([.4,.4,-.8]),0)
            colors=(np.array([210,218,229])[None,:]*(.34+.66*lit[:,None])).astype(int)
            pts=np.rint(t[:,:,:2]*129+[200+400*col,180+340*row]).astype(np.int32)
            for i in np.argsort(t[:,:,2].mean(1)):
                if normal[i,2]<0:cv2.fillConvexPoly(canvas,pts[i],colors[i].tolist())
    return canvas
