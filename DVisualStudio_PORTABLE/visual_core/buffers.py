"""VBO opcional para arrays ya evaluados. No conserva escenas anteriores."""
import ctypes as C
from .rendering import I,U,P

class Buffers:
    LIMIT=96*1024**2
    def __init__(self,pipe):
        self.p=pipe
        self.slots={}
        self.bytes=self.uploads=self.updates=0
        self.enabled=False
        try:
            if pipe.number(pipe.version)<(1,5):return
            for name,args in {"GenBuffers":(I,P),"DeleteBuffers":(I,P),"BindBuffer":(U,U),
                              "BufferData":(U,C.c_ssize_t,P,U),"BufferSubData":(U,C.c_ssize_t,C.c_ssize_t,P)}.items():
                pipe.bind(name,None,*args)
            pipe.bind("GetError",U)
            self.enabled=True
        except (AttributeError,RuntimeError,ValueError):pass

    def drop(self,key):
        handle,source=self.slots.pop(key)
        self.p.DeleteBuffers(1,C.byref(handle))
        self.bytes-=source.nbytes

    def retain(self,keys):
        for key in set(self.slots).difference(keys):self.drop(key)

    def reset(self):
        if self.enabled:
            self.p.BindBuffer(0x8892,0)
            self.p.BindBuffer(0x8893,0)

    def pointer(self,key,array,element=False,dynamic=False):
        ptr=array.ctypes.data_as(P)
        if not self.enabled:return ptr
        p=self.p
        target=0x8893 if element else 0x8892
        if key in self.slots:
            handle,last=self.slots[key]
            if last.nbytes!=array.nbytes:self.drop(key)
            else:
                p.BindBuffer(target,handle)
                if last is array:return None
                p.BufferSubData(target,0,array.nbytes,ptr)
                if p.GetError():raise RuntimeError("Actualización de malla fallida")
                self.updates+=1
                self.slots[key]=handle,array
                return None
        if self.bytes+array.nbytes>self.LIMIT:
            p.BindBuffer(target,0)
            return ptr
        handle=U()
        p.GenBuffers(1,C.byref(handle))
        p.BindBuffer(target,handle)
        p.BufferData(target,array.nbytes,ptr,0x88E8 if dynamic else 0x88E4)
        if p.GetError():
            p.DeleteBuffers(1,C.byref(handle))
            p.BindBuffer(target,0)
            return ptr
        self.bytes+=array.nbytes
        self.slots[key]=handle,array
        self.uploads+=1
        return None
