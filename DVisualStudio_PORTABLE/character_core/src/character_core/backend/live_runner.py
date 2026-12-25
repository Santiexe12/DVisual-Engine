# SPDX-License-Identifier: GPL-3.0-or-later
"""Cliente de transporte residente. Llamadas bloqueantes EXCLUSIVAMENTE en un hilo de fondo."""
import collections
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import time
import threading
import uuid
from .discovery import command, environment, WORKER
from .runner import kill_tree
from ..paths import write_json
from ..live import protocol as p

class LiveRunner:
    def __init__(self, runtime, project, timeout=90, texture_limit=512, cancelled=lambda:False):
        if not 64 <= texture_limit <= 1024:
            raise ValueError("Límite de textura: 64–1024")
        self.session_id = uuid.uuid4().hex
        self.temp = tempfile.TemporaryDirectory(prefix="dvisual-live-")
        self.folder = Path(self.temp.name)
        self.timeout = timeout
        self.cancelled=cancelled
        self.messages = queue.Queue(maxsize=2)
        self.tail = collections.deque(maxlen=40)
        self.topology_id = ""
        self.topology = None
        self.serial = 0
        write_json(self.folder/"session.json",{"session_id":self.session_id,"texture_limit":texture_limit,"project":str(Path(project).resolve())})
        argv = command(runtime,self.folder)
        argv[argv.index(str(WORKER))] = str(WORKER.with_name("live_entry.py"))
        opts = {"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {"start_new_session":True}
        env = environment()
        env["OMP_NUM_THREADS"] = str(runtime.get("threads") or 2)
        try:
            self.process = subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                            env=env,cwd=self.folder,**opts)
        except Exception:
            self.temp.cleanup()
            raise
        self.reader = threading.Thread(target=self._read,daemon=True)
        self.reader.start()

    def _read(self):
        try:
            while True:
                line = self.process.stdout.readline(p.MAX_MESSAGE+len(p.MARK)+2)
                if not line:
                    break
                if line.startswith(p.MARK):
                    self.messages.put_nowait(p.decode(line[len(p.MARK):]))
                else:
                    self.tail.append(line[-1500:].decode("utf-8","replace"))
        except Exception as e:
            self.tail.append(str(e))
        finally:
            try:
                self.messages.put_nowait(None)
            except queue.Full:
                pass

    def request(self, op, revision, payload):
        self.serial += 1
        req = {"protocol":p.VERSION,"session_id":self.session_id,"request_id":uuid.uuid4().hex,
               "base_revision":revision,"seq":self.serial,"op":op,"payload":payload}
        try:
            self.process.stdin.write(p.encode(req))
            self.process.stdin.flush()
            deadline=time.monotonic()+self.timeout
            while True:
                if self.cancelled():raise RuntimeError("Sesión de vista cancelada")
                remaining=deadline-time.monotonic()
                if remaining<=0:raise TimeoutError("Blender residente superó el tiempo límite")
                try:
                    res=self.messages.get(timeout=min(.15,remaining))
                    break
                except queue.Empty:pass
            if res is None:
                raise RuntimeError("Blender residente terminó: "+"".join(self.tail)[-1400:])
            if any(res.get(k)!=req[k] for k in ("protocol","session_id","request_id","base_revision","seq")):
                raise ValueError("Respuesta fuera de sesión")
            if res.get("status")!="ok":
                raise RuntimeError(res.get("error","Error de cálculo"))
            key = res["topology_id"]
            if not isinstance(key,str) or len(key)!=64 or any(c not in "0123456789abcdef" for c in key):
                raise ValueError("Identificador de topología inválido")
            topology = p.read_arrays(self.folder,"topology.npz") if key!=self.topology_id else self.topology
            frame = p.read_arrays(self.folder,"frame.npz")
            p.validate_frame(frame,topology)
            self.topology_id,self.topology = key,topology
            return key,frame,topology,res["result"]
        except BaseException:
            self.close()
            raise

    def close(self):
        process = getattr(self,"process",None)
        if process is not None:
            if process.poll() is None:
                # Cerrar la entrada dispara EOF; si el cálculo está bloqueado, matar el árbol.
                try:
                    process.stdin.close()
                    process.wait(timeout=2)
                except (OSError,subprocess.TimeoutExpired):
                    kill_tree(process)
            self.reader.join(3)
            for stream in (process.stdin,process.stdout):
                if stream and not stream.closed:
                    try:stream.close()
                    except OSError:pass
            self.process = None
        self.temp.cleanup()
