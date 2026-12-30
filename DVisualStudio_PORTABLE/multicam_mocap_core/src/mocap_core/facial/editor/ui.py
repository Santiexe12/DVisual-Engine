"""Facial Studio F2. Standalone Tk app, all heavy work in one cancellable controller."""
from __future__ import annotations
import copy,json,sys,tempfile,time
import numpy as np
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog as fd,messagebox as mb,simpledialog as sd
from .. import api,audio,detector,edits,media,rig
from ...quick import models as auto
from ..contracts import require
from .session import Session,Jobs,FileVideo,AudioPlayer
from .preview import nearest
from .views import Viewport,Timeline,photo,BG,PANEL,TEXT,MUTED,ACCENT,GRID

for _suite_parent in Path(__file__).resolve().parents:
    if (_suite_parent / "workspace" / "studio.py").is_file():
        sys.path.insert(0,str(_suite_parent));break
from workspace.studio import StudioLook
LOOK=StudioLook('facial')
BG=LOOK.c['bg']; PANEL=LOOK.c['panel']; TEXT=LOOK.c['text']; MUTED=LOOK.c['muted']; ACCENT=LOOK.c['accent']; GRID=LOOK.c['border']

class App:
    def __init__(self,root,blender=""):
        self.root=root;self.session=Session(blender);self.jobs=Jobs();self.snap=None;self.video=None;self.player=AudioPlayer()
        self.t=0.;self.playing=False;self.clock=0.;self.closing=False;self.monitor_image=None;self.video_requested=None
        self.root.title("DVisual Engine — Facial | Alpha 0.5 · F2");LOOK.size(root,1320,850,1000,700);root.configure(bg=BG)
        style=ttk.Style(root);style.theme_use("clam")
        style.configure(".",background=PANEL,foreground=TEXT,fieldbackground=BG,font=LOOK.font(10))
        style.configure("TFrame",background=PANEL);style.configure("TLabel",background=PANEL,foreground=TEXT)
        style.configure("TButton",background=GRID,foreground=TEXT,padding=(7,5));style.map("TButton",background=[("active","#416071"),("disabled",PANEL)])
        style.configure("TCombobox",fieldbackground=BG,foreground=TEXT);style.map("TCombobox",fieldbackground=[("readonly",BG)],foreground=[("readonly",TEXT)])
        style.configure("TCheckbutton",background=PANEL,foreground=TEXT);style.configure("Treeview",background=BG,fieldbackground=BG,foreground=TEXT)
        style.configure("Header.TLabel",font=LOOK.font(13,"bold"),foreground=ACCENT)
        LOOK.style(root,"panel")
        self.status=tk.StringVar(value="Crea o abre un proyecto Facial");self.info=tk.StringVar(value="Sin proyecto")
        self.audio_status=tk.StringVar(value="Sin audio");self.video_status=tk.StringVar(value="Sin vídeo")
        self.quality=tk.StringVar(value="Sin detección");self.cover=tk.StringVar(value="Sin rig");self.view_status=tk.StringVar(value="Malla 3D o datos")
        self.project_label=tk.StringVar(value="Sin proyecto");self.time_label=tk.StringVar(value="0.00 / 0.00 s")
        self.buttons=[];self.widgets=[];self.play_btn=None;self.model=tk.StringVar(value=str(auto.face_dir()) if auto.ready("face") else "");self.device=tk.StringVar();self.devices={}
        self.profile=tk.StringVar(value="low_cpu");self.neutral=tk.StringVar(value="2");self.seconds=tk.StringVar(value="8")
        self.landmarks=tk.BooleanVar(value=False);self.mirror=tk.BooleanVar(value=False);self.source_mirrored=tk.BooleanVar(value=False)
        self.clip=tk.StringVar();self.original=tk.BooleanVar(value=False);self.channel=tk.StringVar(value="jawOpen")
        self.weight=tk.DoubleVar(value=0);self.weight_label=tk.StringVar(value="0.000");self.source=tk.StringVar(value="video");self.gain=tk.StringVar(value="1")
        self.fps=tk.StringVar(value="30");self.aoffset=tk.StringVar(value="0");self.foffset=tk.StringVar(value="0")
        self.intensity=tk.StringVar(value="1");self.mouth=tk.StringVar(value="video");self.cuts=tk.StringVar()
        self.build();self.root.protocol("WM_DELETE_WINDOW",self.close);self.root.after(25,self.tick_safe)
        self.root.bind("<Control-z>",lambda e:self.undo(-1));self.root.bind("<Control-y>",lambda e:self.undo(1))
        self.root.bind("<Control-s>",lambda e:self.apply_settings());self.update_enabled()
    def safe(self,fn):
        def call(*args):
            try:return fn(*args)
            except Exception as exc:
                self.status.set(str(exc));mb.showerror("Facial",str(exc),parent=self.root)
        return call
    def label(self,p,text=None,var=None,**kw):
        return ttk.Label(p,text=text if text else "",textvariable=var,**kw)
    def btn(self,p,text,cmd,*,project=True,side=None,**kw):
        b=ttk.Button(p,text=text,command=self.safe(cmd),**kw)
        if side:b.pack(side=side,padx=2,pady=2)
        if project:self.buttons.append(b)
        return b
    def row(self,p):f=ttk.Frame(p);f.pack(fill="x",pady=2);return f
    def section(self,p,text):self.label(p,text,style="Header.TLabel").pack(anchor="w",pady=(8,4))
    def edit(self,p,label,var,width=8):
        f=self.row(p);self.label(f,label).pack(side="left");e=ttk.Entry(f,textvariable=var,width=width);e.pack(side="right",fill="x",expand=False);return e
    def combo(self,p,var,values,callback=None,width=22):
        c=ttk.Combobox(p,textvariable=var,values=values,width=width,state="readonly");c.pack(fill="x",pady=2)
        if callback:c.bind("<<ComboboxSelected>>",self.safe(lambda e:callback()))
        return c
    def scroll_panel(self,parent,width):
        outer=ttk.Frame(parent,width=width);canvas=tk.Canvas(outer,bg=PANEL,width=width-18,highlightthickness=0)
        bar=ttk.Scrollbar(outer,orient="vertical",command=canvas.yview);bar.pack(side="right",fill="y")
        canvas.pack(side="left",fill="both",expand=True);canvas.configure(yscrollcommand=bar.set)
        content=ttk.Frame(canvas,padding=8);win=canvas.create_window((0,0),window=content,anchor="nw")
        content.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(win,width=e.width))
        return outer,content
    def build(self):
        r=self.root
        mast=LOOK.masthead(r,self)
        top=LOOK.commands(r)
        self.btn(top,"Nuevo",lambda:self.open(True),project=False,side="left")
        self.btn(top,"Abrir",lambda:self.open(False),project=False,side="left")
        self.btn(top,"Guardar ajustes",self.apply_settings,side="left")
        self.btn(top,"Deshacer",lambda:self.undo(-1),side="left");self.btn(top,"Rehacer",lambda:self.undo(1),side="left")
        self.btn(top,"Exportar",self.export,side="right");self.btn(top,"Evaluar",lambda:self.run("Evaluar",lambda j:api.evaluate(self.session.project,job=j)),side="right")
        self.label(mast,var=self.project_label).pack(side="left",padx=8)
        split=ttk.Panedwindow(r,orient="horizontal");split.pack(fill="both",expand=True,padx=8,pady=(0,5))
        left_outer,left=self.scroll_panel(split,280);center=ttk.Frame(split,padding=5,width=550);right_outer,right=self.scroll_panel(split,292)
        split.add(left_outer,weight=0);split.add(center,weight=1);split.add(right_outer,weight=0);LOOK.panels(split)
        from workspace.face_map import launch
        self.btn(left,"Face Map",launch,project=False).pack(fill="x",pady=3)
        def open_dir():
            from qtui.binding import G,C
            G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(auto.outputs())))
        if getattr(tk,"_DV_QT",False):self.btn(left,"Carpeta de tomas",open_dir,project=False).pack(fill="x")
        self.section(left,"Origen y captura")
        self.monitor=tk.Canvas(left,width=240,height=156,bg=BG,highlightthickness=0);self.monitor.pack(fill="x")
        self.label(left,var=self.video_status,wraplength=245).pack(anchor="w")
        f=self.row(left);self.btn(f,"Vídeo",lambda:self.import_video(False),side="left");self.btn(f,"Vídeo + CSV",lambda:self.import_video(True),side="left")
        self.btn(left,"Enumerar cámaras",self.enumerate,project=False).pack(fill="x")
        self.device_combo=self.combo(left,self.device,[])
        self.edit(left,"Grabación (s)",self.seconds);self.btn(left,"Grabar cámara",self.capture).pack(fill="x",pady=2)
        self.section(left,"Tracking local")
        self.btn(left,"Preparar detector",self.prepare_model,project=False).pack(fill="x")
        f=self.row(left);self.btn(f,"Modelo local",self.choose_model,project=False,side="left");self.btn(f,"Registrar",self.register_model,project=False,side="left")
        self.label(left,var=self.model,wraplength=245).pack(anchor="w")
        self.combo(left,self.profile,tuple(detector.PROFILES))
        self.edit(left,"Neutral inicial (s)",self.neutral)
        ttk.Checkbutton(left,text="Guardar landmarks",variable=self.landmarks).pack(anchor="w")
        ttk.Checkbutton(left,text="Espejo de monitor",variable=self.mirror).pack(anchor="w")
        ttk.Checkbutton(left,text="Origen ya espejado",variable=self.source_mirrored).pack(anchor="w")
        self.btn(left,"Detectar / calibrar",self.track).pack(fill="x",pady=2)
        self.btn(left,"Pista manual neutra",self.neutral_track).pack(fill="x",pady=2)
        self.label(left,var=self.quality,wraplength=245).pack(anchor="w",pady=3)
        self.btn(left,"Diagnóstico",self.diagnose,project=False).pack(fill="x")
        self.section(center,"Character / Animation")
        f=self.row(center);self.btn(f,"Importar GLB / FBX / BLEND",self.import_rig,side="left");self.btn(f,"Clip separado",self.attach_clip,side="left");self.btn(f,"Rostro",lambda:self.viewport.fit("face"),side="left");self.btn(f,"Cuerpo",lambda:self.viewport.fit("body"),side="left")
        f=self.row(center);self.label(f,"Clip corporal").pack(side="left")
        self.clip_combo=ttk.Combobox(f,textvariable=self.clip,state="readonly",width=27);self.clip_combo.pack(side="left",fill="x",expand=True,padx=5);self.clip_combo.bind("<<ComboboxSelected>>",self.safe(lambda e:self.set_clip()))
        ttk.Checkbutton(f,text="Original",variable=self.original,command=lambda:self.viewport.original(self.original.get())).pack(side="right")
        self.viewport=Viewport(center,self.view_status.set);self.viewport.pack(fill="both",expand=True)
        self.label(center,var=self.view_status,wraplength=590).pack(anchor="w")
        self.section(right,"Expresiones")
        self.channel_combo=self.combo(right,self.channel,edits.CHANNELS,self.channel_changed)
        f=self.row(right)
        for i,(name,c) in enumerate((("Parpadeo","eyeBlinkLeft"),("Boca","jawOpen"),("Sonrisa","mouthSmileLeft"),("Cejas","browInnerUp"))):
            if i==2:f=self.row(right)
            self.btn(f,name,lambda v=c:self.select_channel(v),project=False,side="left",width=9)
        self.label(right,var=self.weight_label).pack(anchor="w")
        ttk.Scale(right,from_=0,to=1,variable=self.weight,command=lambda v:self.weight_label.set(f"Peso a editar: {float(v):.3f}")).pack(fill="x")
        f=self.row(right);self.btn(f,"Añadir / cambiar clave",lambda:self.key(False),side="left");self.btn(f,"Borrar",lambda:self.key(True),side="right")
        self.section(right,"Mezcla por canal")
        self.combo(right,self.source,("video","energy","cues","off"));self.edit(right,"Ganancia (0–2)",self.gain)
        self.btn(right,"Aplicar canal",self.control).pack(fill="x",pady=2)
        self.section(right,"Mapeo de rig")
        self.label(right,var=self.cover,wraplength=258).pack(anchor="w")
        self.btn(right,"Confirmar propuesta",self.confirm_mapping).pack(fill="x",pady=2)
        self.btn(right,"Mapeo manual / huesos",self.mapping_dialog).pack(fill="x",pady=2)
        self.section(right,"Movimiento de cabeza")
        f=self.row(right)
        for axis in "XYZ":self.btn(f,axis,lambda a=axis:self.select_channel("headRotation"+a),project=False,side="left")
        self.label(right,"Rotación observada desde neutral; sin transferencia automática. Eje local verificado y consentimiento.",wraplength=258).pack(anchor="w")
        self.head=tk.StringVar(value="No observado");self.label(right,var=self.head,wraplength=258).pack(anchor="w")
        bottom=ttk.Frame(r,padding=5)
        f=self.row(bottom);self.play_btn=self.btn(f,"Reproducir",self.toggle,side="left");self.label(f,var=self.time_label).pack(side="left",padx=7)
        self.label(f,var=self.audio_status).pack(side="left",padx=5)
        self.btn(f,"Audio",lambda:self.import_audio(False),side="right");self.btn(f,"Audio vídeo",lambda:self.import_audio(True),side="right")
        self.btn(f,"Importar cues",self.import_cues,side="right");self.btn(f,"Editar cues / texto",self.cue_dialog,side="right")
        self.timeline=Timeline(bottom,self.seek);self.timeline.pack(fill="x")
        f=self.row(bottom);self.label(f,"Zoom").pack(side="left");ttk.Scale(f,from_=1,to=20,command=lambda v:self.timeline.set_zoom(v)).pack(side="left")
        self.label(f,"Desplazar").pack(side="left");ttk.Scale(f,from_=0,to=1,command=lambda v:self.timeline.scroll(v)).pack(side="left")
        self.label(f,"Modo boca").pack(side="left",padx=5)
        ttk.Combobox(f,textvariable=self.mouth,values=("video","energy","cues"),state="readonly",width=8).pack(side="left")
        f=self.row(bottom)
        for name,var,width in (("FPS",self.fps,7),("Audio ±s",self.aoffset,7),("Cara ±s",self.foffset,7),("Mezcla",self.intensity,5)):
            self.label(f,name).pack(side="left",padx=(6,1));ttk.Entry(f,textvariable=var,width=width).pack(side="left")
        self.btn(f,"Aplicar",self.apply_settings,side="right");self.btn(f,"Cortes…",self.cut_dialog,side="right");self.btn(f,"Silencio…",self.mute_dialog,side="right")
        footer=ttk.Frame(r,padding=5);footer.pack(side="bottom",fill="x",padx=8,before=split);bottom.pack(side="bottom",fill="x",padx=8,before=split)
        self.label(footer,var=self.status,wraplength=930).pack(side="left",fill="x",expand=True)
        self.cancel_btn=self.btn(footer,"Cancelar trabajo",self.jobs.cancel,project=False,side="right")
        self.progress=ttk.Progressbar(footer,length=110);self.progress.pack(side="right",padx=4)
    def update_enabled(self):
        busy=self.jobs.busy;enabled=self.snap is not None and not busy and not self.closing
        for b in self.buttons:b.configure(state="normal" if enabled else "disabled")
        self.cancel_btn.configure(state="normal" if busy else "disabled")
    def run(self,name,op,refresh=True,done=None):
        require(not self.jobs.busy and not self.closing,"Trabajo en curso")
        self.pause();self.status.set(name+"…");self.done=done
        def task(j):
            result=op(j);return result,self.session.snapshot(j) if refresh and self.session.project else None
        self.jobs.start(task);self.update_enabled()
    def open(self,create):
        require(not self.jobs.busy,"Trabajo en curso")
        import uuid
        p=auto.outputs()/("Facial-"+uuid.uuid4().hex[:10]) if create else fd.askdirectory(parent=self.root,title="Abrir proyecto Facial")
        if p:self.run("Abrir proyecto",lambda j:self.session.open(p,create))
    def refresh(self,s):
        self.snap=s;self.project_label.set(f"{self.session.project.root.name} · {s.cursor+1}/{s.history}")
        settings=s.state["settings"]
        for var,k in ((self.fps,"fps"),(self.aoffset,"audio_offset_s"),(self.foffset,"face_offset_s"),(self.intensity,"intensity"),(self.mouth,"mouth_mode")):var.set(str(settings[k]))
        self.cuts.set("; ".join(f"{a:g}:{b:g}" for a,b in settings["cuts"]))
        self.clip_combo.configure(values=list(s.rig.get("clips",{})));self.clip.set(s.clip or "")
        channels=tuple(dict.fromkeys((*(s.track.channels if s.track is not None else ()),*(s.raw.channels if s.raw is not None else ()),*edits.CHANNELS)))
        self.channel_combo.configure(values=[c for c in channels if not c.startswith("_")])
        if self.channel.get() not in channels:self.channel.set("jawOpen")
        status=s.mapping.get("status",{});counts={k:list(status.values()).count(k) for k in ("mapped","ambiguous","missing")}
        self.cover.set(("Confirmado" if s.mapping.get("confirmed") else "Sin confirmar")+f" · {counts['mapped']} mapeados · {counts['ambiguous']} ambiguos · {counts['missing']} sin destino" if s.mapping else "Sin rig")
        self.view_status.set(("Malla real · "+("transferida" if s.mapping.get("confirmed") else "original sin mapeo confirmado")) if s.scene else "Vista de datos")
        self.viewport.set_snapshot(s,self.original.get())
        if self.video is not None and (not s.video_path or self.video.path!=str(s.video_path)):
            self.video.close();self.video=None
        if s.video_path and not self.video:self.video=FileVideo(s.video_path);self.video_requested=None
        if not s.video_path:self.monitor.delete("all");self.video_status.set("Sin vídeo")
        else:self.video_status.set(f"Vídeo local · {len(s.video_times)} cuadros")
        self.source_mirrored.set(bool((s.raw.metadata or {}).get("source_mirrored",False) if s.raw is not None else s.state.get("video_info",{}).get("source_mirrored",False)))
        if s.raw is not None:
            meta=s.raw.metadata;self.quality.set(f"{len(s.raw.times_ns)} muestras · {s.report.get('lost_samples',0)} valores perdidos\n"+str(meta.get("origin",meta.get("profile","tracking"))))
        else:self.quality.set("Sin detección")
        self.channel_changed();self.seek(min(self.t,s.duration),restart=False)
        if s.warnings:self.status.set(" | ".join(s.warnings))
    def tick_safe(self):
        try:self.tick()
        except Exception as exc:
            self.pause();self.status.set("Editor: "+str(exc))
            if self.closing and not self.jobs.busy:self.destroy()
            else:self.root.after(100,self.tick_safe)
    def tick(self):
        p,m,r=self.jobs.poll()
        if p:
            stage,a,b=p;self.progress["value"]=0 if not b else 100*a/b;self.status.set(f"{stage} · {a:.0f}/{b:.0f}")
        if m:self.show_monitor(*m)
        if r:
            ok,reply=r;self.progress["value"]=0
            if ok:
                result,s=reply;self.status.set("Trabajo completado · revisión guardada")
                if s:self.refresh(s)
                if self.done and not self.closing:self.done(result)
            else:
                self.status.set("Trabajo no completado: "+reply)
                if not self.closing and self.session.project and (self.snap is None or self.snap.revision!=self.session.project.revision):
                    if getattr(self,"recovery_revision",None)!=self.session.project.revision:
                        self.recovery_revision=self.session.project.revision;self.run("Recargar revisión ya guardada",lambda j:None)
            self.update_enabled()
        if self.closing:
            if not self.jobs.busy:self.destroy();return
        elif self.playing and self.snap:
            t=time.monotonic()-self.clock
            if t>=self.snap.duration:self.seek(self.snap.duration,restart=False);self.pause()
            else:
                self.seek(t,restart=False)
                if self.player.ended():self.audio_status.set("Audio finalizado/no disponible · reloj visual")
        if self.video and not self.jobs.busy:
            v=self.video.poll()
            if v:self.show_monitor(*v)
        self.root.after(30,self.tick_safe)
    def show_monitor(self,rgb,info):
        if rgb is None:self.video_status.set(info.get("error","Monitor no disponible"));return
        w,h=self.monitor.winfo_width(),self.monitor.winfo_height();ih,iw=rgb.shape[:2]
        k=min(1.,max(1,w)/iw,max(1,h)/ih);rgb=rgb[np.linspace(0,ih-1,max(1,int(ih*k))).astype(int)[:,None],np.linspace(0,iw-1,max(1,int(iw*k))).astype(int)]
        self.monitor_image=photo(rgb[:,::-1].copy() if self.mirror.get() else rgb)
        self.monitor.delete("all");self.monitor.create_image(w/2,h/2,image=self.monitor_image)
        if self.landmarks.get() and info.get("landmarks"):
            self.monitor.create_rectangle(w-82,2,w-2,82,fill=BG,outline=ACCENT);self.monitor.create_text(w-42,9,text="LM",fill=ACCENT,font=("Segoe UI",7))
            for x,y in info["landmarks"]:
                xx=w-42+x*65;yy=42+y*65;self.monitor.create_oval(xx,yy,xx+1,yy+1,fill=ACCENT,outline="")
        if "flags" in info:self.video_status.set(f"Calidad: flags {info['flags']} · t={info.get('time_ns',0)/1e9:.2f}s")
    def seek(self,t,restart=True):
        if not self.snap:return
        self.t=max(0.,min(float(t),self.snap.duration));self.time_label.set(f"{self.t:.2f} / {self.snap.duration:.2f} s")
        if restart and self.playing:
            self.clock=time.monotonic()-self.t;self.audio_status.set(self.player.start(self.snap.audio_path,self.t))
        self.timeline.marker(self.t);self.viewport.seek(self.t)
        tr=self.snap.track
        if tr is not None:
            i=nearest(tr.times_ns,self.t*1e9);c=self.channel.get();v=float(tr.weights[i,tr.channels.index(c)]) if c in tr.channels else 0.
            self.weight.set(v);self.weight_label.set(f"Peso: {v:.3f}")
            self.head.set("q: "+", ".join(f"{x:.2f}" for x in tr.head_quat_xyzw[i]) if tr.head_valid[i] else "No observado")
        if self.video and self.snap.video_times is not None:
            t0=edits.output_to_source(self.t,self.snap.state["settings"]["cuts"])-self.snap.state["settings"]["face_offset_s"]
            i=nearest(self.snap.video_times,t0)
            if i!=self.video_requested:self.video_requested=i;self.video.request(i)
    def pause(self):
        self.playing=False;self.player.stop()
        if self.play_btn:self.play_btn.configure(text="Reproducir")
    def toggle(self):
        if self.playing:self.pause();return
        require(self.snap and self.snap.duration>0,"Sin pista reproducible")
        if self.t>=self.snap.duration:self.seek(0)
        self.playing=True;self.clock=time.monotonic()-self.t;self.audio_status.set(self.player.start(self.snap.audio_path,self.t));self.play_btn.configure(text="Pausa")
    def undo(self,delta):self.run("Historial",lambda j:self.session.project.move(delta))
    def prepare_model(self):
        missing=not auto.ready('face')
        if missing and not mb.askyesno("MediaPipe",auto.QUESTION,parent=self.root):return
        self.run("Preparando detector",lambda j:auto.ensure(('face',),missing,j.cancelled),False,lambda d:self.model.set(str(d)))
    def choose_model(self):
        p=fd.askdirectory(parent=self.root,title="Directorio del modelo registrado")
        if p:self.model.set(auto.remember(p))
    def register_model(self):
        p=fd.askopenfilename(parent=self.root,filetypes=[("MediaPipe task","*.task")])
        if not p:return
        d=fd.askdirectory(parent=self.root,title="Destino de registro")
        if not d:return
        provenance=sd.askstring("Modelo","Procedencia / URL oficial:",parent=self.root);license_note=sd.askstring("Modelo","Licencia verificada:",parent=self.root)
        if not provenance or not license_note:return
        digest=sd.askstring("Modelo","SHA-256 esperado (opcional):",parent=self.root)
        if digest is None:return
        self.run("Registrar modelo",lambda j:detector.install_model(p,d,provenance=provenance,license_note=license_note,expected_sha256=digest or None),False,lambda _:self.model.set(auto.remember(d)))
    def enumerate(self):
        from ...capture.devices import list_devices
        def done(ds):
            self.devices={f"{d.get('name','Cámara')} · {d['device_id']}":d["device_id"] for d in ds}
            self.device_combo.configure(values=list(self.devices));self.device.set(next(iter(self.devices),""));self.status.set(f"{len(ds)} cámaras/candidatas; disponibilidad no comprobada")
        self.run("Enumerar cámaras",lambda j:list_devices(),False,done)
    def import_video(self,side):
        p=fd.askopenfilename(parent=self.root,filetypes=[("Vídeo","*.mp4 *.mov *.avi *.mkv *.webm *.m4v")])
        if not p:return
        ts=fd.askopenfilename(parent=self.root,filetypes=[("Timestamps Motion","*.csv")]) if side else None
        if side and not ts:return
        self.run("Importar vídeo",lambda j:api.import_video(self.session.project,p,timestamps=ts,job=j))
    def capture(self):
        device=self.devices.get(self.device.get());require(device,"Seleccione cámara enumerada");sec=float(self.seconds.get());model=self.model.get() or None;mirror=self.source_mirrored.get()
        self.run("Grabar cámara",lambda j:media.capture(self.session.project,device,sec,job=j,model_dir=model,source_mirrored=mirror))
    def track(self):
        missing=not auto.ready('face')
        if missing and not mb.askyesno('MediaPipe',auto.QUESTION,parent=self.root):return
        opts={"profile":self.profile.get(),"neutral_s":float(self.neutral.get()),"store_landmarks":self.landmarks.get(),"source_mirrored":self.source_mirrored.get()}
        def track_auto(j):
            model=auto.ensure(('face',),missing,j.cancelled)
            api.track(self.session.project,model,job=j,**opts)
            return model
        self.run("Tracking",track_auto,done=lambda model:self.model.set(str(model)))
    def neutral_track(self):
        if self.snap.raw is not None and not mb.askyesno("Pista manual","¿Reemplazar pista en una nueva revisión?",parent=self.root):return
        d=sd.askfloat("Pista manual","Duración (s)",initialvalue=max(1,self.snap.duration),minvalue=.1,maxvalue=3600,parent=self.root)
        if d:self.run("Pista neutra",lambda j:edits.neutral_track(self.session.project,d,j))
    def diagnose(self):
        model=self.model.get() or None
        self.run("Diagnóstico",lambda j:api.diagnose(model,self.session.blender),False,lambda d:mb.showinfo("Diagnóstico",json.dumps(d,indent=2,ensure_ascii=False),parent=self.root))
    def import_rig(self):
        p=fd.askopenfilename(parent=self.root,filetypes=[("Character / Animation","*.glb *.fbx *.blend")])
        if p:self.run("Inspeccionar rig",lambda j:api.map_target(self.session.project,p,blender=self.session.blender,job=j))
    def attach_clip(self):
        require(self.snap.rig,"Importe Character antes del clip separado")
        path=fd.askopenfilename(parent=self.root,filetypes=[("Animation","*.glb *.fbx *.blend")])
        if not path:return
        def done(info):
            arms={a["name"] for a in info["armatures"]}
            clips=[k for k,v in info["clips"].items() if any(e["owner"].removeprefix("object:") in arms and e["owner"].startswith("object:") for e in v)]
            if not clips:mb.showerror("Clip","No contiene clip de armature",parent=self.root);return
            clip=sd.askstring("Seleccionar clip","Nombre exacto:\n"+"\n".join(clips),initialvalue=clips[0],parent=self.root)
            if not clip:return
            if clip not in clips:mb.showerror("Clip","Nombre inválido",parent=self.root);return
            from .attach import attach_body
            self.run("Adjuntar clip",lambda j:attach_body(self.session.project,path,clip,j,self.session.blender))
        self.run("Inspeccionar clip",lambda j:api.inspect_target(path,blender=self.session.blender,job=j),False,done)
    def set_clip(self):
        c=self.clip.get();self.run("Seleccionar clip",lambda j:self.session.set_clip(c,j))
    def select_channel(self,c):self.channel.set(c);self.channel_changed()
    def channel_changed(self):
        if not self.snap:return
        c=self.channel.get();s=self.snap.state["settings"];ctrl=s["channel_controls"].get(c,{})
        self.source.set(ctrl.get("source",s["mouth_mode"] if c.startswith(("mouth","jaw","viseme_")) else "video"));self.gain.set(str(ctrl.get("intensity",s["intensity"] if c.startswith(("mouth","jaw","viseme_")) else 1)))
        self.timeline.set_data(self.snap,c);self.seek(self.t,restart=False)
    def key(self,delete):
        require(self.snap.track is not None,"Cree/evalúe una pista primero")
        c=self.channel.get();t=edits.output_to_source(self.t,self.snap.state["settings"]["cuts"]);v=None if delete else self.weight.get()
        self.run("Editar clave",lambda j:edits.assign_key(self.session.project,c,t,v,job=j))
    def control(self):
        c=self.channel.get();source=self.source.get();gain=float(self.gain.get())
        require(0<=gain<=2 and (source in ("video","off") or c.startswith(("mouth","jaw","viseme_"))),"Control incompatible con canal")
        require(source!="energy" or "pcm" in self.snap.state["assets"],"Importe audio")
        require(source!="cues" or "cues" in self.snap.state["assets"],"Importe cues")
        controls=copy.deepcopy(self.snap.state["settings"]["channel_controls"]);controls[c]={"source":source,"intensity":gain}
        self.run("Mezclar canal",lambda j:api.align(self.session.project,job=j,channel_controls=controls))
    def settings(self):
        cuts=[[float(v) for v in token.split(":")] for token in self.cuts.get().split(";") if token.strip()]
        return {"fps":self.fps.get(),"audio_offset_s":float(self.aoffset.get()),"face_offset_s":float(self.foffset.get()),"intensity":float(self.intensity.get()),"mouth_mode":self.mouth.get(),"cuts":cuts}
    def apply_settings(self):
        require(self.snap,"Abra un proyecto");s=self.settings();a=self.snap.state["assets"]
        require(s["mouth_mode"]!="energy" or "pcm" in a,"Modo energía requiere audio")
        require(s["mouth_mode"]!="cues" or "cues" in a,"Modo cues requiere cues")
        if all(s[k]==self.snap.state["settings"][k] for k in s):self.status.set("Revisión ya guardada");return
        self.run("Guardar ajustes",lambda j:api.align(self.session.project,job=j,**s))
    def cut_dialog(self):
        value=sd.askstring("Cortes no destructivos","Intervalos a conservar en tiempo original (s), inicio:fin separados por ;\nVacío = conservar todo. Silencio mediante offset o cues REST.",initialvalue=self.cuts.get(),parent=self.root)
        if value is not None:self.cuts.set(value);self.apply_settings()
    def mute_dialog(self):
        initial="; ".join(f"{a:g}:{b:g}" for a,b in edits.silence_ranges(self.snap.state))
        value=sd.askstring("Silencio PCM","Intervalos de silencio en tiempo común original (s), inicio:fin separados por ;. Vacío = sin silencio.",initialvalue=initial,parent=self.root)
        if value is not None:
            rows=[[float(v) for v in token.split(":")] for token in value.split(";") if token.strip()]
            self.run("Silencio no destructivo",lambda j:edits.save_silence(self.session.project,rows,j))
    def import_audio(self,embedded):
        p=None if embedded else fd.askopenfilename(parent=self.root,filetypes=[("Audio","*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus")])
        if embedded or p:self.run("Importar audio",lambda j:api.import_audio(self.session.project,p,embedded=embedded,job=j))
    def import_cues(self):
        p=fd.askopenfilename(parent=self.root,filetypes=[("Cues JSON","*.json")])
        if p:self.run("Importar cues",lambda j:api.import_cues(self.session.project,p,j))
    def cue_dialog(self):
        from .dialogs import CueDialog
        CueDialog(self,self.snap.cues)
    def save_cues(self,doc):
        doc=audio.validate_cues(doc)
        def op(j):
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/"cues.json";p.write_text(json.dumps(doc,ensure_ascii=False),encoding="utf-8");return api.import_cues(self.session.project,p,j)
        self.run("Guardar cues",op)
    def confirm_mapping(self):
        require(self.snap.mapping and self.snap.mapping.get("entries"),"No hay propuesta compatible; use mapeo manual")
        if mb.askyesno("Mapeo","¿Confirmar destinos reales propuestos? Revise cobertura y vista.",parent=self.root):
            profile=copy.deepcopy(self.snap.mapping);self.run("Confirmar rig",lambda j:edits.save_mapping(self.session.project,profile,j))
    def mapping_dialog(self):
        from .dialogs import MappingDialog
        require(self.snap.rig,"Importe un rig");MappingDialog(self,self.snap)
    def save_mapping(self,p):self.run("Guardar mapeo",lambda j:edits.save_mapping(self.session.project,p,j))
    def export(self):
        fmt=sd.askstring("Exportar","Formato: glb / fbx / canonical",initialvalue="glb",parent=self.root)
        if not fmt:return
        require(fmt in ("glb","fbx","canonical"),"Formato no soportado")
        if fmt!="canonical":
            require(self.snap.mapping.get("confirmed"),"Confirme el mapeo antes de exportar 3D")
            require(len(self.snap.rig.get("clips",{}))<=1 or self.snap.clip,"Seleccione clip corporal")
        policy=sd.askstring("Duración","match / trim / extend",initialvalue="match",parent=self.root)
        if not policy:return
        require(policy in ("match","trim","extend"),"Política inválida")
        parent=fd.askdirectory(parent=self.root,title="Carpeta padre de exportación")
        if not parent:return
        name=sd.askstring("Exportar","Nuevo nombre de carpeta",initialvalue="facial_export",parent=self.root)
        if not name:return
        require(Path(name).name==name and name not in (".",".."),"Nombre de carpeta inválido")
        dst=Path(parent)/name;clip=self.snap.clip
        def op(j):
            p=self.session.project
            if "evaluated" not in p.state()["assets"]:api.evaluate(p,job=j)
            return api.export(p,dst,format=fmt,clip=clip,duration=policy,blender=self.session.blender,job=j)
        self.run("Exportar",op,done=lambda r:mb.showinfo("Exportación",str(dst)+("\nFBX no verificado: GLB disponible" if r.get("fbx",{}).get("ok") is False else ""),parent=self.root))
    def close(self):
        self.closing=True;self.pause();self.jobs.cancel();self.status.set("Cerrando y liberando recursos…")
        if not self.jobs.busy:self.destroy()
    def destroy(self):
        if self.video:self.video.close()
        self.viewport.close();self.session.close();self.root.destroy()

def main(argv=None):
    # Optional when this core is distributed independently of DVisual Engine.
    from pathlib import Path as _LocalePath
    import sys as _locale_sys
    _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
    if _locale_root is not None:
        if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
        from dvisual_i18n import install_ui
        install_ui()
    import argparse
    p=argparse.ArgumentParser(description="DVisual Facial F2 editor");p.add_argument("--project");p.add_argument("--blender",default="")
    args=p.parse_args(argv);root=tk.Tk();app=App(root,args.blender)
    if args.project:app.run("Abrir proyecto",lambda j:app.session.open(args.project))
    root.mainloop()
if __name__=="__main__":main()
