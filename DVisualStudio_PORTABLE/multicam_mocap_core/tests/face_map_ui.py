"""Single offscreen walkthrough, ES Amateur and EN Professional."""
import sys,tempfile,os
from pathlib import Path
from dvisual_i18n import set_language
from mocap_core.face_mapping.ui import Window,W
from mocap_core.face_mapping.views import slots,SLOTS
from mocap_core.face_mapping import project
from mocap_core.face_mapping.fit import character_basis
from launcher import launch_spec
import numpy as np

def walkthrough(out):
    app=W.QApplication.instance() or W.QApplication([])
    for name in ("character","motion","facial"):
        assert launch_spec(name)[1].is_dir()
    with tempfile.TemporaryDirectory() as d:
        os.environ["LOCALAPPDATA"]=d
        set_language("es",False)
        w=Window()
        w.show()
        app.processEvents()
        w.ask=lambda text:True
        rng=np.random.default_rng(31)
        for n in (3,6,20):
            w.profile.setCurrentText(str(n))
            w.upgrade()
            for k in slots(w.s)[len(w.s.views):]:
                rgb=rng.integers(40,210,(280,320,3),dtype=np.uint8)
                w.evaluate(k,rgb)
            assert len(w.s.views)==n
        w.refresh("front")
        w.flip.setChecked(True)
        w.region.setCurrentIndex(w.region.findData("nose"))
        w.anchor.setCurrentIndex(w.anchor.findData("tip"))
        w.mark(.25,.5)
        assert w.s.points("front")["tip"]==[239,140]
        w.undo(-1)
        w.undo(1)
        w.flip.setChecked(False)
        app.processEvents()
        w.grab().save(str(out/"es.png"))
        project.save(w.s,Path(d)/"session",True)
        w.close()
        set_language("en",False)
        w=Window()
        w.s=project.load(Path(d)/"session")
        w.refresh("front")
        w.pro.setChecked(True)
        w.tabs.setCurrentIndex(1)
        w.show()
        app.processEvents()
        assert w.tabs.tabText(1)=="Character"
        assert w.s.points("front")["tip"]==[239,140]
        w.grab().save(str(out/"en.png"))
        w.tabs.setCurrentIndex(2)
        w.ask=lambda text:True
        w.close()
        print("Qt ES/EN · 3/6/20 · mirror · undo/redo · reopen · launcher OK")
if __name__=="__main__":walkthrough(Path(sys.argv[1]))
