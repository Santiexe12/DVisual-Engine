"""Local immutable content store + atomic revision cursor. No shared project mutation."""
from __future__ import annotations
import copy
import os
import re
import shutil
import tempfile
import threading
import uuid
from pathlib import Path
from ..paths import atomic_open, write_json, sha256_file, safe_join, session_lock
from .contracts import FacialError, require, read_json, VERSION

MAX_ASSET=4*1024**3
class Job:
    def __init__(self, progress=None, monitor=None):
        self.event=threading.Event(); self.progress=progress or (lambda stage,done,total:None)
        self.monitor=monitor
    def cancel(self): self.event.set()
    def cancelled(self): return self.event.is_set()
    def check(self):
        if self.cancelled(): raise FacialError("Trabajo cancelado")
    def update(self,stage,done,total):
        self.check(); self.progress(stage,done,total)

class Project:
    def __init__(self,root):
        self.root=Path(root).resolve()
        self.index=self._index()
    @classmethod
    def create(cls,root):
        root=Path(root).resolve()
        root.mkdir(parents=True,exist_ok=True)
        require(not any(root.iterdir()),"El directorio del proyecto debe estar vacío")
        (root/"revisions").mkdir(); (root/"assets").mkdir()
        first=uuid.uuid4().hex
        write_json(root/"revisions"/f"{first}.json", {"schema":VERSION,"settings":{
            "fps":"30","audio_offset_s":0.0,"face_offset_s":0.0,"cuts":[],"mouth_mode":"video","intensity":1.0,
            "channel_controls":{}}, "assets":{}})
        write_json(root/"project.json", {"schema":VERSION,"history":[first],"cursor":0})
        return cls(root)
    def _index(self):
        data=read_json(safe_join(self.root,"project.json"))
        require(isinstance(data,dict) and data.get("schema")==VERSION,"Versión de proyecto no admitida")
        hist=data.get("history"); cur=data.get("cursor")
        require(isinstance(hist,list) and 0<len(hist)<=10000 and all(isinstance(x,str) and re.fullmatch("[0-9a-f]{32}",x) for x in hist)
                and len(set(hist))==len(hist) and type(cur)==int and 0<=cur<len(hist),"Historial inválido")
        return data
    @property
    def revision(self): return self.index["history"][self.index["cursor"]]
    def state(self):
        state=read_json(safe_join(self.root,f"revisions/{self.revision}.json"))
        require(isinstance(state,dict) and state.get("schema")==VERSION and isinstance(state.get("settings"),dict)
                and isinstance(state.get("assets"),dict),"Revisión inválida")
        require(set(state["settings"])=={"fps","audio_offset_s","face_offset_s","cuts","mouth_mode","intensity","channel_controls"},
                "Configuración de revisión inválida")
        require(len(state["assets"])<=32,"Demasiados recursos")
        for ref in state["assets"].values(): self.asset(ref,verify=False)
        return state
    def asset(self,ref,verify=True):
        require(isinstance(ref,dict),"Referencia inválida")
        h=ref.get("sha256"); rel=ref.get("path")
        require(isinstance(h,str) and re.fullmatch("[0-9a-f]{64}",h) and isinstance(rel,str)
                and re.fullmatch(r"assets/"+h+r"\.[a-z0-9]{1,12}",rel), "Referencia inválida")
        p=safe_join(self.root,rel)
        require(p.is_file() and p.stat().st_size==ref.get("bytes") and p.stat().st_size<=MAX_ASSET,"Recurso no disponible/tamaño cambiado")
        if verify: require(sha256_file(p)==h,"Hash de recurso no coincide")
        return p
    def put(self,path,job=None):
        """Copy, hash and atomically publish immutable asset. Original is never opened for writing."""
        import hashlib
        job=job or Job(); path=Path(path)
        ext=path.suffix.lower()
        require(path.is_file() and re.fullmatch(r"\.[a-z0-9]{1,12}",ext) and 0<path.stat().st_size<=MAX_ASSET,"Recurso inválido")
        total=path.stat().st_size; count=0; digest=hashlib.sha256()
        fd,tmp=tempfile.mkstemp(dir=safe_join(self.root,"assets"),suffix=".tmp"); os.close(fd)
        try:
            with open(path,"rb") as src, open(tmp,"wb") as dst:
                while block:=src.read(1<<20):
                    count+=len(block); require(count<=MAX_ASSET,"Recurso demasiado grande")
                    digest.update(block); dst.write(block); job.update("copy",count,total)
                dst.flush(); os.fsync(dst.fileno())
            require(count==total,"El archivo fuente cambió durante la lectura")
            h=digest.hexdigest(); rel=f"assets/{h}{ext}"; dst=safe_join(self.root,rel)
            job.check()
            if dst.exists(): require(sha256_file(dst)==h,"Recurso existente corrupto")
            else: os.replace(tmp,dst)
            return {"path":rel,"sha256":h,"bytes":count,"name":path.name}
        finally:
            Path(tmp).unlink(missing_ok=True)
    def commit(self,state,job=None):
        job=job or Job()
        with session_lock(self.root):
            require(self.index==self._index(),"Proyecto cambió durante el trabajo; reabrir")
            job.check()
            require(state.get("schema")==VERSION and isinstance(state.get("settings"),dict) and isinstance(state.get("assets"),dict),
                    "Revisión inválida")
            for ref in state["assets"].values(): self.asset(ref,verify=False)
            rev=uuid.uuid4().hex
            write_json(safe_join(self.root,f"revisions/{rev}.json"),state)
            hist=self.index["history"][:self.index["cursor"]+1]+[rev]
            index={"schema":VERSION,"history":hist,"cursor":len(hist)-1}
            write_json(safe_join(self.root,"project.json"),index); self.index=index
        return rev
    def move(self,delta):
        require(delta in (-1,1),"Movimiento inválido")
        with session_lock(self.root):
            require(self.index==self._index(),"Proyecto cambió; reabrir")
            index=copy.deepcopy(self.index); index["cursor"]+=delta
            require(0<=index["cursor"]<len(index["history"]),"No hay revisión en esa dirección")
            write_json(safe_join(self.root,"project.json"),index); self.index=index
        return self.revision
