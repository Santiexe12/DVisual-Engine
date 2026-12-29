"""Optional live overlay using real hm08 expression units, never a static image."""
import gzip
import numpy as np
from ..facial.rig import CHARACTER,normalized
from ..reconstruction.orientation import to_matrix
from .fit import character_basis,IDS

def prepare(core,ref):
    from character_core.generation.expressions import resolve,EXPRESSIONS
    from character_core.generation.controls import recipe
    from character_core.backend.discovery import mpfb_dir
    basis,doc=character_basis(core,ref)
    root=mpfb_dir()/"data"
    head=set()
    with (root/"3dobjs/base.obj").open() as stream:
        body=False
        for line in stream:
            if line.startswith("g "):body=line.strip()=="g body"
            elif body and line.startswith("f "):head.update(int(p.split("/")[0])-1 for p in line.split()[1:])
    full=basis.master-basis.master[IDS].mean(0)
    ids=np.array([i for i in sorted(head) if full[i,1]>-1.1])
    lookup={idx:i for i,idx in enumerate(ids)}
    mix=recipe(doc["controls"])["macro"]["race"]
    morphs=[]
    for key in EXPRESSIONS:
        if key=="neutral":continue
        delta=np.zeros((len(ids),3))
        for name,weight in resolve(dict(id=key),mix):
            with gzip.open(root/"targets"/name,"rt") as stream:
                for line in stream:
                    if not line.strip() or line.startswith("#"):continue
                    ix,*xyz=line.split()
                    if int(ix) in lookup:delta[lookup[int(ix)]]+=weight*np.array(xyz,float)
        if np.any(delta):morphs.append((CHARACTER[normalized(key)][0],delta))
    return Live(full[ids],morphs,doc["revision"])

class Live:
    def __init__(self,base,morphs,revision):
        self.base,self.morphs,self.revision=base,morphs,revision
        self.start=None
        self.origin=None
        self.samples=[]

    def draw(self,p):
        import cv2
        frame=np.full((230,285,3),[17,23,31],np.uint8)
        if p.count!=1 or not p.scores or p.quat is None:
            cv2.putText(frame,"LOST",(100,114),0,.6,(250,200,120))
            return frame
        if self.start is None:self.start=p.t_ns
        if p.t_ns-self.start<2000000000 or len(self.samples)<3:
            self.samples.append((p.scores,p.quat))
            cv2.putText(frame,"Neutral  2 s",(65,114),0,.6,(190,220,240))
            return frame
        if self.origin is None:
            self.origin={k:np.median([s[k] for s,q in self.samples]) for k in p.scores}
            q=np.median([q for s,q in self.samples],axis=0)
            self.rot=to_matrix(q/np.linalg.norm(q))
        points=self.base.copy()
        for channels,delta in self.morphs:
            values=[np.clip((p.scores[k]-self.origin[k])/max(.15,1-self.origin[k]),0,1) for k in channels if k in p.scores]
            if values:points+=max(values)*delta
        points=points@(to_matrix(p.quat)@self.rot.T).T
        x,y=np.rint(points[:,:2]*[78,-78]+[143,123]).astype(int).T
        valid=(x>=0)&(x<285)&(y>=0)&(y<230)&(points[:,2]>-.4)
        frame[y[valid],x[valid]]=[146,228,214]
        for h in p.hands:
            hand=np.rint(h.xy*[284,229]).astype(np.int32)
            for i in range(1,21,4):
                cv2.polylines(frame,[hand[[0,i,i+1,i+2,i+3]]],False,(255,194,108),1,cv2.LINE_AA)
        return frame
