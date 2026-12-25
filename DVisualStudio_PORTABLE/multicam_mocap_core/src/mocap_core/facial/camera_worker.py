"""Internal F1 camera subprocess. One device, one detector, one bounded latest frame."""
import json
import struct
import sys
from pathlib import Path
from ..paths import atomic_open,write_json
from .contracts import read_json
from .project import Job
from .media import _record_camera

def main():
    request=read_json(sys.argv[1]);folder=Path(request["folder"])
    def monitor(frame,info):
        data=json.dumps(info,allow_nan=False).encode("utf-8");h,w=frame.shape[:2]
        with atomic_open(folder/"latest.bin","wb") as f:
            f.write(struct.pack("<III",len(data),h,w));f.write(data);f.write(frame.tobytes())
    try:
        info=_record_camera(job=Job(monitor=monitor),**request)
        reply={"ok":True,"info":info}
    except Exception as exc:reply={"ok":False,"error":str(exc)}
    write_json(folder/"result.json",reply)

if __name__=="__main__":main()
