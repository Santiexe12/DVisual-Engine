"""Developer smoke test: run in an isolated X11 session with xdotool, libX11 and the installed package. Do not run on a user desktop with active projects."""
import ctypes as C, subprocess as S, time, os
X=C.CDLL("libX11.so.6")
X.XOpenDisplay.restype=C.c_void_p
D=X.XOpenDisplay(None)
assert D
class Hint(C.Structure):
    _fields_=[("res_name",C.c_char_p),("res_class",C.c_char_p)]
class Msg(C.Structure):
    _fields_=[("type",C.c_int),("serial",C.c_ulong),("send_event",C.c_int),("display",C.c_void_p),("window",C.c_ulong),("message_type",C.c_ulong),("format",C.c_int),("data",C.c_long*5)]
class Event(C.Union):
    _fields_=[("xclient",Msg),("pad",C.c_long*24)]
X.XGetClassHint.argtypes=[C.c_void_p,C.c_ulong,C.POINTER(Hint)]
X.XInternAtom.argtypes=[C.c_void_p,C.c_char_p,C.c_int]; X.XInternAtom.restype=C.c_ulong
X.XSendEvent.argtypes=[C.c_void_p,C.c_ulong,C.c_int,C.c_long,C.POINTER(Event)]
X.XFlush.argtypes=[C.c_void_p]
p=S.Popen(["/usr/bin/dvisual-studio"],env={**os.environ,"QT_QPA_PLATFORM":"xcb"})
try:
    for _ in range(60):
        r=S.run(["xdotool","search","--onlyvisible","--name","Workspace"],capture_output=True,text=True)
        if r.returncode==0:break
        if p.poll() is not None:raise RuntimeError("exited "+str(p.returncode))
        time.sleep(.5)
    else:raise RuntimeError("Workspace not visible")
    w=int(r.stdout.splitlines()[0]); print("Visible window:",S.check_output(["xdotool","getwindowname",str(w)],text=True).strip(),flush=True)
    h=Hint(); assert X.XGetClassHint(D,w,C.byref(h))
    print("WM_CLASS:",h.res_name,h.res_class,flush=True)
    assert h.res_class==b"io.dvisual.Studio",h.res_class
    time.sleep(1)
    m=Event(); m.xclient.type=33;m.xclient.display=D;m.xclient.window=w
    m.xclient.message_type=X.XInternAtom(D,b"WM_PROTOCOLS",0);m.xclient.format=32
    m.xclient.data[0]=X.XInternAtom(D,b"WM_DELETE_WINDOW",0)
    assert X.XSendEvent(D,w,0,0,C.byref(m));X.XFlush(D)
    code=p.wait(timeout=12);assert code==0,code
    print("Clean exit: PASS",flush=True)
finally:
    if p.poll() is None:p.terminate();p.wait(timeout=5)
