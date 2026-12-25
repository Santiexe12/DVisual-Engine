"""Render real de Character. Ejecutar desde la raíz portable con Qt5 o Tk y EGL/GLX/WGL."""
import sys,os,time,subprocess,tempfile,shutil,json,ctypes as C
from pathlib import Path
root=Path.cwd()
sys.path[:0]=[str(root),str(root/'character_core/src'),str(root/'multicam_mocap_core/src'),str(root/'optimization_core/src')]
import numpy as np
from PIL import Image
from character_core.backend.live_runner import LiveRunner

def prepare(folder):
    folder.mkdir(parents=True,exist_ok=True)
    model=Path("character_core/tests/data/models/named.glb").resolve()
    blend=folder/"revisions/1/character.blend"
    blend.parent.mkdir(parents=True,exist_ok=True)
    script=f"import bpy;bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(disable_bone_shape=True,filepath={str(model)!r});bpy.ops.wm.save_as_mainfile(filepath={str(blend)!r})"
    runtime=dict(kind="blender",path=shutil.which("blender"),threads=2)
    subprocess.run([runtime["path"],"-b","--factory-startup","--disable-autoexec","--python-exit-code","5","--python-expr",script],check=True,stdout=subprocess.DEVNULL)
    worker=LiveRunner(runtime,folder)
    try:
        key,frame,topology,_=worker.request("snapshot",1,{"blend":str(blend)})
        np.savez(folder/"frame.npz",**frame)
        np.savez(folder/"topology.npz",**topology)
        (folder/"key.txt").write_text(key)
    finally:worker.close()
    assert not worker.folder.exists()
    print(len(frame["positions"]),len(topology["indices"])//3)

def test(folder,out,label):
    if sys.platform=="linux":import resource
    from character_core.live import protocol
    frame,topology=protocol.validate_frame(protocol.read_arrays(folder,"frame.npz"),protocol.read_arrays(folder,"topology.npz"))
    key=(folder/"key.txt").read_text()
    if "--tk" not in sys.argv:
        from qtui import activate
        activate()
    import tkinter as tk
    from character_core.live import viewport as module
    from mocap_core.animation.editor.gl import EGL,fn
    if "--native" not in sys.argv:
        class Context(EGL):
            def __init__(self,widget):
                super().__init__()
                self.gl=self.lib
                self.bind(576,512)
            def current(self):self.bind(*self.size)
            def swap(self):pass
            def extension(self,name,result,*args):return fn(self.gl,name,result,list(args))
        module.GLX=Context
    root=tk.Tk()
    root.geometry("576x546")
    errors=[]
    if getattr(tk,"_DV_QT",False):
        from qtui import bridge
        bridge.report=errors.append
    host=tk.Frame(root)
    host.pack(fill='both',expand=True)
    view=module.Viewport(host,errors.append)
    view.pack(fill="both",expand=True)
    def pump(t=.08):
        end=time.monotonic()+t
        while time.monotonic()<end:root.update();time.sleep(.003)
    pump()
    count=0
    original=view._draw
    measured="--native" not in sys.argv
    w,h=576,512
    if measured:
        view.winfo_width=lambda:w
        view.winfo_height=lambda:h
    def draw():
        nonlocal count
        original()
        count+=1
    view._draw=draw
    def pixels():
        data=np.empty((h,w,3),np.uint8)
        fn(view.context.gl,"glReadPixels",None,[C.c_int]*4+[C.c_uint]*2+[C.c_void_p])(0,0,w,h,0x1907,0x1401,C.c_void_p(data.ctypes.data))
        return data[::-1].copy()
    start=time.perf_counter()
    view.upload(key,frame,topology)
    new=hasattr(view,"camera")
    if new:
        view.camera.fov=45
        view.camera.yaw=.28
        view.camera.pitch=.16
        view.camera.center[:]=(frame["positions"].min(0)+frame["positions"].max(0))/2
        view.camera.distance=1.12*np.ptp(frame["positions"][:,2])/(2*np.tan(np.pi/8))
    else:
        view.yaw=-np.degrees(.28)
        view.pitch=np.degrees(.16)
        view.distance=1.12*np.ptp(frame["positions"][:,2])/(2*np.tan(np.pi/8))
    draw()
    if measured:
        img=pixels()
        assert img.std()>7
    startup=(time.perf_counter()-start)*1000
    if measured:Image.fromarray(img).save(out/(label+".png"))
    ids=(view.buffers.copy(),view.textures.copy())
    pump(.35)
    assert not errors,errors
    before=count
    t=time.process_time()
    pump(.45)
    cpu=time.process_time()-t
    idle=count-before
    assert idle==0,(count,before)
    samples=[]
    for k in range(45):
        start=time.perf_counter()
        draw()
        if measured:pixels()
        if k>=5:samples.append((time.perf_counter()-start)*1000)
    gl=view.context.gl
    gls=lambda n:view.g["GetString"](n).decode()
    stat=dict(label=label,version=gls(0x1F02),device=gls(0x1F01),vertices=len(frame["positions"]),triangles=len(topology["indices"])//3,
              VBO_bytes=sum(a.nbytes for a in (frame["positions"],frame["normals"],topology["uv"],topology["indices"])),
              texture_bytes=sum(v.nbytes for k,v in topology.items() if k.startswith('tex')),idle_cpu_ms=cpu*1000,idle_draws=idle,
              startup_ms=startup,p50_ms=np.median(samples),p95_ms=np.percentile(samples,95),samples=len(samples),
              peak_rss_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if sys.platform=="linux" else None)
    if new:
        assert view.pipeline.program or not measured
        view.camera.orbit(8,-5)
        pivot=view.center.copy()
        distance=view.distance
        updated={k:v.copy() for k,v in frame.items()}
        updated['positions'][:,0]+=.02
        updated['colors'][:,:3]*=.7
        view.upload(key,updated,topology)
        assert np.array_equal(pivot,view.center) and distance==view.distance
        assert ids==(view.buffers,view.textures)
        draw()
        if measured:assert np.any(img!=pixels())
        view.fit("head")
        assert view.distance<distance
        view.fit("body")
        if view.fbo_api:
            view.scale=.75
            draw()
            assert view.fbo_size
            stat["fbo_bytes_est"]=int(np.prod(view.fbo_size)*8)
            view.scale=1.
            draw()
        view.tools.open()
        pump()
        view.tools.dismiss()
        view.suspend()
        assert not view.buffers and not view.textures and not view.context and not view.pipeline
        view.upload(key,frame,topology)
        draw()
        view.clear()
    view.destroy()
    root.destroy()
    assert not errors,errors
    print(json.dumps(stat))
    (out/(label+".json")).write_text(json.dumps(stat,indent=2,default=float))
if __name__=="__main__":
    folder=Path(sys.argv[1]).resolve()
    if not (folder/"key.txt").exists():prepare(folder)
    if len(sys.argv)>2:
        with tempfile.TemporaryDirectory() as d:
            os.environ["LOCALAPPDATA"]=d
            test(folder,Path(sys.argv[2]),sys.argv[3])
