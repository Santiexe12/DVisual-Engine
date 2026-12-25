# SPDX-License-Identifier: GPL-3.0-or-later
"""Adaptador de fondo: una sesión residente, una petición pendiente como máximo."""
import queue
import threading
from ..backend.live_runner import LiveRunner

class LiveClient:
    def __init__(self, core, callback):
        self.core,self.callback = core,callback
        self.tasks = queue.Queue(maxsize=1)
        self.stopping = threading.Event()
        self.release_requested = threading.Event()
        self.thread = threading.Thread(target=self.run,daemon=True)
        self.thread.start()

    def submit(self, token, seq, project, revision, patch, snapshot=False):
        task=(token,seq,project,revision,patch,snapshot)
        try:self.tasks.put_nowait(task)
        except queue.Full:
            old=self.tasks.get_nowait()
            if old!="release":
                self.tasks.put_nowait(old)
                raise
            self.tasks.put_nowait(task)

    def stop(self):
        self.stopping.set()
        try:self.tasks.put_nowait(None)
        except queue.Full:pass

    def release(self):
        self.release_requested.set()
        try:self.tasks.put_nowait("release")
        except queue.Full:pass

    def run(self):
        worker, active = None,None
        try:
            while not self.stopping.is_set():
                task = self.tasks.get()
                if task is None or self.stopping.is_set():
                    break
                if self.release_requested.is_set():
                    if worker:worker.close();worker=None
                    self.release_requested.clear()
                if task=="release":continue
                token,seq,project,revision,patch,snapshot = task
                try:
                    if active!=token and worker:
                        worker.close()
                        worker=None
                    if not worker:
                        config=self.core.config.get("live",{})
                        worker=LiveRunner(self.core._backend(),project,timeout=config.get("timeout_s",90),
                                          texture_limit=config.get("texture_limit",512),
                                          cancelled=lambda:self.stopping.is_set() or self.release_requested.is_set())
                        active=token
                    if snapshot:
                        payload={"blend":self.core.live_snapshot(project,revision)}
                    else:
                        changes,options=patch
                        payload=self.core.prepare_live(project,changes,revision,**options)
                    result=worker.request("snapshot" if snapshot else "update",revision,payload)
                    self.callback(("live",(token,seq,result,None)))
                except Exception as exc:
                    if worker:
                        worker.close()
                        worker=None
                    self.callback(("live",(token,seq,None,str(exc))))
        finally:
            if worker:
                worker.close()
            self.callback(("live_closed",None))
