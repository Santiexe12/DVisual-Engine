"""Ciclo de eventos Qt y presentadores reales sin captura de vídeo."""
import os,sys,tempfile,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
root_dir=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root_dir),str(root_dir/'multicam_mocap_core'),str(root_dir/'multicam_mocap_core/src')]
tmp=tempfile.TemporaryDirectory()
os.environ.update(LOCALAPPDATA=tmp.name,DV_GUIDED_UI="0")
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from qtui import activate
activate()
from qtui import bridge
import tkinter as tk
from check import rig,make_pose
from mocap_core.animation.editor.viewport import Viewport
from mocap_core.facial.editor.views import Viewport as Face
from mocap_core.events import EventBus
from mocap_core.session import Session
from mocap_core.config import DEFAULTS
from mocap_core.reconstruction.skeleton import INDEX
from dvisual_motion import App

def pump(d=.12):
    t=time.monotonic()+d
    while time.monotonic()<t:
        bridge.app().processEvents()
        time.sleep(.004)

def scene_tests(root):
    for n in range(2):
        window=tk.Toplevel(root)
        window.geometry('1120x800')
        hits=[]
        anchors=[]
        v=Viewport(window,hits.append,lambda name,p:anchors.append((name,p)))
        v.pack(fill="both",expand=True)
        pump()
        scene=rig()
        v.camera.yaw=v.camera.pitch=0
        v.set_scene(scene,True)
        pump()
        assert v.renderer and v.renderer.pipeline.draws>0,v.failure
        pipe=v.renderer.pipeline
        start=pipe.draws
        for _ in range(60):v.request()
        pump()
        assert pipe.draws==start+1,(pipe.draws,start)
        ox,oy,w,h=v.rect
        p=scene.joint_positions(0)[INDEX["head"]]
        x,y,_=v.camera.project([p],w,h)[0][0]
        e=SimpleNamespace(x=x+ox,y=y+oy,state=0)
        v.camera.xray=False
        v.press(e,1);v.release(e)
        assert not hits,hits
        v.camera.xray=True
        v.press(e,1);v.release(e)
        assert hits==["head"],hits
        prop=rig()
        prop.prop_meshes["item"]=prop.rig_mesh
        prop.rig_mesh=None
        prop.clip={"props":{"item":{"scale":1.}}}
        prop.pose["prop_item_matrix"]=np.tile(np.eye(4),(3,1,1))
        v.set_scene(prop)
        pump()
        x,y,_=v.camera.project([[0,.9,.3]],w,h)[0][0]
        e=SimpleNamespace(x=x+ox,y=y+oy,state=0)
        v.pick_anchor=True
        v.press(e,1);v.release(e)
        assert anchors and np.allclose(anchors[0][1],[0,.9,.3],atol=1e-6),anchors
        v.tools.open()
        pump()
        v.tools.change("quality","Económico")
        v.tools.change("mode","Normales")
        v.tools.dismiss()
        v.press(e,1);e.x+=25;v.motion(e)
        pump(.09)
        assert v.camera.scale==.75 and pipe.target.size
        pump(.3)
        assert v.camera.scale==1
        window.withdraw();pump(.04)
        window.geometry('900x590');window.deiconify();pump()
        v.set_scene(scene,True);pump()
        count=pipe.draws
        pump(.35)
        assert pipe.draws==count,(count,pipe.draws)
        v.request();v.close();v.close()
        assert not pipe.program and v.pending is None and not v.renderer and not pipe.target.ids
        window.destroy()
    print("PASS clic con escala, oclusión, ancla, calidad, cambio de escena, cierre, 60 peticiones → 1 dibujo")
    window=tk.Toplevel(root)
    with patch('mocap_core.animation.editor.viewport.Renderer',side_effect=RuntimeError("fallo inducido")):
        view=Viewport(window,lambda j:None,lambda n,p:None)
        view.pack(fill="both",expand=True)
        view.set_scene(rig(),True);pump()
        assert not view.renderer and 'fallo inducido' in view.status.get(),view.status.get()
        view.close()
    window.destroy()
    window=tk.Toplevel(root)
    messages=[]
    face=Face(window,messages.append)
    face.pack(fill='both',expand=True)
    pump()
    face.seek(.12);pump()
    assert face.key and face.t==.12
    face.close();window.destroy()
    print("PASS fallback esqueleto por fallo inducido y datos faciales sin malla")

def review_tests(root):
    bus=EventBus()
    session=Session.create(Path(tmp.name),DEFAULTS,"live")
    motion=App(root,SimpleNamespace(subscribe_events=bus.subscribe))
    motion.set_session(dict(path=str(session.dir),state=session.data["state"]))
    motion.tabs.select(motion.review)
    data=make_pose(4)
    from mocap_core.reconstruction.skeleton import PARENTS
    data["parents"]=PARENTS
    data["times_ns"]=np.array([0,17000000,55000000,99000000])
    data["joint_state"][2,0]=8
    before=[data[k].tobytes() for k in ("positions_m","joint_state","times_ns")]
    motion.skeleton=data
    motion.slider.configure(to=3)
    motion.frame.set(2)
    motion.draw();pump()
    assert "0.055 s" in motion.time_label.cget("text"),motion.time_label.cget("text")
    motion.rotate();motion.review_view.zoom(2);pump()
    assert before==[data[k].tobytes() for k in ("positions_m","joint_state","times_ns")]
    for _ in range(2):
        motion.open_animation()
        pump(.25)
        window=motion.animation_window
        assert window and window.winfo_exists() and window.q.parentWidget() is root.q
        window.q.close()
        pump()
        assert root.winfo_exists() and motion.animation_window is None and motion.session==str(session.dir)
    motion.review_view.close()
    motion.sub.unsubscribe()
    print("PASS Motion · sesión, confianza, tiempos irregulares y dos retornos desde Animation")

errors=[]
bridge.report=lambda e:errors.append(repr(e))
root=tk.Tk()
done=[]
def run():
    try:
        if "--motion" not in sys.argv:scene_tests(root)
        review_tests(root)
        done.append(True)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:root.destroy()
root.after(100,run)
root.mainloop()
tmp.cleanup()
assert done and not errors,errors
