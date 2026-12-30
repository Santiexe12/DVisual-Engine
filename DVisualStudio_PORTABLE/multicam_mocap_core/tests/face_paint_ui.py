# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt gesture regression with a mirrored geometry-only reference and no webcam."""
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint,Qt
from mocap_core.face_mapping.ui import Window,W
from mocap_core.face_mapping import paint,project
from face_paint_checks import SAMPLE, reference
from types import SimpleNamespace
from mocap_core.face_mapping.perception import Packet
import numpy as np
from dvisual_i18n import set_language


def run():
    app=W.QApplication.instance() or W.QApplication([])
    set_language("es",False)
    w=Window()
    w.ask=lambda _:True
    w.s=project.load(SAMPLE)
    w.refresh("front")
    w.show()
    app.processEvents()
    w.flip.setChecked(True)
    w.chips["mouth"].click()
    app.processEvents()
    w.redraw()
    x,y,a,b=w.preview.rect_image
    def at(px,py):
        return QPoint(round(x+a*(1-px/959)),round(y+b*py/719))
    p=w.preview
    initial=w.s.points("front")
    QTest.mousePress(p,Qt.LeftButton,pos=at(432,421))
    QTest.mouseMove(p,at(439,422))
    QTest.mouseRelease(p,Qt.LeftButton,pos=at(446,424))
    assert w.accept_paint.isVisible() and w.s.points("front")==initial,w.guide.text()
    assert len(paint.strokes(w.s,"front"))==1
    w.accept_paint.click()
    assert w.s.points("front")["corner.R"]!=initial["corner.R"]
    assert w.s.points("front")["corner.L"]==initial["corner.L"]
    w.chips["forehead"].click()
    w.size_slider.setValue(70)
    app.processEvents()
    x,y,a,b=p.rect_image
    QTest.mousePress(p,Qt.LeftButton,pos=at(450,134))
    QTest.mouseMove(p,at(490,120))
    QTest.mouseRelease(p,Qt.LeftButton,pos=at(540,130))
    assert len(w._paths)==2 and w._paths[-1]["path"][0][1]<138
    w.limit_button.click()
    QTest.mouseClick(p,Qt.LeftButton,pos=at(480,98))
    assert "forehead_limit" in w.s.edits[-1]
    w.clear_button.click()
    assert len(w._paths)==1
    w.undo(-1)
    assert len(w._paths)==2
    QTest.mousePress(p,Qt.LeftButton,pos=at(510,150))
    QTest.mouseRelease(p,Qt.LeftButton,pos=QPoint(-5,-5))
    assert len(w._paths)==3
    w.mode.setCurrentIndex(0)
    assert not w.palette.isVisible() and not p.paint_mode
    w.mode.setCurrentIndex(2)
    w.list.setCurrentRow(1)
    assert w.active_region is None and not paint.strokes(w.s,"left")
    w.precision.setChecked(True)
    assert w.details.isVisible() and not w.palette.isVisible()
    w.precision.setChecked(False)
    w.s, face, rgb = reference()
    w.refresh("front")
    w.chips["forehead"].click()
    w.camera = SimpleNamespace(close=lambda: None)
    for i,x in enumerate([447,469,490]):
        xy = np.zeros((21,2))
        xy[[0,5,6,8]] = [[x,170],[x,149],[x,139],[x,125]]
        hand = SimpleNamespace(xy=xy/[960,720])
        w.update_packet(Packet(i,i*60_000_000,rgb,1,face,hands=(hand,)))
    assert w.brush.path
    w.update_packet(Packet(3,180_000_000,rgb,0))
    assert len(w._paths)==1 and not w.brush.path
    w.update_packet(Packet(4,240_000_000,rgb,1,face,angles=(30,0)))
    layer = w.paint_layer(True)
    assert layer.paths and layer.paths[0][3]
    w.stop_camera()
    assert len(w._paths)==1
    w.close()
    print("PASS mirrored pointer events, persistent paint, edge exit, adjustable forehead, separate fit, automatic/manual, view change, point editor")


if __name__=="__main__":run()
