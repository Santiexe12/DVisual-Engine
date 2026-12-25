"""Native Windows waveOut playback; no global mixer volume changes.
One short PCM buffer at a time, software volume, pause/reset via waveOut.
"""
import ctypes as C
import threading,time,wave,array
from ctypes import wintypes as W

class Format(C.Structure):
    _fields_=[('tag',W.WORD),('channels',W.WORD),('rate',W.DWORD),('avg',W.DWORD),('align',W.WORD),('bits',W.WORD),('extra',W.WORD)]
class Header(C.Structure):
    _fields_=[('data',C.c_void_p),('length',W.DWORD),('recorded',W.DWORD),('user',C.c_size_t),('flags',W.DWORD),('loops',W.DWORD),('next',C.c_void_p),('reserved',C.c_size_t)]

class WaveOut:
    def __init__(self,path,volume):
        self.path=path;self.volume=volume;self.handle=C.c_void_p();self.stop_event=threading.Event();self.paused=False;self.error=None;self.lock=threading.RLock()
        self.lib=C.WinDLL('winmm')
        for name in ('waveOutPause','waveOutRestart','waveOutReset','waveOutClose'):
            getattr(self.lib,name).argtypes=[C.c_void_p]
        for name in ('waveOutPrepareHeader','waveOutUnprepareHeader','waveOutWrite'):
            getattr(self.lib,name).argtypes=[C.c_void_p,C.POINTER(Header),W.UINT]
        self.lib.waveOutOpen.argtypes=[C.POINTER(C.c_void_p),W.UINT,C.POINTER(Format),C.c_size_t,C.c_size_t,W.DWORD]
        with wave.open(str(path),'rb') as w:rate=w.getframerate()
        fmt=Format(1,1,rate,rate*2,2,16,0)
        self.check(self.lib.waveOutOpen(C.byref(self.handle),0xffffffff,C.byref(fmt),0,0,0))
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def check(self,code):
        if code:
            buf=C.create_unicode_buffer(256);self.lib.waveOutGetErrorTextW(code,buf,256);raise OSError(buf.value or f'waveOut error {code}')
    def run(self):
        try:
            with wave.open(str(self.path),'rb') as w:
                # Queue two 100-ms blocks so audio remains continuous while volume changes.
                buffers=[]
                while not self.stop_event.is_set():
                    for b,h in list(buffers):
                        if h.flags&1:
                            with self.lock:self.check(self.lib.waveOutUnprepareHeader(self.handle,C.byref(h),C.sizeof(h)))
                            buffers.remove((b,h))
                    if self.paused or len(buffers)>=2:
                        self.stop_event.wait(.01);continue
                    data=w.readframes(max(1,w.getframerate()//10))
                    if not data:
                        if not buffers:break
                        self.stop_event.wait(.01);continue
                    a=array.array('h');a.frombytes(data);gain=max(0,min(100,self.volume))/100
                    if gain!=1:data=array.array('h',(round(x*gain) for x in a)).tobytes()
                    b=C.create_string_buffer(data);h=Header(C.addressof(b),len(data),0,0,0,0,None,0)
                    with self.lock:
                        self.check(self.lib.waveOutPrepareHeader(self.handle,C.byref(h),C.sizeof(h)))
                        try:self.check(self.lib.waveOutWrite(self.handle,C.byref(h),C.sizeof(h)))
                        except Exception:self.lib.waveOutUnprepareHeader(self.handle,C.byref(h),C.sizeof(h));raise
                    buffers.append((b,h))
        except Exception as e:self.error=e
        finally:
            with self.lock:
                if self.handle:
                    self.lib.waveOutReset(self.handle)
                    for b,h in locals().get('buffers',[]):self.lib.waveOutUnprepareHeader(self.handle,C.byref(h),C.sizeof(h))
                    self.lib.waveOutClose(self.handle);self.handle=C.c_void_p()
    def pause(self):
        with self.lock:
            if self.handle:
                self.check((self.lib.waveOutRestart if self.paused else self.lib.waveOutPause)(self.handle));self.paused=not self.paused
    def stop(self):
        self.stop_event.set()
        with self.lock:
            if self.handle:self.lib.waveOutReset(self.handle)
        self.thread.join(timeout=2)
        if self.thread.is_alive():raise OSError('No se pudo cerrar waveOut')
