import os,tempfile,time,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.update(QT_QPA_PLATFORM='offscreen',DV_GUIDED_UI='0')
with tempfile.TemporaryDirectory() as tmp:
    os.environ['LOCALAPPDATA']=tmp
    from qtui import activate
    activate()
    from qtui import bridge
    import tkinter as tk
    from workspace.ui import Workspace
    from workspace.model import Store
    from edie.engine import scan,export
    class Control:
        def active(self):return None
    root=tk.Tk()
    errors=[]
    bridge.report=lambda e:errors.append(repr(e))
    app=Workspace(root,Control(),Store(Path(tmp)/'workspace.json'))
    def pump(n=.2):
        end=time.monotonic()+n
        while time.monotonic()<end:
            root.update()
            time.sleep(.004)
        assert not errors,errors
    project=Path(tmp)/'Ciudad á'
    for part in ['scripts','assets/texturas','audio/sfx','audio/voces']:
        (project/part).mkdir(parents=True)
    src=project/'scripts/villager.gd'
    src.write_text('const TALK = {"juan":["¡Hola!", "¿Qué tal?", "¡Hola!"]}\n# shout("No incluir")\nSfx.play("paso")\nvar obj = "objetos/mesa"\n',encoding='utf8')
    for i in range(90):
        (project/f'assets/texturas/t{i}.png').touch()
    (project/'audio/voces/¡Hola!.wav').touch()
    (project/'audio/sfx/paso.ogg').touch()
    snapshot=lambda:{p:p.read_bytes() for p in project.rglob('*') if p.is_file()}
    before=snapshot()
    try:scan(tmp)
    except ValueError:pass
    else:raise AssertionError()
    pump()
    app.tools_button.q.click()
    pump()
    p=app.tools
    assert p.w.q.isVisible()
    p.w.geometry('800x500')
    p.load(project)
    for _ in range(50):
        pump(.04)
        if not p.busy:break
    assert not p.busy and len(p.visible)==91 and len(p.tree.get_children())==80
    p.next.q.click();pump()
    assert len(p.tree.get_children())==11
    p.missing.q.click();pump()
    assert len(p.visible)==1 and p.visible[0][1]=='objetos/mesa'
    assert json.loads((export(tmp,0,p.visible)/'recursos.json').read_text())[0]['clave']=='objetos/mesa'
    p.tabs[1].q.click();pump()
    p.query.set('paso');pump()
    assert len(p.visible)==1 and p.visible[0][2]=='Disponible'
    assert (export(tmp,1,p.visible)/'audio.json').is_file()
    p.tabs[2].q.click();pump()
    assert len(p.visible)==2 and p.visible[0][2]=='Disponible',p.visible
    dest=export(tmp,2,p.visible)
    assert (dest/'frases.txt').read_text().splitlines()==['¡Hola!','¿Qué tal']
    assert json.loads((dest/'frases_info.json').read_text())['¿Qué tal']['texto']=='¿Qué tal?'
    assert export(tmp,2,p.visible)!=dest
    p.missing.q.click();pump()
    assert len(p.visible)==1
    p.refresh.q.click();p.w.q.close();pump()
    app.tools_button.q.click();pump()
    assert app.tools.w.winfo_exists() and app.tools is not p
    assert snapshot()==before
    app.close()
    print('PASS EDIE Qt, 91 recursos, audio, frases, filtros, paginación, exportación, cierre y reapertura, originales intactos')
