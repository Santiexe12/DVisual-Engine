"""Compact recordings. Raw RGB, voice and face landmarks are never recorded."""
import copy,uuid,tempfile
from pathlib import Path
import numpy as np
from ..facial.contracts import empty_track,calibrate_filter,require,OBSERVED,NO_FACE
from ..facial.project import Project
from ..tracking.association import HandAssociator
from ..reconstruction.skeleton import FINGERS,SIDES,INDEX,pack
from ..reconstruction.orientation import to_matrix,axis_angle
from ..animation.data import canonical,save_npz
from ..paths import write_json,sha256_json

def finger_angles(world):
    p=world[...,1:,:].reshape(*world.shape[:-2],5,4,3)
    vectors=np.diff(p,axis=-2,prepend=np.broadcast_to(world[...,None,:1,:],p[...,:1,:].shape))
    unit=vectors/np.maximum(np.linalg.norm(vectors,axis=-1,keepdims=True),1e-8)
    angles=np.arccos(np.clip((unit[...,1:,:]*unit[...,:-1,:]).sum(-1),-1,1))
    across=world[...,5,:]-world[...,17,:]
    along=world[...,9,:]-world[...,0,:]
    norm=np.cross(across,along)
    norm/=np.maximum(np.linalg.norm(norm,axis=-1,keepdims=True),1e-8)
    spread=np.arctan2((np.cross(unit[...,0,:],unit[...,1,:])*norm[...,None,:]).sum(-1),
                      (unit[...,0,:]*unit[...,1,:]).sum(-1))
    return angles,spread

class Take:
    def __init__(self,revision,rig=None,models=None,anatomical=False):
        from .spool import Rows
        self.rows=Rows()
        self.revision=revision
        self.fingerprint=sha256_json(rig) if rig else None
        self.models=models or {}
        self.assoc=None
        self.anatomical=anatomical

    def record(self,p):
        require(len(self.rows)<36000,"RESOURCE_LIMIT")
        require(not self.rows or p.t_ns>self.rows[-1][0],"Invalid PTS")
        size=p.rgb.shape[1::-1]
        if self.assoc is None:self.assoc=HandAssociator(size,self.anatomical,True)
        require(np.array_equal(self.assoc.size,size),"Resolution changed")
        t=p.t_ns/1e9
        det=self.assoc.deduplicate(p.hands) if p.count<=1 else []
        assigned=self.assoc.assign(det,None,False,t)
        xy=np.zeros((2,21,2),np.float32)
        world=np.zeros((2,21,3),np.float32)
        q=np.zeros(2,np.float32)
        for side,item in enumerate(assigned):
            if not item:continue
            h=item[0]
            if (h.score<.65 or self.assoc.side_of_label(h.label)!=side or
                not np.isfinite(h.world).all() or not np.isfinite(h.xy).all() or
                np.linalg.norm(h.world[0]-h.world[9])<1e-5):
                assigned[side]=None
                continue
            xy[side]=h.xy*size
            world[side]=h.world-h.world[0]
            q[side]=h.score
        self.assoc.commit(assigned,t)
        self.rows.append((p.t_ns,p.scores if p.count==1 else None,p.quat if p.count==1 else None,xy,world,q,p.gap))

    def finish(self,neutral=2):
        require(self.rows and 2<=neutral<=3,"Need 2–3 seconds of neutral")
        count=len(self.rows)
        times=np.empty(count,np.int64)
        channels={}
        skipped=0
        for i,row in enumerate(self.rows):
            times[i]=row[0]-self.rows[0][0]
            for channel in row[1] or {}:channels[channel]=True
            skipped+=row[6]
        names=tuple(channels)
        require(names,"No facial channels")
        raw=empty_track(times,names)
        xy=np.empty((count,2,21,2),np.float32)
        world=np.empty((count,2,21,3),np.float32)
        q=np.empty((count,2),np.float32)
        for i,(_,scores,quat,x,w,quality,_) in enumerate(self.rows):
            xy[i],world[i],q[i]=x,w,quality
            if not scores:
                raw.flags[i]=NO_FACE
                continue
            for j,k in enumerate(names):
                if k in scores:
                    raw.weights[i,j]=scores[k]
                    raw.state[i,j]=OBSERVED
                    raw.confidence[i,j]=1
            if quat is not None:
                raw.head_quat_xyzw[i]=quat
                raw.head_valid[i]=True
        raw.metadata=dict(models=self.models,calibrated=False,resolution=self.assoc.size.tolist(),
                          skipped=skipped,source_mirrored=False)
        track=calibrate_filter(copy.deepcopy(raw),neutral)
        peaks={}
        mask=times<=neutral*1e9
        for j,name in enumerate(names):
            valid=(~mask)&(track.state[:,j]==OBSERVED)
            if valid.sum()<3 or name=="_neutral":continue
            peak=float(np.quantile(track.weights[valid,j],.98))
            if peak>=.12:
                peaks[name]=peak
                track.weights[:,j]=np.clip(track.weights[:,j]/peak,0,1)
        self.rows.close()
        valid=q>0
        angles,spread=finger_angles(world)
        flex=np.zeros_like(angles)
        abduction=np.zeros_like(spread)
        mapped=[]
        for side in (0,1):
            ok=mask&valid[:,side]
            if ok.sum()<3:continue
            mapped.append("LR"[side])
            delta=angles[:,side]-np.median(angles[ok,side],axis=0)
            lateral=spread[:,side]-np.median(spread[ok,side],axis=0)
            for i in np.flatnonzero(valid[:,side]):
                flex[i,side]=np.clip(delta[i],0,1.65)
                abduction[i,side]=np.clip(lateral[i],-.4,.4)
                if i and valid[i-1,side] and times[i]-times[i-1]<160000000:
                    a=1-np.exp(-(times[i]-times[i-1])/45000000)
                    for arr in (flex,abduction):
                        arr[i,side]=arr[i-1,side]*(1-a)+a*arr[i,side]
        self.calibration=dict(schema_version=1,calibration_id=str(uuid.uuid4()),identity_revision=self.revision,
            anatomical_labels=self.anatomical,rig_fingerprint=self.fingerprint,models=self.models,channels=list(names),ranges=peaks,
            neutral=track.metadata["neutral_baseline"],hand_sides=mapped,neutral_samples=int(mask.sum()),
            lost=int((raw.flags==NO_FACE).sum()),head_space=track.metadata["head_space"])
        track.metadata.update(calibrated=True,calibration_id=self.calibration["calibration_id"])
        self.raw,self.track=raw.validate(),track.validate()
        self.hands=dict(times_ns=times,points2d=xy,hand_local_xyz=world,quality=q,
            point_valid=np.repeat(valid[:,:,None],21,axis=2),state=valid.astype(np.uint8),
            handedness=np.array(["L","R"]),flexion_rad=flex,abduction_rad=abduction,
            coordinates=np.array("unmirrored px; local wrist-relative MediaPipe xyz"))
        return self

    def save(self,directory):
        root=Path(directory)
        root.mkdir(exist_ok=False,parents=True)
        self.raw.save(root/"raw.npz")
        self.track.save(root/"track.npz")
        save_npz(root/"hands.npz",self.hands)
        write_json(root/"calibration.json",self.calibration)
        project=Project.create(root/"Facial")
        state=project.state()
        for key,path in (("raw_track","raw.npz"),("track","track.npz")):
            state["assets"][key]=project.put(root/path)
        project.commit(state)
        return project

    def animate(self,body):
        """Apply onto an existing canonical take, preserving root and unsupported joints."""
        src=canonical(body)
        local=to_matrix(src["local_quat_xyzw"])
        state=src["joint_state"].copy()
        times=self.track.times_ns/1e9
        for i,t in enumerate(src["times_s"]):
            n=np.searchsorted(times,t)
            if n==len(times):break
            if n and t-times[n-1]<times[n]-t:n-=1
            if abs(times[n]-t)>.08:continue
            for side,prefix in enumerate(SIDES):
                if "LR"[side] not in self.calibration["hand_sides"] or not self.hands["state"][n,side]:continue
                for f,name in enumerate(FINGERS):
                    for j,a in enumerate(self.hands["flexion_rad"][n,side,f]):
                        idx=INDEX[f"{prefix}_{name}_{j+1}"]
                        local[i,idx]=axis_angle(np.array([0.,0.,2*side-1]),a)
                        if not j:
                            local[i,idx]=axis_angle(np.array([0.,1.,0.]),self.hands["abduction_rad"][n,side,f])@local[i,idx]
                        state[i,idx]=OBSERVED
        out=pack(local,src["root_position_m"],src["rest_offsets_m"],state)
        return dict(out,times_s=src["times_s"],origin_ns=src["origin_ns"])
