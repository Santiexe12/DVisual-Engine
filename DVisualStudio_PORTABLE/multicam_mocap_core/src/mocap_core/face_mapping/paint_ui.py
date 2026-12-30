# SPDX-License-Identifier: GPL-3.0-or-later
"""Face Map regional overlay and interaction, shared by Character and Motion."""
import numpy as np
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from dvisual_i18n import language
from . import paint
from .gestures import REGIONS, mirror
from .labels import label


def tr(es,en):
    return en if language()=="en" else es


MESSAGES={
    "ready":("Señala en el aire, mantén el índice quieto un instante y deslízalo. Retira la mano al terminar.",
             "Point in the air, hold your index finger still briefly and trace. Withdraw your hand to finish."),
    "drawing":("Pintando… Retira la mano para revisar.","Painting… Withdraw your hand to review."),
    "hold":("Mantén la posición…","Hold still…"),
    "review":("Revisa los puntos blancos antes de aplicar.","Check the white points before applying."),
    "lost":("Trazo interrumpido. Vuelve a encuadrar un solo rostro.","Stroke interrupted. Center one face again."),
    "align":("Vuelve al ángulo de la referencia o usa el ratón.","Match the reference angle or use the mouse."),
    "short":("Haz una pincelada algo más larga.","Make a slightly longer stroke."),
    "near":("Pasa más cerca del punto que quieres corregir.","Trace closer to the point you want to adjust."),
    "outside":("Pinta dentro de la zona seleccionada.","Paint inside the selected area."),
    "blocked":("Muestra solo el índice y evita tapar la zona.","Point with one index finger and keep the area clear."),
    "anchors":("Marca primero los puntos de referencia en la foto.","Mark reference points on the photo first."),
    "saved":("Zona corregida. Elige otra o continúa a Personaje.","Region updated. Pick another or continue to Character."),
}


def overlay(painter, at, scale, layer):
    import cv2
    points, active, paths, draft, pending = layer
    painter.save()
    for region, color in paint.COLORS.items():
        for xy,radius in paint.centers(points,region):
            hull=cv2.convexHull(xy.astype(np.float32)).reshape(-1,2)
            color_q=G.QColor(color)
            color_q.setAlpha(88 if region==active else 42)
            pen=G.QPen(color_q,max(2,scale*radius*1.3),C.Qt.SolidLine,C.Qt.RoundCap,C.Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(color_q)
            painter.drawPolygon(G.QPolygonF([at(v) for v in hull]))
            if len(hull)==1:painter.drawPoint(at(hull[0]))
            if region==active:
                painter.setBrush(C.Qt.NoBrush)
                painter.setPen(G.QPen(G.QColor(color),1.6,C.Qt.DashLine))
                painter.drawPolygon(G.QPolygonF([at(v) for v in hull]))
    for item in paths+([draft] if draft else []):
        color=G.QColor(paint.COLORS[item["region"]])
        color.setAlpha(190 if item is draft else 146)
        painter.setPen(G.QPen(color,max(2,scale*item["radius"]*2),C.Qt.SolidLine,C.Qt.RoundCap,C.Qt.RoundJoin))
        path=G.QPolygonF([at(v) for v in item["path"]])
        if len(path)==1:painter.drawPoint(path[0])
        else:painter.drawPolyline(path)
    for pt in pending.values():
        painter.setPen(G.QPen(G.QColor("#13212b"),1.5))
        painter.setBrush(G.QColor("#ffffff"))
        painter.drawEllipse(at(pt),4.5,4.5)
    painter.restore()


class PaintPanel:
    def build_paint(self,layout):
        self.brush=paint.Brush()
        self.active_region=None
        self.paint_state=None
        self.dragging=False
        self.mode=W.QComboBox()
        self.mode.addItems([tr("Automático","Automatic"),tr("Asistido","Assisted"),tr("Manual","Manual")])
        self.mode.setCurrentIndex(1)
        layout.addWidget(self.mode)
        self.guide=W.QLabel()
        self.guide.setWordWrap(True)
        layout.addWidget(self.guide)
        self.palette=W.QWidget()
        grid=W.QGridLayout(self.palette)
        grid.setContentsMargins(0,2,0,2)
        self.chips={}
        for i,(key,color) in enumerate(paint.COLORS.items()):
            btn=W.QPushButton(label(key).capitalize())
            btn.setCheckable(True)
            btn.setStyleSheet(f"QPushButton{{border-left:5px solid {color};text-align:left}}"
                              f"QPushButton:checked{{border:2px solid {color};font-weight:bold}}")
            btn.clicked.connect(lambda checked,k=key:self.choose_region(k if checked else None))
            grid.addWidget(btn,i//2,i%2)
            self.chips[key]=btn
        layout.addWidget(self.palette)
        self.review=W.QWidget()
        bar=W.QHBoxLayout(self.review)
        bar.setContentsMargins(0,0,0,0)
        self.accept_paint=W.QPushButton(tr("Aplicar trazo","Apply stroke"))
        self.accept_paint.setProperty("primary",True)
        self.accept_paint.clicked.connect(self.apply_paint)
        redo=W.QPushButton(tr("Repetir","Retry"))
        redo.clicked.connect(self.reset_paint)
        bar.addWidget(self.accept_paint)
        bar.addWidget(redo)
        layout.addWidget(self.review)
        self.mode.currentIndexChanged.connect(lambda:self.choose_region(None))
        self.preview.drag.connect(self.paint_drag)

    def reset_paint(self):
        self.brush.reset()
        self.paint_state=None
        self.dragging=False
        self.redraw()

    def choose_region(self,key):
        self.active_region=key
        self.ptr.reset()
        if key:
            self.region.setCurrentIndex(self.region.findData(key))
            self.auto.setChecked(False)
            self.shot=None
        self.reset_paint()

    def paint_enabled(self):
        return (self.tabs.currentIndex()==0 and self.mode.currentIndex()!=0 and
                self.slot() in self.s.views and not self.recording and not self.task and
                not self.precision.isChecked())

    def needed_point(self,k,issues):
        region=self.active_region
        if not region:return None
        points=self.s.points(k)
        missing=[key for key in issues.get(region,[]) if key not in points]
        if region=="ears" and not any(key in points for key in REGIONS[region]):
            missing=list(REGIONS[region])
        elif region=="ears":
            missing=[key for key in REGIONS[region] if key not in points and
                     any(other.endswith(key[-2:]) for other in points if other in REGIONS[region])]
        return missing[0] if missing else None

    def update_paint(self):
        k=self.slot()
        available=k in self.s.views
        enabled=self.paint_enabled()
        self.palette.setVisible(enabled)
        self.review.setVisible(enabled and bool(self.brush.pending))
        self.preview.paint_mode=bool(enabled and self.active_region and not self.camera)
        self.preview.setCursor(C.Qt.CrossCursor if self.preview.paint_mode else C.Qt.ArrowCursor)
        self.accept_paint.setEnabled(not self.camera or bool(self.packet and self.packet.count==1 and not self.packet.hands))
        cache_key=(self.s.meta["session_id"],self.s.version,self.s.meta["neutral_revision"],k)
        if getattr(self,"_guide_key",None)!=cache_key:
            self._guide_key=cache_key
            self._issues=paint.guidance(self.s,k) if available else {}
            self._paths=paint.strokes(self.s,k) if available else []
        issues=self._issues
        for key,btn in self.chips.items():
            btn.setChecked(key==self.active_region)
            btn.setText(("!  " if key in issues else "")+label(key).capitalize())
        if not available:
            msg=tr("Importa una foto o toma la vista indicada sin taparte la cara.",
                   "Import a photo or capture the requested view with your face clear.")
        elif self.precision.isChecked():
            msg=tr("Desmarca el editor para volver a las zonas de color.",
                   "Uncheck the editor to return to color regions.")
        elif not enabled:
            msg=tr("La pintura es opcional. Elige Asistido para corregir zonas.",
                   "Painting is optional. Choose Assisted to correct regions.")
        elif self.paint_state:
            msg=tr(*MESSAGES[self.paint_state])
            if self.paint_state=="drawing" and not self.camera:
                msg=tr("Suelta para revisar el trazo.","Release to review the stroke.")
        elif self.active_region:
            msg=tr(*MESSAGES["ready"]) if self.camera else tr("Arrastra sobre el punto que quieras corregir. Suelta para revisar.",
                                                               "Drag across the point to adjust. Release to review.")
        elif issues and self.mode.currentIndex()==1:
            msg=tr("Revisa las zonas con !. Empieza por ","Check regions marked !. Start with ")+label(next(iter(issues)))
        else:
            msg=tr("Elige una zona para corregirla o continúa a Personaje.",
                   "Choose a region to correct or continue to Character.")
        if enabled and self.active_region:
            missing=self.needed_point(k,issues)
            if missing and not self.camera:
                msg=tr("Haz clic para ubicar ","Click to place ")+label(missing)
            elif missing and self.camera:
                msg=tr("Detén la cámara para marcar el punto en la foto.","Stop the camera to mark the point on the photo.")
            msg=label(self.active_region).capitalize()+" · "+msg
        self.guide.setText(msg)

    def paint_drag(self,kind,u,v):
        if not self.paint_enabled() or not self.active_region or self.camera or self.brush.pending:return
        k=self.slot()
        view=self.s.views[k]
        w,h=view["width"],view["height"]
        xy=mirror([u*(w-1),v*(h-1)],w,self.flip.isChecked())
        if kind=="cancel":
            self.reset_paint()
            return
        if kind=="start":
            missing=self.needed_point(k,paint.guidance(self.s,k))
            if missing:
                # Ear sides are optional. Pick the visible side from the unmirrored photo.
                if self.active_region=="ears" and not any(key in self.s.points(k) for key in REGIONS["ears"]):
                    mid=self.s.points(k).get("tip",[w/2])[0]
                    missing="earTop.L" if xy[0]>mid else "earTop.R"
                self.s.edit(k,{missing:xy})
                self.paint_state=None
                self.redraw()
                return
            self.brush.begin(self.s,k,self.active_region,"manual")
            self.dragging=True
        if not self.dragging:return
        self.brush.append(xy,view)
        self.paint_state="drawing"
        if kind=="end":
            self.dragging=False
            self.paint_state=self.brush.finish(self.s)
            if not self.brush.pending:self.brush.reset()
        self.redraw()

    def apply_paint(self):
        if not self.paint_enabled() or not self.accept_paint.isEnabled():return
        if self.brush.commit(self.s):
            self.paint_state="saved"
            self.show_fit()
        else:
            self.status.setText(tr("Revisa la referencia o el límite de trazos.","Check reference and stroke limit."))
        self.redraw()

    def paint_layer(self,live=None):
        if not self.paint_enabled():return None
        k=self.slot()
        points=self.s.points(k)
        paths=self._paths
        draft=None
        if self.brush.path:
            draft=dict(region=self.active_region,path=self.brush.path,radius=self.brush.radius)
        pending=self.brush.pending or {}
        if live is not None:
            if not live:return None
            if max(abs(np.subtract(self.packet.angles,self.s.views[k]["estimated_pose_deg"])))>23:
                return live,self.active_region,[],None,{}
            try:
                ref=self.s.views[k]["automatic"] or points
                warp=paint.Warp(ref,live)
                ratio=paint.span(live)/paint.span(ref)
                def project(item):
                    return dict(region=item["region"],radius=item["radius"]*ratio,path=warp(item["path"]))
                paths=[project(item) for item in paths]
                draft=project(draft) if draft else None
                pending=dict(zip(pending,warp(list(pending.values())))) if pending else {}
                points=dict(live)
                if points and ref:
                    extra=[key for key in self.s.points(k) if key not in live]
                    if extra:
                        frozen=self.s.points(k)
                        points.update(zip(extra,warp([frozen[key] for key in extra])))
            except ValueError:return live,self.active_region,[],None,{}
        return points,self.active_region,paths,draft,pending
