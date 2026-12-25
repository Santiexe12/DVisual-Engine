"""Un destino de arrastre por contexto. El blit se ejecuta en GPU, sin leer WGL."""
import ctypes as C
from .rendering import U,I,P

class Target:
    def __init__(self,pipe):
        self.pipe=pipe
        self.ids=None
        self.size=None
        self.destination=None
        self.available=False
        try:
            if pipe.number(pipe.version)<(3,0):return
            for name,args in {
                "GenFramebuffers":(None,I,P),"DeleteFramebuffers":(None,I,P),
                "BindFramebuffer":(None,U,U),"CheckFramebufferStatus":(U,U),
                "GenRenderbuffers":(None,I,P),"DeleteRenderbuffers":(None,I,P),
                "BindRenderbuffer":(None,U,U),"RenderbufferStorage":(None,U,U,I,I),
                "FramebufferRenderbuffer":(None,U,U,U,U),
                "BlitFramebuffer":(None,I,I,I,I,I,I,I,I,U,U),"GetError":(U,)
            }.items():pipe.bind(name,*args)
            self.available=True
        except (AttributeError,RuntimeError,ValueError):pass

    def close(self):
        if not self.ids:return
        f,r=self.ids
        self.pipe.BindFramebuffer(0x8D40,0)
        self.pipe.DeleteFramebuffers(1,C.byref(f))
        self.pipe.DeleteRenderbuffers(2,r)
        self.ids=self.size=self.destination=None

    def bind(self,w,h,scale):
        if not self.available or scale>=1:return w,h
        s=min(scale,(2073600/(w*h))**.5)
        size=max(1,round(w*s)),max(1,round(h*s))
        p=self.pipe
        if self.size!=size:
            self.close()
            f,r=U(),(U*2)()
            p.GenFramebuffers(1,C.byref(f))
            p.GenRenderbuffers(2,r)
            self.ids=f,r
            p.BindFramebuffer(0x8D40,f)
            for rb,fmt,attachment in ((r[0],0x8058,0x8CE0),(r[1],0x81A6,0x8D00)):
                p.BindRenderbuffer(0x8D41,rb)
                p.RenderbufferStorage(0x8D41,fmt,*size)
                p.FramebufferRenderbuffer(0x8D40,attachment,0x8D41,rb)
            p.BindRenderbuffer(0x8D41,0)
            status=p.CheckFramebufferStatus(0x8D40)
            if p.GetError() or status!=0x8CD5:
                self.close()
                self.available=False
                return w,h
            self.size=size
        else:p.BindFramebuffer(0x8D40,self.ids[0])
        self.destination=w,h
        return size

    def resolve(self):
        if self.destination:
            p=self.pipe
            p.BindFramebuffer(0x8CA9,0)
            p.BlitFramebuffer(0,0,*self.size,0,0,*self.destination,0x4000,0x2601)
            p.BindFramebuffer(0x8D40,0)
            self.destination=None
