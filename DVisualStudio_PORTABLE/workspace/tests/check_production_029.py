# SPDX-License-Identifier: GPL-3.0-or-later
import os,sys,tempfile,time,shutil,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
os.environ.update(QT_QPA_PLATFORM='offscreen',DV_GUIDED_UI='0')
with tempfile.TemporaryDirectory() as temp:
    os.environ['LOCALAPPDATA']=temp
    from qtui import activate
    activate()
    from qtui import bridge
    from qtui.binding import W
    import tkinter as tk
    from workspace.project_hub.workflow import template
    from workspace.project_hub.registry import set_active_project
    from workspace.project_hub import production as p
    from workspace.project_hub.publication import verify_package
    from workspace.project_hub.viewer import snapshot
    from workspace.ui import Workspace
    from workspace.model import Store
    from launcher import ModuleLauncher
    root=Path(temp);reg=template(root,True);set_active_project(reg)
    rows=reg.open_project()['resources'][1:3]
    cfg=dict(name='Review',target='Godot',formats=['gltf'],max_mib=4,report=True,export=True)
    p.remember(cfg);assert p.profiles()==[cfg]
    for bad in [dict(cfg,command='x'),dict(cfg,max_mib=-1),dict(cfg,formats=['exe'])]:
        try:p.profile(bad)
        except ValueError:pass
        else:raise AssertionError()
    p.run(reg,rows,cfg,root/'batch',lambda:False)
    verify_package(root/'batch');assert (root/'batch-QA.json').exists()
    p.recover(reg,rows[0],root/'copy',lambda:False)
    assert (root/'copy'/rows[0]['name']).is_file()
    audit=p.audit();assert len(audit)==29 and all(ok for _,ok in audit)
    print('Production checks PASS',flush=True)
    errors=[];bridge.report=lambda e:errors.append(repr(e))
    w=tk.Tk();app=Workspace(w,ModuleLauncher(),Store(root/'workspace.json'));app.open_project_hub();h=app.hub
    def pump(seconds):
        end=time.monotonic()+seconds
        while time.monotonic()<end:bridge.app().processEvents();time.sleep(.012)
    h.busy=True;app.close();assert w.winfo_exists();h.busy=False
    pump(.2);h.production.exercise(2);assert h.selected("resources")["kind"]=="motion_take"
    h.production.exercise(0)
    for i in range(60):
        pump(.1)
        if not h.busy:break
    view=h.production.view;assert len(view.models)==2
    W.QFileDialog.getSaveFileName=lambda *_:(str(root/'image.png'),'')
    snapshot(view);assert (root/'image.png').stat().st_size>3000
    if shutil.which('ffmpeg'):
        W.QFileDialog.getSaveFileName=lambda *_:(str(root/'test.mp4'),'')
        view.dv_rec.toggle();pump(1.0);view.close();pump(1)
        assert (root/'test.mp4').stat().st_size>1000
        subprocess.run(['ffmpeg','-loglevel','error','-i',str(root/'test.mp4'),'-f','null','-'],check=True)
        print('Video PASS')
    h.production.editor();pump(.2);assert not errors,errors
    view.close();w.destroy()
    print('Qt PASS')
