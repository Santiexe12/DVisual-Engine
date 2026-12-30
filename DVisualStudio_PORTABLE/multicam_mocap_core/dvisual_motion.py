"""D'Visual Motion — desktop client for MocapCore 0.5."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
import threading, queue, time, json, os, sys, subprocess, base64, math
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"src"))
BG="#11151d"; PANEL="#1b2230"; FG="#e5edf7"; MUTED="#98a9be"; BLUE="#53a8ff"
# W3: load the shared visual contract from the installed suite (also for direct entry).
for _suite_parent in Path(__file__).resolve().parents:
    if (_suite_parent / "workspace" / "studio.py").is_file():
        sys.path.insert(0,str(_suite_parent));sys.path.insert(0,str(_suite_parent/"character_core/src"));break
from workspace.studio import StudioLook
LOOK=StudioLook('motion')
BG=LOOK.c['bg']; PANEL=LOOK.c['panel']; FG=LOOK.c['text']; MUTED=LOOK.c['muted']; BLUE=LOOK.c['accent']

STAGES={"sync":"Sincronizar","tracking":"Detectar cuerpo y manos","calibration":"Calibrar","reconstruction":"Reconstruir","instrument":"Instrumento","retarget":"Adaptar personaje","export":"Exportar"}
class App:
 def __init__(self,w,core):
  self.w=w; self.core=core; self.q=queue.Queue(); self.session=None; self.job=None; self.busy=False; self.recording=False; self.devices={}; self.skeleton=None; self.play=False; self.angle=0; self.images={}; self.last=0
  self.animation_window=None
  self.sub=core.subscribe_events(lambda e:self.q.put(("event",e)))
  w.title("D'Visual Engine | Motion"); LOOK.size(w,1120,760,850,650); w.configure(bg=BG)
  st=ttk.Style(w); st.theme_use("clam"); st.configure(".",background=PANEL,foreground=FG,fieldbackground="#252f40",font=LOOK.font(10)); st.configure("TFrame",background=BG); st.configure("TButton",padding=7); st.map("TButton",background=[("active","#344b66")]); st.configure("TLabel",background=BG); st.configure("TCheckbutton",background=BG); st.configure("TNotebook",background=BG); st.configure("TNotebook.Tab",padding=(15,8)); st.configure("Horizontal.TProgressbar",background=BLUE)
  LOOK.style(w)
  self.vars={k:tk.StringVar(value=v) for k,v in {"cam0":"","cam1":"","quality":"Ligero","posture":"De pie","format":"canonical","rig":"","profile":str(ROOT/"configs/retarget_mixamo.json"),"calibration":"","pattern":"","annotations":"","instrument":"","output":"","blender":"","offset":"","clip":"full_take","start":"0","end":"1"}.items()}
  self.accept=tk.BooleanVar(); self.loop=tk.BooleanVar()
  top=LOOK.masthead(w,self)
  ttk.Label(top,text="ESTUDIO DE CAPTURA  •  LOCAL",foreground=MUTED).pack(side="right")
  self.status=tk.StringVar(value="Sin sesión"); ttk.Label(w,textvariable=self.status,padding=(16,0)).pack(anchor="w")
  bar=LOOK.commands(w)
  self.btn(bar,"Abrir sesión",self.open_session); self.btn(bar,"Carpeta de sesión",self.open_folder); self.btn(bar,"Diagnóstico",lambda:self.work("Diagnóstico",self.core.capabilities,self.show_result)); self.btn(bar,"Instalar modelos",self.models); self.btn(bar,"Animation",self.open_animation)
  from workspace.face_map import launch
  self.btn(bar,"Face Map",launch)
  if getattr(w,'quick',None):self.btn(bar,"Captura rápida",self.quick_mode)
  self.tabs=ttk.Notebook(w); self.tabs.pack(fill="both",expand=True,padx=16,pady=8)
  self.capture=ttk.Frame(self.tabs,padding=12); self.process=ttk.Frame(self.tabs,padding=12); self.review=ttk.Frame(self.tabs,padding=12); self.export=ttk.Frame(self.tabs,padding=12)
  for tab,title in [(self.capture,"01  Capturar"),(self.process,"02  Procesar"),(self.review,"03  Revisar"),(self.export,"04  Exportar")]: self.tabs.add(tab,text=title)
  self.build_capture(); self.build_process(); self.build_review(); self.build_export()
  bottom=ttk.Frame(w,padding=(16,0,16,12)); bottom.pack(side="bottom",fill="x",before=self.tabs)
  self.progress=ttk.Progressbar(bottom,mode="determinate"); self.progress.pack(fill="x")
  self.log=tk.Text(bottom,height=3,bg=PANEL,fg=MUTED,insertbackground=FG,relief="flat",font=("Consolas",9),state="disabled"); self.log.pack(fill="x",pady=5)
  self.btn(bottom,"Cancelar trabajo",self.cancel)
  w.protocol("WM_DELETE_WINDOW",self.close); w.after(80,self.tick)
 def btn(self,p,t,f): 
  b=ttk.Button(p,text=t,command=f); b.pack(side="left",padx=4,pady=4); return b
 def row(self,p,label,key,choices=None,file=False,directory=False):
  r=ttk.Frame(p); r.pack(fill="x",pady=3); ttk.Label(r,text=label,width=24).pack(side="left")
  v=self.vars[key]
  e=ttk.Combobox(r,textvariable=v,values=choices,state="readonly") if choices is not None else ttk.Entry(r,textvariable=v)
  e.pack(side="left",fill="x",expand=True)
  if file or directory:
   def pick():
    x=filedialog.askdirectory() if directory else filedialog.askopenfilename()
    if x:v.set(x)
   self.btn(r,"Buscar",pick)
  return e
 def build_capture(self):
  p=self.capture
  ttk.Label(p,text="Graba una toma o importa vídeos existentes.",font=LOOK.font(14,"bold")).pack(anchor="w")
  r=ttk.Frame(p); r.pack(fill="x"); self.btn(r,"Detectar cámaras",lambda:self.work("Buscando cámaras",self.core.list_devices,self.set_devices)); self.btn(r,"Importar vídeos",self.import_video)
  self.cam_boxes=[self.row(p,"Cámara principal","cam0",[]),self.row(p,"Cámara secundaria","cam1",[])]
  self.row(p,"Calidad","quality",["Ligero","Alta"]); self.row(p,"Postura","posture",["De pie","Sentado"])
  r=ttk.Frame(p); r.pack(fill="x"); self.btn(r,"● Grabar",self.record).configure(style="Accent.TButton"); self.btn(r,"■ Detener y guardar",self.stop)
  self.preview=ttk.Frame(p); self.preview.pack(fill="both",expand=True,pady=8)
  self.views=[]
  for i in range(2):
   l=tk.Label(self.preview,text=f"Cámara {i+1} · vista durante grabación",bg=PANEL,fg=MUTED); l.pack(side="left",fill="both",expand=True,padx=4); self.views.append(l)
 def build_process(self):
  p=self.process; ttk.Label(p,text="Convierte tu toma en movimiento",font=LOOK.font(14,"bold")).pack(anchor="w")
  ttk.Label(p,text="Sin calibración: profundidad estimada, no medición 3D real.",foreground=MUTED).pack(anchor="w")
  self.row(p,"Calibración existente","calibration",file=True); self.row(p,"Patrón medido (opcional)","pattern",file=True)
  ttk.Checkbutton(p,text="Confirmo que las cámaras no se movieron desde la calibración",variable=self.accept).pack(anchor="w")
  self.row(p,"Desfase cámara 2 (s)","offset"); self.row(p,"Anotaciones instrumento","annotations",file=True); self.row(p,"Perfil instrumento","instrument",file=True)
  r=ttk.Frame(p); r.pack(fill="x"); self.btn(r,"Procesar movimiento",lambda:self.pipeline(False)).configure(style="Accent.TButton"); self.btn(r,"Marcar sincronía",self.mark)
  self.stage_labels={}
  for k,v in STAGES.items():
   r=ttk.Frame(p); r.pack(fill="x",pady=2); ttk.Label(r,text=v,width=30).pack(side="left"); l=ttk.Label(r,text="Pendiente",foreground=MUTED); l.pack(side="left"); self.stage_labels[k]=l
 def build_review(self):
  p=self.review; self.quality_label=ttk.Label(p,text="Carga una reconstrucción para revisar el movimiento.",wraplength=800); self.quality_label.pack(anchor="w")
  r=ttk.Frame(p); r.pack(fill="x"); self.btn(r,"Cargar esqueleto",self.load_skeleton); self.btn(r,"▶ / Pausa",self.toggle); self.btn(r,"Girar vista",self.rotate)
  self.canvas=tk.Canvas(p,bg="#101923",highlightthickness=0); self.canvas.configure(takefocus=True)
  from visual_core.review import Review
  self.review_view=Review(self)
  self.canvas.pack(fill="both",expand=True)
  self.frame=tk.DoubleVar(); self.slider=ttk.Scale(p,from_=0,to=1,variable=self.frame,command=lambda _:self.draw()); self.slider.pack(fill="x"); self.time_label=ttk.Label(p,text="0.00 s"); self.time_label.pack(anchor="w")
 def build_export(self):
  p=self.export; ttk.Label(p,text="Prepara tu animación para el juego",font=LOOK.font(14,"bold")).pack(anchor="w")
  self.row(p,"Formato","format",["canonical","fbx","glb"]); self.row(p,"Personaje destino","rig",file=True); self.row(p,"Perfil de esqueleto","profile",file=True); self.row(p,"Blender (opcional)","blender",file=True); self.row(p,"Carpeta de salida","output",directory=True)
  ttk.Label(p,text="FBX/GLB requieren Blender y un personaje compatible. Canónico conserva los datos.",wraplength=800).pack(anchor="w")
  self.row(p,"Nombre del clip","clip"); self.row(p,"Inicio (segundos)","start"); self.row(p,"Final (segundos)","end"); ttk.Checkbutton(p,text="Repetir en bucle",variable=self.loop).pack(anchor="w")
  r=ttk.Frame(p); r.pack(fill="x"); self.btn(r,"Guardar clip",self.save_clip); self.btn(r,"Ver clips",lambda:self.session_work("Clips",lambda s:self.core.list_clips(s),self.show_result)); self.btn(r,"Exportar animación",lambda:self.pipeline(True)).configure(style="Accent.TButton")
 def logmsg(self,t):
  self.log.configure(state="normal"); self.log.insert("end",str(t)+"\n"); self.log.see("end"); self.log.configure(state="disabled")
 def work(self,title,fn,done=None):
  if self.busy or self.job: messagebox.showinfo("Trabajo activo","Espera o cancela el trabajo actual."); return
  self.busy=True; self.status.set(title); self.progress.configure(mode="indeterminate"); self.progress.start(12)
  def run():
   try:self.q.put(("done",(done,fn())))
   except Exception as e:self.q.put(("error",str(e)))
  threading.Thread(target=run,daemon=True).start()
 def session_work(self,title,fn,done=None):
  if not self.session:messagebox.showinfo("Sesión","Abre o crea una sesión."); return
  s=self.session; self.work(title,lambda:fn(s),done)
 def show_result(self,result):
  win=tk.Toplevel(self.w); win.title("Resultado"); win.geometry("650x420"); t=tk.Text(win,bg=PANEL,fg=FG,wrap="word"); t.pack(fill="both",expand=True); t.insert("1.0",json.dumps(result,ensure_ascii=False,indent=2,default=str)); t.configure(state="disabled")
 def set_devices(self,items):
  self.devices={}; seen=set()
  for d in items:
   if d["physical_id"] in seen:continue
   seen.add(d["physical_id"]); self.devices[f'{d["name"] or "Cámara"} · {d["device_id"]}']=d["device_id"]
  names=list(self.devices); self.cam_boxes[0]["values"]=names; self.cam_boxes[1]["values"]=[""]+names
  self.vars["cam0"].set(names[0] if names else ""); self.vars["cam1"].set(names[1] if len(names)>1 else "")
  if not names:self.logmsg("No se detectaron cámaras. Puedes importar vídeos.")
 def config(self):
  high=self.vars["quality"].get()=="Alta"
  return {"capture":{"width":1280 if high else 640,"height":720 if high else 480,"fps":30,"preview_fps":6},"tracking":{"inference_width":0 if high else 640,"max_workers":1},"reconstruction":{"posture":"seated" if self.vars["posture"].get()=="Sentado" else "standing"}}
 def set_session(self,info):
  self.session=info["path"]; self.skeleton=None; self.play=False; self.status.set("Sesión: "+Path(self.session).name+" · "+info["state"]); self.logmsg(self.session)
  for l in self.stage_labels.values():l.configure(text="Pendiente")
  for k in info.get("stages",{}):
   if k in self.stage_labels:self.stage_labels[k].configure(text="Guardado")
  self.draw()
 def open_session(self):
  p=filedialog.askdirectory()
  if p:self.work("Abriendo sesión",lambda:self.core.inspect_session(p),self.set_session)
 def open_folder(self):
  if not self.session:return
  if sys.platform=="win32":os.startfile(self.session)
  else:subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",self.session])
 def import_video(self):
  paths=filedialog.askopenfilenames(filetypes=[("Vídeos","*.mp4 *.avi *.mov *.mkv *.webm"),("Todos","*")])
  if paths:
   cfg=self.config(); self.work("Importando vídeos",lambda:self.core.import_videos(list(paths),{"config":cfg}),self.set_session)
 def record(self):
  ids=[self.devices.get(self.vars[k].get()) for k in ("cam0","cam1")]; ids=[x for x in ids if x]
  if not ids or len(set(ids))!=len(ids):messagebox.showerror("Cámaras","Selecciona cámaras distintas.");return
  cfg=self.config(); cfg["cameras"]=[{"camera_id":f"cam{i}","device_id":d} for i,d in enumerate(ids)]
  def start():
   info=self.core.create_session(cfg); return info,self.core.start_recording(info["path"])
  def done(x):self.set_session(x[0]); self.job=x[1]; self.recording=True; self.status.set("Grabando…")
  self.work("Preparando grabación",start,done)
 def stop(self):
  if self.recording and self.job:self.core.cancel_job(self.job,action="stop"); self.status.set("Guardando grabación…")
 def cancel(self):
  if self.job:self.core.cancel_job(self.job)
  elif self.busy:self.logmsg("Operación de preparación en curso; espera a que termine.")
 def mark(self):
  if not self.session:return
  cam=simpledialog.askstring("Sincronía","Cámara (cam0, cam1)",initialvalue="cam0"); label=simpledialog.askstring("Sincronía","Nombre del mismo evento en ambas cámaras",initialvalue="palmada")
  sec=simpledialog.askfloat("Sincronía","Segundo del evento",minvalue=0)
  if cam and label and sec is not None:self.session_work("Guardando marca",lambda s:self.core.add_mark(s,cam,label,time_s=sec),self.show_result)
 def pipeline(self,export):
  if not self.session:return messagebox.showinfo("Sesión","Primero captura o importa vídeos.")
  v={k:x.get() for k,x in self.vars.items()}
  opt={"format":v["format"] if export else "canonical"}
  if not export:opt["until"]="instrument" if v["annotations"] else "reconstruction"
  if v["offset"]:
   try:opt["offsets_s"]={"cam1":float(v["offset"])}; opt["sync_method"]="offset"
   except ValueError:return messagebox.showerror("Desfase","Introduce un número.")
  for a,b in [("calibration","calibration"),("pattern","pattern"),("annotations","annotations"),("instrument","instrument_profile"),("rig","rig"),("profile","rig_profile"),("output","output_dir")]:
   if v[a]:opt[b]=v[a]
  if v["calibration"] and not self.accept.get():return messagebox.showerror("Calibración","Confirma que las cámaras no se movieron.")
  if self.accept.get():opt["accept_setup"]=True
  if v["blender"]:opt["config"]={"export":{"blender_executable":v["blender"]}}
  if export and v["format"]!="canonical" and not v["rig"]:return messagebox.showerror("Personaje","Selecciona un personaje destino.")
  def launch(s):
   from mocap_core.paths import read_json, write_json
   manifest=Path(s)/"manifests/pipeline.json"
   if manifest.exists():
    saved=read_json(manifest); saved["options"]={}; write_json(manifest,saved)
   return self.core.run_pipeline(s,opt)
  self.session_work("Preparando procesamiento",launch,self.job_started)
 def job_started(self,j):self.job=j; self.status.set("Procesando…")
 def save_clip(self):
  try:c={"clip_id":self.vars["clip"].get(),"start_s":float(self.vars["start"].get()),"end_s":float(self.vars["end"].get()),"loop":self.loop.get()}
  except ValueError:return messagebox.showerror("Clip","Introduce segundos válidos.")
  self.session_work("Guardando clip",lambda s:self.core.set_clip(s,c),self.show_result)
 def models(self):
  if not messagebox.askyesno("Modelos","Descargar modelos oficiales de pose y manos? Requiere internet una sola vez."):return
  def fetch():
   from mocap_core.tracking import models
   return models.fetch(models.model_dir())
  self.work("Descargando modelos",fetch,self.show_result)
 def load_skeleton(self):
  def load(s):
   d=self.core.get_skeleton(s); q=json.loads((Path(s)/"reconstruction/quality.json").read_text(encoding="utf8"));return d,q
  def done(x):
   self.skeleton,q=x; self.frame.set(0); self.slider.configure(to=max(1,len(self.skeleton["positions_m"])-1)); self.quality_label.configure(text=q["limitation"]); self.vars["end"].set(str(q["duration_s"])); self.draw()
  self.session_work("Cargando movimiento",load,done)
 def toggle(self):self.play=not self.play if self.skeleton is not None else False; self.last=time.monotonic()
 def rotate(self):self.review_view.cam.yaw+=math.pi/4; self.draw()
 def draw(self):self.review_view.request()
 def tick(self):
  try:
   while True:
    kind,data=self.q.get_nowait()
    if kind=="done":
     self.busy=False; self.progress.stop(); self.progress.configure(mode="determinate"); self.status.set("Listo")
     cb,result=data
     if cb:cb(result)
    elif kind=="error":
     self.busy=False; self.progress.stop(); self.progress.configure(mode="determinate"); self.status.set("Error"); self.logmsg(data); messagebox.showerror("Error",data)
    else:
     e=data; self.logmsg(e["message"]); detail=e.get("details",{}); k=detail.get("pipeline_stage")
     if k in self.stage_labels:self.stage_labels[k].configure(text=detail.get("status",""))
     p=e.get("progress") or {}
     if p.get("total"):self.progress.configure(mode="determinate",maximum=p["total"],value=p.get("completed",0))
  except queue.Empty:pass
  if self.job:
   try:
    st=self.core.get_job(self.job)
    if st["state"] not in ("queued","running","stopping"):
     self.job=None; self.recording=False; self.status.set("Trabajo: "+st["state"]); self.logmsg(st.get("error") or st["state"])
     if st["stage"]=="capture" and st["state"] in ("succeeded","partial"):self.logmsg("Toma guardada. Abre Procesar.")
    elif self.recording:
     import cv2
     for k,im in self.core.get_previews(self.session).items():
      i=int(k[3:]); ok,buf=cv2.imencode(".png",im)
      if ok and i<2:
       self.images[i]=tk.PhotoImage(data=base64.b64encode(buf.tobytes()).decode()); self.views[i].configure(image=self.images[i],text="")
   except Exception as e:self.logmsg(e)
  if self.play and self.skeleton is not None:
   now=time.monotonic(); d=self.skeleton; i=int(self.frame.get()); times=d["times_ns"]; target=int(times[i])+int((now-self.last)*1e9)
   import numpy as np
   n=int(np.searchsorted(times,target,side="right")-1)
   if n>i:self.frame.set(n); self.last=now; self.draw()
   if n>=len(times)-1:self.play=False
  self.w.after(100,self.tick)
 def open_animation(self):
  if self.job or self.busy or self.recording:
   messagebox.showinfo("Animation","Detén o espera el trabajo de Motion antes de abrir Animation.");return
  if self.animation_window is not None:
   self.animation_window.lift();return
  self.play=False
  # Owned window: one event loop and the same Motion engine/session.
  editor_root=tk.Toplevel(self.w)
  self.animation_window=editor_root
  def back():
   self.animation_window=None;self.w.deiconify();self.w.lift()
  try:
   from mocap_core.animation.editor.ui import Editor
   Editor(editor_root,core=self.core,session_ref=self.session,on_close=back)
   self.w.withdraw()
  except Exception as exc:
   editor_root.destroy();back();messagebox.showerror("Animation",str(exc),parent=self.w)
 def quick_mode(self):
  if self.busy or self.job or self.animation_window is not None:
   messagebox.showinfo('Motion','Finaliza el trabajo actual antes de cambiar de modo.');return
  self.play=False;self.w.withdraw();self.w.quick.show();self.w.quick.raise_()
 def close(self):
  if self.animation_window is not None:self.animation_window.lift();return
  if self.job or self.busy:messagebox.showinfo("Trabajo activo","Detén o espera el trabajo antes de cerrar.");return
  if getattr(self.w,'quick',None) and not self.w.quick.replace_ok():return
  self.review_view.close()
  self.w.destroy()
def main():
 # Optional when this core is distributed independently of DVisual Engine.
 from pathlib import Path as _LocalePath
 import sys as _locale_sys
 _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
 if _locale_root is not None:
     if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
     from dvisual_i18n import install_ui
     install_ui()
 w=tk.Tk()
 try:
  from mocap_core.api import MocapCore
  core=MocapCore(Path.home()/"DVisual"/"sessions")
 except Exception as e:
  messagebox.showerror("Instalación incompleta",str(e)+"\nEjecuta instalar_windows.bat primero.");w.destroy();return
 import os
 if getattr(tk,'_DV_QT',False) and not os.environ.get('DV_NATIVE_PROJECT'):
  from mocap_core.quick.ui import Quick
  w.withdraw()
  def advanced():
   if not hasattr(w,'editor'):w.editor=App(w,core)
   w.deiconify();w.lift()
  def finished():
   if hasattr(w,'editor'):w.editor.review_view.close()
   w.destroy()
  def open_unified_animation(path):
   from mocap_core.animation.editor.ui import Editor
   editor_root=tk.Toplevel(w)
   def back():
    w.quick.show();w.quick.raise_()
   try:Editor(editor_root,core=core,initial_project=path,on_close=back)
   except Exception:editor_root.destroy();back();raise
  w.quick=Quick(advanced,finished,open_unified_animation);w.quick.show()
 else:
  app=App(w,core)
  if os.environ.get("DV_NATIVE_PROJECT"):app.work("Abriendo sesión",lambda:core.inspect_session(os.environ["DV_NATIVE_PROJECT"]),app.set_session)
 w.mainloop()
if __name__=="__main__":main()
