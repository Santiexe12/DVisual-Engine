"""Qt offscreen regression: opening Voice never starts the engine."""
import os,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ['DV_GUIDED_UI']='0'
with tempfile.TemporaryDirectory() as tmp:
    os.environ['LOCALAPPDATA']=tmp
    from qtui import activate,bridge
    assert activate()
    from workspace.amateur import save_mode
    save_mode(Path(tmp)/'DVisualDesktop','pro')
    import tkinter as tk
    from voice_core import ui
    from voice_core.backend.protocol import VoiceError
    def wait(n):
        end=time.monotonic()+n
        while time.monotonic()<end:bridge.app().processEvents();time.sleep(.01)
    errors=[];bridge.report=lambda exc:errors.append(str(exc))
    with patch.object(ui,'python_path',return_value=Path(sys.executable)),patch.object(ui,'available',return_value=True):
        root=tk.Tk();app=ui.App(root)
        calls=[]
        def fake_request(op,stop,event,**kw):
            calls.append(op)
            event(dict(event='phase',phase='TORCH',message='PyTorch test',budget_seconds=60))
            assert stop.wait(3)
            raise VoiceError('CANCELLED','Carga cancelada')
        app.service.request=fake_request
        wait(.65);assert not calls and not app.busy
        app.preview_voice();wait(.25)
        assert app.busy and 'límite' in app.elapsed.get(),app.elapsed.get()
        app.tabs.select(2);wait(.1)
        assert app.cancel_controls[-1].q.isVisible()
        app.cancel_controls[-1].q.click();wait(.35)
        assert not app.busy and app.gen.cget('state')=='normal' and not app.spinning
        assert calls==['generate'] and 'CANCELLED' in app.status.get(),app.status.get()
        assert not errors,errors
        app.close()
        print('PASS opening Voice with model present is idle; generation countdown; global cancel; recovery')
