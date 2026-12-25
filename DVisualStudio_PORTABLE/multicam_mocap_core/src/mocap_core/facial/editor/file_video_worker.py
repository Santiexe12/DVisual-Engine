"""Disposable file-only local decoder. Binary latest frame protocol; never opens cameras."""
import json,struct,sys

def main():
    cap=None;out=sys.stdout.buffer
    try:
        import cv2
        cap=cv2.VideoCapture(sys.argv[1])
        if not cap.isOpened():raise RuntimeError("No se puede abrir monitor local")
        last=-2
        for line in sys.stdin:
            i=int(line.strip())
            if i!=last+1:cap.set(cv2.CAP_PROP_POS_FRAMES,i)
            ok,frame=cap.read()
            if not ok:raise RuntimeError("Cuadro no disponible")
            last=i;h,w=frame.shape[:2];scale=min(1.,320/w,240/h)
            rgb=cv2.cvtColor(cv2.resize(frame,(max(1,int(w*scale)),max(1,int(h*scale)))),cv2.COLOR_BGR2RGB)
            h,w=rgb.shape[:2];out.write(struct.pack("<III",h,w,0));out.write(rgb.tobytes());out.flush()
    except Exception as exc:
        message=str(exc).encode("utf-8")[:4096];out.write(struct.pack("<III",0,0,len(message)));out.write(message);out.flush()
    finally:
        if cap is not None:cap.release()
if __name__=="__main__":main()
