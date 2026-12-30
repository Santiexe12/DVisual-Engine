# SPDX-License-Identifier: GPL-3.0-or-later
"""Compact contextual MP4 player. GUI widgets stay on the UI thread."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import threading
import time

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from . import guide_assets as assets
from .guide_player import Audio, decode, WIDTH, HEIGHT, FPS


class Canvas(W.QWidget):
    """Always contain a 16:9 video; never stretch or overlay capture widgets."""
    def __init__(self):
        super().__init__()
        self.image = G.QImage()
        self.message = ""
        self.setMinimumHeight(126)
        self.setMaximumHeight(166)
        self.setSizePolicy(W.QSizePolicy.Preferred, W.QSizePolicy.Fixed)

    def sizeHint(self):
        return C.QSize(288, 162)

    def display(self, data):
        self.image = G.QImage(data, WIDTH, HEIGHT, WIDTH * 3, G.QImage.Format_RGB888).copy()
        self.update()

    def clear(self, message=""):
        self.image = G.QImage()
        self.message = message
        self.update()

    def paintEvent(self, event):
        painter = G.QPainter(self)
        painter.fillRect(self.rect(), G.QColor("#f4f6f8"))
        if not self.image.isNull():
            s = min(self.width() / WIDTH, self.height() / HEIGHT)
            w, h = WIDTH * s, HEIGHT * s
            rect = C.QRectF((self.width()-w)/2, (self.height()-h)/2, w, h)
            painter.setRenderHint(G.QPainter.SmoothPixmapTransform)
            painter.drawImage(rect, self.image)
        else:
            painter.setPen(G.QColor("#40566a"))
            painter.drawText(self.rect().adjusted(12, 8, -12, -8),
                             int(getattr(C.Qt.AlignCenter, "value", C.Qt.AlignCenter)) |
                             int(getattr(C.Qt.TextWordWrap, "value", C.Qt.TextWordWrap)), self.message)
        painter.end()


class MediaDamaged(ValueError):
    pass


class GuidePanel(W.QWidget):
    """Autofollow current instruction in Beginner mode; replay only by request.

    context() -> (clip id, recording, allow_download, suspend_heavy_work).
    All capture states are read-only. Decode/download use a dedicated worker.
    """
    def __init__(self, context, surface, locale="es", beginner=True, parent=None):
        super().__init__(parent)
        self.context = context
        self.locale = locale if locale in ("es", "en") else "es"
        self.surface = surface
        self.dead = False
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="DVisualGuide")
        self.audio = Audio()
        self.meta = None
        self.clips = {}
        self.ready = False
        self.failed = False
        self.download_bytes = 0
        self.future = None
        self.work = None
        self.cancel = threading.Event()
        self.current_id = None
        self.decoded = None
        self.position = 0.
        self.epoch = None
        self.frame_index = -1
        self.seen = set()
        self.request_play = False
        self.next_context = 0.
        self.candidate = None
        self.candidate_since = 0.
        self.recording = False
        self.can_download = True
        self.suspended = False
        self.restore_play = False
        self.setMinimumWidth(218)
        self.setMaximumWidth(345)
        self.setObjectName("DVisualGuidePanel")
        box = W.QVBoxLayout(self)
        box.setContentsMargins(3, 4, 3, 4)
        box.setSpacing(4)
        header = W.QHBoxLayout()
        box.addLayout(header)
        title = W.QLabel("D’Visual Guide")
        title.setStyleSheet("font-weight:600")
        header.addWidget(title, 1)
        self.follow = W.QCheckBox(self.tr("Auto", "Auto"))
        self.follow.setChecked(True)
        self.follow.setToolTip(self.tr("Seguir el paso actual", "Follow the current step"))
        header.addWidget(self.follow)
        self.collapse = W.QPushButton("−")
        self.collapse.setFixedWidth(30)
        self.collapse.setToolTip(self.tr("Ocultar guía", "Hide guide"))
        self.collapse.clicked.connect(self.hide)
        header.addWidget(self.collapse)
        self.selector = W.QComboBox()
        self.selector.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
        box.addWidget(self.selector)
        self.canvas = Canvas()
        box.addWidget(self.canvas)
        self.caption = W.QLabel()
        self.caption.setTextFormat(C.Qt.PlainText)
        self.caption.setWordWrap(True)
        self.caption.setMaximumHeight(68)
        self.caption.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.caption.setStyleSheet("font-size:12px")
        box.addWidget(self.caption)
        self.note = W.QLabel()
        self.note.setTextFormat(C.Qt.PlainText)
        self.note.setWordWrap(True)
        self.note.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.note.setStyleSheet("font-size:11px")
        self.note.hide()
        box.addWidget(self.note)
        self.progress = W.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setValue(0)
        box.addWidget(self.progress)
        buttons = W.QHBoxLayout()
        box.addLayout(buttons)
        self.play = W.QPushButton(self.tr("Ver", "Play"))
        self.play.clicked.connect(self.toggle_play)
        buttons.addWidget(self.play, 1)
        self.sound = W.QCheckBox(self.tr("Voz", "Voice"))
        self.sound.setChecked(True)
        self.sound.toggled.connect(self.change_sound)
        buttons.addWidget(self.sound)
        box.addStretch(1)
        self.selector.activated.connect(self.choose)
        self.follow.toggled.connect(self.change_follow)
        try:
            self.meta = assets.index()
            self.clips = {c["id"]: c for c in self.meta["clips"]}
            related = {"face_map", "face_map_performance"} if surface == "face_map" else {"quick_motion", "face_map_performance"}
            for clip in sorted(self.meta["clips"], key=lambda c: c["trigger"]["surface"] not in related):
                self.selector.addItem(clip["title"][self.locale], clip["id"])
            self.ready = assets.installed(self.meta)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.failed = True
            self.message(self.tr("Guía no disponible: ", "Guide unavailable: ") + str(error)[:140])
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(50)
        self.setVisible(beginner)
        self.update_controls()

    def tr(self, es, en):
        return en if self.locale == "en" else es

    def message(self, text=""):
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def professional(self, enabled):
        if enabled:
            self.hide()
        else:
            self.show()

    def toggle_visible(self):
        self.setVisible(self.isHidden())

    def hideEvent(self, event):
        self.pause()
        self.request_play = False
        if self.future is not None:
            self.cancel.set()
        super().hideEvent(event)

    def showEvent(self, event):
        self.next_context = 0.
        super().showEvent(event)

    def shutdown(self):
        if self.dead:
            return
        self.dead = True
        self.timer.stop()
        self.cancel.set()
        self.audio.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.decoded = None

    def update_controls(self):
        if not self.meta:
            self.play.setEnabled(False)
            self.selector.setEnabled(False)
            return
        downloading = self.work == "download"
        if downloading:
            self.play.setText(self.tr("Preparando…", "Preparing…"))
        elif not self.ready:
            self.play.setText(self.tr("Reintentar", "Retry") if self.failed else self.tr("Descargar", "Download"))
        elif self.epoch is not None:
            self.play.setText(self.tr("Pausa", "Pause"))
        elif self.decoded and self.position >= self.decoded.duration:
            self.play.setText(self.tr("Repetir", "Replay"))
        else:
            self.play.setText(self.tr("Ver", "Play"))
        self.play.setEnabled(not downloading and not self.suspended)
        self.sound.setEnabled(not self.recording)
        self.sound.setToolTip(self.tr("Voz en pausa durante la grabación", "Voice muted while recording") if self.recording else "")

    def change_follow(self, enabled):
        if enabled:
            self.candidate = None
            self.next_context = 0.
        # Manual selection does not disturb the actual capture target.

    def choose(self, _):
        self.follow.setChecked(False)
        self.select_clip(self.selector.currentData(), play=True)

    def select_clip(self, cue, play=False):
        if cue not in self.clips:
            return
        if cue == self.current_id:
            if play:
                self.request_play = True
                if self.decoded and not self.suspended:
                    self.start_play()
            return
        self.pause()
        if self.work and self.work != "download":
            self.cancel.set()
        self.current_id = cue
        if self.ready:
            self.failed = False
        self.decoded = None
        self.position = 0.
        self.frame_index = -1
        self.progress.setValue(0)
        self.request_play = play
        self.restore_play = False
        self.selector.blockSignals(True)
        self.selector.setCurrentIndex(self.selector.findData(cue))
        self.selector.blockSignals(False)
        text = self.clips[cue]["text"][self.locale]
        self.caption.setText(text)
        self.caption.setToolTip(text)
        self.canvas.clear(self.tr("Preparando demostración", "Preparing demonstration"))
        if not self.failed:
            self.message()
        self.update_controls()

    def fetch(self):
        if self.future is not None or not self.meta or not self.can_download:
            return
        self.failed = False
        self.cancel = threading.Event()
        self.download_bytes = 0
        self.work = "download"
        meta = self.meta
        def progress(done, total):
            self.download_bytes = done
        self.future = self.pool.submit(assets.install, meta, self.cancel, progress)
        self.message(self.tr("Preparando la guía · descarga única", "Preparing guide · one-time download"))
        self.progress.setValue(0)
        self.update_controls()

    def prepare(self):
        if not self.current_id or self.future is not None or not self.ready or self.suspended:
            return
        self.cancel = threading.Event()
        cue = self.current_id
        clip, lang, meta, cancel = self.clips[cue], self.locale, self.meta, self.cancel
        self.work = ("decode", cue)
        def load():
            try:
                path = assets.clip_path(clip, lang, meta)
            except (OSError, ValueError) as error:
                raise MediaDamaged(str(error)) from error
            return decode(path, cancel)
        self.future = self.pool.submit(load)

    def accept_work(self):
        if self.future is None or not self.future.done():
            return
        future, work = self.future, self.work
        self.future = self.work = None
        try:
            result = future.result()
        except InterruptedError:
            self.update_controls()
            return
        except Exception as error:
            if self.cancel.is_set():
                self.update_controls()
                return
            if work == "download":
                # Another studio may have finished while the cache lock was held.
                self.ready = assets.installed(self.meta)
                if self.ready:
                    self.failed = False
                    self.message()
                else:
                    self.failed = True
                    self.message(self.tr("No se pudo descargar. Pulsa Reintentar.", "Download failed. Press Retry."))
                    self.note.setToolTip(str(error)[:220])
            elif work[1] == self.current_id:
                if isinstance(error, MediaDamaged):
                    self.ready = False
                    self.failed = True
                    self.message(self.tr("Guía dañada. Pulsa Reintentar para repararla.", "Guide damaged. Press Retry to repair."))
                    self.update_controls()
                    return
                self.failed = True
                self.message(self.tr("No se pudo preparar el MP4. Pulsa Ver para reintentar.",
                                     "Could not prepare MP4. Press Play to retry."))
                self.note.setToolTip(str(error)[:220])
            self.update_controls()
            return
        self.failed = False
        self.message()
        if work == "download":
            self.ready = True
        elif work[1] == self.current_id:
            self.decoded = result
            self.position = 0.
            self.draw_frame(0)
            if self.isVisible() and not self.suspended and (self.request_play or self.follow.isChecked() and self.current_id not in self.seen):
                self.start_play()
        self.update_controls()

    def draw_frame(self, index):
        if self.decoded is None:
            return
        index = min(max(0, index), self.decoded.count-1)
        if index != self.frame_index:
            self.canvas.display(self.decoded.frame(index))
            self.frame_index = index

    def start_play(self):
        if self.decoded is None or self.suspended or not self.isVisible():
            return
        self.request_play = False
        if self.position >= self.decoded.duration:
            self.position = 0.
            self.progress.setValue(0)
        self.epoch = time.monotonic() - self.position
        self.seen.add(self.current_id)
        if self.sound.isChecked() and not self.recording:
            self.audio.play(self.decoded, self.position)
        self.update_controls()

    def pause(self):
        if self.epoch is not None:
            self.position = max(0., time.monotonic() - self.epoch)
            self.epoch = None
        self.audio.stop()
        if hasattr(self, "play"):
            self.update_controls()

    def toggle_play(self):
        if not self.ready:
            self.fetch()
        elif self.epoch is not None:
            self.pause()
        elif self.decoded:
            self.start_play()
        else:
            self.failed = False
            self.request_play = True
            self.prepare()

    def change_sound(self, enabled):
        self.audio.stop()
        if enabled and self.epoch is not None and not self.recording and self.decoded:
            self.audio.play(self.decoded, max(0., time.monotonic() - self.epoch))

    def read_context(self, now):
        try:
            cue, recording, can_download, suspended = self.context()
        except (AttributeError, KeyError, IndexError, RuntimeError):
            return  # host may still be constructing or closing
        self.can_download = bool(can_download)
        if recording and not self.recording:
            self.audio.stop()
        self.recording = bool(recording)
        if suspended and not self.suspended:
            self.restore_play = self.epoch is not None
            self.pause()
            if self.work and self.work != "download":
                self.cancel.set()
        self.suspended = bool(suspended)
        if not self.can_download and self.work == "download":
            self.cancel.set()
        if self.follow.isChecked() and cue in self.clips:
            if cue != self.candidate:
                self.candidate, self.candidate_since = cue, now
            # Debounce transient camera/paint signals so demonstrations do not flicker.
            delay = 1.15 if cue.startswith("setup.") or cue == "paint.recover" else .45
            if self.current_id is None or now - self.candidate_since >= delay:
                self.select_clip(cue)
        if self.restore_play and not self.suspended and self.decoded:
            self.restore_play = False
            self.start_play()
        self.update_controls()

    def tick(self):
        if self.dead or not self.meta:
            return
        self.accept_work()
        if not self.isVisible():
            return
        now = time.monotonic()
        if now >= self.next_context:
            self.next_context = now + .25
            self.read_context(now)
        if not self.ready:
            if self.work == "download":
                self.progress.setValue(int(self.download_bytes * 100 / self.meta["size"]))
            elif not self.failed and self.can_download:
                self.fetch()
            return
        if self.current_id is None:
            return
        if not self.decoded and not self.failed and not self.suspended:
            self.prepare()
        if self.epoch is not None and self.decoded:
            self.position = now - self.epoch
            self.draw_frame(int(self.position * FPS))
            self.progress.setValue(min(100, int(self.position * 100 / self.decoded.duration)))
            if self.position >= self.decoded.duration:
                self.pause()
                self.position = self.decoded.duration
                self.update_controls()
        if self.audio.error:
            self.message(self.tr("Audio no disponible; la demostración sigue visible.",
                                 "Audio unavailable; video continues."))
            self.note.setToolTip(self.audio.error)
            self.audio.error = None
