"""Regression: real Qt viewport mouse press/release on embedded HUD buttons."""
import os,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
os.environ["DV_GUIDED_UI"]="0"
with tempfile.TemporaryDirectory() as tmp:
    os.environ["LOCALAPPDATA"]=tmp
    from qtui import activate
    activate()
    from qtui import bridge
    from qtui.binding import C,G,W,Qt,BINDING
    import tkinter as tk
    from workspace.ui import Workspace,INFO
    from workspace.model import Store
    from workspace.board import matching_keys
    from workspace.wallpaper import alpha_png
    class Controller:
        def active(self):return None
    errors=[]
    bridge.report=lambda e:errors.append(repr(e))
    root=tk.Tk()
    store=Store(Path(tmp)/"workspace.json")
    store.state["layout"]["wallpaper"]=store.assets.put(alpha_png(128,72,"#22364b",1),"png")
    app=Workspace(root,Controller(),store)
    root.geometry("1280x800")
    def pump(seconds=.15):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            root.update()
            time.sleep(.003)
    def button(title):
        matches=[b for b in app.board.widgets if isinstance(b,tk.Button) and b.cget("text")==title]
        assert len(matches)==1,(title,len(matches))
        return matches[0]
    def mouse(title,*,hold=False,settle=True):
        b=button(title)
        cv=app.viewport
        proxy=b.q.graphicsProxyWidget()
        assert proxy is not None
        pos=cv.q.mapFromScene(proxy.sceneBoundingRect().center())
        assert cv.q.viewport().rect().contains(pos),(title,pos)
        for event,buttons in [(C.QEvent.MouseButtonPress,Qt.LeftButton),(C.QEvent.MouseButtonRelease,Qt.NoButton)]:
            local=C.QPointF(pos)
            glob=C.QPointF(cv.q.viewport().mapToGlobal(pos))
            ev=G.QMouseEvent(event,local,glob,Qt.LeftButton,buttons,Qt.NoModifier)
            W.QApplication.sendEvent(cv.q.viewport(),ev)
            if hold and event==C.QEvent.MouseButtonPress:
                app.schedule_render(0)
                pump(.12)
                assert b.winfo_exists() and cv.q.scene().mouseGrabberItem() is proxy
        if "--baseline" not in sys.argv:
            assert b.winfo_exists() and b.q.graphicsProxyWidget() is proxy,"Proxy destruido dentro del clic"
        if settle:pump()
    pump(.45)
    categories=[("creation","Personajes y voz"),("motion","Movimiento"),("world","Escenarios"),("resources","Recursos"),("all","Todos")]
    total=0
    def count(category):
        assert app.category==category,(category,app.category,errors)
        assert root.winfo_exists() and root.q.isVisible()
        assert len(app.buttons)==len(matching_keys(store.state["layout"],INFO,category,app.query.get()))+(app.page=="home"),(app.page,category,len(app.buttons))
        assert len(app.side_launch)==9
        assert app.redraw_job is None
    for page,geometry,scale,wall in (("home","1280x800",100,True),("studios","900x590",125,True),("home","1280x800",100,False)):
        app.navigate(page)
        root.geometry(geometry)
        layout=store.state["layout"];layout["font_scale"]=scale
        if not wall:layout["wallpaper"]=""
        app.render_shell()
        pump(.35)
        for category,title in categories:
            mouse(title,hold=category=="creation")
            count(category)
            total+=1
        # Rapid release events on the old row before the redraw timer executes.
        mouse("Personajes y voz",settle=False)
        mouse("Recursos",settle=False)
        pump()
        count("resources")
        total+=2
        app.query.set("no-existe-123")
        pump()
        count("resources")
        mouse("Limpiar filtros")
        count("all")
        total+=1
        app.query.set("voz")
        pump()
        count("all")
        app.query.set("")
        pump()
        count("all")
        # Explicit navigation reset survives an intervening resize/search request.
        app.viewport.yview_moveto(.5)
        app.navigate("studios")
        app.schedule_render(0)
        pump()
        assert app.viewport.canvasy(0)==0
        assert bool(app.viewport.find_withtag("wallpaper_image"))==wall
    app.render_page()
    assert app.redraw_job is not None
    app.close()
    pump(.05)
    assert not errors,errors
    assert root.dead and app.redraw_job is None
    print(f"PASS {total} clics reales, primer clic, pulsación sostenida con redibujado pendiente, filtro rápido, búsqueda, restablecer, fondo, navegación y cierre · {BINDING}",flush=True)
