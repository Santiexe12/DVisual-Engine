"""Desde la raíz portable. Pruebas sin instalación, archivos externos ni cámara física."""
import sys,tempfile,math,hashlib,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'multicam_mocap_core/src'),str(ROOT/'optimization_core/src'),str(ROOT/'multicam_mocap_core/tests')]
import numpy as np
from visual_core.camera import Camera
from visual_core.rendering import Pipeline
from visual_core.ui import OPTIONS,load,save
from mocap_core.animation.editor.gl import Renderer,ray_mesh
from mocap_core.animation.editor.mesh import Scene,Mesh
from optimization_core.editor.view import SurfaceRenderer
from animation_a_checks import make_pose

def math_checks():
    cases=0
    for up in ('Z','Y'):
        cam=Camera(up)
        for size in (1.e-10,1.,1.e12):
            lo=np.array([1,2,-1])*size
            hi=np.array([7,3,1])*size
            data=np.array(np.meshgrid(*zip(lo,hi))).reshape(3,-1).T
            original=data.tobytes()
            for w,h in ((1,1024),(2048,1),(833,519),(0,0)):
                for ortho in (True,False):
                    cam.ortho=ortho
                    cam.fit((lo,hi),aspect=max(w,1)/max(h,1))
                    xy,visible=cam.project(data,w,h)
                    assert visible.all() and np.isfinite(xy).all()
                    for p,(x,y,z) in zip(data,xy):
                        o,d=cam.ray(x,y,w,h)
                        assert np.linalg.norm(np.cross(p-o,d))<size*1e-7
                    cases+=1
            assert original==data.tobytes()
            v=np.array([[-1,-1,0],[1,-1,0],[0,1,0],[-1,-1,1],[1,-1,1],[0,1,1]])*size
            hit=ray_mesh(np.array([0,0,2.])*size,np.array([0,0,-1.]),v,np.arange(6).reshape(2,3))
            assert abs(hit-size)<size*1e-6
        cam.fit(np.zeros((2,3)))
        for v in (None,[],[[np.nan]*3]*2,[[np.inf]*3]*2):assert not cam.fit(v)
        cam.zoom(-1.e9);cam.zoom(1.e9);cam.orbit(float('inf'),100000)
        assert cam.distance>0 and np.isfinite(cam.matrices(0,0)).all()
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'p.json'
        path.write_text('{"ortho":1,"preset":"x","quality":"Alto","axes":false}')
        load(path,cam,OPTIONS)
        assert not cam.ortho and cam.preset=='Estudio neutro' and cam.quality=='Alto' and not cam.axes
        save(path,cam,OPTIONS);assert len(list(path.parent.iterdir()))==1
    print('PASS proyección, rayos, entradas degeneradas, preferencias',cases)

def surface_test():
    from PIL import Image
    cam=Camera()
    cam.yaw=cam.pitch=0
    cam.grid=cam.axes=False
    cam.ortho=True
    cam.distance=1/cam.tangent
    arrays={}
    groups=[]
    def quad(name,z,color,alpha="OPAQUE",tex=None):
        v=np.array([[-1,-1],[1,-1],[1,1],[1,1],[-1,1],[-1,-1]],np.float32)*.85
        arrays[name+'_v']=np.column_stack((v,np.full(6,z,np.float32)))
        arrays[name+'_n']=np.tile(np.array([0,0,1],np.float32),(6,1))
        arrays[name+'_uv']=(v/.85+1)*.5
        groups.append(dict(key=name,part=name,uv=True,material=dict(color=color,alpha=alpha,texture=tex,cutoff=.5)))
    arrays['tile']=np.repeat(np.repeat(np.array([[[255,0,0,255],[0,255,0,255]],[[0,0,255,255],[255,255,255,0]]],np.uint8),8,0),8,1)
    quad('map',.3,[1,1,1,1],'MASK','tile')
    quad('base',0,[.65,.55,.25,1])
    quad('far',-.1,[0,1,1,1])
    quad('near',.6,[1,0,0,.5],'BLEND')
    quad('middle',.4,[0,0,1,.5],'BLEND')
    r=SurfaceRenderer()
    try:
        asset=({'frames':[groups[:3]]},arrays)
        def draw(obj=asset,**kw):return r.draw_asset(obj,0,cam,320,320,**kw)
        full=draw()
        base=draw(part='base')
        assert full[230,90].argmax()==0 and full[230,230].argmax()==1 and full[90,90].argmax()==2
        assert np.array_equal(full[90,230],base[90,230])
        assert np.array_equal(draw(),full) and r.uploads==1 and r.buffers.updates==0
        images=[full,draw(wire=True),draw(mode='clay')]
        cam.mode="Normales"
        images.append(draw())
        cam.mode="Material"
        assert len({hashlib.sha256(x).digest() for x in images})==4
        blend=draw(({'frames':[groups]},arrays))
        assert blend[90,230,0]>blend[90,230,2]>blend[90,230,1]
        assert np.array_equal(draw(),full)
        if len(sys.argv)>1:Image.fromarray(np.hstack(images)).save(Path(sys.argv[1])/'modos.png')
        cam.scale=.7
        draw()
        assert r.pipeline.target.size==(224,224)
        cam.scale=1.
        assert np.array_equal(draw(),full)
        r.pipeline.close()
        r.pipeline=Pipeline(r.ctx.lib,fragment=b'#version 120\ninvalid')
        assert r.pipeline.tier=='Compatible' and not r.pipeline.program and r.pipeline.reason
        compat=draw()
        assert compat[230,90].argmax()==0 and compat[90,90].argmax()==2
        assert np.array_equal(draw(mode="clay")[90,230],draw(part="base",mode="clay")[90,230])
        print('PASS profundidad, UV, recorte y mezcla, cuatro modos, FBO y fallo de compilación',r.pipeline.reason[:60])
    finally:r.close();r.close()
    assert not r.tex and not r.buffers.slots

def rig():
    v=np.array([[-.35,.45,.3],[.35,.45,.3],[.35,1.45,.3],[-.35,1.45,.3]],np.float32)
    me=Mesh(dict(vertices=v,normals=np.tile([0,0,1],(4,1)),colors=np.tile([.63,.45,.2],(4,1)),
            triangles=np.array([[0,1,2],[2,3,0]]),bones=np.array([]),rest_world=np.empty((0,4,4)),
            vertex_ids=np.empty(0,int),bone_ids=np.empty(0,int),weights=np.empty(0)),{})
    pose=make_pose(3)
    return Scene(pose=pose,report={'rig_axes_canonical_to_blender':np.eye(3)},rig_mesh=me)

def animation_test():
    scene=rig()
    cam=Camera()
    cam.yaw=cam.pitch=0
    cam.fit(scene.bounds(0),aspect=1.25)
    r=Renderer()
    try:
        def render(**kw):return r.draw(scene,0,cam,500,400,**kw)
        plain=render(bones=False)
        mesh=scene.geometry(0)[0][1]
        xray=render(selected='hips')
        cam.xray=False
        depth=render(selected='hips')
        assert np.any(plain!=xray) and np.any(xray!=depth)
        assert scene.geometry(0)[0][1] is mesh
        assert r.buffers.uploads==4 and r.buffers.updates==0
        cam.xray=True
        r.draw(scene,1,cam,500,400)
        assert r.buffers.uploads==4 and r.buffers.updates==2
        r.draw(Scene(),0,cam,500,400)
        assert not r.buffers.bytes
        if len(sys.argv)>1:
            from PIL import Image
            Image.fromarray(np.hstack([depth,xray])).save(Path(sys.argv[1])/'profundidad.png')
        print('PASS esqueleto, selección, profundidad, revisión y liberación de VBO')
    finally:r.close()

if __name__=='__main__':
    math_checks()
    if sys.platform.startswith('linux'):
        surface_test()
        animation_test()
