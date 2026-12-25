"""Validación integrada de las escenas evaluadas sobre Qt y EGL. Sin exportaciones de usuario."""
import os,sys,time,json,tempfile,subprocess
from pathlib import Path
import numpy as np
from PIL import Image
root=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root),str(root/"multicam_mocap_core/tests"),str(root/"multicam_mocap_core/src"),str(root/"optimization_core/src")]
work=tempfile.TemporaryDirectory()
base=Path(work.name)
os.environ.update(LOCALAPPDATA=work.name,DV_GUIDED_UI='0')
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from qtui import activate
activate()
from qtui import bridge
import tkinter as tk
from mocap_core.facial.editor.views import Viewport
from mocap_core.facial.editor.session import Session
from mocap_core.facial import api,edits,Job
from mocap_core.animation.editor.gl import Renderer,Camera
from mocap_core.animation.editor.mesh import build_scene,AssetCache
from optimization_core import preview
from optimization_core.editor.app import App
from animation_b_checks import make_project
out=Path(sys.argv[2])
errors=[]
bridge.report=lambda e:errors.append(repr(e))
def pump(t=.18):
    end=time.monotonic()+t
    while time.monotonic()<end:
        bridge.app().processEvents()
        time.sleep(.004)
def animation():
    p=make_project(base)
    cache=AssetCache()
    scene=build_scene(p,p.snapshot(),"walk",cache)
    cam=Camera()
    cam.fit(scene.bounds(15),aspect=1.25)
    r=Renderer()
    try:
        images=[]
        for frame in (15,30):
            images.append(r.draw(scene,frame,cam,550,440,selected="left_hand"))
        assert np.any(images[0]!=images[1]) and scene.anchors(15)
        geo=scene.geometry(30)
        n=(r.buffers.uploads,r.buffers.updates)
        for mode in ("Sólido","Normales","Aristas"):
            cam.mode=mode
            cam.orbit(2,0)
            r.draw(scene,30,cam,550,440)
        assert scene.geometry(30) is geo and cache.extractions==2 and n==(r.buffers.uploads,r.buffers.updates)
        Image.fromarray(np.hstack(images)).save(out/"pose.png")
        print("PASS Animation · contacto, pose, VBO sin recargas",n,r.buffers.bytes)
    finally:r.close()
def facial(window):
    source=base/'face.glb'
    fixture=root/'multicam_mocap_core/tests/facial_fixture_blender.py'
    subprocess.run(["blender","-b","--factory-startup","--python-exit-code","5","--python",str(fixture),"--",str(source),"--bone"],check=True,stdout=subprocess.DEVNULL)
    s=Session();s.open(base/'facial',True)
    p=s.project
    api.map_target(p,source)
    edits.neutral_track(p,2)
    info=json.loads(p.asset(p.state()["assets"]["rig"]).read_text())
    clip=next(k for k,v in info["clips"].items() if any(x["owner"].startswith("object:") for x in v))
    s.set_clip(clip,Job())
    edits.save_mapping(p,s.snapshot(Job()).mapping)
    edits.assign_key(p,"jawOpen",1,1)
    snap=s.snapshot(Job())
    messages=[]
    v=Viewport(window,messages.append)
    v.pack(fill='both',expand=True)
    pump()
    v.t=1
    v.set_snapshot(snap);pump(.32)
    assert v.renderer and not v.failed,messages
    index=v.key[0]
    geo=v.scene.geometry(index)
    old=v.camera.center.copy()
    before=v.renderer.draw(v.scene,index,v.camera,454,350,bones=False)
    v.tools.change('preset','Estudio suave')
    v.seek(1.00001);pump()
    assert v.key[0]==index and v.scene.geometry(index) is geo
    v.tools.change('preset','Estudio neutro')
    v.original(True);pump()
    after=v.renderer.draw(v.scene,index,v.camera,454,350,bones=False)
    assert np.any(before!=after) and np.array_equal(old,v.camera.center)
    assert s.cache.extractions==1 and v.t==1.00001
    Image.fromarray(np.hstack([after,before])).save(out/'morph.png')
    v.close();v.destroy();s.close()
    print("PASS Facial · panel real, morph, original, tiempo y geometría en caché")
def optimize(window):
    a,b,counts=json.loads((Path(sys.argv[1])/'cache.json').read_text())
    app=App(window)
    window.q.setMinimumSize(0,0)
    window.geometry('900x590')
    pump()
    app.views={name:preview.load((Path(path),meta)) for name,(path,meta) in zip(('Original','Resultado'),(a,b))}
    app.loaded_signature=app.signature()
    app.loaded_label='LOD1'
    app.wire.set(True)
    app.fit();pump()
    assert app.renderer and app.photo
    old=app.camera.matrices(640,360)
    for name,count in zip(('Original','Resultado'),counts):
        app.side.set(name)
        app.schedule_render();pump()
        assert str(count).replace(' ','') in app.note.cget("text").replace(".",""),app.note.cget("text")
        assert np.array_equal(old,app.camera.matrices(640,360))
    print("PASS Optimization · comparación y recuentos en 900 × 590",app.canvas.winfo_width(),app.canvas.winfo_height())
    assert app.canvas.winfo_height()>=140
    app.close();pump()
if 'animation' in sys.argv or len(sys.argv)==3:animation()
window=tk.Tk()
window.geometry("720x480")
if 'facial' in sys.argv or len(sys.argv)==3:facial(window)
if 'optimization' in sys.argv or len(sys.argv)==3:optimize(window)
if window.winfo_exists():window.destroy()
assert not errors,errors
work.cleanup()
