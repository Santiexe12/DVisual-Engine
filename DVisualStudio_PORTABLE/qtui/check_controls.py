"""One focused native Qt input test (no camera, Blender or project required)."""
import os,sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from qtui import activate
activate()
from qtui.binding import C,W,Qt,BINDING
from qtui.bridge import app
from qtui.binding import G
import tkinter as tk
from tkinter import ttk
r=tk.Tk();r.geometry("600x440")
seen=[]
b=ttk.Button(r,text="Aceptar",command=lambda:seen.append("button"));b.pack()
v=tk.IntVar(value=100);s=ttk.Spinbox(r,from_=85,to=125,textvariable=v,width=5);s.pack()
c=tk.Canvas(r,width=400,height=300);c.pack(fill="both",expand=True);c.bind("<ButtonPress-1>",lambda e:seen.append(("canvas",e.x,e.y)))
app().processEvents()
def click(widget,p):
    for typ,buttons in [(C.QEvent.MouseButtonPress,Qt.LeftButton),(C.QEvent.MouseButtonRelease,Qt.NoButton)]:
        event=G.QMouseEvent(typ,C.QPointF(p),C.QPointF(widget.mapToGlobal(p)),Qt.LeftButton,buttons,Qt.NoModifier)
        app().sendEvent(widget,event)
click(b.q,b.q.rect().center())
app().sendEvent(s.q,G.QKeyEvent(C.QEvent.KeyPress,Qt.Key_Up,Qt.NoModifier))
click(c.q.viewport(),C.QPoint(20,20))
app().processEvents()
print(BINDING,seen,v.get())
assert "button" in seen and sum(isinstance(x,tuple) and x[0]=="canvas" for x in seen)==1
assert v.get()==101
r.destroy()
print("OK: native button, QSpinBox, and QGraphicsView mouse event")
