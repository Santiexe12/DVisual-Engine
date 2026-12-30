# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt desktop controller. A single worker owns the camera and all detectors."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading, time
import numpy as np
from PySide6 import QtWidgets as W, QtCore as C, QtGui as G
from . import models, formats
from ..animation.data import load_npz, canonical
from ..reconstruction.skeleton import PARENTS, INDEX


class Viewer(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 245)
        self.frame = self.pose = self.live_points = None
        self.angle = 0.14
        self.setCursor(C.Qt.SizeHorCursor)
        self.start = None

    def mousePressEvent(self, e):
        self.start = e.position().x()

    def mouseMoveEvent(self, e):
        if self.start is not None:
            self.angle += (e.position().x() - self.start) * 0.013
            self.start = e.position().x()
            self.update()

    def mouseReleaseEvent(self, e):
        self.start = None

    def paintEvent(self, e):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), G.QColor("#0b121b"))
        if self.frame is not None:
            # Show the live 3D estimates beside the tracked camera frame.
            points = self.live_points
            has_pose = (
                points is not None and np.isfinite(points[[11, 12, 23, 24]]).all()
            )
            area = int(w * 0.59) if has_pose else w
            q = self.frame.scaled(
                area, h, C.Qt.KeepAspectRatio, C.Qt.SmoothTransformation
            )
            p.drawImage((area - q.width()) // 2, (h - q.height()) // 2, q)
            if has_pose:
                from .capture import LINKS, FINGERS

                scale = min((w - area) * 0.50, h * 0.44)
                px = points[:, 0] * np.cos(self.angle) + points[:, 2] * np.sin(
                    self.angle
                )
                coords = np.column_stack(
                    ((w + area) * 0.5 + px * scale, h * 0.48 - points[:, 1] * scale)
                )
                for offset, edges in ((0, LINKS), (33, FINGERS), (54, FINGERS)):
                    for i, j in edges:
                        a, b = coords[i + offset], coords[j + offset]
                        if not np.isfinite([a, b]).all():
                            continue
                        color = (
                            "#64dfcf"
                            if (offset == 33 or (not offset and j % 2))
                            else "#91afff"
                        )
                        p.setPen(
                            G.QPen(
                                G.QColor(color),
                                2 if offset else 5,
                                C.Qt.SolidLine,
                                C.Qt.RoundCap,
                            )
                        )
                        p.drawLine(C.QPointF(*a), C.QPointF(*b))
                if np.isfinite(coords[0]).all():
                    p.setPen(G.QPen(G.QColor("#b3ccff"), 2))
                    p.drawEllipse(C.QPointF(*coords[0]), 0.08 * scale, 0.105 * scale)
            p.end()
            return
        p.setPen(G.QColor("#192837"))
        for x in range(-10, 11):
            p.drawLine(w // 2 + x * 40, int(h * 0.7), w // 2 + x * 125, h)
        for f in (0.7, 0.73, 0.77, 0.82, 0.89, 0.98):
            p.drawLine(0, int(h * f), w, int(h * f))
        if self.pose is not None:
            a = self.pose - self.pose[0]
            x = a[:, 0] * np.cos(self.angle) + a[:, 2] * np.sin(self.angle)
            scale = min(w * 0.51, h * 0.46)
            pts = [
                C.QPointF(w * 0.5 + xx * scale, h * 0.48 - yy * scale)
                for xx, yy in zip(x, a[:, 1])
            ]
            for i, parent in enumerate(PARENTS):
                if parent < 0:
                    continue
                color = G.QColor("#64dfcf" if "left" in formats.NAMES[i] else "#91afff")
                r = 2 if np.linalg.norm(a[i] - a[parent]) < 0.105 else 6
                p.setPen(G.QPen(color, r, C.Qt.SolidLine, C.Qt.RoundCap))
                p.drawLine(pts[parent], pts[i])
                p.setPen(C.Qt.NoPen)
                p.setBrush(G.QColor("#dcf3ff"))
                p.drawEllipse(pts[i], r * 0.65, r * 0.65)
            p.setPen(G.QPen(G.QColor("#b3ccff"), 3))
            p.setBrush(G.QColor("#182b40"))
            p.drawEllipse(
                pts[INDEX["head"]] - C.QPointF(0, 0.05 * scale),
                0.078 * scale,
                0.106 * scale,
            )
        p.end()


class Quick(W.QMainWindow):
    def __init__(self, advanced, finish):
        super().__init__()
        self.advanced = advanced
        self.finish = finish
        self.setWindowTitle("D’Visual Engine  /  Motion")
        self.resize(1020, 670)
        self.setMinimumSize(760, 555)
        self.setStyleSheet("""
        QMainWindow,QWidget{background:#101923;color:#edf3ff;font:14px 'Segoe UI',sans-serif}
        QPushButton,QComboBox,QSpinBox{background:#202f42;border:1px solid #30445b;border-radius:7px;padding:9px 12px}
        QPushButton:hover{background:#304661}
        QPushButton:disabled,QComboBox:disabled{color:#75859c;background:#17212e}
        QPushButton#start{background:#53d7bd;color:#071f20;font-weight:bold;border:0;padding:13px}
        QPushButton#start:disabled{background:#385e5c;color:#a3b8bb}
        QLabel#title{font-size:23px;font-weight:700}
        QLabel#info{color:#a6b8cd;font-size:13px}
        QLabel#status{color:#78dfcd}
        QLabel#section{color:#afc0dc;font-weight:bold;font-size:13px}
        QSlider::groove:horizontal{background:#314259;height:5px;border-radius:2px}
        QSlider::handle:horizontal{background:#62dcc7;width:13px;margin:-4px 0;border-radius:6px}
        """)
        self.pool = ThreadPoolExecutor(1)
        self.future = None
        self.cancel = threading.Event()
        self.pending = None
        self.msg = None
        self.closing = False
        self.target = None
        self.take = None
        self.playing = False
        self.live = False
        self.shown = False
        self.unsaved = False
        widget = W.QWidget()
        self.setCentralWidget(widget)
        shell = W.QVBoxLayout(widget)
        shell.setContentsMargins(22, 18, 22, 18)
        shell.setSpacing(14)

        def row(box):
            r = W.QHBoxLayout()
            box.addLayout(r)
            return r

        def label(box, s, style="info"):
            item = W.QLabel(s)
            item.setObjectName(style)
            item.setWordWrap(True)
            box.addWidget(item)
            return item

        def button(box, s, fn):
            b = W.QPushButton(s)
            b.clicked.connect(lambda: fn())
            box.addWidget(b)
            return b

        top = row(shell)
        label(top, "Captura de movimiento", "title")
        top.addStretch()
        from workspace.face_map import launch

        self.face_map = button(top, "Face Map", launch)
        self.more = button(top, "Modo avanzado", self.open_advanced)
        main = row(shell)
        main.setSpacing(22)
        left = W.QVBoxLayout()
        main.addLayout(left, 1)
        self.viewer = Viewer()
        left.addWidget(self.viewer, 1)
        controls = row(left)
        self.play = button(controls, "Reproducir", self.toggle)
        self.slider = W.QSlider(C.Qt.Horizontal)
        controls.addWidget(self.slider, 1)
        self.slider.sliderPressed.connect(self.pause)
        self.slider.valueChanged.connect(self.draw)
        self.clock = label(controls, "0:00")
        self.clock.setMinimumWidth(56)
        self.hint = label(left, "Vista de ejemplo · Arrastra para girar el esqueleto.")
        panel = W.QWidget()
        panel.setFixedWidth(257)
        main.addWidget(panel)
        right = W.QVBoxLayout(panel)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)
        cam = row(right)
        label(cam, "Cámara", "section")
        cam.addStretch()
        self.cam = W.QSpinBox()
        self.cam.setToolTip(
            "0 es la cámara predeterminada. Prueba 1 si usas otra cámara."
        )
        self.cam.setRange(0, 32)
        cam.addWidget(self.cam)
        self.record = button(right, "Grabar con cámara", self.camera)
        self.record.setObjectName("start")
        self.video = button(right, "Importar vídeo", self.video_file)
        self.demo = button(right, "Probar ejemplo", self.example)
        right.addSpacing(6)
        label(right, "Personaje opcional", "section")
        self.avatar = button(right, "Cargar personaje", self.select)
        self.name = label(right, "Esqueleto de D’Visual")
        self.reset = button(right, "Quitar personaje", self.clear_target)
        self.reset.hide()
        right.addStretch()
        label(right, "Guardar al terminar", "section")
        self.fmt = W.QComboBox()
        right.addWidget(self.fmt)
        self.fmt.currentTextChanged.connect(self.format_changed)
        self.desc = label(right, "")
        self.save = button(right, "Exportar toma", self.save_again)
        self.folder = button(right, "Abrir carpeta de tomas", self.open_folder)
        self.status = label(shell, "", "status")
        self.status.setTextInteractionFlags(C.Qt.TextSelectableByMouse)
        self.status.setMinimumHeight(36)
        self.status.setTextFormat(C.Qt.PlainText)
        self.name.setTextFormat(C.Qt.PlainText)
        self.settings = C.QSettings("DVisual", "MotionQuick")
        self.cam.setValue(int(self.settings.value("camera", 0)))
        self.cam.valueChanged.connect(
            lambda value: self.settings.setValue("camera", value)
        )
        self.set_target(None, 0)
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(33)
        self.example_path = (
            Path(__file__).resolve().parents[4] / "workspace/pulso/Ejemplos/Pulso.npz"
        )
        if self.example_path.exists():
            try:
                self.viewer.pose = canonical(load_npz(self.example_path))[
                    "positions_m"
                ][0]
            except Exception:
                pass
        self.status.setText(
            "Elige una cámara o un vídeo. La primera captura puede requerir internet."
        )
        last = self.settings.value("avatar", "")
        if last:
            previous = Path(last)
            if not str(last).startswith(("//", chr(92) * 2)) and previous.is_file():
                self.begin(
                    lambda: formats.inspect(previous),
                    lambda n: self.set_target(previous, n),
                    "Abriendo personaje…",
                )

        self.refresh()

    def format_changed(self, s):
        self.desc.setText(
            "Solo esqueleto y movimiento."
            if s == "BVH" or (s == "FBX" and not self.target)
            else "Personaje con animación corporal."
            if s == "FBX"
            else "Incluye expresiones si hay formas faciales compatibles."
            if self.target
            else "Maniquí animado de D’Visual."
        )

    def set_target(self, path, count):
        self.target = path
        if path:
            self.settings.setValue("avatar", str(path or ""))
        self.name.setText(
            f"{path.name[:25]} · {count} huesos" if path else "Esqueleto de D’Visual"
        )
        self.reset.setVisible(bool(path))
        self.fmt.clear()
        self.fmt.addItems(
            (["FBX"] if path.suffix.lower() == ".fbx" else ["GLB", "glTF"])
            if path
            else ["GLB", "FBX", "glTF", "BVH"]
        )
        self.status.setText(
            "Pulsa Exportar toma para aplicar el cambio."
            if self.take is not None
            else "Listo para grabar."
        )

    def clear_target(self):
        self.settings.remove("avatar")
        self.set_target(None, 0)

    def select(self):
        p = W.QFileDialog.getOpenFileName(
            self, "Personaje con esqueleto", "", "Personajes (*.glb *.gltf *.vrm *.fbx)"
        )[0]
        if p:
            self.begin(
                lambda: formats.inspect(Path(p)),
                lambda n: self.set_target(Path(p), n),
                "Leyendo personaje…",
            )

    def refresh(self):
        busy = self.future is not None
        for w in (
            self.cam,
            self.more,
            self.face_map,
            self.avatar,
            self.reset,
            self.fmt,
            self.demo,
            self.video,
        ):
            w.setEnabled(not busy)
        for w in (self.play, self.save, self.slider):
            w.setEnabled(not busy and self.take is not None)
        self.record.setEnabled(not busy or self.capturing)
        self.record.setText(
            ("Detener y guardar" if self.live and self.shown else "Cancelar")
            if busy and self.capturing
            else "Grabar con cámara"
        )

    capturing = False

    def open_folder(self):
        try:
            if not G.QDesktopServices.openUrl(
                C.QUrl.fromLocalFile(str(models.outputs()))
            ):
                self.status.setText(str(models.outputs()))
        except Exception as e:
            self.status.setText(str(e))

    def open_advanced(self):
        if self.future:
            return
        self.pause()
        self.hide()
        try:
            self.advanced()
        except Exception as e:
            self.show()
            self.status.setText(str(e))

    def begin(self, fn, done, msg, capturing=False):
        if self.future:
            return
        self.pause()
        self.status.setText(msg)
        self.cancel.clear()
        self.capturing = capturing
        self.shown = False
        self.pending = None
        self.msg = None
        self.done = done
        self.future = self.pool.submit(fn)
        self.refresh()

    def camera(self):
        if self.future:
            self.cancel.set()
            self.record.setEnabled(False)
            self.status.setText("Finalizando…")
            return
        self.start(self.cam.value())

    def video_file(self):
        path = W.QFileDialog.getOpenFileName(
            self, "Vídeo local", "", "Vídeos (*.mp4 *.avi *.mov *.mkv *.webm *.m4v)"
        )[0]
        if path:
            self.start(path)

    def replace_ok(self):
        return (
            not self.unsaved
            or W.QMessageBox.question(
                self, "Motion", "Hay una toma sin exportar. ¿Descartarla?"
            )
            == W.QMessageBox.Yes
        )

    def start(self, source):
        if self.future or not self.replace_ok():
            return
        needed = models.missing(models.ALL)
        if (
            needed
            and W.QMessageBox.question(self, "Google MediaPipe", models.QUESTION)
            != W.QMessageBox.Yes
        ):
            return
        self.live = isinstance(source, int)
        self.hint.setText(
            "Una persona · Mantén el cuerpo y las manos dentro del encuadre. Máximo 5 min."
        )

        def capture():
            from .capture import track

            return track(
                source,
                bool(needed),
                self.cancel,
                lambda s: setattr(self, "msg", s),
                self.preview,
            )

        self.begin(capture, self.captured, "Preparando detectores…", True)

    def preview(self, rgb, t, body, face, hands, points):
        self.pending = (rgb, t, body, face, hands, points)

    def captured(self, data):
        if data is None:
            self.status.setText("Captura cancelada.")
            return
        self.loaded(data)
        self.unsaved = True
        self.save_again()

    def example(self):
        if self.replace_ok():
            self.begin(
                lambda: canonical(load_npz(self.example_path)),
                self.loaded,
                "Cargando ejemplo…",
            )

    def loaded(self, data):
        self.take = data
        self.unsaved = False
        self.slider.setRange(0, len(data["times_s"]) - 1)
        self.slider.setValue(0)
        self.draw()
        self.hint.setText(
            "Vista del esqueleto · Arrastra para girar. El personaje se aplica al exportar."
        )
        self.status.setText("Toma lista para exportar.")
        self.toggle()

    def save_again(self):
        if self.take is None:
            return
        fmt = self.fmt.currentText()
        target = self.target
        data = self.take

        def done(out):
            self.unsaved = False
            self.status.setText("Guardado en " + str(out))
            if not self.playing and not self.closing:
                self.toggle()

        self.begin(
            lambda: formats.export(data, fmt, target), done, "Guardando " + fmt + "…"
        )

    def pause(self):
        self.playing = False
        self.play.setText("Reproducir")

    def toggle(self):
        if self.playing:
            self.pause()
            return
        if self.take is None:
            return
        self.playing = True
        self.play.setText("Pausa")
        self.epoch = time.monotonic() - self.take["times_s"][self.slider.value()]

    def draw(self, *args):
        if self.take is None:
            return
        i = self.slider.value()
        self.viewer.pose = self.take["positions_m"][i]
        self.viewer.update()
        self.clock.setText("%.1f s" % self.take["times_s"][i])

    def poll(self):
        if self.future:
            msg, self.msg = self.msg, None
            if msg:
                self.status.setText(msg)
            frame, self.pending = self.pending, None
            if frame is not None:
                rgb, t, body, face, hands, self.viewer.live_points = frame
                self.viewer.frame = G.QImage(
                    rgb.data,
                    rgb.shape[1],
                    rgb.shape[0],
                    rgb.strides[0],
                    G.QImage.Format_RGB888,
                ).copy()
                self.viewer.update()
                self.clock.setText("%.1f s" % t)
                self.status.setText(
                    ("Grabando" if self.live else "Procesando vídeo")
                    + ("  ·  Cuerpo" if body else "")
                    + ("  ·  Rostro" if face else "")
                    + f"  ·  Manos {hands}"
                )
                if not self.shown and not self.cancel.is_set():
                    self.shown = True
                    self.refresh()
            if self.future.done():
                job, self.future = self.future, None
                self.viewer.frame = self.viewer.live_points = None
                self.viewer.update()
                self.capturing = False
                try:
                    self.done(job.result())
                except InterruptedError:
                    self.status.setText("Cancelado.")
                except Exception as e:
                    self.status.setText("No se completó la operación. " + str(e)[:260])
                self.refresh()
                if self.closing and not self.future:
                    self.close()
        elif self.playing and self.take is not None:
            times = self.take["times_s"]
            t = (time.monotonic() - self.epoch) % times[-1]
            self.slider.setValue(int(np.searchsorted(times, t, side="right") - 1))

    def closeEvent(self, e):
        if self.future:
            self.closing = True
            self.cancel.set()
            self.status.setText("Cerrando la captura…")
            e.ignore()
            return
        if not self.replace_ok():
            self.closing = False
            e.ignore()
            return
        self.timer.stop()
        self.pool.shutdown(wait=False)
        e.accept()
        self.finish()
