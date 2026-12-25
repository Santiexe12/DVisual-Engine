"""Cámara en unidades del productor. Ejes nativos, coordenadas de ventana desde arriba."""
import math
import numpy as np

def finite(x, fallback=0.):
    try:
        x=float(x)
        return x if math.isfinite(x) else fallback
    except (ValueError,TypeError,OverflowError):
        return fallback

def size(x):
    return max(1,finite(x,1))

class Camera:
    def __init__(self,up="Y"):
        self.center=np.zeros(3)
        self.distance=3.
        self.radius=1.
        self.home=(.28,.16) if up=="Y" else (0.,.12)
        self.yaw,self.pitch=self.home
        self.fov=38.
        self.up=up
        self.floor=-.8
        self.mode="Material"
        self.preset="Estudio neutro"
        self.exposure=0
        self.background="Grafito"
        self.quality="Equilibrado"
        self.grid=self.axes=self.xray=True
        self.ortho=False

    @property
    def tangent(self):
        return math.tan(math.radians(max(5,min(150,finite(self.fov,38)))/2))

    def basis(self):
        a,b=finite(self.yaw),max(-math.pi/2,min(math.pi/2,finite(self.pitch)))
        s,c=math.sin(a),math.cos(a)
        offset=np.array([s*math.cos(b),math.sin(b),c*math.cos(b)])
        right=np.array([c,0.,-s])
        if self.up=="Z":
            offset=offset[[0,2,1]]*[1,-1,1]
            right=right[[0,2,1]]*[1,-1,1]
        return self.center+offset*self.distance,right,np.cross(offset,right),-offset

    def fit(self,bounds,region="body",aspect=1.):
        try:
            a,b=np.asarray(bounds,float).reshape(2,3)
        except (TypeError,ValueError,OverflowError):
            return False
        if not np.isfinite([a,b]).all() or np.max(np.abs([a,b]))>1e35:return False
        lo,hi=np.minimum(a,b),np.maximum(a,b)
        self.center=(hi+lo)*.5
        half=(hi-lo)*.5
        self.radius=max(float(np.linalg.norm(half)),1e-12,np.max(abs(self.center))*1e-12)
        if region=="body":self.floor=float(lo[1 if self.up=="Y" else 2])
        _,r,u,f=self.basis()
        sx,sy,sz=abs(np.array([r,u,f]))@half
        self.distance=max(self.radius*.1,sz+1.12*max(sx/max(1e-7,finite(aspect,1)),sy)/self.tangent)
        return True

    def matrices(self,w,h):
        eye,r,u,f=self.basis()
        v=np.eye(4)
        v[:3,:3]=[r,u,-f]
        v[:3,3]=-v[:3,:3]@eye
        d=self.distance
        near=min(max(d*.0002,d-2*self.radius),d*.1)
        far=max(d*6,d+4*self.radius)
        p=np.zeros((4,4))
        p[1,1]=1/self.tangent
        p[0,0]=p[1,1]*size(h)/size(w)
        if self.ortho:
            p[:2,:2]/=d
            p[2,2]=2/(near-far)
            p[2,3]=(far+near)/(near-far)
            p[3,3]=1
        else:
            p[2,2]=(far+near)/(near-far)
            p[2,3]=2*far*near/(near-far)
            p[3,2]=-1
        return v,p

    def project(self,p,w,h):
        v,m=self.matrices(w,h)
        p=np.asarray(p,float).reshape(-1,3)
        with np.errstate(invalid="ignore",divide="ignore",over="ignore"):
            q=np.column_stack((p,np.ones(len(p))))@(m@v).T
            nd=q[:,:3]/q[:,3:4]
            ok=(q[:,3]>0)&np.isfinite(nd).all(1)&(np.abs(nd)<=1+1e-9).all(1)
            nd[:,0]=(1+nd[:,0])*size(w)/2
            nd[:,1]=(1-nd[:,1])*size(h)/2
        return np.nan_to_num(nd),ok

    def ray(self,x,y,w,h):
        eye,r,u,f=self.basis()
        offset=((2*finite(x)-size(w))*r+(size(h)-2*finite(y))*u)*self.tangent/size(h)
        m=self.matrices(w,h)[1]
        near=-m[2,3]
        if self.ortho:
            return eye+offset*self.distance+f*((1+m[2,3])/m[2,2]),f
        v=f+offset
        return eye+v*near/(1-m[2,2]),v/np.linalg.norm(v)

    def orbit(self,dx,dy):
        self.yaw=(self.yaw-finite(dx)*.009)%math.tau
        self.pitch=max(-1.57079,min(1.57079,self.pitch+finite(dy)*.009))

    def pan(self,dx,dy,height):
        _,r,u,_=self.basis()
        self.center+=(-finite(dx)*r+finite(dy)*u)*2*self.distance*self.tangent/size(height)

    def zoom(self,steps):
        d=self.distance*math.exp(max(-20,min(20,-finite(steps)*.12)))
        self.distance=min(self.radius*1e9,max(self.radius*.005,d))

    def ground(self):
        k=2 if self.up=="Y" else 1
        cell=10**math.floor(math.log10(self.distance/4))
        if self.distance/cell>15:cell*=2.5
        x,z=np.round(self.center[[0,k]]/cell)*cell
        def point(a,b):
            return (a,self.floor,b) if k==2 else (a,b,self.floor)
        span=14*cell
        for j in range(-14,15):
            yield point(x+j*cell,z-span),point(x+j*cell,z+span)
            yield point(x-span,z+j*cell),point(x+span,z+j*cell)
