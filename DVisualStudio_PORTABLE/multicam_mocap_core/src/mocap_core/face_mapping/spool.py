"""Private temporary numerical blocks; no RGB or audio in the spool."""
import tempfile
from pathlib import Path
import numpy as np

class Rows:
    def __init__(self,size=512):
        self.block=size
        self.pending=[]
        self.files=[]
        self.root=None
        self.first=self.last=None

    def __len__(self):
        return len(self.files)*self.block+len(self.pending)

    def __getitem__(self,index):
        if index==0:return self.first
        if index==-1:return self.last
        raise IndexError(index)

    def append(self,row):
        if not self.first:self.first=row
        self.last=row
        self.pending.append(row)
        if len(self.pending)==self.block:
            if self.root is None:self.root=tempfile.TemporaryDirectory(prefix="dv-take-")
            path=Path(self.root.name)/f"{len(self.files)}.npz"
            names=tuple(dict.fromkeys(k for r in self.pending for k in r[1] or {}))
            np.savez(path,t=np.array([r[0] for r in self.pending],np.int64),
                names=np.array(names,dtype="U128"),
                weights=np.array([[(r[1] or {}).get(k,-1) for k in names] for r in self.pending],np.float32),
                rotations=np.array([r[2] if r[2] is not None else [0,0,0,0] for r in self.pending],np.float32),
                xy=np.stack([r[3] for r in self.pending]),world=np.stack([r[4] for r in self.pending]),
                quality=np.stack([r[5] for r in self.pending]),gap=np.array([r[6] for r in self.pending]))
            self.files.append(path)
            self.pending.clear()

    def __iter__(self):
        for path in self.files:
            with np.load(path,allow_pickle=False) as archive:
                names=archive["names"].tolist()
                arrays=[archive[k] for k in ("t","weights","rotations","xy","world","quality","gap")]
            for t,w,q,xy,world,quality,gap in zip(*arrays):
                scores={k:float(v) for k,v in zip(names,w) if v>=0}
                yield int(t),scores or None,q if q.any() else None,xy,world,quality,int(gap)
        yield from self.pending

    def close(self):
        if self.root:self.root.cleanup()
        self.files.clear()
        self.pending.clear()
        self.first=self.last=None
