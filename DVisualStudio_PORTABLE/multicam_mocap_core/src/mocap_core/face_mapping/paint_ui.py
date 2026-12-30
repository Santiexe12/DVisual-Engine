# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared Face Map painting controls for Motion and Character."""
from dataclasses import dataclass
import numpy as np
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from dvisual_i18n import language
from . import paint
from .surface import Surface
from .gestures import REGIONS, mirror
from .labels import label


def tr(es, en):
    return en if language() == "en" else es


MESSAGES = {
    "drawing": ("Pintando… Retira el dedo para terminar.", "Painting… Move your finger away to finish."),
    "lost": ("En pausa. Vuelve a mostrar un solo rostro.", "Paused. Show one face to resume."),
    "align": ("En pausa. Gira un poco hacia la referencia.", "Paused. Turn back toward the reference."),
    "gap": ("Movimiento brusco. Continúa con otro trazo.", "Sudden movement. Continue with another stroke."),
    "blocked": ("Muestra un solo índice para pintar.", "Show one index finger to paint."),
    "edge": ("Llegaste al borde de la foto. Se conservó la parte visible.", "Photo edge reached. The visible part was kept."),
    "full": ("Límite de trazos. Borra una zona o deshaz el último trazo.", "Stroke limit. Clear a region or undo the last stroke."),
    "saved": ("Trazo añadido. Puedes seguir pintando.", "Stroke added. Keep painting."),
    "adjusted": ("Puntos ajustados. Deshacer revierte el ajuste.", "Points adjusted. Undo restores their positions."),
    "limit": ("Haz clic en la foto donde termina tu frente.", "Click the top of your forehead in the photo."),
    "anchors": ("Faltan referencias para seguir la cara. Pinta en la foto o edita los puntos.",
                "More landmarks are needed to track the face. Paint on the photo or edit points."),
}


@dataclass
class Layer:
    points: dict
    active: object
    guides: list
    paths: list
    proposal: dict
    cursor: object = None


def overlay(painter, at, scale, layer):
    painter.save()
    for region, hull, radius in layer.guides:
        color = G.QColor(paint.COLORS[region])
        active = region == layer.active
        color.setAlpha(58 if active else (16 if layer.active else 38))
        painter.setPen(G.QPen(color, max(2, scale*radius*1.3), C.Qt.SolidLine, C.Qt.RoundCap, C.Qt.RoundJoin))
        painter.setBrush(color)
        shape = G.QPolygonF([at(v) for v in hull])
        painter.drawPolygon(shape)
        if len(hull) == 1:
            painter.drawPoint(at(hull[0]))
        if active:
            painter.setBrush(C.Qt.NoBrush)
            painter.setPen(G.QPen(G.QColor(paint.COLORS[region]), 1.5, C.Qt.DashLine))
            painter.drawPolygon(shape)
    for region, xy, radius, provisional in layer.paths:
        color = G.QColor(paint.COLORS[region])
        color.setAlpha(111 if provisional else 196)
        painter.setPen(G.QPen(color, max(2, scale*radius*2), C.Qt.SolidLine, C.Qt.RoundCap, C.Qt.RoundJoin))
        path = G.QPolygonF([at(v) for v in xy])
        if len(path) == 1:
            painter.drawPoint(path[0])
        else:
            painter.drawPolyline(path)
        if provisional:
            painter.setPen(G.QPen(G.QColor("#ffe6ac"), 1.6, C.Qt.DashLine))
            painter.drawPolyline(path)
    for pt in layer.proposal.values():
        painter.setPen(G.QPen(G.QColor("#13212b"), 1.5))
        painter.setBrush(G.QColor("#ffffff"))
        painter.drawEllipse(at(pt), 4.5, 4.5)
    if layer.cursor:
        point, radius = layer.cursor
        painter.setBrush(C.Qt.NoBrush)
        for color, width in (("#111a29", 3.5), ("#ffffff", 1.6)):
            painter.setPen(G.QPen(G.QColor(color), width))
            painter.drawEllipse(at(point), radius*scale, radius*scale)
    painter.restore()


def guides(points, cap):
    import cv2
    result = []
    for key in paint.COLORS:
        for xy, radius in paint.centers(points, key, cap):
            hull = cv2.convexHull(xy.astype(np.float32)).reshape(-1, 2)
            result.append((key, hull, radius))
    return result


def portions(xy, visible, pending):
    """Never connect two visible pieces across a hidden section."""
    cuts = np.flatnonzero((visible[1:] != visible[:-1]) | (pending[1:] != pending[:-1])) + 1
    start = 0
    for end in [*cuts, len(xy)]:
        if visible[start]:
            yield xy[start-int(start > 0 and visible[start-1]):end], pending[start]
        start = end


class PaintPanel:
    def build_paint(self, layout):
        self.brush = paint.Brush()
        self.active_region = self.paint_state = self.surface = None
        self.dragging = False
        self.mode = W.QComboBox()
        self.mode.addItems([tr("Automático","Automatic"), tr("Asistido","Assisted"), tr("Manual","Manual")])
        self.mode.setCurrentIndex(1)
        layout.addWidget(self.mode)
        self.guide = W.QLabel()
        self.guide.setWordWrap(True)
        self.guide.setMinimumHeight(54)
        layout.addWidget(self.guide)
        self.palette = W.QWidget()
        grid = W.QGridLayout(self.palette)
        grid.setContentsMargins(0, 2, 0, 2)
        self.chips = {}
        for i, (key, color) in enumerate(paint.COLORS.items()):
            btn = W.QPushButton(label(key).capitalize())
            btn.setCheckable(True)
            btn.setStyleSheet(f"QPushButton{{border-left:5px solid {color};text-align:left}}"
                              f"QPushButton:checked{{border:2px solid {color};font-weight:bold}}")
            btn.clicked.connect(lambda checked, k=key: self.choose_region(k if checked else None))
            grid.addWidget(btn, i//2, i%2)
            self.chips[key] = btn
        layout.addWidget(self.palette)
        self.tools = W.QWidget()
        bar = W.QGridLayout(self.tools)
        bar.setContentsMargins(0, 0, 0, 0)
        self.size_label = W.QLabel()
        self.size_slider = W.QSlider(C.Qt.Horizontal)
        self.size_slider.setRange(35, 180)
        self.size_slider.setValue(100)
        self.size_slider.setAccessibleName(tr("Grosor del pincel", "Brush size"))
        self.size_slider.valueChanged.connect(self.resize_brush)
        bar.addWidget(self.size_label, 0, 0)
        bar.addWidget(self.size_slider, 0, 1)
        self.limit_button = W.QPushButton(tr("Marcar límite de frente", "Set forehead edge"))
        self.limit_button.setCheckable(True)
        self.limit_button.clicked.connect(self.set_limit_mode)
        bar.addWidget(self.limit_button, 1, 0, 1, 2)
        self.clear_button = W.QPushButton(tr("Borrar zona", "Clear region"))
        self.clear_button.clicked.connect(self.clear_zone)
        bar.addWidget(self.clear_button, 2, 0)
        self.accept_paint = W.QPushButton(tr("Ajustar puntos", "Adjust points"))
        self.accept_paint.setToolTip(tr("Usa los puntos blancos para ajustar la anatomía de esta zona.",
                                        "Use the white points to adjust the anatomy of this region."))
        self.accept_paint.clicked.connect(self.apply_paint)
        bar.addWidget(self.accept_paint, 2, 1)
        layout.addWidget(self.tools)
        self.mode.currentIndexChanged.connect(lambda: self.choose_region(None))
        self.preview.drag.connect(self.paint_drag)

    def resize_brush(self, value):
        self.brush.factor = value/100.
        self.redraw()

    def set_limit_mode(self, checked):
        self.finish_paint()
        self.limit_button.setChecked(checked)
        self.paint_state = "limit" if checked else None
        self.redraw()

    def finish_paint(self):
        self.dragging = False
        self.limit_button.setChecked(False)
        self.paint_state = self.brush.finish(self.s) if self.brush.path else None

    def choose_region(self, key):
        self.finish_paint()
        self.active_region = key
        self.paint_state = None
        self.ptr.reset()
        if key:
            self.region.setCurrentIndex(self.region.findData(key))
            self.auto.setChecked(False)
            self.shot = None
        self.redraw()

    def paint_enabled(self):
        return (self.tabs.currentIndex() == 0 and self.mode.currentIndex() != 0 and
                self.slot() in self.s.views and not self.recording and not self.task and
                not self.precision.isChecked())

    def track_paint(self, packet, live):
        k = self.slot()
        view = self.s.views[k]
        key = (id(self.s), k, view["sha256"], self.s.meta["neutral_revision"])
        if self.surface is None or self._surface_key != key:
            try:
                self.surface = Surface(view, self.s.points(k))
            except ValueError:
                self.surface = None
                self.finish_paint()
                self.paint_state = "anchors"
                return
            self._surface_key = key
        self.surface.track(packet, live)
        if W.QApplication.activeModalWidget() is not None:
            self.finish_paint()
            return
        if self.active_region:
            self.paint_state = self.brush.feed(self.s, k, self.active_region, packet, self.surface)

    def update_paint(self):
        k, region = self.slot(), self.active_region
        enabled = self.paint_enabled()
        self.palette.setVisible(enabled)
        self.tools.setVisible(enabled and bool(region))
        self.preview.paint_mode = bool(enabled and region and not self.camera)
        self.preview.setCursor(C.Qt.CrossCursor if self.preview.paint_mode else C.Qt.ArrowCursor)
        if k not in self.s.views:
            self.guide.setText(tr("Importa una foto o toma la vista indicada con la cara despejada.",
                                  "Import a photo or capture the requested view with your face clear."))
            return
        if not enabled:
            self.guide.setText(tr("Para pintar, elige Asistido y cierra el editor de puntos.",
                                  "To paint, choose Assisted and close the point editor."))
            return
        cache_key = (id(self.s), self.s.version, self.s.meta["neutral_revision"], self.s.history_epoch, k, region)
        if getattr(self, "_guide_key", None) != cache_key:
            self._guide_key = cache_key
            self._issues = paint.guidance(self.s, k)
            self._paths = paint.strokes(self.s, k)
            self._points = self.s.points(k)
            cap = paint.forehead_cap(self.s, k, self._points, self._paths)
            self._guides = guides(self._points, cap)
            self._proposal = paint.propose(self.s, k, region)
            if self.surface:
                self.surface.cache.clear()
            for key, btn in self.chips.items():
                btn.setChecked(key == region)
                issues = self._issues.get(key, [])
                btn.setToolTip((tr("Revisa en el editor de puntos · ", "Check in the point editor · ")+
                                ", ".join(label(k) for k in dict.fromkeys(issues))) if issues else "")
                count = sum(p["region"] == key for p in self._paths)
                btn.setText(("!  " if key in self._issues else "")+label(key).capitalize()+
                            (f"  · {count}" if count else ""))
        self.size_label.setText(tr("Grosor ", "Size ")+str(self.size_slider.value())+" %")
        self.limit_button.setVisible(region == "forehead" and not self.camera and
                                     {"forehead", "root"} <= self._points.keys())
        idle = not self.brush.path and not self.limit_button.isChecked()
        self.clear_button.setEnabled(idle and any(p["region"] == region for p in self._paths))
        self.clear_button.setToolTip(tr("Borra la pintura de esta zona. Conserva los puntos ajustados.",
                                        "Clear this region’s paint. Adjusted landmarks stay in place."))
        self.accept_paint.setVisible(bool(self._proposal))
        self.accept_paint.setEnabled(idle and (not self.camera or bool(
            self.packet and self.packet.count == 1 and not self.packet.hands and self.surface and self.surface.valid)))
        if not region:
            msg = (tr("Revisa las zonas con !. Empieza por ", "Check regions marked !. Start with ")+label(next(iter(self._issues)))
                   if self._issues and self.mode.currentIndex() == 1 else
                   tr("Elige una zona para pintar o continúa a Personaje.", "Choose a region to paint or continue to Character."))
        elif self.paint_state == "drawing" and not self.camera:
            msg = tr("Suelta para dejar el trazo en la foto.", "Release to keep the stroke on the photo.")
        elif self.paint_state in MESSAGES:
            msg = tr(*MESSAGES[self.paint_state])
        elif self.camera:
            msg = (tr("Desliza el índice sobre tu frente. Retíralo para terminar.", "Slide your index along your forehead. Lift it to finish.")
                   if region == "forehead" else tr("Desliza el índice sobre la zona. Evita tocar los ojos.",
                                                  "Trace the region with your index. Avoid touching your eyes."))
        else:
            msg = tr("Arrastra sobre la foto. El trazo se queda al soltar.", "Drag on the photo. Release to keep the stroke.")
            if not REGIONS[region].keys() & self._points.keys():
                msg = tr("Puedes pintar. Para ajustar la forma, marca los puntos en el editor.",
                         "You can paint. To fit the shape, place landmarks in the point editor.")
        self.guide.setText((label(region).capitalize()+" · " if region else "")+msg)

    def clear_zone(self):
        if not self.paint_enabled() or not self.active_region or self.brush.path:
            return
        if self.s.cursor >= 10000:
            self.paint_state = "full"
        else:
            self.s.edit(self.slot(), {}, clear_region=self.active_region)
            self.paint_state = None
        self.redraw()

    def paint_drag(self, kind, u, v):
        if not self.paint_enabled() or not self.active_region or self.camera:
            return
        k = self.slot()
        view = self.s.views[k]
        w, h = view["width"], view["height"]
        xy = mirror([u*(w-1), v*(h-1)], w, self.flip.isChecked())
        if kind == "cancel":
            if self.dragging:
                self.finish_paint()
                self.redraw()
            return
        if kind == "start":
            if self.limit_button.isChecked():
                self.limit_button.setChecked(False)
                if self.s.cursor < 10000:
                    self.s.edit(k, {}, forehead_limit=xy)
                    self.paint_state = None
                else:
                    self.paint_state = "full"
                self.redraw()
                return
            if not self.brush.begin(self.s, k, self.active_region, "manual"):
                self.paint_state = "full"
                self.redraw()
                return
            self.dragging = True
        if not self.dragging:
            return
        self.brush.append(xy, view)
        self.paint_state = "drawing"
        if kind == "end":
            self.finish_paint()
        self.redraw()

    def apply_paint(self):
        if not self.paint_enabled() or not self.active_region or not self.accept_paint.isEnabled():
            return
        if paint.apply_region(self.s, self.slot(), self.active_region):
            self.paint_state = "adjusted"
            self.show_fit()
        self.redraw()

    def paint_layer(self, live=None):
        if not self.paint_enabled():
            return None
        surface = self.surface if live is not None else None
        layer = Layer({}, self.active_region, [], [], {})
        if live is not None and (not surface or not surface.valid or surface.frame is not self.packet):
            return layer
        ratio = surface.scale if surface else 1.
        def project_dict(values, key):
            if not surface or not values:
                return values
            xy, visible, _ = surface.project(list(values.values()), key)
            return {k:p for k,p,ok in zip(values,xy,visible) if ok}
        layer.points = project_dict(self._points, "points")
        if not self.brush.path:
            layer.proposal = project_dict(self._proposal, "proposal")
        for i, (region, hull, radius) in enumerate(self._guides):
            if surface:
                hull, visible, _ = surface.project(hull, ("guide", i))
                if not visible.all():
                    continue
            layer.guides.append((region, hull, radius*ratio))
        paths = self._paths
        if self.brush.path:
            paths = paths+[dict(region=self.active_region, path=self.brush.path, radius=self.brush.radius)]
        pending = False
        for i, item in enumerate(paths):
            xy = item["path"]
            radius = item["radius"]*ratio
            if not surface:
                layer.paths.append((item["region"], xy, radius, False))
                continue
            cached = i < len(self._paths)
            xy, visible, outside = surface.project(xy, ("ink", i) if cached else None)
            pending |= bool(outside.any())
            for part, tentative in portions(xy, visible, outside):
                layer.paths.append((item["region"], part, radius, tentative))
            if not cached and visible[-1]:
                layer.cursor = (xy[-1], radius)
        if pending and not self.brush.path and self.paint_state in (None, "saved", "ready"):
            self.guide.setText(tr("Trazo con línea discontinua · posición estimada. Puedes ajustar el límite en la foto.",
                                  "Stroke with dashed line · estimated position. Check the photo to adjust the edge."))
        return layer
