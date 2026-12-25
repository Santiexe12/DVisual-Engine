"""Real editor smoke: python workspace/tests/check_w3.py character deep_ocean (use Xvfb in Linux)."""
import os,sys,tempfile,time,traceback
from pathlib import Path
p=Path(__file__).resolve().parents[2];sys.path[:0]=[str(p),str(p/'character_core'),str(p/'character_core/src'),str(p/'multicam_mocap_core'),str(p/'multicam_mocap_core/src'),str(p/'optimization_core/src')]
import tkinter as tk
from tkinter import ttk
from workspace.model import Store
key=sys.argv[1];theme=sys.argv[2];sandbox=tempfile.TemporaryDirectory();os.environ['LOCALAPPDATA']=sandbox.name;os.environ['HOME']=sandbox.name;home=Path(sandbox.name)/'DVisualDesktop';store=Store(home/'workspace.json');lay=store.state['layout'];lay['font']='Arial';lay['font_scale']=110;lay['tiles'][key]['accent']='#7b8edc';lay['tiles'][key]['icon']=store.assets.put((p/'desktop/DVisual_Logo_128.png').read_bytes(),'png');store.set_appearance(theme,lay)
if key=='character':
 import dvisual_character as m
 from character_core.config import load_config
 from character_core.api import CharacterCore
 cfg=load_config();cfg['project']['output_root']=str(home/'chars');r=tk.Tk();app=m.App(r,CharacterCore(cfg))
elif key=='motion':
 import dvisual_motion as m
 from mocap_core.api import MocapCore
 r=tk.Tk();app=m.App(r,MocapCore(home/'sessions'))
elif key=='animation':
 from mocap_core.animation.editor import ui as m
 r=tk.Tk();app=m.Editor(r)
elif key=='facial':
 from mocap_core.facial.editor import ui as m
 r=tk.Tk();app=m.App(r)
else:
 from optimization_core.editor import app as m
 r=tk.Tk();app=m.App(r)
errors=[]
r.report_callback_exception=lambda *args:errors.append(''.join(traceback.format_exception(*args)))
r.update();r.update_idletasks();r.update();s=ttk.Style(r)
assert r.cget('bg')==m.LOOK.c['bg'],(r.cget('bg'),m.LOOK.c)
assert s.lookup('TButton','foreground')==m.LOOK.c['text']
assert m.LOOK.c['accent']=='#7b8edc'
def children(w):
 for c in w.winfo_children():
  yield c;yield from children(c)
allw=list(children(r));assert len(allw)>30
assert any(isinstance(w,tk.Label) and w.cget('text')==m.LOOK.key.capitalize()+' Studio' for w in allw)
assert any(hasattr(w,'_dv_icon') for w in allw)
assert m.LOOK.font(10)[0:2]==('Arial',11)
panes=[w for w in allw if isinstance(w,ttk.Panedwindow)]
if key!='motion':
 assert panes
 pane=panes[0];r.update();pane.sashpos(0,int(pane.winfo_width()*.30));pane.event_generate('<ButtonRelease-1>',x=10,y=10);r.update();assert (home/'studio_panels.json').exists()
print(key,theme,'widgets',len(allw),'panes',len(panes),'size',r.winfo_width(),r.winfo_height(),'errors',errors,flush=True)
assert not errors
# Critical cancel/progress remains mapped at 1366x768.
progress=app.progress
assert progress.winfo_ismapped(), (key,'progress hidden')
assert progress.winfo_rooty()+progress.winfo_height() <= r.winfo_rooty()+r.winfo_height(), (key,'progress clipped')
app.close();deadline=time.monotonic()+3
while time.monotonic()<deadline:
 try:
  if not r.winfo_exists():break
  r.update();time.sleep(.02)
 except tk.TclError:break
