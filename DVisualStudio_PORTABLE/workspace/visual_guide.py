# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional bilingual tutorial player; no new Qt/codec dependencies are required."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import threading
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from . import guide_assets as assets


def show(parent, surface, slot=None, locale="es"):
    existing = getattr(parent, "_visual_guide", None)
    if existing is not None and existing.isVisible():
        existing.raise_()
        return
    try:
        dialog = VisualGuide(parent, surface, slot, locale)
    except (OSError, ValueError, KeyError) as error:
        W.QMessageBox.warning(parent, "D’Visual Guide", str(error))
        return
    parent._visual_guide = dialog
    dialog.finished.connect(lambda _: setattr(parent, "_visual_guide", None))
    dialog.setAttribute(C.Qt.WA_DeleteOnClose)
    dialog.open()  # Asynchronous, window-modal: capture controls stay untouched.


class VisualGuide(W.QDialog):
    def __init__(self, parent, surface, slot, locale):
        super().__init__(parent)
        self.locale = locale if locale in ("es", "en") else "es"
        self.meta = assets.index()
        self.future = None
        self.cancel = threading.Event()
        self.progress_bytes = 0
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.setWindowTitle("D’Visual Guide")
        self.resize(770, 590)
        box = W.QVBoxLayout(self)
        self.top = W.QLabel(self.tr2("Aprende con demostraciones breves", "Learn with short demonstrations"))
        self.top.setStyleSheet("font-size: 19px; font-weight: bold")
        box.addWidget(self.top)
        controls = W.QHBoxLayout()
        box.addLayout(controls)
        self.selector = W.QComboBox()
        controls.addWidget(self.selector, 1)
        self.languages = W.QComboBox()
        self.languages.addItem("Español", "es")
        self.languages.addItem("English", "en")
        self.languages.setCurrentIndex(0 if self.locale == "es" else 1)
        controls.addWidget(self.languages)
        self.player = None
        self.video = None
        self.sound = None
        try:
            from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
            from PySide6.QtMultimediaWidgets import QVideoWidget
            self.player = QMediaPlayer(self)
            self.sound = QAudioOutput(self)
            self.video = QVideoWidget(self)
            self.video.setMinimumHeight(270)
            self.player.setAudioOutput(self.sound)
            self.player.setVideoOutput(self.video)
            self.player.errorOccurred.connect(self.playback_error)
            box.addWidget(self.video, 1)
        except (ImportError, OSError, RuntimeError):
            self.player = None
            self.video = None
        self.caption = W.QLabel()
        self.caption.setWordWrap(True)
        self.caption.setTextFormat(C.Qt.PlainText)
        box.addWidget(self.caption)
        self.note = W.QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(C.Qt.PlainText)
        box.addWidget(self.note)
        self.bar = W.QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
        box.addWidget(self.bar)
        buttons = W.QHBoxLayout()
        box.addLayout(buttons)
        self.play = W.QPushButton(self.tr2("Reproducir", "Play"))
        self.play.clicked.connect(self.play_clip)
        buttons.addWidget(self.play)
        self.pause = W.QPushButton(self.tr2("Pausar", "Pause"))
        self.pause.clicked.connect(lambda: self.player.pause() if self.player else None)
        self.pause.setVisible(self.player is not None)
        buttons.addWidget(self.pause)
        self.external = W.QPushButton(self.tr2("Abrir vídeo", "Open video"))
        self.external.clicked.connect(self.open_clip)
        buttons.addWidget(self.external)
        self.download = W.QPushButton(self.tr2("Descargar guía", "Download guide"))
        self.download.clicked.connect(self.start_download)
        buttons.addWidget(self.download)
        self.close_button = W.QPushButton(self.tr2("Cerrar", "Close"))
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.close_button)
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.poll)
        # Related clips first; the whole library remains accessible from either studio.
        self.clips = sorted(self.meta["clips"], key=lambda c:
                            0 if c["trigger"]["surface"] in (surface, "face_map_performance") else 1)
        self.populate(slot)
        self.selector.currentIndexChanged.connect(self.selection_changed)
        self.languages.currentIndexChanged.connect(self.change_language)
        self.update_status()

    def tr2(self, es, en):
        return en if self.locale == "en" else es

    def populate(self, slot=None, selected=None):
        self.selector.blockSignals(True)
        self.selector.clear()
        for clip in self.clips:
            self.selector.addItem(clip["title"][self.locale], clip["id"])
        chosen = next((i for i, c in enumerate(self.clips)
                       if c["id"] == selected or (slot and c["trigger"].get("slot_id") == slot)), 0)
        self.selector.setCurrentIndex(chosen)
        self.selector.blockSignals(False)
        self.selection_changed()

    def current(self):
        return self.clips[max(0, self.selector.currentIndex())]

    def selection_changed(self, *_):
        if self.player:
            self.player.stop()
            self.player.setSource(C.QUrl())
        self.caption.setText(self.current()["text"][self.locale])

    def change_language(self):
        selected = self.current()["id"]
        self.locale = self.languages.currentData()
        self.populate(selected=selected)
        for widget, es, en in ((self.top, "Aprende con demostraciones breves", "Learn with short demonstrations"),
                               (self.play, "Reproducir", "Play"), (self.pause, "Pausar", "Pause"),
                               (self.external, "Abrir vídeo", "Open video"),
                               (self.download, "Descargar guía", "Download guide"),
                               (self.close_button, "Cerrar", "Close")):
            widget.setText(self.tr2(es, en))
        self.update_status()

    def update_status(self):
        busy = self.future is not None
        ready = assets.installed(self.meta)
        self.play.setEnabled(ready and not busy)
        self.external.setEnabled(ready and not busy)
        self.pause.setEnabled(ready and not busy and self.player is not None)
        self.download.setEnabled(not busy)
        self.download.setVisible(not ready or busy)
        self.close_button.setText(self.tr2("Cancelar descarga", "Cancel download") if busy else self.tr2("Cerrar", "Close"))
        self.languages.setEnabled(not busy)
        self.note.setText(self.tr2(
            "La guía se descarga una sola vez y funciona sin conexión después.",
            "The guide downloads once and works offline afterwards.") if not ready
            else self.tr2("Selecciona una demostración y pulsa Reproducir.", "Select a demonstration and press Play."))
        if ready and not self.player:
            self.note.setText(self.tr2("Los vídeos se abren en el reproductor del sistema.",
                                      "Videos open in the system player."))

    def playable(self):
        try:
            return assets.clip_path(self.current(), self.locale, self.meta)
        except (OSError, ValueError):
            self.note.setText(self.tr2("El archivo está dañado. Descarga la guía de nuevo.",
                                      "The file is damaged. Download the guide again."))
            self.download.show()
            return None

    def play_clip(self):
        path = self.playable()
        if path is None:
            return
        if self.player:
            self.player.setSource(C.QUrl.fromLocalFile(str(path)))
            self.player.play()
        else:
            self.open_clip()

    def playback_error(self, *_):
        self.note.setText(self.tr2("El reproductor integrado no admite este vídeo. Usa Abrir vídeo.",
                                  "The integrated player cannot play this video. Use Open video."))

    def open_clip(self):
        path = self.playable()
        if path is not None and not G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(path))):
            self.note.setText(self.tr2("No se encontró un reproductor de vídeo del sistema.",
                                      "No system video player was found."))

    def start_download(self):
        if self.future is not None:
            return
        self.cancel.clear()
        self.progress_bytes = 0
        def progress(done, total):
            self.progress_bytes = done
        self.future = self.pool.submit(assets.install, self.meta, self.cancel, progress)
        self.bar.setValue(0)
        self.bar.show()
        self.update_status()
        self.timer.start(100)

    def poll(self):
        self.bar.setValue(int(self.progress_bytes * 100 / self.meta["size"]))
        if not self.future or not self.future.done():
            return
        f, self.future = self.future, None
        self.timer.stop()
        self.bar.hide()
        self.update_status()
        try:
            f.result()
        except InterruptedError:
            self.note.setText(self.tr2("Descarga cancelada.", "Download canceled."))
        except Exception as error:
            self.note.setText(self.tr2("No se pudo descargar la guía: ", "Couldn't download the guide: ") + str(error)[:200])
            self.download.show()
        else:
            self.note.setText(self.tr2("Guía lista. Pulsa Reproducir.", "Guide ready. Press Play."))

    def reject(self):
        if self.future is not None:
            self.cancel.set()
            self.note.setText(self.tr2("Cancelando descarga…", "Canceling download…"))
            return
        if self.player:
            self.player.stop()
        self.pool.shutdown(wait=False)
        super().reject()

    def closeEvent(self, event):
        if self.future is not None:
            self.cancel.set()
            self.note.setText(self.tr2("Cancelando descarga…", "Canceling download…"))
            event.ignore()
        else:
            if self.player:
                self.player.stop()
            self.pool.shutdown(wait=False)
            super().closeEvent(event)
