# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt gesture regression with a mirrored geometry-only reference and no webcam."""
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint,Qt
from mocap_core.face_mapping.ui import Window,W
from mocap_core.face_mapping import paint,project
from face_paint_checks import SAMPLE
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
    assert w.review.isVisible() and w.brush.pending and w.s.points("front")==initial,w.guide.text()
    w.accept_paint.click()
    assert w.s.points("front")["corner.R"]!=initial["corner.R"]
    assert w.s.points("front")["corner.L"]==initial["corner.L"]
    w.mode.setCurrentIndex(0)
    assert not w.palette.isVisible() and not p.paint_mode
    w.mode.setCurrentIndex(2)
    w.list.setCurrentRow(1)
    assert w.active_region is None and not paint.strokes(w.s,"left")
    w.precision.setChecked(True)
    assert w.details.isVisible() and not w.palette.isVisible()
    w.close()
    print("PASS mirrored pointer events, review before commit, automatic/manual, view change, point editor")


if __name__=="__main__":run()
