"""Process counters, no dependency on psutil. Values are MiB or unavailable."""
import os
from pathlib import Path

def memory():
    try:
        if os.name=="nt":
            import ctypes as c
            from ctypes import wintypes as w
            class Counters(c.Structure):
                _fields_=[("cb",w.DWORD),("faults",w.DWORD)]+[(name,c.c_size_t) for name in
                    ("peak","rss","a","b","c","d","e","f","private")]
            counter=Counters()
            counter.cb=c.sizeof(counter)
            if c.windll.psapi.GetProcessMemoryInfo(c.windll.kernel32.GetCurrentProcess(),c.byref(counter),counter.cb):
                return counter.rss//1048576,counter.peak//1048576
        else:
            lines=Path("/proc/self/status").read_text().splitlines()
            fields={s.split(":")[0]:int(s.split()[1])//1024 for s in lines if s.startswith(("VmRSS:","VmHWM:"))}
            return fields["VmRSS"],fields["VmHWM"]
    except (OSError,ValueError,KeyError,AttributeError):pass
    return None,None
