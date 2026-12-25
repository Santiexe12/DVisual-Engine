"""Run in a separate process for each profile. Uses real Qt widgets and temporary storage."""
import os,sys,time,tempfile,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
os.environ["DV_GUIDED_UI"]="0"
sandbox=tempfile.TemporaryDirectory()
os.environ["LOCALAPPDATA"]=sandbox.name
from qtui import activate
activate()
from qtui import bridge
from qtui.binding import C,G,W,Qt,BINDING
import tkinter as tk
from workspace.ui import Workspace
from workspace.model import Store,PROFILES
from workspace.fluid import memory
from edie.catalog import TOOLS

class Controller:
    running=None
    def active(self):return self.running
    def open(self,key):
        assert not self.running
        self.running=key
        return True

errors=[]
bridge.report=lambda e:errors.append(repr(e))
sys.excepthook=lambda *e:errors.append(''.join(traceback.format_exception(*e)))
root=tk.Tk()
store=Store(Path(sandbox.name)/'workspace.json')
profile=sys.argv[1] if len(sys.argv)>1 else 'Ligero'
assert profile in PROFILES
if profile!='Ligero':
    store.set_appearance('liquid',store.for_theme('liquid'),dict(profile=profile))
app=Workspace(root,Controller(),store)
root.geometry('1160x720')

def pump(t=.3):
    end=time.monotonic()+t
    while time.monotonic()<end:
        root.update()
        time.sleep(.001)
    assert not errors,errors

def click(b):
    assert b.isVisible() and b.isEnabled(),b
    pos=b.rect().center()
    for event,buttons in [(C.QEvent.MouseButtonPress,Qt.LeftButton),(C.QEvent.MouseButtonRelease,Qt.NoButton)]:
        ev=G.QMouseEvent(event,C.QPointF(pos),C.QPointF(b.mapToGlobal(pos)),Qt.LeftButton,buttons,Qt.NoModifier)
        W.QApplication.sendEvent(b,ev)

def select(key):
    g=app.gallery
    click(g.banners[key].q)
    assert g.key==key
    return {k:v for k,v,*_ in g.fields}

def apply():
    g=app.gallery
    b=next(x for x in g.win.q.findChildren(W.QPushButton) if x.text()=='Aplicar' and x.isVisible())
    click(b)
    pump(.4)

def check():
    pump()
    if profile=='Ligero':
        click(app.theme_button.q)
        pump(.08)
        assert len({(Path(__file__).parents[1]/'art'/(k+'.png')).read_bytes() for k in app.gallery.cards})==5
        select('nebula')['font_scale'].set('115')
        select('liquid')
        assert select('nebula')['font_scale'].get()=='115'
        pump(.06)
        apply()
        click(app.theme_button.q)
        select('liquid')
        pump(.06)
        apply()
        assert store.state['layout']['font_scale']==100
    h=app.fluid
    assert h.opts['profile']==profile
    assert len(h.keys)==9
    ticks=[]
    h.clock.timeout.connect(lambda:ticks.append(time.monotonic()))
    click(h.tabs['creation'])
    pump(.36)
    assert set(h.keys)=={'character','voice','facial'}
    assert h.slide==1 and not h.clock.isActive()
    assert len(ticks)>=2
    rss=memory()
    print(BINDING,profile,'RSS MiB',rss,'ticks',len(ticks),'interval ms',round(1000*(ticks[-1]-ticks[0])/(len(ticks)-1),2),flush=True)
    if profile=='Ligero':
        click(h.stars['voice'])
        click(h.nav['star'])
        assert h.keys==['voice']
        click(h.cards['voice'])
        assert app.controller.active()=='voice'
        h.run('character')
        assert app.controller.active()=='voice'
        app.controller.running=None
        click(h.nav['recent'])
        assert h.keys==['voice']
        h.search.setText('camara')
        assert 'motion' in h.keys
        h.search.setText('mixamo')
        assert 'gestor_mixamo' in h.keys
        click(h.nav['alltools'])
        assert len(h.keys)==len(TOOLS)==20
        click(h.nav['menu'])
        pump()
        assert h.left==82
        click(h.nav['projects'])
        pump()
        assert app.board and app.page=='projects'
        click(app.nav['home'].q)
        pump()
        assert app.fluid and app.fluid.left==82
        loaded=Store(store.path)
        assert loaded.for_theme('nebula')['font_scale']==115 and loaded.state['favorites']==['voice']
        click(app.fluid.top[0])
        select('graphite')
        app.gallery.win.destroy()
        assert store.state['theme']=='liquid'
        click(app.fluid.top[0])
        fields=select('liquid')
        fields['motion'].set(False)
        fields['large_icons'].set(True)
        fields['compact'].set(True)
        fields['font_scale'].set('125')
        pump(.1)
        apply()
        root.geometry('820x590')
        pump()
        h=app.fluid
        click(h.tabs['resources'])
        assert h.slide==4 and not h.clock.isActive() and not h.motion
        assert h.width()==820 and h.keys==['optimization','asset','folder_optimizer']
        assert all(h.content.rect().contains(h.cards[k].geometry()) for k in h.keys)
        click(h.top[0])
        select('nebula')
        pump(.06)
        apply()
        assert app.fluid is None and store.state['layout']['font_scale']==115
    elif profile=='Equilibrado':
        click(h.tabs['motion'])
        click(h.tabs['resources'])
        click(h.nav['menu'])
        pump()
        assert h.slide==4 and h.left==82 and not h.jobs
        h.search.setText('inexistente')
        assert not h.keys
        click(h.nav['home'])
        h.scroll.verticalScrollBar().setValue(220)
        pump()
        assert h.scroll.verticalScrollBar().value()>0
    else:
        card=h.cards['character']
        card.effect('heat',1)
        h.animate(card,'light',.25)
        pump()
        assert card.heat==1 and card.light==.25
        assert not root.q.grab().isNull()
        click(h.tabs['all'])
        assert h.clock.isActive()
    app.close()
    pump(.05)
    assert h.closed and not h.jobs and root.dead
    print('PASS',profile,flush=True)

if __name__=='__main__':
    try:check()
    except Exception:
        traceback.print_exc()
        print(errors)
        sys.exit(1)
