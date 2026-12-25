"""A single cooperative background job; progress coalesces, final result never lost."""
from threading import Thread,Lock
from .errors import Job,check

class Worker:
    def __init__(self):
        self.lock=Lock();self.thread=None;self.job=None;self.progress=None;self.result=None
    def start(self,operation):
        with self.lock:
            check(self.thread is None,"WORKER_BUSY","Recoja el resultado anterior")
            self.progress=self.result=None
            def progress(stage,done,total):
                with self.lock:self.progress=(stage,done,total)
            self.job=Job(progress)
            def task():
                try:r=(True,operation(self.job))
                except Exception as exc:r=(False,exc)
                with self.lock:self.result=r
            self.thread=Thread(target=task,name="npc-drawer-job",daemon=True);self.thread.start()
    def poll(self):
        with self.lock:
            p=self.progress;self.progress=None;r=self.result
            if self.thread and not self.thread.is_alive() and r is not None:self.thread.join();self.thread=None;self.result=None;return p,r
            return p,None
    def cancel(self):
        if self.job:self.job.cancel()
    def close(self,timeout=.5):
        self.cancel();t=self.thread
        if t:t.join(timeout)
        return t is None or not t.is_alive()
