"""Face Map, D'Visual Qt6. The GUI owns session state between worker operations."""
import os,time,threading,uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from queue import Empty
from collections import deque
import numpy as np
from PySide6 import QtCore as C,QtGui as G,QtWidgets as W
from dvisual_i18n import language
from workspace.studio import StudioLook
from workspace.amateur import read_mode
from character_core.api import CharacterCore
from ..facial.contracts import require
from ..animation.data import load_npz,save_npz
from . import project,fit,views,resources,paint
from .paint_ui import PaintPanel,overlay
from .gestures import Session,REGIONS,Pointer,automatic,mirror,REGION
from .performance import Take
from .perception import Camera,Coordinator
from .export import export
from .labels import label as caption
from ..quick import models as auto

def tr(es,en):
    return en if language()=="en" else es

def fit_rig_hash(core,ref):
    from ..paths import sha256_json
    return sha256_json(core.get_rig(ref))

def pick(label,fn):
    b=W.QPushButton(label)
    b.clicked.connect(lambda:fn())
    return b

def row(*buttons):
    r=W.QHBoxLayout()
    for b in buttons:r.addWidget(b)
    return r

class Preview(W.QLabel):
    clicked=C.Signal(float,float)
    drag=C.Signal(str,float,float)
    paint_mode=False
    def __init__(self):
        super().__init__()
        self.setAlignment(C.Qt.AlignCenter)
        self.setMinimumSize(320,260)
        self.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        self.setStyleSheet("background:#10141b;border-radius:8px;color:#cbd8e5")
        self.setWordWrap(True)
        self.rect_image=None

    def position_event(self,event,kind):
        if self.rect_image:
            x,y,w,h=self.rect_image
            u=(event.position().x()-x)/w
            v=(event.position().y()-y)/h
            if 0<=u<1 and 0<=v<1:
                if self.paint_mode:self.drag.emit(kind,u,v)
                elif kind=="start":self.clicked.emit(u,v)
            elif self.paint_mode:self.drag.emit("cancel",0.,0.)

    def mousePressEvent(self,event):
        if event.button()==C.Qt.LeftButton:self.position_event(event,"start")

    def mouseMoveEvent(self,event):
        if self.paint_mode and event.buttons() & C.Qt.LeftButton:self.position_event(event,"move")

    def mouseReleaseEvent(self,event):
        if self.paint_mode and event.button()==C.Qt.LeftButton:self.position_event(event,"end")

    def display(self,rgb,points,selected,confirmed,tips=(),flip=False,pending=None,layer=None):
        rgb=np.ascontiguousarray(rgb[:,::-1] if flip else rgb)
        h,w=rgb.shape[:2]
        image=G.QImage(rgb.data,w,h,3*w,G.QImage.Format_RGB888)
        pix=G.QPixmap.fromImage(image).scaled(self.size(),C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation)
        painter=G.QPainter(pix)
        painter.setRenderHint(G.QPainter.Antialiasing)
        def at(p):
            x,y=mirror(p,w,flip)
            return C.QPointF(x*pix.width()/w,y*pix.height()/h)
        if layer is not None:
            overlay(painter,at,pix.width()/w,layer)
            points={k:v for k,v in layer.points.items() if k in REGIONS.get(layer.active,{}) and k not in layer.proposal}
            if layer.cursor:tips=()
            selected=None
        for k,pt in points.items():
            center=at(pt)
            painter.setPen(G.QPen(G.QColor("#101820"),2))
            painter.setBrush(G.QColor("#65ebbf" if k in confirmed else "#ffffff"))
            if k in confirmed:painter.drawRect(C.QRectF(center.x()-4,center.y()-4,8,8))
            else:painter.drawEllipse(center,4,4)
            if k==selected:
                painter.setPen(G.QPen(G.QColor("#ffd669"),2))
                painter.setBrush(C.Qt.NoBrush)
                painter.drawEllipse(center,10,10)
        painter.setBrush(C.Qt.NoBrush)
        painter.setPen(G.QPen(G.QColor("#ffbe59"),3))
        for p in tips:painter.drawEllipse(at(p),13,13)
        painter.setPen(G.QPen(G.QColor("#60ccff"),3))
        for p in (pending or {}).values():painter.drawEllipse(at(p),8,8)
        painter.end()
        self.rect_image=((self.width()-pix.width())/2,(self.height()-pix.height())/2,pix.width(),pix.height())
        self.setPixmap(pix)

class Window(PaintPanel,W.QMainWindow):
    def __init__(self,ref=None):
        super().__init__()
        self.setWindowTitle("D’Visual Engine  /  Face Map")
        self.resize(1130,760)
        self.pool=ThreadPoolExecutor(1)
        self.cancel=threading.Event()
        self.task=self.infer=None
        self.camera=self.detector=self.packet=self.recording=self.take=self.basis=None
        self.retiring_camera=None
        self.ptr=Pointer()
        self.s=Session()
        self.core=CharacterCore()
        self.ref=ref
        self.folder=None
        self.model=None
        self.last_export=None
        self.avatar=None
        self.rss=self.peak=self.initial_rss=None
        self.latency=deque(maxlen=120)
        self.frame_times=deque(maxlen=120)
        self.shot=None
        self.stable_since=None
        self.next_index=0
        self.last_frame=-1
        look=StudioLook("facial")
        c=look.c
        self.setStyleSheet(f"""QWidget {{background:{c['bg']};color:{c['text']};font-size:13px}}
          QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QTabBar::tab {{padding:7px;border:1px solid {c['border']};border-radius:5px;background:{c['panel']}}}
          QPushButton:hover,QTabBar::tab:selected {{border-color:{c['accent']}}}
          QPushButton:disabled {{color:{c['muted']}}}
          QListWidget {{border:0;background:{c['panel']}}} QListWidget::item {{padding:6px}}
          QListWidget::item:selected {{background:{c['active']};color:{c['text']}}}
          QPushButton[primary="true"] {{background:{c['button']};color:{c['on_button']};font-weight:bold}}""")
        root=W.QWidget()
        self.setCentralWidget(root)
        layout=W.QVBoxLayout(root)
        layout.setContentsMargins(18,14,18,14)
        self.pro=W.QCheckBox(tr("Profesional","Professional"))
        self.pro.setChecked(read_mode(look.home)=="pro")
        self.profile=W.QComboBox()
        self.profile.addItems(["3","6","20"])
        self.profile.activated.connect(self.upgrade)
        self.progress=W.QProgressBar()
        self.progress.hide()
        self.progress.setMaximumWidth(135)
        self.fraction=None
        self.title=W.QLabel("Face Map")
        self.title.setStyleSheet("font-size:21px;font-weight:bold")
        self.photos=W.QCheckBox(tr("Incluir fotos al guardar","Include photos on save"))
        self.video_guide=pick(tr("Guía visual","Visual guide"),self.open_visual_guide)
        layout.addLayout(row(self.title,W.QLabel(tr("Fotos","Photos")),self.profile,self.pro,
            pick(tr("Abrir sesión","Open session"),self.open_session),self.photos,pick(tr("Guardar","Save"),self.save),self.video_guide))
        self.pane=W.QWidget()
        layout.addWidget(self.pane,1)
        main=W.QHBoxLayout(self.pane)
        main.setContentsMargins(0,0,0,0)
        self.list=W.QListWidget()
        self.list.setMaximumWidth(172)
        self.list.setIconSize(C.QSize(48,36))
        self.list.currentRowChanged.connect(self.select)
        main.addWidget(self.list)
        middle=W.QVBoxLayout()
        main.addLayout(middle,1)
        self.hint=W.QLabel()
        self.hint.setWordWrap(True)
        middle.addWidget(self.hint)
        self.preview=Preview()
        self.preview.clicked.connect(lambda u,v:self.mark(u,v) if self.precision.isChecked() else None)
        self.preview.setFocusPolicy(C.Qt.StrongFocus)
        middle.addWidget(self.preview,1)
        self.info=W.QLabel()
        self.info.setWordWrap(True)
        middle.addWidget(self.info)
        self.flip=W.QCheckBox(tr("Espejo","Mirror"))
        self.flip.toggled.connect(self.redraw)
        self.live=pick(tr("Cámara","Camera"),self.toggle_camera)
        middle.addLayout(row(self.live,self.flip,pick(tr("Foto en 2 s","Photo in 2 s"),self.timer_shot),
                             pick(tr("Importar foto","Import photo"),self.import_photo)))
        sidebar=W.QWidget()
        sidebar.setFixedWidth(347)
        side=W.QVBoxLayout(sidebar)
        side.setContentsMargins(0,0,0,0)
        side.setSpacing(5)
        self.tabs=W.QTabWidget()
        side.addWidget(self.tabs,1)
        main.addWidget(sidebar)
        def tab(name):
            page=W.QWidget()
            outer=W.QScrollArea()
            outer.setWidgetResizable(True)
            outer.setWidget(page)
            self.tabs.addTab(outer,name)
            return W.QVBoxLayout(page)
        a=tab(tr("Mapa","Map"))
        def label(box,text):
            item=W.QLabel(text)
            item.setWordWrap(True)
            box.addWidget(item)
            return item
        label(a,tr("Usa referencias autorizadas. Las fotos quedan en memoria salvo que elijas guardarlas.",
                   "Use authorized references. Photos stay in memory unless you save them."))
        self.build_paint(a)
        a.addLayout(row(pick(tr("Deshacer","Undo"),lambda:self.undo(-1)),pick(tr("Rehacer","Redo"),lambda:self.undo(1))))
        self.auto=W.QCheckBox(tr("Captura automática estable","Auto capture when stable"))
        a.addWidget(self.auto)
        self.precision=W.QCheckBox(tr("Editar puntos y ajustes","Point editor and settings"))
        a.addWidget(self.precision)
        self.details=W.QWidget()
        a.addWidget(self.details)
        a.addStretch()
        a=W.QVBoxLayout(self.details)
        a.setContentsMargins(0,0,0,0)
        self.details.hide()
        self.precision.toggled.connect(self.details.setVisible)
        self.precision.toggled.connect(lambda:self.choose_region(None))
        a.addWidget(pick(tr("Abrir carpeta de tomas","Open takes folder"),lambda:G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(auto.outputs())))))
        self.manual=W.QCheckBox(tr("Importar sin detectores","Import without detectors"))
        a.addWidget(self.manual)
        self.camid=W.QSpinBox()
        self.camid.setRange(0,64)
        self.low=W.QCheckBox(tr("Ahorro","Low CPU"))
        self.low.setChecked(True)
        self.original_flip=W.QCheckBox(tr("Fuente ya reflejada","Already mirrored source"))
        a.addWidget(self.original_flip)
        a.addLayout(row(W.QLabel(tr("Cámara","Camera")),self.camid,self.low))
        self.region=W.QComboBox()
        for r in REGIONS:self.region.addItem(caption(r),r)
        self.anchor=W.QComboBox()
        self.region.currentTextChanged.connect(self.set_anchors)
        self.anchor.currentTextChanged.connect(self.select)
        a.addLayout(row(self.region,self.anchor))
        label(a,tr("Haz clic en la foto para corregir un punto. Para señalar, selecciona la frontal y activa el puntero. No toques los ojos.",
                   "Click the photo to correct a point. To point, select the front view and arm. Keep clear of your eyes."))
        self.action=W.QComboBox()
        self.action.addItems([tr("Un índice","One index"),tr("Dos índices","Two indices"),tr("Contorno","Trace")])
        a.addWidget(self.action)
        self.action.currentIndexChanged.connect(self.select)
        a.addLayout(row(pick(tr("Activar","Arm"),self.arm),pick(tr("Fin de trazo","Finish trace"),lambda:self.safe(self.ptr.finish_trace))))
        self.confirm=pick(tr("Confirmar punto","Confirm point"),self.commit)
        self.confirm.setProperty("primary",True)
        a.addLayout(row(self.confirm,pick(tr("Cancelar","Cancel"),lambda:self.ptr.reset())))
        a.addWidget(pick(tr("Excluir punto oculto","Exclude hidden point"),self.exclude))
        self.cover=label(a,"")
        a.addStretch()
        b=tab(tr("Personaje","Character"))
        label(b,tr("MakeHuman usa los puntos corregidos al ajustar las vistas neutras.","MakeHuman uses corrected points when fitting neutral views."))
        self.actor=label(b,str(Path(ref).name) if ref else tr("Selecciona un proyecto de Character en reposo.","Select a neutral Character project."))
        create=pick(tr("Crear en reposo","Create neutral"),lambda:self.character(True))
        create.setVisible(self.pro.isChecked())
        self.pro.toggled.connect(create.setVisible)
        b.addLayout(row(create,pick(tr("Abrir personaje","Open character"),lambda:self.character(False))))
        self.partial=W.QCheckBox(tr("Permitir cobertura parcial","Allow partial coverage"))
        b.addWidget(self.partial)
        self.solve_button=pick("",self.solve)
        self.solve_button.setProperty("primary",True)
        self.update_character_action()
        b.addWidget(self.solve_button)
        self.metric_label=label(b,"")
        self.show_regions=W.QCheckBox(tr("Ver zonas pintadas en 3D","Show painted regions in 3D"))
        self.show_regions.toggled.connect(self.compare)
        b.addWidget(self.show_regions)
        self.param=W.QComboBox()
        self.param.currentTextChanged.connect(self.show_value)
        self.value=W.QDoubleSpinBox()
        self.value.setRange(-1,1)
        self.value.setDecimals(3)
        self.value.setSingleStep(.025)
        self.value.valueChanged.connect(self.edit_value)
        b.addLayout(row(self.param,self.value))
        for advanced in (self.param,self.value,self.partial):
            advanced.setVisible(self.pro.isChecked())
            self.pro.toggled.connect(advanced.setVisible)
        self.pro.toggled.connect(lambda enabled:self.partial.setChecked(enabled and self.partial.isChecked()))
        self.yaw=W.QSlider(C.Qt.Horizontal)
        self.yaw.setRange(-90,90)
        self.yaw.sliderReleased.connect(self.compare)
        b.addWidget(self.yaw)
        # Fit and rotation already refresh the comparison.

        self.apply_button=pick(tr("Aplicar en nueva revisión","Apply in new revision"),self.apply)
        b.addWidget(self.apply_button)
        self.uv_button=pick(tr("Capa UV privada · 20 fotos","Private UV layer · 20 photos"),self.texture)
        b.addWidget(self.uv_button)
        b.addStretch()
        d=tab(tr("Movimiento","Motion"))
        label(d,tr("Con cámara activa, mantén rostro neutro y manos abiertas 2 s. Después sonríe, parpadea, mueve la cabeza y haz puño y pinza.",
                   "With camera on, hold a neutral face and open hands for 2 s. Then smile, blink, turn, make a fist and pinch."))
        self.monitor=W.QLabel()
        self.monitor.setAlignment(C.Qt.AlignCenter)
        d.addWidget(self.monitor)
        d.addWidget(pick(tr("Activar vista 3D en vivo","Enable live 3D preview"),self.enable_avatar))
        self.record=pick(tr("Grabar toma","Record take"),self.toggle_record)
        d.addWidget(self.record)
        self.take_info=label(d,"")
        d.addWidget(pick(tr("Guardar toma y proyecto Facial","Save take and Facial project"),self.save_take))
        d.addWidget(pick(tr("Añadir dedos a Motion NPZ","Add fingers to Motion NPZ"),self.motion))
        self.anatomical=W.QCheckBox(tr("Etiquetas L/R anatómicas","Anatomical L/R labels"))
        d.addWidget(self.anatomical)
        self.head=W.QCheckBox(tr("Incluir giro de cabeza","Include head rotation"))
        d.addWidget(self.head)
        self.use_take=W.QCheckBox(tr("Incluir última toma","Include last take"))
        d.addWidget(self.use_take)
        d.addWidget(pick(tr("Exportar GLB","Export GLB"),self.export))
        d.addWidget(pick(tr("Registrar GLB en Project Hub","Register GLB in Project Hub"),self.register))
        d.addStretch()
        self.status=W.QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(200)
        self.status.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
        self.cancel_job=pick(tr("Cancelar trabajo","Cancel job"),self.cancel.set)
        self.cancel_job.hide()
        layout.addLayout(row(self.status,self.progress,self.cancel_job))
        self.pro.toggled.connect(self.redraw)
        self.pro.toggled.connect(lambda:self.show_fit())
        self.tabs.currentChanged.connect(self.change_tab)
        self.set_anchors()
        self.refresh()
        self._guide_issue=None
        from workspace.visual_guide import GuidePanel
        self.guide_panel=GuidePanel(self.visual_context,"face_map",language(),not self.pro.isChecked(),sidebar)
        side.insertWidget(0,self.guide_panel)
        self.pro.toggled.connect(self.guide_panel.professional)
        self.preview.installEventFilter(self)
        self.preview.setMouseTracking(False)
        self.timer=C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(33)
        self.shortcuts=[]
        for code,fn in (("Ctrl+S",self.save),("Ctrl+Z",lambda:self.undo(-1)),("Ctrl+Y",lambda:self.undo(1)),("Escape",lambda:self.choose_region(None)),("Ctrl+Return",lambda:self.apply_paint() if self.accept_paint.isVisible() else self.commit())):
            self.shortcuts.append(G.QShortcut(G.QKeySequence(code),self,activated=fn))

    def change_tab(self,index):
        self.choose_region(None)
        if index==1:self.compare()

    def safe(self,fn):
        try:return fn()
        except Exception as exc:self.status.setText(str(exc))

    def ask(self,text):
        return W.QMessageBox.question(self,"Face Map",text)==W.QMessageBox.Yes

    def job(self,fn,done=None):
        if self.task or self.recording:
            self.status.setText(tr("Finaliza la toma o el trabajo actual.","Finish the take or current job first."))
            return
        self.stop_camera()
        self.cancel.clear()
        self.centralWidget().setEnabled(True)
        self.pane.setEnabled(False)
        self.profile.setEnabled(False)
        self.pro.setEnabled(False)
        self.status.setText(tr("Procesando…","Working…"))
        self.fraction=None
        self.progress.setRange(0,0)
        self.progress.show()
        self.cancel_job.show()
        self.task=self.pool.submit(fn),done

    def poll(self):
        if self.task:
            future,done=self.task
            if self.fraction is not None:
                self.progress.setRange(0,100)
                self.progress.setValue(int(self.fraction*100))
            if future.done():
                self.task=None
                self.progress.hide()
                self.cancel_job.hide()
                self.pane.setEnabled(True)
                self.profile.setEnabled(True)
                self.pro.setEnabled(True)
                try:
                    result=future.result()
                    self.status.setText(tr("Listo","Done"))
                    if done:done(result)
                except Exception as exc:self.status.setText(str(exc))
            return
        if self.infer and self.infer.done():
            job=self.infer
            self.infer=None
            try:
                packet=job.result()
                if self.camera:self.update_packet(packet)
            except Exception as exc:
                self.stop_camera()
                self.status.setText(str(exc))
        if self.camera and not self.infer:
            try:frame=self.camera.queue.get_nowait()
            except Empty:return
            if isinstance(frame,Exception):
                interrupted=self.recording
                self.recording=None
                self.stop_camera()
                if interrupted:
                    self.record.setText(tr("Grabar toma","Record take"))
                    self.safe(lambda:setattr(self,"take",interrupted.finish()))
                self.status.setText(tr("La cámara dejó de enviar imágenes válidas. Revisa la conexión y pulsa Cámara para reintentar.",
                                       "The camera stopped sending usable images. Check the connection and press Camera to retry.")
                                    if str(frame)=="CAMERA_LOST" else str(frame))
                return
            rgb,self.next_index,t=frame
            self.infer=self.pool.submit(self.detector.infer,rgb,self.next_index,t,self.original_flip.isChecked())

    def stop_camera(self):
        self.finish_paint()
        self.surface=None
        if self.camera:
            # Camera reads and driver release belong to the producer thread.
            # A slow driver must not block the Qt event loop.
            self.retiring_camera=self.camera
            self.camera.close(wait=False)
            self.camera=None
        if self.detector:
            self.pool.submit(self.detector.close)
            self.detector=None
        self.monitor.clear()
        self.original_flip.setEnabled(True)
        self.ptr.reset("LOST")
        self.stable_since=None
        self.packet=self.shot=self.infer=None
        self.live.setText(tr("Cámara","Camera"))
        if self.recording:
            self.recording.rows.close()
            self.recording=None
            self.record.setText(tr("Grabar toma","Record take"))
            self.status.setText(tr("Toma interrumpida","Take interrupted"))
        self.redraw()

    def visual_context(self):
        from workspace.guide_context import face_cue
        p=self.packet
        k=self.slot()
        rejection=None
        if self._guide_issue and self._guide_issue[0]==k and time.monotonic()<self._guide_issue[2]:
            rejection=self._guide_issue[1]
        elapsed=None
        if self.recording:
            elapsed=0.
            if p and self.recording.rows:
                elapsed=max(0.,(p.t_ns-self.recording.rows[0][0])*1e-9)
        cue=face_cue(k,tab=self.tabs.currentIndex(),camera=bool(self.camera),
                     count=p.count if p is not None else None,
                     photo_pending=bool(self.shot),hands=bool(p.hands) if p is not None else False,
                     paint_region=self.active_region,paint_state=self.paint_state,
                     adjust=self.accept_paint.isVisible() and self.accept_paint.isEnabled(),
                     rejection=rejection, recording_seconds=elapsed)
        return cue, bool(self.recording), not (self.recording or self.task), bool(self.task)

    def open_visual_guide(self):
        self.guide_panel.toggle_visible()

    def closeEvent(self,event):
        if self.task:
            self.cancel.set()
            event.ignore()
            return
        if (self.s.views or self.recording or self.take) and not self.ask(tr("¿Cerrar y descartar cambios sin guardar?","Close and discard unsaved data?")):
            event.ignore()
            return
        self.guide_panel.shutdown()
        self.timer.stop()
        self.stop_camera()
        self.pool.shutdown(wait=False)
        event.accept()

    def authorize(self):
        missing=auto.missing(auto.PAIR)
        if missing and not self.ask(auto.QUESTION):return None
        return bool(missing)

    def models(self):
        allowed=self.authorize()
        if allowed is None:return
        def ready(path):
            self.model=path
            self.status.setText(tr("Detectores listos. Ya puedes activar la cámara.","Ready to start the camera."))
        self.job(lambda:auto.ensure(auto.PAIR,allowed,self.cancel.is_set),ready)

    def toggle_camera(self):
        if self.camera:
            if self.recording:self.toggle_record()
            else:self.stop_camera()
            return
        if self.retiring_camera is not None:
            if self.retiring_camera.thread.is_alive():
                self.status.setText(tr("Esperando que la cámara se libere. Reintenta en unos segundos.","Waiting for the camera to release. Retry in a few seconds."))
                return
            self.retiring_camera=None
        allowed=self.authorize()
        if allowed is None:return
        def start(detector):
            self.detector=detector
            self.s.meta["model_id"]=detector.models
            self.anatomical.setChecked(detector.anatomical)
            if self.avatar:
                self.avatar.start=self.avatar.origin=None
                self.avatar.samples.clear()
            self.original_flip.setEnabled(False)
            self.camera=Camera(self.camid.value(),self.low.isChecked())
            self.live.setText(tr("Detener","Stop"))
            self.next_index=-1
            self.latency.clear()
            self.frame_times.clear()
        self.initial_rss=resources.memory()[0]
        self.job(lambda:Coordinator(auto.ensure(auto.PAIR,allowed,self.cancel.is_set)),start)

    def update_packet(self,p):
        self.packet=p
        if self.paint_enabled():
            live_pts=automatic(p.face) if p.face is not None else {}
            self.track_paint(p,live_pts)
        else:
            self.surface=None
        if self.avatar is not None and self.tabs.currentIndex()==2:
            img=self.avatar.draw(p)
            self.monitor.setPixmap(G.QPixmap.fromImage(G.QImage(img.data,285,230,855,G.QImage.Format_RGB888)))
        if len(self.frame_times)%15==0:
            self.rss,self.peak=resources.memory()
            if self.rss and self.initial_rss and self.rss-self.initial_rss>900:
                self.stop_camera()
                self.status.setText("RESOURCE_LIMIT · "+tr("Prueba Ahorro","Try Low CPU"))
                return
        self.frame_times.append(p.t_ns)
        if self.recording:
            self.recording.record(p)
            elapsed=(p.t_ns-self.recording.rows[0][0])*1e-9
            self.take_info.setText(f"{elapsed:.1f} s · "+(tr("Neutral","Neutral") if elapsed<2 else tr("Expresiones y dedos","Expressions and fingers")))
            if len(self.recording.rows)>=36000:self.toggle_record()
        elif p.count>1:
            self.ptr.reset("LOST")
            self.shot=None
            self.status.setText(tr("Hay más de un rostro. Reactiva con una sola persona.","Multiple faces. Rearm with only one person."))
        else:
            pts=automatic(p.face) if p.face is not None else {}
            tips=list(p.tips())
            # Reject covered regions when palm or non-pointing digits obscure the selected area.
            blocked=bool(p.hands and not tips)
            if pts and self.ptr.state in ("ARMED","CANDIDATE","STABLE"):
                width=np.linalg.norm(np.subtract(pts["cheek.L"],pts["cheek.R"]))
                target=[pts[k] for k in REGIONS[self.ptr.region] if k in pts and (not self.ptr.key or self.ptr.key==k)]
                for hand in p.hands:
                    palm=hand.xy[[0,5,9,13,17,12,16,20]]*p.rgb.shape[1::-1]
                    if target and np.linalg.norm(palm[:,None]-np.array(target),axis=2).min()<.04*width:blocked=True
            self.ptr.step(p.t_ns,pts,tips,p.count,blocked)
            if self.auto.isChecked() and not self.shot and self.slot() not in self.s.views and self.ptr.state in ("IDLE","CANCELLED","LOST"):
                steady=p.count==1 and not p.hands and p.quat is not None and max(abs(np.subtract(p.angles,views.SLOTS[self.slot()])))<7
                if not steady:self.stable_since=None
                elif self.stable_since is None:self.stable_since=p.t_ns
                elif p.t_ns-self.stable_since>=800000000:
                    self.stable_since=None
                    self.auto.setChecked(False)
                    self.evaluate(self.slot(),p.rgb,p)
            if self.shot and time.monotonic()>=self.shot[0]:
                slot=self.shot[1]
                self.shot=None
                if p.count==1 and slot==self.slot():self.evaluate(slot,p.rgb,p)
                else:self.status.setText(tr("Repite con una cara visible","Retry with one visible face"))
        self.redraw()
        self.latency.append((time.perf_counter_ns()-p.t_ns)/1e6)

    def timer_shot(self):
        if self.camera and not self.recording:
            self.choose_region(None)
            self.ptr.reset()
            self.shot=(time.monotonic()+2,self.slot())
            self.status.setText(tr("Retira las manos · 2 s","Hands away · 2 s"))
        else:self.status.setText(tr("Activa la cámara fuera de una grabación.","Start the camera outside a recording."))

    def slot(self):
        return views.slots(self.s)[max(0,self.list.currentRow())]

    def select(self,*_):
        if self.sender() is self.list:
            self._guide_issue=None
            self.finish_paint()
            self.surface=None
            self.active_region=None
            self.paint_state=None
            self.dragging=False
        self.ptr.reset()
        self.stable_since=None
        self.redraw()

    def refresh(self,slot=None):
        self.finish_paint()
        self.surface=None
        self.active_region=None
        self.dragging=False
        self.paint_state=None
        slot=slot or self.slot()
        self.list.blockSignals(True)
        self.list.clear()
        for k in views.slots(self.s):
            item=W.QListWidgetItem(("✓ " if k in self.s.views else "○ ")+caption(k))
            if k in self.s.frames:
                a=self.s.frames[k]
                item.setIcon(G.QIcon(G.QPixmap.fromImage(G.QImage(a.data,a.shape[1],a.shape[0],3*a.shape[1],G.QImage.Format_RGB888)).scaled(48,36,C.Qt.KeepAspectRatio)))
            self.list.addItem(item)
        self.list.setCurrentRow(views.slots(self.s).index(slot))
        self.list.blockSignals(False)
        self.profile.setCurrentText(str(self.s.meta["profile"]))
        self.redraw()

    def upgrade(self,*_):
        self.safe(lambda:views.upgrade(self.s,int(self.profile.currentText())))
        self.refresh()

    def set_anchors(self,*_):
        self.ptr.reset()
        self.anchor.clear()
        for key in REGIONS[self.region.currentData()]:self.anchor.addItem(caption(key),key)

    def redraw(self,*_):
        k=self.slot()
        p=self.packet
        target=views.SLOTS[k]
        self.update_paint()
        role_name={"neutral":tr("Foto neutra","Neutral photo"),"expression":tr("Expresión","Expression"),
                   "holdout":tr("Comprobación","Validation")}[views.role(k)]
        angles=f"   ·   yaw {target[0]}°   pitch {target[1]}°" if self.pro.isChecked() else ""
        self.hint.setText(f"{len(self.s.views)}/{self.s.meta['profile']}   ·   {caption(k)}   /   {role_name}"+angles)
        self.confirm.setEnabled(self.ptr.state=="REVIEW" and p is not None and not p.hands and p.count==1)
        if p:
            pts=automatic(p.face) if p.face is not None else {}
            preview=self.ptr.project(pts) if self.ptr.pending and pts else {}
            self.preview.display(p.rgb,pts,self.anchor.currentData(),set(),list(p.tips()),self.flip.isChecked(),preview,self.paint_layer(pts))
            text=(f"{caption(self.ptr.state)}   ·   {p.angles[0]:.0f}° / {p.angles[1]:.0f}°"
                  if self.precision.isChecked() or self.pro.isChecked() else
                  (tr("Un rostro visible","One face visible") if p.count==1 else tr("Centra un solo rostro","Center one face")))
            if self.pro.isChecked() and len(self.latency)>1:
                fps=(len(self.frame_times)-1)*1e9/(self.frame_times[-1]-self.frame_times[0])
                text+=f"   ·   {fps:.1f} fps   p95 {np.percentile(self.latency,95):.0f} ms"
                if self.rss:text+=f" · RSS {self.rss}/{self.peak} MiB"
                text+=f" · {p.rgb.shape[1]}×{p.rgb.shape[0]}"
            if self.recording and self.recording.rows:
                text+="   "+" ".join("LR"[i] for i,q in enumerate(self.recording.rows[-1][5]) if q>0)
            self.info.setText(text)
        elif k in self.s.views:
            pts=self.s.points(k)
            manual={key for key in pts if self.s.views[k]["automatic"].get(key)!=pts[key]}
            rgb=self.s.frames.get(k)
            if rgb is None:
                v=self.s.views[k]
                rgb=np.full((v["height"],v["width"],3),[19,31,46],np.uint8)
            layer=self.paint_layer()
            self.preview.display(rgb,pts,self.anchor.currentData(),manual,flip=self.flip.isChecked(),layer=layer)
            if k not in self.s.frames:self.info.setText(tr("Solo geometría guardada. Activa la cámara para ver tu cara.","Geometry only. Start the camera to see your face."))
            elif layer:self.info.setText(tr("Los trazos quedan en la sesión. Pulsa Guardar para conservarlos al cerrar.","Strokes stay in this session. Save to keep them after closing."))
            else:self.info.setText(tr("○ Automático   □ Corregido   ◉ Selección","○ Automatic   □ Edited   ◉ Selected"))
        else:
            self.preview.rect_image=None
            self.preview.setText(tr("Importa una foto o activa la cámara.","Import a photo or start the camera."))
            self.info.setText(tr("Sin imagen guardada","No saved image") if k in self.s.views else "")
        self.cover.setText("   ".join(f"{caption(r)} {x}/{n}" for r,(x,n) in self.s.coverage(k).items()) if k in self.s.views else "")
        self.fit_controls()
        if not self.s.fit:
            self.metric_label.clear()
            self.value.setEnabled(False)
            self.basis=None

    def arm(self):
        if self.slot()!="front":
            self.status.setText(tr("Selecciona Frontal para usar el puntero de puntos.",
                                   "Select Front to use the landmark pointer."))
            return
        if "front" not in self.s.views:
            self.status.setText(tr("Toma o importa una foto de frente primero.",
                                   "Capture or import a front photo first."))
            return
        if self.recording or not self.camera:
            self.status.setText(tr("Activa la cámara fuera de una grabación.",
                                   "Start the camera outside a recording."))
            return
        if not {"tip","cheek.L","cheek.R"}<=self.s.points("front").keys():
            self.status.setText(tr("Marca primero tip y cheek.L/R.","Mark tip and cheek.L/R first."))
            return
        action=("point","pair","trace")[self.action.currentIndex()]
        self.ptr.arm(self.region.currentData(),action,self.anchor.currentData() if action=="point" else None)
        self.status.setText(tr("Señala, mantén y retira las manos para revisar.","Point, hold and remove hands to review."))

    def commit(self):
        if self.confirm.isEnabled():
            self.safe(lambda:self.ptr.confirm(self.s,"front"))
            self.redraw()

    def eventFilter(self,obj,event):
        if obj is self.preview and event.type()==C.QEvent.KeyPress and self.precision.isChecked() and not self.camera and not self.task:
            dxdy={C.Qt.Key_Left:(-1,0),C.Qt.Key_Right:(1,0),C.Qt.Key_Up:(0,-1),C.Qt.Key_Down:(0,1)}
            key=self.anchor.currentData()
            k=self.slot()
            if event.key() in dxdy and k in self.s.views and key in self.s.points(k):
                dx,dy=dxdy[event.key()]
                x,y=self.s.points(k)[key]
                self.safe(lambda:self.s.edit(k,{key:[x+(-dx if self.flip.isChecked() else dx),y+dy]}))
                self.redraw()
                return True
        return super().eventFilter(obj,event)

    def mark(self,u,v):
        if self.camera or self.task or self.slot() not in self.s.views or not self.anchor.currentData():return
        k=self.slot()
        h,w=self.s.views[k]["height"],self.s.views[k]["width"]
        xy=mirror([round(u*(w-1)),round(v*(h-1))],w,self.flip.isChecked())
        self.s.edit(k,{self.anchor.currentData():xy})
        self.redraw()

    def exclude(self):
        if self.slot() in self.s.views and not self.camera:
            self.s.edit(self.slot(),{self.anchor.currentData():None})
            self.redraw()

    def undo(self,n):
        if not self.task and not self.recording:
            self.finish_paint()
            self.s.undo(n)
            self.paint_state=None
            self.redraw()
            if self.tabs.currentIndex()==1:self.compare()

    def import_photo(self):
        path=W.QFileDialog.getOpenFileName(self,"RGB","","JPEG / PNG / WebP (*.jpg *.jpeg *.png *.webp)")[0]
        if not path:return
        k=self.slot()
        flipped=self.original_flip.isChecked()
        use_model=not self.manual.isChecked()
        allowed=self.authorize() if use_model else False
        if allowed is None:return
        def read():
            rgb,o=views.decode(path)
            if flipped:rgb=np.ascontiguousarray(rgb[:,::-1])
            p=None
            if use_model:
                detector=Coordinator(auto.ensure(auto.PAIR,allowed,self.cancel.is_set))
                try:p=detector.infer(rgb,0,0)
                finally:detector.close()
            return rgb,p,o
        self.job(read,lambda result:self.evaluate(k,*result))

    def confirm_neutral_photo(self,rgb):
        dialog=W.QMessageBox(self)
        dialog.setWindowTitle("Face Map")
        dialog.setText(tr("El detector marcó una posible expresión. Si tienes el rostro relajado, puedes usar esta foto.",
                          "The detector flagged a possible expression. If your face is relaxed, you can use this photo."))
        height,width=rgb.shape[:2]
        image=G.QImage(rgb.data,width,height,rgb.strides[0],G.QImage.Format_RGB888)
        dialog.setIconPixmap(G.QPixmap.fromImage(image).scaled(280,220,C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation))
        use=dialog.addButton(tr("Usar esta foto","Use this photo"),W.QMessageBox.AcceptRole)
        retry=dialog.addButton(tr("Repetir","Retake"),W.QMessageBox.RejectRole)
        dialog.setDefaultButton(retry)
        dialog.setEscapeButton(retry)
        dialog.exec()
        return dialog.clickedButton()==use

    def evaluate(self,k,rgb,p=None,o=1):
        pose=None
        if not p or not p.count or p.quat is None:
            if not self.ask(tr("Sin pose automática. ¿Confirmas el ángulo indicado y la ausencia de manos? Marca los puntos manualmente.",
                               "No automatic pose. Confirm the requested angle and no hands? Mark the points manually.")):return
            pose=views.SLOTS[k]
        v=views.assess(self.s,k,rgb,p,pose,o,self.low.isChecked())
        blocking=[issue for issue in v["issues"] if issue!="neutral"]
        if blocking:
            from workspace.guide_context import issue_cue
            tip=issue_cue(blocking)
            if tip:self._guide_issue=(k,tip,time.monotonic()+7.)
            self.status.setText(tr("Repite la foto","Retake photo")+" · "+", ".join(map(caption,blocking)))
            return
        if v["issues"]==["neutral"]:
            self.status.setText(tr("Revisa la última foto.","Review the last photo."))
            if not self.confirm_neutral_photo(rgb):
                return
            v=dict(v,issues=[],accepted=True)
        if (k in self.s.views and self.s.views[k]["sha256"]!=v["sha256"] and paint.strokes(self.s,k)
                and not self.ask(tr("La foto nueva sustituirá la referencia. Sus trazos se quedarán en la anterior. ¿Reemplazar?",
                                    "New photo will replace the reference. Strokes stay with the previous photo. Replace it?"))):
            return
        self.finish_paint()
        views.accept(self.s,v,rgb)
        self._guide_issue=None
        self.status.setText(tr("Vista aceptada","View accepted")+" · "+caption(k))
        self.refresh(k)

    def open_session(self):
        if self.recording or self.task:return
        d=W.QFileDialog.getExistingDirectory(self,"Face Map")
        if not d or ((self.s.views or self.take) and not self.ask(tr("¿Descartar la sesión actual?","Discard current session?"))):return
        self.open_session_path(d)

    def open_session_path(self,d):
        """Open the verified reference folder provided by a caller, without a picker."""
        if self.recording or self.task:return
        def ready(s):
            self.s=s
            self.folder=Path(d)
            self.take=self.basis=self.avatar=None
            self.monitor.clear()
            self.use_take.setChecked(False)
            self.refresh("front")
            self.show_fit()
        self.job(lambda:project.load(d),ready)

    def save(self):
        if self.task or self.recording:return
        self.finish_paint()
        if not self.folder:self.folder=auto.outputs()/("FaceMap-"+self.s.meta["session_id"])
        photos=self.photos.isChecked()
        if not self.ask(tr("Se guardará geometría personal. Las revisiones anteriores conservan sus referencias. ¿Continuar?",
                           "This saves personal geometry. Older revisions retain their references. Continue?")):return
        def saved(_):
            self.status.setText(tr("Mapa guardado en ","Map saved in ")+str(self.folder))
            if self.tabs.currentIndex()==1:self.compare()
        self.job(lambda:project.save(self.s,self.folder,photos),saved)

    def update_character_action(self):
        self.solve_button.setText(tr("Ajustar mi rostro","Fit my face") if self.ref else
                                  tr("Crear y ajustar rostro","Create and fit face"))

    def character(self,new,fit_after=False):
        d=auto.outputs() if new else W.QFileDialog.getExistingDirectory(self,"Character")
        if not d:return
        def link():
            path=Path(d)
            if new:
                path=path/("FaceMap-"+uuid.uuid4().hex[:10])
                self.core.create_project(path)
                fit.wait(self.core,self.core.create_human(path),self.cancel.is_set)
            doc=self.core.open_project(path)
            return path,doc
        def ready(result):
            self.ref,doc=result
            self.update_character_action()
            self.avatar=None
            self.monitor.clear()
            self.actor.setText(f"{self.ref.name} · r{doc['revision']}")
            if self.take and (self.take.revision!=doc["revision"] or self.take.fingerprint!=fit_rig_hash(self.core,self.ref)):
                self.use_take.setChecked(False)
                self.s.calibration=None
                self.s.meta["calibration_id"]=None
            if (self.s.fit or {}).get("character_id")!=doc["project_id"]:
                self.s.fit=self.s.calibration=self.basis=None
                self.show_fit()
            if fit_after:self.solve()
        self.job(link,ready)

    def solve(self):
        partial=self.partial.isChecked()
        pending=[k for k in views.slots(self.s) if k not in self.s.views]
        if pending and not partial:
            self.status.setText(tr("Completa la vista ","Complete the view ")+caption(pending[0]))
            self.tabs.setCurrentIndex(0)
            self.list.setCurrentRow(views.slots(self.s).index(pending[0]))
            return
        if sum(views.role(k)=="neutral" and len(self.s.points(k))>=6 for k in self.s.views)<2:
            self.status.setText(tr("Marca seis puntos en al menos dos vistas neutras.","Mark six points on at least two neutral views."))
            return
        if not self.ref:
            self.character(True,fit_after=True)
            return
        def ready(basis):
            self.basis=basis
            self.show_fit()
            self.compare()
        self.job(lambda:fit.fit_character(self.s,self.core,self.ref,partial,self.cancel.is_set,lambda f:setattr(self,"fraction",f)),ready)

    def fit_controls(self):
        review=bool(self.s.fit and self.basis)
        self.show_regions.setVisible(review and any(paint.strokes(self.s,k) for k in self.s.views if views.role(k)=="neutral"))
        self.yaw.setVisible(review)
        self.uv_button.setVisible(bool(self.s.fit and self.s.meta["profile"]==20 and self.s.frames))
        self.apply_button.setEnabled(bool(self.s.fit and self.s.fit.get("fit_status")=="review" and self.ref))

    def show_fit(self):
        self.param.clear()
        self.fit_controls()
        result=self.s.fit
        if not result:
            self.metric_label.clear()
            return
        self.param.addItems(list(result["parameters"]))
        text=caption(result["fit_status"])
        if self.pro.isChecked():text+=f" · NME {result['nme']:.5f}"
        if result["warnings"]:text+="\n"+", ".join(result["warnings"])
        if self.pro.isChecked():
            text+=f"\n{result['iterations']} iter · {result['duration_ms']} ms"
            for key,group in result["view_residuals"].get(self.slot(),{}).items():
                text+=f"\n{key}  {group['median']:.4f} / p95 {group['p95']:.4f}"
        self.metric_label.setText(text)
        self.value.setEnabled(result["fit_status"]=="review")

    def show_value(self,name):
        if name and self.s.fit:
            self.value.blockSignals(True)
            self.value.setValue(self.s.fit["parameters"][name])
            self.value.blockSignals(False)

    def edit_value(self,v):
        if self.s.fit and self.param.currentText() and self.s.fit["fit_status"]=="review":
            self.s.fit["parameters"][self.param.currentText()]=v
            self.s.fit["edited"]=True
            self.metric_label.setText(tr("Edición manual · métricas del ajuste anterior","Manual edit · metrics reflect previous fit"))
            self.compare()

    def compare(self,*_):
        if self.basis is None or not self.s.fit or self.camera:return
        a=self.basis
        x=np.array([self.s.fit["parameters"].get(k,a.start[i]) for i,k in enumerate(fit.CONTROLS)])
        from .mesh import render
        zones=set()
        if self.show_regions.isChecked():
            zones={stroke["region"] for key in self.s.views if views.role(key)=="neutral"
                   for stroke in paint.strokes(self.s,key)}
        canvas=render(a.preview,x,self.yaw.value(),zones,a.shape(x))
        self.preview.display(canvas,{},"",set())
        self.preview.rect_image=None
        self.info.setText(tr("Izquierda · antes     Derecha · después     Desliza para girar","Left · before     Right · after     Slide to rotate"))

    def apply(self):
        if not self.s.fit or not self.ref:return
        if not self.ask(tr("¿Crear una revisión del personaje seleccionado?","Create a revision of the selected character?")):return
        def ready(doc):
            self.actor.setText(f"{self.ref.name} · r{doc['revision']}")
            self.show_fit()
            self.use_take.setChecked(False)
            self.avatar=None
            self.monitor.clear()
        self.job(lambda:fit.apply(self.s,self.core,self.ref,self.cancel.is_set),ready)

    def enable_avatar(self):
        from .live import prepare
        if not self.ref:
            self.status.setText(tr("Abre el personaje.","Open your character."))
            return
        def ready(avatar):
            self.avatar=avatar
            self.status.setText(tr("Activa la cámara con expresión neutra.","Start camera with a neutral expression."))
        self.job(lambda:prepare(self.core,self.ref),ready)

    def toggle_record(self):
        if self.recording:
            take=self.recording
            self.recording=None
            self.record.setText(tr("Grabar toma","Record take"))
            def ready(t):
                self.take=t
                self.s.calibration=t.calibration
                self.s.meta["calibration_id"]=t.calibration["calibration_id"]
                self.use_take.setChecked(True)
                self.take_info.setText(f"{len(t.track.times_ns)} frames · {len(t.calibration['ranges'])} "+tr("rangos","ranges"))
            self.job(take.finish,ready)
            return
        if not self.camera or not self.ref or not self.packet or self.packet.count!=1:
            self.status.setText(tr("Abre el personaje y activa la cámara con un rostro.","Open a character and start the camera with one face."))
            return
        def begin():
            doc=self.core.open_project(self.ref)
            self.ptr.reset()
            self.auto.setChecked(False)
            self.shot=None
            self.recording=Take(doc["revision"],self.core.get_rig(self.ref),self.detector.models,self.anatomical.isChecked())
            self.record.setText(tr("Finalizar toma","Finish take"))
        self.safe(begin)

    def save_take(self):
        if self.take is None:
            self.status.setText(tr("Graba una toma primero.","Record a take first."))
            return
        folder=auto.outputs()
        if folder:
            dest=Path(folder)/("Take-"+uuid.uuid4().hex[:10])
            self.job(lambda:self.take.save(dest),lambda p:self.status.setText(str(p.root)))

    def motion(self):
        if self.take is None:
            self.status.setText(tr("Graba una toma primero.","Record a take first."))
            return
        file=W.QFileDialog.getOpenFileName(self,"Motion","","Motion (*.npz)")[0]
        if not file:return
        out=Path(file).with_name("Motion-"+uuid.uuid4().hex[:10]+".npz")
        self.job(lambda:save_npz(out,self.take.animate(project.motion_source(Path(file)))),lambda _:self.status.setText(str(out)))

    def export(self):
        if not self.ref or (self.use_take.isChecked() and not self.take):
            self.status.setText(tr("Revisa el personaje y la toma.","Check character and take."))
            return
        folder=auto.outputs()
        if not folder:return
        dest=Path(folder)/("Export-"+uuid.uuid4().hex[:10])
        take=self.take if self.use_take.isChecked() else None
        head=self.head.isChecked()
        if take and not self.ask(tr("¿Autorizar morphs compatibles y dedos del rig actual? Los canales ausentes quedarán en el informe.",
                                    "Allow compatible morphs and fingers on this rig? Unavailable channels are reported.")):return
        def ready(folder):
            self.last_export=folder/"FaceMap.glb" if take else next(folder.rglob("*.glb"))
            self.status.setText(str(self.last_export))
        self.job(lambda:export(self.core,self.ref,dest,take,head,self.cancel.is_set),ready)

    def register(self):
        from workspace.project_hub.registry import active_project
        if not self.last_export:
            self.status.setText(tr("Exporta un GLB primero.","Export a GLB first."))
            return
        def run():
            reg=active_project()
            require(reg is not None,tr("Abre un proyecto en Project Hub","Open a Project Hub project"))
            kind="facial_output" if self.last_export.name=="FaceMap.glb" else "character_rig"
            return reg.register_resource(reg.open_project()["revision"],kind,self.last_export,external=True)
        self.job(run)

    def texture(self):
        if not self.ref or not self.s.fit:return
        if not self.ask(tr("¿Crear una capa UV privada con las fotos? Puede contener sombras o pelo. Usa el material base debajo.",
                           "Create a private UV layer from photos? It may include shadows or hair. Keep the base material underneath.")):return
        d=auto.outputs()
        if not d:return
        from .texture import layer
        out=Path(d)/("UV-"+uuid.uuid4().hex[:10]+".png")
        self.job(lambda:layer(self.s,self.core,self.ref,out,cancel=self.cancel.is_set),lambda path:self.status.setText(str(path)))

