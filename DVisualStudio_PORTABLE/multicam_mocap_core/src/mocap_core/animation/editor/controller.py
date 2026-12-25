"""Controlador sin Tk: un job serial, revisión protegida y reloj monotónico."""
from __future__ import annotations

from dataclasses import dataclass
import queue
import threading
import time
import traceback
from pathlib import Path

import numpy as np

from ..project import AnimationProject
from ..data import fail
from .mesh import AssetCache, build_scene, Scene


class JobRunner:
    def __init__(self):
        self.result=queue.Queue(maxsize=1)
        self.event=threading.Event()
        self.thread=None
        self.lock=threading.Lock()
        self.status=("",0.)
        self.active=False

    def start(self,call):
        if self.active:raise RuntimeError("Un trabajo ya está activo")
        self.event.clear(); self.active=True
        self.progress("prepare",0)
        def worker():
            try: self.result.put((True,call(self.event.is_set,self.progress)))
            except Exception as exc:
                self.result.put((False,(str(exc),traceback.format_exc())))
        self.thread=threading.Thread(target=worker,name="animation-job",daemon=False)
        self.thread.start()

    def progress(self,stage,value):
        with self.lock:self.status=(str(stage),float(np.clip(value,0,1)))

    def get_progress(self):
        with self.lock:return self.status

    def poll(self):
        try: result=self.result.get_nowait()
        except queue.Empty:return None
        # Worker publica exactamente un resultado terminal; no espera a UI para liberar archivos.
        self.active=False
        return result

    def cancel(self):self.event.set()


class FrameClock:
    def __init__(self):
        self.times=np.array([0.]);self.frame=0;self.running=False;self.loop=False;self.fps=30.
        self.start_clock=0.; self.start_time=0.

    def load(self,times,loop=False,fps=30.,preserve_time=None):
        self.running=False;self.times=np.asarray(times,float);self.loop=bool(loop);self.fps=float(fps)
        self.frame=0 if preserve_time is None else self.nearest(preserve_time)

    def nearest(self,t):
        i=int(np.searchsorted(self.times,t))
        if i<=0:return 0
        if i>=len(self.times):return len(self.times)-1
        return i if abs(self.times[i]-t)<abs(self.times[i-1]-t) else i-1

    def seek(self,i):
        self.running=False;self.frame=int(np.clip(i,0,len(self.times)-1));return self.frame

    def play(self,now=None):
        if len(self.times)<2:return False
        if self.frame==len(self.times)-1 and not self.loop:self.frame=0
        self.start_clock=time.monotonic() if now is None else now
        self.start_time=float(self.times[self.frame]);self.running=True;return True

    def tick(self,now=None):
        if not self.running:return self.frame
        now=time.monotonic() if now is None else now
        t=self.start_time+max(0,now-self.start_clock)
        if self.loop:t%=max(self.times[-1]+1/self.fps,1/self.fps)
        elif t>=self.times[-1]:
            self.running=False;self.frame=len(self.times)-1;return self.frame
        self.frame=int(np.clip(np.searchsorted(self.times,t,side="right")-1,0,len(self.times)-1))
        return self.frame

    def pause(self):self.running=False


@dataclass
class EditorState:
    root: Path
    snapshot: dict
    clip_id: str | None
    scene: Scene
    error: str | None = None
    result: object = None


class EditorBackend:
    """Solo se llama desde el worker serial. Nunca toma el contexto OpenGL."""
    def __init__(self):
        self.cache=AssetCache()

    def run(self,root,clip_id,*,expected=None,mutation=None,create_id=None,blender="",cancelled=lambda:False,
            progress=lambda *a:None):
        project=AnimationProject.create(root,create_id) if create_id else AnimationProject(root)
        if expected is not None:project.guard_revision(expected)
        result=None;error=None
        try:
            if mutation is not None:
                result=mutation(project,cancelled,progress)
                if isinstance(result,dict) and result.get("select_clip"):clip_id=result["select_clip"]
        except Exception as exc:error=str(exc)
        # Incluso si una edición se guardó antes de un fallo de preview, el estado real se devuelve.
        snapshot=project.snapshot()
        if clip_id not in snapshot["clips"]:clip_id=next(iter(snapshot["clips"]),None)
        scene=Scene()
        if not cancelled():
            try:
                scene=build_scene(project,snapshot,clip_id,self.cache,blender=blender,cancelled=cancelled,progress=progress)
                if project.snapshot()["revision"]!=snapshot["revision"]:
                    raise RuntimeError("Revisión externa cambió durante la vista. Actualice el proyecto.")
            except Exception as exc:
                scene=Scene(warnings=[str(exc)])
                error="; ".join(x for x in (error,str(exc)) if x)
        else:error="; ".join(x for x in (error,"Trabajo cancelado; revisar estado guardado.") if x)
        return EditorState(project.root,snapshot,clip_id,scene,error,result)

    def export(self,root,revision,clip_id,preview_fingerprint,output,fmt,*,blender="",cancelled=lambda:False,progress=lambda *a:None):
        p=AnimationProject(root);p.guard_revision(revision)
        if p.snapshot()["revision"]!=revision:fail("El proyecto ha cambiado; actualiza antes de exportar","REVISION_CHANGED")
        if p._prepare(clip_id,True)[3]!=preview_fingerprint:
            fail("La vista no corresponde a la evaluación de exportación; actualiza","REVISION_CHANGED")
        return p.export(clip_id,output,fmt,blender=blender,cancelled=cancelled,progress=progress)
