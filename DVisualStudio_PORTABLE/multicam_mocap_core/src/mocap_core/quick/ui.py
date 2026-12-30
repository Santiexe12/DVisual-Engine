# SPDX-License-Identifier: GPL-3.0-or-later
"""One Motion Studio window. Qt widgets are only touched on the GUI thread."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading, time
import numpy as np
from PySide6 import QtWidgets as W, QtCore as C, QtGui as G
from . import models, formats
from .session import TakeStore, SessionController, State, slice_motion
from .preview import Mesh, mannequin
from ..animation.data import canonical, load_npz
from ..reconstruction.skeleton import PARENTS


def tr(es, en):
    try:
        from dvisual_i18n import language
        return en if language()=="en" else es
    except ImportError:
        return es


class Viewport(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(260,210)
        self.mesh=self.data=None
        self.frame=0
        self.angle=.12
        self.anchor=None
        self.geometry=None
        self.setCursor(C.Qt.SizeHorCursor)

    def put(self,data,frame=0):
        self.data,self.frame=data,frame
        self.geometry=None
        if self.mesh is not None:
            try:self.geometry=self.mesh.deform(data,frame)
            except ValueError:pass
        self.update()

    def mousePressEvent(self,e):self.anchor=e.position().x()
    def mouseMoveEvent(self,e):
        if self.anchor is not None:
            self.angle+=(e.position().x()-self.anchor)*.012
            self.anchor=e.position().x()
            self.update()
    def mouseReleaseEvent(self,e):self.anchor=None

    def paintEvent(self,event):
        p=G.QPainter(self)
        p.fillRect(self.rect(),G.QColor("#0b1420"))
        w,h=self.width(),self.height()
        p.setRenderHint(G.QPainter.Antialiasing)
        c,s=np.cos(self.angle),np.sin(self.angle)
        def project(pts,center,radius):
            v=pts-center
            return np.column_stack([w*.5+(v[:,0]*c-v[:,2]*s)*h*.77/radius,
                     h*.53-v[:,1]*h*.77/radius,v[:,0]*s+v[:,2]*c])
        p.setPen(G.QPen(G.QColor("#27384a"),1))
        for i in range(1,5):p.drawLine(0,int(h*.77+i*h*.045),w,int(h*.77+i*h*.045))
        if self.geometry is not None:
            verts,tri,colors=self.geometry
            v=project(verts,self.mesh.center,self.mesh.radius)
            # Cap paint overhead independently of the full mesh skinning.
            order=np.argsort(v[tri,2].mean(axis=1))
            xyz=verts[tri]
            n=np.cross(xyz[:,1]-xyz[:,0],xyz[:,2]-xyz[:,0])
            light=.52+.43*np.abs(n @ np.array([.25,.65,.72]))/(np.linalg.norm(n,axis=1)+1e-9)
            shaded=np.clip(colors*light[:,None]*255,0,255).astype(int)
            for idx in order:
                t=tri[idx]
                color=shaded[idx]
                p.setPen(C.Qt.NoPen)
                p.setBrush(G.QColor(*map(int,color)))
                p.drawPolygon(G.QPolygonF([C.QPointF(float(v[k,0]),float(v[k,1])) for k in t]))
        elif self.data is not None:
            pts=self.data["positions_m"][self.frame]
            v=project(pts,(pts.max(0)+pts.min(0))/2,max(1.,float(np.ptp(pts,axis=0).max())))
            p.setPen(G.QPen(G.QColor("#55bccc"),3))
            for i,parent in enumerate(PARENTS):
                if parent>=0:p.drawLine(C.QPointF(*v[i,:2]),C.QPointF(*v[parent,:2]))
            p.setPen(G.QColor("#a4b7cc"))
            p.drawText(12,h-12,tr("Vista ósea (respaldo)","Skeleton preview (fallback)"))
        p.end()


class Quick(W.QMainWindow):
    def __init__(self,advanced,finish,animation=None):
        super().__init__()
        self.advanced,self.finish,self.animation=advanced,finish,animation
        self.face_window=None
        self.setWindowTitle("D’Visual Engine / Motion Studio")
        self.resize(1120,700);self.setMinimumSize(780,580)
        self.setStyleSheet("""
        QWidget{background:#101b2a;color:#e7eef9;font-size:13px}
        QPushButton,QComboBox,QSpinBox,QListWidget{background:#1d3044;border:1px solid #32485f;border-radius:5px;padding:7px}
        QPushButton:hover{background:#294960}
        QPushButton:disabled,QComboBox:disabled{color:#718398;background:#142131}
        QPushButton#primary{background:#51cdb8;color:#102b2c;font-weight:bold}
        QPushButton#primary:disabled{background:#24433f;color:#76918e}
        QLabel#title{font-size:24px;font-weight:bold}
        QLabel#muted{color:#a9bfd4}
        QListWidget::item:selected{background:#2a5269}
        """)
        self.store=TakeStore()
        self.controller=SessionController(self.store)
        self.settings=C.QSettings("DVisual","MotionQuick")
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.future=None;self.done=None;self.cancel=threading.Event()
        self.mail_lock=threading.Lock();self.pending=None;self.msg=None
        self.closing=False;self.playing=False;self.take=None;self.key=None
        self.target=None;self.default_path=None;self.default_mesh=None;self.output=None
        self.start_mark=0;self.end_mark=0
        self.example_path=Path(__file__).resolve().parents[4]/"workspace/pulso/Ejemplos/Pulso.npz"
        widget=W.QWidget();self.setCentralWidget(widget)
        box=W.QVBoxLayout(widget);box.setContentsMargins(16,12,16,12);box.setSpacing(8)
        def line(parent):
            r=W.QHBoxLayout();parent.addLayout(r);return r
        def button(parent,es,en,fn,primary=False):
            b=W.QPushButton(tr(es,en))
            if primary:b.setObjectName("primary")
            b.clicked.connect(lambda:fn())
            parent.addWidget(b);return b
        def label(parent,es,en=None,name="muted"):
            l=W.QLabel(tr(es,en or es));l.setObjectName(name)
            l.setWordWrap(True);l.setTextFormat(C.Qt.PlainText);parent.addWidget(l);return l
        top=line(box);label(top,"Motion Studio",name="title");top.addStretch()
        self.avatar=button(top,"Cargar personaje","Load character",self.select)
        self.reset=button(top,"Maniquí","Mannequin",self.clear_target)
        self.face_map=button(top,"Face Map","Face Map",self.open_face_map)
        self.video_guide=button(top,"Guía visual","Visual guide",self.open_visual_guide)
        self.pro=W.QCheckBox(tr("Profesional","Professional"));top.addWidget(self.pro)
        try:
            from workspace.studio import StudioLook
            from workspace.amateur import read_mode
            self.pro.setChecked(read_mode(StudioLook("motion").home)=="pro")
        except Exception:
            self.pro.setChecked(self.settings.value("professional",False,type=bool))
        self.pro.toggled.connect(self.mode)
        self.avatar_name=label(box,"Maniquí incluido · modelo local","Included mannequin · local model")
        controls=line(box)
        self.cam=W.QSpinBox();self.cam.setRange(0,32);self.cam.setValue(self.settings.value("camera",0,type=int))
        self.cam.setPrefix(tr("Cámara ","Camera "));controls.addWidget(self.cam)
        self.cam.valueChanged.connect(lambda i:self.settings.setValue("camera",i))
        self.devices=W.QComboBox();self.devices.hide();controls.addWidget(self.devices)
        self.devices.activated.connect(lambda i:self.settings.setValue("camera",self.devices.itemData(i)))
        self.activate=button(controls,"Activar cámara","Enable camera",self.camera,True)
        self.video=button(controls,"Importar vídeo","Import video",self.video_file)
        self.demo=button(controls,"Probar ejemplo","Try example",self.example)
        self.mirror=W.QCheckBox(tr("Espejo","Mirror"));controls.addWidget(self.mirror);controls.addStretch()
        pane=W.QSplitter(C.Qt.Horizontal);box.addWidget(pane,1)
        self.image=W.QLabel(tr("Cámara desactivada","Camera off"))
        self.image.setAlignment(C.Qt.AlignCenter);self.image.setMinimumSize(220,210)
        self.image.setStyleSheet("background:#0b1420;border:1px solid #253b50")
        pane.addWidget(self.image)
        self.viewer=Viewport();pane.addWidget(self.viewer)
        self.signals=label(box,"Cuerpo —   Rostro —   Manos —","Body —   Face —   Hands —")
        actions=line(box)
        self.record=button(actions,"Grabar","Record",self.record_take,True)
        self.pause_record=button(actions,"Pausar","Pause",self.pause_take)
        self.stop_record=button(actions,"Detener","Stop",self.stop_take)
        self.duration=label(actions,"0.0 s");actions.addStretch()
        self.status=label(box,"Activa la cámara o prueba el ejemplo sin internet.","Enable the camera or try the example offline.")
        review=line(box)
        self.takes=W.QComboBox();review.addWidget(self.takes,1)
        self.takes.activated.connect(self.choose_take)
        self.play=button(review,"Reproducir","Play",self.toggle)
        self.slider=W.QSlider(C.Qt.Horizontal);self.slider.setRange(0,0);review.addWidget(self.slider,2)
        self.slider.valueChanged.connect(self.draw);self.slider.sliderPressed.connect(self.pause)
        self.clock=label(review,"0.0 s")
        edits=line(box)
        self.mark_a=button(edits,"Inicio","In",lambda:self.mark(True))
        self.mark_b=button(edits,"Fin","Out",lambda:self.mark(False))
        self.crop=button(edits,"Recortar copia","Trim copy",self.trim)
        self.copy=button(edits,"Duplicar","Duplicate",self.duplicate)
        self.range=label(edits,"—");edits.addStretch()
        self.fmt=W.QComboBox();edits.addWidget(self.fmt)
        self.fmt.setToolTip(tr("GLB/glTF: malla y animación; BVH y FBX sin personaje: solo huesos.","GLB/glTF: mesh and animation; BVH and FBX without an avatar: bones only."))
        self.save=button(edits,"Exportar animación","Export animation",self.export,True)
        self.open_result=button(edits,"Abrir archivo","Open file",lambda:self.open_path(self.output))
        self.folder=button(edits,"Carpeta","Folder",lambda:self.open_path(self.output.parent if self.output else self.store.root))
        self.extra=W.QWidget();box.addWidget(self.extra)
        advanced_box=W.QVBoxLayout(self.extra);advanced_box.setContentsMargins(0,0,0,0)
        adv=line(advanced_box)
        self.high=W.QCheckBox(tr("Mayor detalle","Higher detail"));adv.addWidget(self.high)
        self.high.setChecked(self.settings.value("high",False,type=bool))
        self.high.toggled.connect(lambda b:self.settings.setValue("high",b))
        self.with_face=W.QCheckBox(tr("Rostro","Face"));adv.addWidget(self.with_face)
        self.with_hands=W.QCheckBox(tr("Manos","Hands"));adv.addWidget(self.with_hands)
        for control,name in ((self.with_face,"trackFace"),(self.with_hands,"trackHands")):
            control.setChecked(self.settings.value(name,True,type=bool))
            control.toggled.connect(lambda b,k=name:self.settings.setValue(k,b))
        self.diag=label(adv,"—")
        self.face_channel=W.QComboBox();adv.addWidget(self.face_channel)
        self.face_gain=W.QDoubleSpinBox();self.face_gain.setRange(0,2);self.face_gain.setSingleStep(.1);self.face_gain.setValue(1);adv.addWidget(self.face_gain)
        self.face_edit=button(adv,"Ajustar expresión (copia)","Adjust expression (copy)",self.edit_face)
        references=line(advanced_box)
        label(references,"Face Map · "+tr("referencias geométricas","geometry references"))
        self.profile=W.QComboBox();self.profile.addItems(["3","6","20"]);references.addWidget(self.profile)
        self.slot=W.QComboBox();references.addWidget(self.slot)
        self.profile.currentTextChanged.connect(self.reference_slots)
        self.reference_slots()
        self.ref_capture=button(references,"Guardar referencia","Save reference",self.reference_capture)
        self.more=button(references,"Multicámara","Multicamera",self.open_advanced)
        self.animation_button=button(references,"Editar animación","Edit animation",self.open_animation)
        self.extra.setVisible(self.pro.isChecked())
        self._guide_stats={}
        self._guide_reference=None
        self._guide_ref_until=0.
        self.slot.activated.connect(self.reference_guide)
        from workspace.visual_guide import GuidePanel
        self.guide_panel=GuidePanel(self.visual_context,"quick_motion",tr("es","en"),not self.pro.isChecked(),pane)
        pane.addWidget(self.guide_panel)
        pane.setSizes([370,440,270])
        pane.setCollapsible(2,False)
        self.pro.toggled.connect(self.guide_panel.professional)
        self.setAcceptDrops(True)
        self.timer=C.QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(80)
        self.update_formats();self.refresh_takes();self.refresh()
        last=str(self.settings.value("avatar",""))
        def initial():
            example=canonical(load_npz(self.example_path))
            path,mesh=mannequin(example,self.store.root)
            target=None;custom=None;warning=""
            if last and not last.startswith(("//",chr(92)*2)):
                try:
                    target=Path(last);formats.inspect(target);
                    try:custom=Mesh(target)
                    except Exception:custom=None
                except Exception:
                    target=None;warning=tr("Personaje reciente no disponible; usando maniquí.","Recent character unavailable; using mannequin.")
            try:
                from ..capture.devices import list_devices
                seen=set();devices=[]
                for item in list_devices():
                    if item.get("name") and item["physical_id"] not in seen:
                        seen.add(item["physical_id"]);devices.append(item)
            except Exception:devices=[]
            return example,path,mesh,target,custom,warning,devices
        self.begin(initial,self.initialized,tr("Preparando maniquí…","Preparing mannequin…"))

    def mode(self,b):
        self.settings.setValue("professional",b);self.extra.setVisible(b)

    def initialized(self,result):
        example,self.default_path,self.default_mesh,target,custom,warning,devices=result
        if devices:
            for dev in devices:self.devices.addItem(dev["name"],dev["index"])
            self.devices.setCurrentIndex(max(0,self.devices.findData(self.cam.value())))
            self.devices.setVisible(len(devices)>1)
            self.cam.hide()
        self.example_data=example
        self.target=target;self.viewer.mesh=custom if target else self.default_mesh
        self.viewer.put(example,0);self.target_label()
        recent=self.settings.value("take","")
        if recent:
            try:self.loaded(recent,self.store.load(recent))
            except Exception:pass
        self.status.setText(warning or tr("Activa la cámara o prueba el ejemplo sin internet.","Enable the camera or try the example offline."))

    def begin(self,fn,done,message):
        if self.future is not None:return False
        self.pause();self.cancel.clear();self.msg=None;self.pending=None
        self.status.setText(message);self.done=done
        self.future=self.pool.submit(fn);self.refresh();return True

    def post(self,rgb,data,stats):
        with self.mail_lock:self.pending=(rgb,data,stats)

    def status_from_worker(self,msg):
        translations={"Opening camera…":tr("Abriendo cámara…","Opening camera…"),
                      "Processing video…":tr("Procesando vídeo…","Processing video…")}
        with self.mail_lock:self.msg=translations.get(msg,msg)

    def camera(self):
        if self.future:
            self.cancel.set()
            if self.controller.state in (State.RECORDING,State.PAUSED):self.controller.stop()
            self.refresh();return
        self.start(self.devices.currentData() if self.devices.count() else self.cam.value())

    def start(self,source):
        if self.future:return
        # The registry performs SHA verification off the GUI thread.
        def consent(needed):
            if not needed:self.start_tracking(source,False);return
            dialog=W.QMessageBox(W.QMessageBox.Question,"Google MediaPipe",
              tr("Descargar los detectores oficiales que faltan (hasta 48 MB por modelo). Solo se envían peticiones de descarga; las imágenes permanecen en tu equipo.\n"+models.TERMS,
                 "Download missing official detectors (up to 48 MB per model). Only model download requests are sent; images stay on your device.\n"+models.TERMS),
              W.QMessageBox.Yes|W.QMessageBox.No,self)
            self.consent=dialog
            dialog.finished.connect(lambda result:self.start_tracking(source,True) if result==W.QMessageBox.Yes else self.status.setText(tr("Descarga cancelada.","Download cancelled.")))
            dialog.open()
        kinds=("pose",)+(("face",) if self.with_face.isChecked() else ())+(("hands",) if self.with_hands.isChecked() else ())
        self.begin(lambda:models.missing(kinds),consent,tr("Comprobando detectores…","Checking detectors…"))

    def start_tracking(self,source,allowed):
        if not self.controller.start_source("camera" if isinstance(source,int) else "video",str(self.target) if self.target else None):return
        from .capture import unified_track
        high=self.high.isChecked();face=self.with_face.isChecked();hands=self.with_hands.isChecked()
        self.output=None
        self._guide_stats={}
        def task():return unified_track(source,allowed,self.cancel,self.status_from_worker,self.post,self.controller,high,enable_face=face,enable_hands=hands)
        self.begin(task,self.capture_done,tr("Preparando seguimiento…","Preparing tracking…"))

    def record_take(self):self.controller.record();self.refresh()
    def pause_take(self):self.controller.pause();self.refresh()
    def stop_take(self):
        if self.controller.stop():self.cancel.set()
        self.refresh()
    def capture_done(self,key):
        self.image.clear();self.image.setText(tr("Cámara desactivada","Camera off"))
        if key:self.loaded(key,self.store.load(key))
        else:self.status.setText(tr("Seguimiento detenido.","Tracking stopped."))
        self.refresh_takes()

    def video_file(self):
        path=W.QFileDialog.getOpenFileName(self,tr("Vídeo local","Local video"),"","Videos (*.mp4 *.avi *.mov *.mkv *.webm *.m4v)")[0]
        if path:self.start(path)

    def target_label(self):
        self.avatar_name.setText((self.target.name if self.target else tr("Maniquí incluido","Included mannequin"))+
          (f" · {len(self.viewer.mesh.links)} "+tr("huesos reconocidos","mapped bones") if self.viewer.mesh else " · "+tr("vista ósea","skeleton preview")))
        self.update_formats()

    def select(self):
        name=W.QFileDialog.getOpenFileName(self,tr("Modelo 3D","3D model"),"","Model (*.glb *.gltf *.vrm *.fbx)")[0]
        if name:self.import_avatar(Path(name))

    def import_avatar(self,path):
        if self.future:return
        def job():
            n=formats.inspect(path)
            try:return n,Mesh(path),None
            except Exception as e:
                # Explicit skeleton fallback. Invalid rig files fail inspect.
                return n,None,str(e)
        def done(result):
            n,self.viewer.mesh,warning=result
            self.target=path;self.settings.setValue("avatar",str(path));self.target_label();self.draw()
            self.status.setText(tr("Vista de malla no disponible: ","Mesh preview unavailable: ")+warning if warning else f"{n} "+tr("huesos asociados. Vista real; materiales planos.","bones mapped. Live mesh; flat materials."))
        self.begin(job,done,tr("Validando personaje…","Validating character…"))

    def clear_target(self):
        if self.future:return
        self.target=None;self.viewer.mesh=self.default_mesh;self.settings.remove("avatar");self.target_label();self.draw()

    def dragEnterEvent(self,e):
        if not self.future and e.mimeData().hasUrls():e.acceptProposedAction()
    def dropEvent(self,e):
        urls=e.mimeData().urls()
        if len(urls)==1 and urls[0].isLocalFile():
            p=Path(urls[0].toLocalFile())
            if p.suffix.lower() in (".glb",".gltf",".vrm",".fbx"):self.import_avatar(p);e.acceptProposedAction()

    def refresh_takes(self):
        self.takes.blockSignals(True);self.takes.clear()
        self.takes.addItem(tr("Seleccionar toma","Select take"),None)
        for meta in self.store.entries():
            if meta["state"]=="missing":continue
            name=meta["created"][:16].replace("T"," ")+" · "+meta["source"]
            if meta["state"]!="ready":name+=" · "+tr("recuperar","recover")
            else:name+=f" · {meta['duration_s']:.1f} s"
            self.takes.addItem(name,meta["id"])
        idx=self.takes.findData(self.key)
        self.takes.setCurrentIndex(max(0,idx));self.takes.blockSignals(False)

    def choose_take(self):
        key=self.takes.currentData()
        if not key:return
        def job():
            if self.store.metadata(key)["state"]!="ready":self.store.recover(key)
            return self.store.load(key)
        self.begin(job,lambda data:self.loaded(key,data),tr("Cargando toma…","Loading take…"))

    def loaded(self,key,data):
        self.key,self.take=key,data;self.controller.set(State.REVIEW)
        if key:self.settings.setValue("take",key)
        self.slider.setRange(0,len(data["times_s"])-1);self.slider.setValue(0)
        self.start_mark,self.end_mark=0,len(data["times_s"])-1;self.mark_range()
        self.face_channel.clear();self.face_channel.addItems(sorted(data.get("face",{})))
        self.draw();self.refresh_takes();self.refresh()
        self.status.setText(tr("Toma lista. Puedes revisar y exportar.","Take ready. Review and export."))

    def example(self):
        self.begin(lambda:canonical(load_npz(self.example_path)),lambda d:self.loaded(None,d),tr("Cargando ejemplo…","Loading example…"))

    def mark(self,a):
        if a:self.start_mark=min(self.slider.value(),self.end_mark-1)
        else:self.end_mark=max(self.slider.value(),self.start_mark+1)
        self.mark_range()
    def mark_range(self):
        if self.take is not None:self.range.setText(f"{self.take['times_s'][self.start_mark]:.2f} – {self.take['times_s'][self.end_mark]:.2f} s")
    def derive(self,fn,source):
        avatar=str(self.target) if self.target else None;parent=self.key
        def job():
            d=fn();key=self.store.derive(d,source,avatar,parent=parent);return key,d
        self.begin(job,lambda r:self.loaded(*r),tr("Guardando copia…","Saving copy…"))
    def trim(self):
        data,a,b=self.take,self.start_mark,self.end_mark
        self.derive(lambda:slice_motion(data,a,b),"trim")
    def duplicate(self):
        data=self.take;self.derive(lambda:data,"copy")
    def edit_face(self):
        name=self.face_channel.currentText();gain=self.face_gain.value();data=self.take
        def edit():
            d=dict(data);d["face"]=dict(data["face"]);d["face"][name]=np.clip(d["face"][name]*gain,0,1);return d
        if name:self.derive(edit,"facial edit")

    def update_formats(self):
        old=self.fmt.currentText() or self.settings.value("format","GLB")
        options=["FBX","BVH"] if self.target and self.target.suffix.lower()==".fbx" else ["GLB","glTF","BVH"]+([] if self.target else ["FBX"])
        self.fmt.clear();self.fmt.addItems(options)
        self.fmt.setCurrentText(old if old in options else options[0])
    def export(self):
        fmt=self.fmt.currentText();target=self.target;data=self.take
        self.settings.setValue("format",fmt)
        if target is None and fmt in ("GLB","glTF"):target=self.default_path
        self.controller.set(State.EXPORTING)
        key=self.key;avatar=str(self.target) if self.target else None
        def job():
            ref=key or self.store.derive(data,"example",avatar)
            return ref,formats.export(self.store.load(ref),fmt,target)
        def done(result):
            self.key,self.output=result;self.settings.setValue("take",self.key)
            self.refresh_takes();self.controller.set(State.REVIEW)
            self.status.setText(tr("Exportado: ","Exported: ")+str(self.output))
        self.begin(job,done,tr("Exportando…","Exporting…"))
    def open_path(self,path):
        if path and path.exists():G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(path)))
    def reference_slots(self,*args):
        from ..face_mapping.views import SLOTS
        self.slot.clear();self.slot.addItems(list(SLOTS)[:int(self.profile.currentText() or "3")])
    def reference_capture(self):
        if not self.settings.value("geometryConsent",False,type=bool):
            dialog=W.QMessageBox(W.QMessageBox.Question,"Face Map",tr("Guardar puntos geométricos del rostro localmente, sin fotos ni vídeo. ¿Continuar?","Save facial geometry locally, without photos or video. Continue?"),W.QMessageBox.Yes|W.QMessageBox.No,self)
            self.geometry_dialog=dialog
            def confirmed(result):
                if result==W.QMessageBox.Yes:
                    self.settings.setValue("geometryConsent",True);self.reference_capture()
            dialog.finished.connect(confirmed);dialog.open();return
        if self.controller.request_reference(int(self.profile.currentText()),self.slot.currentText()):
            self.status.setText(tr("Evaluando referencia en el próximo cuadro…","Checking next frame as reference…"))
    def open_face_map(self):
        if self.future:return
        if self.face_window is not None:
            self.face_window.raise_();return
        try:
            from ..face_mapping.ui import Window
            w=Window()
            self.face_window=w
            w.setAttribute(C.Qt.WA_DeleteOnClose)
            self.centralWidget().setEnabled(False)
            def closed(*args):
                self.face_window=None;self.centralWidget().setEnabled(True);self.refresh()
            w.destroyed.connect(closed)
            root=self.store.root/"face-map"
            w.folder=root
            if (root/"face.json").is_file():w.open_session_path(root)
            w.show()
        except Exception as exc:
            self.face_window=None;self.centralWidget().setEnabled(True);self.status.setText(str(exc))
    def open_animation(self):
        if self.future or not self.take or self.animation is None:return
        data,key=self.take,self.key
        def job():
            from ..animation.project import AnimationProject
            ref=key or self.store.derive(data,"example")
            root=self.store.directory(ref)/"animation"
            path=root/"animation.json"
            project=AnimationProject(root) if path.is_file() else AnimationProject.create(root,"motion-"+ref)
            state=project._state()
            if "source" not in state["takes"]:
                project.import_take("source",self.store.directory(ref)/"motion.npz")
            if "motion" not in project._state()["clips"]:
                project.create_clip("motion","source",name="Motion")
            return root
        def open_editor(path):
            self.pause();self.hide()
            try:self.animation(path)
            except Exception as exc:self.show();self.status.setText(str(exc))
        self.begin(job,open_editor,tr("Preparando animación…","Preparing animation…"))
    def open_advanced(self):
        if not self.future:self.pause();self.hide();self.advanced()
    def replace_ok(self):return True

    def draw(self,*args):
        if self.take is not None:
            i=self.slider.value();self.viewer.put(self.take,i);self.clock.setText(f"{self.take['times_s'][i]:.2f} s")
        else:self.viewer.put(self.viewer.data,self.viewer.frame)
    def pause(self):
        self.playing=False;self.play.setText(tr("Reproducir","Play"))
    def toggle(self):
        if self.playing:self.pause();return
        if self.take is None:return
        self.playing=True;self.play.setText(tr("Pausa","Pause"));self.epoch=time.monotonic()-self.take["times_s"][self.slider.value()]
    def refresh(self):
        state=self.controller.state;busy=self.future is not None;active=state in (State.PREPARING,State.LIVE,State.RECORDING,State.PAUSED,State.FINALIZING)
        for b in (self.avatar,self.reset,self.video,self.demo,self.cam,self.devices,self.takes,self.more,self.face_map,self.high,self.with_face,self.with_hands):b.setEnabled(not busy)
        self.activate.setEnabled(not busy or active and not self.cancel.is_set())
        self.activate.setText(tr("Detener seguimiento","Stop tracking") if active else tr("Activar cámara","Enable camera"))
        self.ref_capture.setEnabled(state in (State.LIVE,State.RECORDING,State.PAUSED) and self.controller.source=="camera" and self.with_face.isChecked())
        self.record.setEnabled(state==State.LIVE and self.controller.source=="camera")
        self.pause_record.setEnabled(state in (State.RECORDING,State.PAUSED) and self.controller.source=="camera")
        self.pause_record.setText(tr("Continuar","Resume") if state==State.PAUSED else tr("Pausar","Pause"))
        self.stop_record.setEnabled(state in (State.RECORDING,State.PAUSED))
        ready=not busy and self.take is not None
        for b in (self.play,self.slider,self.mark_a,self.mark_b,self.crop,self.copy,self.save,self.fmt):b.setEnabled(ready)
        self.face_edit.setEnabled(ready and bool(self.take.get("face")))
        self.animation_button.setEnabled(ready and self.animation is not None)
        self.open_result.setEnabled(not busy and self.output is not None and self.output.is_file())

    def poll(self):
        if self.future:
            with self.mail_lock:
                msg,self.msg=self.msg,None;packet,self.pending=self.pending,None
            if msg:self.status.setText(msg)
            if packet:
                rgb,data,stats=packet
                self._guide_stats=stats
                if self.mirror.isChecked():rgb=np.ascontiguousarray(rgb[:,::-1])
                q=G.QImage(rgb.data,rgb.shape[1],rgb.shape[0],rgb.strides[0],G.QImage.Format_RGB888).copy()
                self.image.setPixmap(G.QPixmap.fromImage(q).scaled(self.image.size(),C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation))
                if data is not None:self.viewer.put(data,len(data["times_s"])-1)
                self.signals.setText(tr("Cuerpo","Body")+(" ✓" if stats["body"] else " —")+"   "+tr("Rostro","Face")+(" ✓" if stats["face"] else " —")+"   "+tr("Manos","Hands")+f" {stats['hands']}")
                self.duration.setText(f"{stats['elapsed']:.1f} s")
                self.diag.setText(f"{stats['fps']:.1f} fps · p95 {stats['p95_ms']:.0f} ms · "+tr("omitidos","skipped")+f" {stats['skipped']} · RSS {stats.get('rss') or '—'} MiB")
                self.refresh()
            if self.future.done():
                f,self.future=self.future,None
                try:self.done(f.result())
                except Exception as e:
                    self.controller.set(State.ERROR);self.image.clear();self.image.setText(tr("Cámara desactivada","Camera off"));self.status.setText(tr("No se completó: ","Could not complete: ")+str(e)[:300]);self.refresh_takes()
                self.refresh()
                if self.closing and not self.future:self.close()
        elif self.playing and self.take is not None:
            t=(time.monotonic()-self.epoch)%self.take["times_s"][-1]
            self.slider.setValue(int(np.searchsorted(self.take["times_s"],t,side="right")-1))

    def reference_guide(self,*_):
        self._guide_reference=self.slot.currentText()
        self._guide_ref_until=time.monotonic()+6.

    def visual_context(self):
        from workspace.guide_context import motion_cue
        state=self.controller.state
        stats=self._guide_stats
        reference=self._guide_reference if time.monotonic()<self._guide_ref_until else None
        elapsed=float(stats.get("elapsed",0.))
        recording=state in (State.RECORDING,State.PAUSED)
        cue=motion_cue(state.value,reference=reference,elapsed=elapsed,
                       body=stats.get("body"),hands=stats.get("hands"))
        suspended=state in (State.PREPARING,State.FINALIZING,State.EXPORTING) or (self.future is not None and state not in (State.LIVE,State.RECORDING,State.PAUSED))
        return cue,recording,not (recording or suspended),suspended

    def open_visual_guide(self):
        self.guide_panel.toggle_visible()

    def closeEvent(self,e):
        if self.face_window is not None:
            self.face_window.raise_();e.ignore();return
        if self.future:
            self.closing=True;self.cancel.set();self.controller.stop()
            self.status.setText(tr("Cerrando y guardando…","Closing and saving…"));e.ignore();return
        self.guide_panel.shutdown();self.timer.stop();self.pool.shutdown(wait=False);e.accept();self.finish()

