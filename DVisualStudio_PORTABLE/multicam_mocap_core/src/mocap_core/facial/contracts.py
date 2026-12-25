"""Version 1 facial curves, bounded numerical storage and temporal operations."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import json
import zipfile
import numpy as np

from ..paths import atomic_open, write_json

VERSION = 1
MAX_FRAMES = 120_000
MAX_CHANNELS = 256
MAX_DURATION_NS = 3_600_000_000_000
MAX_NPZ_BYTES = 256 * 1024**2
LOST, OBSERVED, INTERPOLATED, AUTHORED = 0, 1, 2, 3
NO_FACE, DARK, OUTSIDE, SMALL, LANDMARK_INVALID = 1, 2, 4, 8, 16

class FacialError(ValueError):
    """Recoverable input, dependency or processing error."""

def require(condition, message):
    if not condition:
        raise FacialError(message)

def read_json(path, limit=16*1024**2):
    path = Path(path)
    require(path.is_file() and path.stat().st_size <= limit, f"JSON ausente/demasiado grande: {path.name}")
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, "Clave JSON duplicada")
            result[k] = v
        return result
    def invalid(value):
        raise FacialError(f"Número JSON inválido: {value}")
    try:
        def finite(v):
            x=float(v);require(np.isfinite(x),"Número JSON no finito");return x
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs, parse_constant=invalid,parse_float=finite)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise FacialError(f"JSON inválido: {path.name}") from exc

def fps_fraction(value):
    try:
        rate = Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise FacialError("FPS racional inválido") from exc
    require(1 <= rate <= 120 and rate.denominator <= 100_000, "FPS fuera de rango")
    return rate

def output_times(duration_ns, fps):
    rate = fps_fraction(fps)
    count = int(round(Fraction(int(duration_ns)*rate.numerator, 10**9*rate.denominator)))+1
    require(1 <= count <= MAX_FRAMES and 0 <= duration_ns <= MAX_DURATION_NS, "Duración/número de frames excedido")
    return np.array([round(Fraction(i*10**9*rate.denominator, rate.numerator)) for i in range(count)], np.int64)

@dataclass
class Track:
    times_ns: np.ndarray
    channels: tuple[str, ...]
    weights: np.ndarray
    confidence: np.ndarray
    state: np.ndarray
    flags: np.ndarray
    head_quat_xyzw: np.ndarray
    head_valid: np.ndarray
    landmarks: np.ndarray | None = None
    metadata: dict | None = None

    def validate(self):
        n, c = len(self.times_ns), len(self.channels)
        require(1 <= n <= MAX_FRAMES and 0 <= c <= MAX_CHANNELS, "Número de frames/canales fuera de rango")
        require(all(isinstance(s, str) and 0 < len(s) <= 128 for s in self.channels)
                and len(set(self.channels)) == c, "Nombres de canal inválidos o duplicados")
        def arr(a, dtype, shape):
            require(isinstance(a, np.ndarray) and a.dtype == np.dtype(dtype) and a.shape == shape,
                    f"Array inválido; esperado {dtype} {shape}")
            require(np.isfinite(a).all(), "Array no finito")
        arr(self.times_ns, "int64", (n,))
        require(0 <= self.times_ns[0] <= self.times_ns[-1] <= MAX_DURATION_NS and
                (np.diff(self.times_ns)>0).all(), "Timestamps no crecientes o fuera de rango")
        arr(self.weights, "float32", (n,c)); arr(self.confidence, "float32", (n,c))
        arr(self.state, "uint8", (n,c)); arr(self.flags, "uint8", (n,))
        require(((0<=self.weights)&(self.weights<=1)).all() and
                ((0<=self.confidence)&(self.confidence<=1)).all() and (self.state<=AUTHORED).all(),
                "Peso/confianza/estado fuera de rango")
        require((self.confidence[self.state==LOST]==0).all() and (self.weights[self.state==LOST]==0).all(),
                "Lost debe almacenar cero con confianza cero (no es una actuación)")
        arr(self.head_quat_xyzw, "float32", (n,4)); arr(self.head_valid, "bool", (n,))
        require(np.allclose(np.linalg.norm(self.head_quat_xyzw, axis=1), 1, atol=1e-4),
                "Cuaternión no unitario")
        if self.landmarks is not None:
            require(self.landmarks.ndim==3 and 1<=self.landmarks.shape[1]<=512 and
                    self.landmarks.nbytes<=MAX_NPZ_BYTES//2, "Landmarks fuera de rango")
            arr(self.landmarks, "float32", (n,self.landmarks.shape[1],3))
        require(isinstance(self.metadata or {}, dict), "Metadata inválida")
        try: json.dumps(self.metadata or {},allow_nan=False)
        except (TypeError,ValueError,RecursionError) as exc: raise FacialError("Metadata inválida") from exc
        return self

    def save(self, path):
        self.validate()
        path=Path(path)
        names = ("times_ns","weights","confidence","state","flags","head_quat_xyzw","head_valid","landmarks")
        values = {k:getattr(self,k) for k in names if getattr(self,k) is not None}
        values["channels"] = np.asarray(self.channels, dtype="U128")
        encoded=json.dumps({"schema":VERSION,"metadata":self.metadata or {}}, ensure_ascii=False, allow_nan=False).encode("utf-8")
        require(len(encoded)<=1_000_000, "Metadata demasiado grande")
        values["metadata_json"] = np.frombuffer(encoded, dtype=np.uint8)
        require(sum(a.nbytes for a in values.values())+4096 <= MAX_NPZ_BYTES, "Pista demasiado grande")
        with atomic_open(path, "wb") as stream:
            np.savez_compressed(stream, **values)

    @classmethod
    def load(cls,path):
        required={"times_ns","channels","weights","confidence","state","flags","head_quat_xyzw","head_valid","metadata_json"}
        try:
            with zipfile.ZipFile(path) as z:
                names=z.namelist()
                require(len(names)==len(set(names)) and all(x.endswith(".npy") for x in names), "NPZ inválido")
                keys={x[:-4] for x in names}
                require(required <= keys <= required|{"landmarks"}, "Arrays inesperados")
                require(sum(x.file_size for x in z.infolist())<=MAX_NPZ_BYTES, "NPZ demasiado grande")
                # Check header dimensions and payload before np.load allocates.
                for name in names:
                    with z.open(name) as f:
                        version=np.lib.format.read_magic(f)
                        require(version in ((1,0),(2,0)), "Versión NPY no admitida")
                        reader=np.lib.format.read_array_header_1_0 if version==(1,0) else np.lib.format.read_array_header_2_0
                        shape, _, dtype=reader(f, max_header_size=8192)
                        import math
                        require(not dtype.hasobject and dtype.itemsize*math.prod(shape)==z.getinfo(name).file_size-f.tell(),
                                "Tamaño/dtype NPY inválido")
            with np.load(path,allow_pickle=False,max_header_size=8192) as data:
                ch=data["channels"]; meta=data["metadata_json"]
                require(ch.ndim==1 and ch.dtype.kind=="U" and ch.dtype.itemsize<=512 and ch.size<=MAX_CHANNELS and
                        meta.dtype==np.uint8 and meta.ndim==1 and meta.size<=1_000_000,"Cabecera de pista inválida")
                desc=json.loads(meta.tobytes().decode("utf-8"))
                require(desc["schema"]==VERSION, "Versión de pista no admitida")
                return cls(data["times_ns"],tuple(ch.tolist()),data["weights"],data["confidence"],data["state"],
                           data["flags"],data["head_quat_xyzw"],data["head_valid"],
                           data["landmarks"] if "landmarks" in data else None,desc["metadata"]).validate()
        except (OSError, KeyError, TypeError, UnicodeError, zipfile.BadZipFile, EOFError, ValueError) as exc:
            if isinstance(exc,FacialError): raise
            raise FacialError(f"Pista inválida: {exc}") from exc

def empty_track(times, channels=()):
    times=np.asarray(times,np.int64); n,c=len(times),len(channels)
    return Track(times,tuple(channels),np.zeros((n,c),np.float32),np.zeros((n,c),np.float32),
                 np.zeros((n,c),np.uint8),np.zeros(n,np.uint8),
                 np.tile(np.array([0,0,0,1],np.float32),(n,1)),np.zeros(n,bool))

def stabilize_quaternions(quats, valid):
    last=None
    for i in np.flatnonzero(valid):
        if last is not None and np.dot(quats[last],quats[i])<0: quats[i]*=-1
        last=i

def calibrate_filter(track, neutral_s=2.0, max_gap_s=.16):
    """Neutral baseline, time-aware EMA; preserve rapid eye/lip changes; no long-gap fill."""
    track.validate()
    require(1<=neutral_s<=3 and 0<=max_gap_s<=.25,"Calibración 1–3 s; hueco máximo 250 ms")
    t=track.times_ns; w=track.weights; st=track.state; conf=track.confidence
    require(t[-1]-t[0]>=neutral_s*1e9, "Grabación demasiado corta para calibrar")
    baseline=[]
    for j,name in enumerate(track.channels):
        good=(t-t[0]<=neutral_s*1e9)&(st[:,j]==OBSERVED)
        require(good.sum()>=3 and good.sum()>=.6*np.sum(t-t[0]<=neutral_s*1e9),
                "Neutral insuficiente: mantenga la cara visible e iluminada")
        base=float(np.median(w[good,j])); baseline.append(base)
        observed=st[:,j]==OBSERVED
        w[observed,j]=np.clip((w[observed,j]-base)/max(.15,1-base),0,1)
        valid=np.flatnonzero(observed)
        for a,b in zip(valid[:-1],valid[1:]):
            if b>a+1 and t[b]-t[a]<=max_gap_s*1e9:
                x=(t[a+1:b]-t[a])/(t[b]-t[a]); w[a+1:b,j]=w[a,j]+x*(w[b,j]-w[a,j])
                st[a+1:b,j]=INTERPOLATED; conf[a+1:b,j]=.5*min(conf[a,j],conf[b,j])
        tau=.022 if name.lower().startswith(("eye","mouth","jaw")) else .075
        for i in range(1,len(t)):
            dt=(t[i]-t[i-1])/1e9
            if st[i,j] and st[i-1,j] and dt<=max_gap_s:
                delta=abs(float(w[i,j]-w[i-1,j]))
                alpha=1-np.exp(-dt/(tau/(1+8*delta)))
                w[i,j]=w[i-1,j]+alpha*(w[i,j]-w[i-1,j])
    stabilize_quaternions(track.head_quat_xyzw,track.head_valid)
    # Head orientation relative to median neutral rotation; no camera translation applied.
    good=(t-t[0]<=neutral_s*1e9)&track.head_valid
    if good.any():
        ref=np.median(track.head_quat_xyzw[good],axis=0); ref/=np.linalg.norm(ref)
        v=-ref[:3]; s=ref[3]
        q=track.head_quat_xyzw[track.head_valid]; u=q[:,:3]; r=q[:,3]
        rel=np.c_[s*u+r[:,None]*v+np.cross(v,u), s*r-u@v]
        rel/=np.linalg.norm(rel,axis=1)[:,None]
        track.head_quat_xyzw[track.head_valid]=rel
        for a,b in zip(np.flatnonzero(track.head_valid)[:-1],np.flatnonzero(track.head_valid)[1:]):
            if b==a+1 and t[b]-t[a]<=max_gap_s*1e9:
                alpha=1-np.exp(-(t[b]-t[a])/1e9/.06)
                q=(1-alpha)*track.head_quat_xyzw[a]+alpha*track.head_quat_xyzw[b]
                track.head_quat_xyzw[b]=q/np.linalg.norm(q)
    track.metadata={**(track.metadata or {}),"neutral_s":neutral_s,"neutral_baseline":baseline,
                    "max_gap_s":max_gap_s,"head_space":"neutral-relative camera rotation xyzw"}
    return track.validate()

def resample(track,times, max_gap_s=.20):
    """No extrapolation; only interpolate between valid samples in bounded brackets."""
    out=empty_track(times,track.channels); out.metadata=dict(track.metadata or {})
    t=track.times_ns; target=out.times_ns
    pos=np.searchsorted(t,target)
    exact=(pos<len(t))&(t[np.minimum(pos,len(t)-1)]==target)
    ii=np.flatnonzero(exact); src=pos[ii]
    for k in ("weights","confidence","state","flags","head_quat_xyzw","head_valid"):
        getattr(out,k)[ii]=getattr(track,k)[src]
    ii=np.flatnonzero(~exact&(pos>0)&(pos<len(t))); b=pos[ii]; a=b-1
    allowed=t[b]-t[a]<=max_gap_s*1e9
    ii,a,b=ii[allowed],a[allowed],b[allowed]
    f=((target[ii]-t[a])/(t[b]-t[a]))[:,None]
    ok=(track.state[a]!=LOST)&(track.state[b]!=LOST)
    out.weights[ii]=np.where(ok,track.weights[a]*(1-f)+track.weights[b]*f,0)
    out.confidence[ii]=np.where(ok,np.minimum(track.confidence[a],track.confidence[b]),0)
    out.state[ii]=np.where(ok,INTERPOLATED,LOST)
    out.flags[ii]=track.flags[a]|track.flags[b]
    hv=track.head_valid[a]&track.head_valid[b]
    qa=track.head_quat_xyzw[a]; qb=track.head_quat_xyzw[b].copy()
    qb[(qa*qb).sum(axis=1)<0]*=-1
    q=qa*(1-f)+qb*f
    q/=np.maximum(np.linalg.norm(q,axis=1)[:,None],1e-8)
    out.head_quat_xyzw[ii[hv]]=q[hv]; out.head_valid[ii[hv]]=True
    return out.validate()
