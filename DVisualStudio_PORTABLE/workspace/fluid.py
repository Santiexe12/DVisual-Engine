"""Fluid UI. One clock for transient effects, no continuous render loop."""
import os
import time
import math
from pathlib import Path
from qtui.binding import C,G,W,Qt
from dvisual_i18n import tr, message, localized_search, language
from qtui.bridge import invoke
from edie.catalog import GROUPS,TOOLS
from .board import CATEGORIES,matching_keys,normalize
from .custom import placement
from .hud import INTERNAL_VERSION
from .palette import STUDIO_ACCENTS,readable
from .model import PROFILES

ART=Path(__file__).parent/'art'
R=C.QRectF
Color=G.QColor

def memory():
    try:
        if os.name=='nt':
            import ctypes as ct
            data=(ct.c_size_t*12)()
            data[0]=ct.sizeof(data)
            if ct.windll.psapi.GetProcessMemoryInfo(ct.c_void_p(-1),ct.byref(data),ct.sizeof(data)):
                return data[1+8//ct.sizeof(ct.c_size_t)]//1048576
        else:
            return int(Path('/proc/self/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')//1048576
    except (OSError,ValueError,AttributeError,IndexError):
        pass

def shade(code,a):
    color=Color(code)
    color.setAlpha(max(0,min(255,int(a))))
    return color

def label(p,hud,x,y,w,h,text,size=13,bold=False,color='#f6fbff',align=Qt.AlignLeft):
    if w<4:return
    f=G.QFont(hud.config['font'])
    f.setPixelSize(round(size*hud.scale))
    f.setBold(bold)
    p.setFont(f)
    p.setPen(Color(color))
    p.drawText(R(x,y,w,h),align|Qt.AlignVCenter,p.fontMetrics().elidedText(str(message(text)),Qt.ElideRight,int(w)))

class Control(W.QAbstractButton):
    def __init__(self,hud,parent,title,fn,kind='button',key=None):
        super().__init__(parent)
        self.hud=hud
        self.kind=kind
        self.key=key
        self.selected=False
        self.heat=self.press=0.
        self.setText(tr(title))
        self.setAccessibleName(tr(title))
        self.setToolTip(tr('Contraer o ampliar barra' if key=='menu' else title))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.clicked.connect(lambda checked=False:invoke(fn))
        self.pressed.connect(lambda:self.effect('press',1))
        self.released.connect(lambda:self.effect('press',0))
        self.setMouseTracking(True)
        self.light=.65

    def effect(self,name,value):
        self.hud.animate(self,name,value,.12)
    def enterEvent(self,e):
        self.effect('heat',1)
        super().enterEvent(e)
    def leaveEvent(self,e):
        self.effect('heat',0)
        super().leaveEvent(e)
    def mouseMoveEvent(self,e):
        if self.hud.level and self.hud.motion:
            pos=e.position() if hasattr(e,'position') else e.localPos()
            self.hud.animate(self,'light',pos.x()/max(1,self.width()),.09)
        super().mouseMoveEvent(e)
    def focusInEvent(self,e):
        super().focusInEvent(e)
        if self.kind in ('card','star','guide'):
            self.hud.scroll.ensureWidgetVisible(self,4,6)
    def paintEvent(self,event):
        p=G.QPainter(self)
        try:self.draw(p)
        finally:p.end()

    def draw(self,p):
        h=self.hud
        w,b=self.width(),self.height()
        p.setRenderHint(G.QPainter.Antialiasing)
        if self.press:
            p.translate(w*.015*self.press,b*.025*self.press)
            p.scale(1-.03*self.press,1-.05*self.press)
        accent=h.accent
        rect=R(1,1,w-2,b-2)
        card=self.kind=='card'
        if card:
            accent=h.colors[self.key]
            h.glass(p,self,rect,accent)
        elif self.kind=='button' or self.heat or (self.selected and self.kind=='nav'):
            p.setPen(shade('#def6ff',42+50*self.heat))
            p.setBrush(shade(accent,46*self.heat+(56 if self.selected else 19)))
            p.drawRoundedRect(rect,13,13)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(G.QPen(Color(accent),1.5))
            p.drawRoundedRect(rect,13,13)
        if card:
            h.card(p,self,w,b,accent)
        elif self.kind=='nav':
            h.symbol(p,self.key,21,b/2,accent)
            if w>100:label(p,h,43,0,w-47,b,self.text(),13,self.selected)
        elif self.kind=='star':
            h.symbol(p,'star',w/2,b/2,'#ffdb82' if self.selected else '#c8dafa',self.selected)
        else:
            label(p,h,2,0,w-4,b,self.text(),12 if self.kind in ('tab','guide') else 13,
                  self.selected or self.kind=='button',accent if self.selected else '#f1f8ff',Qt.AlignHCenter)

class Dashboard(W.QWidget):
    def __init__(self,parent,app,info):
        super().__init__(parent)
        self.app=app
        self.info=info
        self.state=app.store.state
        self.config=self.state['layout']
        self.opts=self.state['fluid']
        self.level=PROFILES.index(self.opts['profile'])
        self.motion=self.opts['motion']
        self.scale=self.config['font_scale']/100
        self.accent=readable(app.c['accent'],'#17314a',4.5)
        self.side=float(not self.opts['collapsed'])
        self.jobs={}
        self.clock=C.QTimer(self)
        self.clock.setTimerType(Qt.PreciseTimer)
        self.clock.setInterval((34,17,9)[self.level])
        self.clock.timeout.connect(self.step)
        self.closed=False
        self.since=time.monotonic()
        self.started=None
        self.sample=(0,0)
        if not hasattr(app,'activity'):app.activity=[]
        self.history=app.activity
        self.toast=''
        self.summary=''
        self.section='home'
        self.category='all'
        self.slide=0.
        self.reveal=1.
        self.back=G.QImage(str(ART/'glass.jpg'))
        self.custom=False
        self.area=R()
        if self.config["wallpaper"]:
            reader=G.QImageReader(str(app.store.assets.path(self.config["wallpaper"])))
            size=reader.size()
            if size.isValid() and size.width()*size.height()<=16000000:
                size.scale(1440,900,Qt.KeepAspectRatio)
                reader.setScaledSize(size)
                img=reader.read()
                if not img.isNull():
                    self.back=img
                    self.custom=True
        self.blur=self.back.scaled((96,160,240)[self.level],(60,100,150)[self.level],Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
        self.icons={}
        self.colors={}
        for k,t in self.config['tiles'].items():
            self.colors[k]=readable(t['accent'] or STUDIO_ACCENTS[k],'#18304a')
            if t['icon']:
                reader=G.QImageReader(str(app.store.assets.path(t['icon'])))
                reader.setScaledSize(C.QSize(48,48))
                self.icons[k]=reader.read()
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.search=W.QLineEdit(self)
        self.search.setPlaceholderText(tr('Buscar estudios y herramientas…'))
        self.search.setAccessibleName('Búsqueda global')
        self.search.setClearButtonEnabled(True)
        self.search.setMaxLength(150)
        self.search.setStyleSheet('QLineEdit {border:1px solid #49658a;border-radius:15px;padding:6px 12px;background:rgba(9,20,43,180);font-size:14px;}')
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.first)
        self.top=[Control(self,self,t,fn) for t,fn in [('Temas',app.open_themes),('Ajustes',app.open_settings),('Ayuda',app.guide)]]
        self.nav={}
        for k,title,fn in [('menu','D’VISUAL',self.collapse),('home','Inicio',lambda:self.select('home')),
                ('star','Favoritos',lambda:self.select('star')),('recent','Recientes',lambda:self.select('recent')),
                ('projects','Proyectos',lambda:app.navigate('projects')),('tools','Herramientas',app.open_tools),
                ('alltools','Catálogo EDIE',lambda:self.select('alltools')),('music','Música',app.toggle_music),
                ('log','Actividad',self.events),('diag','Diagnóstico',app.diagnostics)]:
            self.nav[k]=Control(self,self,title,fn,'nav',k)
        self.tabs={k:Control(self,self,t,lambda key=k:self.filter_to(key),'tab') for k,t,_ in CATEGORIES}
        self.scroll=W.QScrollArea(self)
        self.scroll.setFrameShape(W.QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet('QScrollArea, QWidget#surface {background:transparent;border:none} QScrollBar:vertical {width:7px;background:transparent} QScrollBar::handle:vertical {background:#7492b6;border-radius:3px;min-height:24px}')
        self.content=W.QWidget()
        self.content.setObjectName('surface')
        self.scroll.setWidget(self.content)
        for child in (self.scroll.viewport(),self.content):
            child.setAutoFillBackground(False)
            child.setStyleSheet('background:transparent')
        self.scroll.verticalScrollBar().valueChanged.connect(lambda _:self.content.update())
        self.cards={}
        self.stars={}
        self.guides={}
        for k in [*info,*TOOLS]:
            title,desc=(info[k][0],info[k][2]) if k in info else TOOLS[k][:2]
            card=self.cards[k]=Control(self,self.content,title,lambda key=k:self.run(key),'card',k)
            card.setToolTip(message(desc))
            if k in info:
                self.stars[k]=Control(self,card,'Favorito · '+title,lambda key=k:self.favorite(key),'star')
                self.guides[k]=Control(self,card,'Guía',lambda key=k:app.guide(key),'guide')
            else:self.colors[k]=self.accent
        self.search.installEventFilter(self)
        self.refresh()
        if self.config['wallpaper'] and not self.custom:self.notify('Fondo no disponible o demasiado grande. Se usa el fondo Liquid.')
        self.stats()
        box=W.QVBoxLayout(parent)
        box.setContentsMargins(0,0,0,0)
        box.addWidget(self)

    def eventFilter(self,obj,event):
        if event.type()==C.QEvent.KeyPress:
            if event.key()==Qt.Key_F1:
                self.app.guide()
                return True
            if event.key()==Qt.Key_Escape:
                self.search.clear()
                return True
            if event.key()==Qt.Key_F and event.modifiers() & Qt.ControlModifier:
                self.search.selectAll()
                return True
        return super().eventFilter(obj,event)

    def shutdown(self):
        self.closed=True
        self.clock.stop()
        self.jobs.clear()
        self.back=G.QImage()
        self.blur=G.QImage()
        self.icons.clear()
        self.hide()

    def animate(self,obj,attr,target,duration=.21):
        if self.closed:return
        key=(obj,attr)
        self.jobs.pop(key,None)
        if not self.motion:
            setattr(obj,attr,target)
            if attr=='side':self.arrange()
            obj.update()
            return
        self.jobs[key]=(time.monotonic(),duration,getattr(obj,attr),target)
        if not self.clock.isActive():self.clock.start()

    def step(self):
        now=time.monotonic()
        for (obj,name),(start,d,a,b) in tuple(self.jobs.items()):
            t=min(1.,(now-start)/d)
            setattr(obj,name,a+(b-a)*(1-(1-t)**3))
            if t>=1:self.jobs.pop((obj,name),None)
            if name=='side':self.arrange()
            if name=='reveal':
                self.content.move(0,-self.scroll.verticalScrollBar().value()+round(12*(1-self.reveal)))
            obj.update()
        if not self.jobs:self.clock.stop()

    def persist(self,name,value,container):
        old=container[name]
        container[name]=value
        try:self.app.store.save()
        except OSError as err:
            container[name]=old
            self.notify(str(err))
            return False
        return True

    def collapse(self):
        if self.persist('collapsed',not self.opts['collapsed'],self.opts):
            self.animate(self,'side',float(not self.opts['collapsed']))

    def favorite(self,k):
        fav=self.state['favorites']
        if self.persist('favorites',[s for s in fav if s!=k] if k in fav else fav+[k],self.state):
            self.refresh()

    def notify(self,msg):
        self.history.append(time.strftime('%H:%M:%S')+'   '+msg)
        del self.history[:-40]
        self.toast=msg
        self.until=time.monotonic()+4
        self.update()

    def events(self):
        W.QMessageBox.information(self,'Actividad de esta sesión','\n'.join(self.history[-12:]) or 'Sin eventos recientes.')

    def stats(self):
        now=time.monotonic()
        last,cpu=self.sample
        if now-last<1:return
        cur=time.process_time()
        mem=memory()
        self.summary='HUD   '+(f'RAM  {mem} MiB    ' if mem else '')+(f'CPU  {100*(cur-cpu)/(now-last)/(os.cpu_count() or 1):.1f} %' if last else '')
        self.sample=(now,cur)
        if self.toast and now>=self.until:self.toast=''
        music='Pausar música' if self.app.music.active else 'Música'
        if self.nav['music'].text()!=music:self.nav['music'].setText(tr(music))
        self.update(0,self.height()-42,self.width(),42)

    def first(self):
        if self.keys:self.run(self.keys[0])

    def run(self,k):
        if k in self.info:self.app.launch(k)
        else:
            self.app.open_tools()
            panel=self.app.tools
            if panel.busy:
                self.notify('EDIE está procesando el proyecto.')
                return
            panel.open_deck()
            deck=panel.deck
            group=next(g for g in GROUPS if k in GROUPS[g])
            if deck.proc is not None:
                self.notify('Ya hay una herramienta de EDIE en ejecución.')
                return
            deck.switch(group)
            deck.start(deck.keys.index(k))

    def select(self,section):
        self.section=section
        self.category='all'
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.transition()

    def filter(self,query):
        if query:
            self.section='home'
            self.category='all'
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def filter_to(self,k):
        start=self.slide
        self.category=k
        self.section='home'
        self.transition()
        self.slide=start
        self.animate(self,'slide',float(list(self.tabs).index(k)))

    def transition(self):
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)
        if self.motion:
            self.reveal=0.
            self.animate(self,'reveal',1.)

    def refresh(self):
        active=self.app.controller.active()
        if active!=getattr(self,'active',None):
            self.started=time.monotonic() if active else None
            self.notify('Abierto · '+self.info[active][0] if active else 'Estudio cerrado')
        self.active=active
        query=self.search.text()
        keys=matching_keys(self.config,self.info,self.category,query)
        if self.section=='star':keys=self.state['favorites'][:]
        elif self.section=='recent':keys=[r['studio'] for r in self.state['recent_launches']]
        elif self.section=='alltools':keys=list(TOOLS)
        elif query.strip() and self.category=='all':
            keys.extend(k for k,v in TOOLS.items() if all(word in normalize(' '.join(localized_search(s) for s in v[:2])) for word in normalize(query).split()))
        self.keys=keys
        self.jobs.pop((self,'slide'),None)
        self.slide=float(list(self.tabs).index(self.category))
        for k,btn in self.cards.items():
            btn.setVisible(k in keys)
            if k in self.info:
                self.stars[k].selected=k in self.state['favorites']
                self.stars[k].update()
            btn.update()
        for k,btn in self.nav.items():
            btn.selected=self.section==k
            btn.update()
        for k,btn in self.tabs.items():
            btn.selected=self.category==k
            btn.setVisible(self.section=='home')
            btn.update()
        self.arrange()
        self.update()

    def resizeEvent(self,e):
        self.arrange()

    def arrange(self):
        w,b=self.width(),self.height()
        self.area=R(0,0,w,b)
        if self.custom and self.config['wallpaper_mode']!='stretch':
            ratio=(max if self.config['wallpaper_mode']=='cover' else min)(w/self.back.width(),b/self.back.height())
            self.area=R(0,0,self.back.width()*ratio,self.back.height()*ratio)
            self.area.moveCenter(C.QPointF(w/2,b/2))
        self.left=left=82+round((115+max(0,(self.scale-1)*100))*self.side)
        for i,btn in enumerate(self.nav.values()):
            y=20+i*48 if i<7 else b-48*(10-i)-45
            btn.setGeometry(18,y,left-38,40)
        self.search.setGeometry(left+10,21,max(110,w-left-296),38)
        for i,btn in enumerate(self.top):btn.setGeometry(w-270+84*i,21,80,38)
        self.tab_y=117
        self.widths=[.13,.29,.21,.19,.18]
        x=left+10
        for k,ratio in zip(self.tabs,self.widths):
            width=round((w-left-37)*ratio)
            self.tabs[k].setGeometry(x,self.tab_y,width,36)
            x+=width
        y=167 if self.section=='home' else 121
        self.scroll.setGeometry(left+8,y,max(1,w-left-24),max(1,b-y-45))
        available=self.scroll.width()-13
        cols=min(self.config['columns'],max(1,int(available/(280*self.scale))))
        self.app.columns=cols
        tiles=self.config['tiles']
        cells=placement(self.keys,{k:tiles.get(k,{'span':1}) for k in self.keys},cols)
        heights={}
        for k,r,c,span in cells:
            mode='compact' if self.opts['compact'] else tiles.get(k,{}).get('height','normal')
            heights[r]=max(heights.get(r,0),round(dict(compact=87,normal=123,large=153)[mode]*self.scale))
        offsets=[0]
        for height in heights.values():offsets.append(offsets[-1]+height+11)
        self.content.resize(max(1,available),max(1,offsets[-1]))
        for k,r,c,span in cells:
            btn=self.cards[k]
            unit=(available+12)/cols
            width=round(span*unit)-12
            btn.setGeometry(round(c*unit),offsets[r],width,heights[r])
            if k in self.info:
                self.stars[k].setGeometry(width-45,8,36,32)
                self.guides[k].setGeometry(width-58,heights[r]-35,49,29)

    def symbol(self,p,key,x,y,color,filled=False):
        paths={'menu':[(2,5,20,5),(2,11,16,11),(2,17,20,17)],
               'home':[(2,10,11,2,20,10,20,20,13,20,13,13,9,13,9,20,2,20,2,10)],
               'projects':[(2,5,9,5,12,8,20,8,20,19,2,19,2,5)],
               'recent':[(11,5,11,11,15,14)],'music':[(6,17,6,5,18,3,18,15),(7,8,18,6)],
               'tools':[(2,7,20,7,20,19,2,19,2,7),(8,7,8,3,14,3,14,7),(2,12,20,12)],
               'diag':[(1,12,6,12,9,4,13,18,16,10,21,10)],
               'log':[(3,4,19,4),(3,11,19,11),(3,18,13,18)],
               'star':[(11,2,14,8,21,9,16,14,17,21,11,17,5,21,6,14,1,9,8,8,11,2)]}
        p.save()
        p.translate(x-11,y-11)
        p.setPen(G.QPen(Color(color),1.7,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        p.setBrush(Color(color) if filled else Qt.NoBrush)
        if key=='recent':p.drawEllipse(R(2,2,18,18))
        if key=='music':
            for i,j in [(1,15),(13,13)]:p.drawEllipse(R(i,j,5,4))
        if key=='alltools':
            for i in (2,13):
                for j in (2,13):p.drawRoundedRect(R(i,j,7,7),2,2)
        for coords in paths.get(key,()):
            poly=G.QPolygonF([C.QPointF(*pair) for pair in zip(coords[::2],coords[1::2])])
            if filled:p.drawPolygon(poly)
            else:p.drawPolyline(poly)
        p.restore()

    def glass(self,p,btn,r,accent):
        path=G.QPainterPath()
        path.addRoundedRect(r,18,18)
        p.save()
        p.setClipPath(path)
        point=btn.mapTo(self,C.QPoint(0,0))
        sx=self.blur.width()/max(1,self.area.width())
        sy=self.blur.height()/max(1,self.area.height())
        sample=R((point.x()-self.area.x())*sx,(point.y()-self.area.y())*sy,r.width()*sx,r.height()*sy)
        p.setRenderHint(G.QPainter.SmoothPixmapTransform)
        if self.level:
            shift=btn.heat*(btn.light-.5)*self.level*9
            sample.adjust(sx*(6+shift),sy*3,sx*(shift-6),-sy*3)
        p.drawImage(r,self.blur,sample)
        if self.level==2 and btn.heat:
            # Lens the reflected backdrop in strips. Only the hovered tile is refracted.
            center=btn.light*r.width()
            for i in range(16):
                left=r.x()+i*r.width()/16
                dx=(left-center)/r.width()
                warp=math.sin(dx*math.pi*2)*btn.heat*8
                p.drawImage(R(left,1,r.width()/16+1,r.height()),self.blur,
                            R(sample.x()+i*sample.width()/16+sx*warp,sample.y()+sy*abs(warp)*.4,
                              sample.width()/16+sx,sample.height()-sy*abs(warp)*.8))
        p.fillPath(path,shade('#09182e',self.config['panel_opacity']*2.55))
        glow=G.QRadialGradient(btn.light*r.width() if self.level else 34,0,r.width()*.8)
        glow.setColorAt(0,shade(accent,36+38*btn.heat))
        glow.setColorAt(1,shade('#a0baf4',3))
        p.fillPath(path,glow)
        p.restore()
        rim=G.QLinearGradient(0,0,0,r.height())
        rim.setColorAt(0,shade('#efffff',110+btn.heat*90))
        rim.setColorAt(.55,shade(accent,50+btn.heat*90))
        rim.setColorAt(1,shade('#abcaff',80))
        p.setPen(G.QPen(G.QBrush(rim),1.2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def card(self,p,btn,w,b,accent):
        k=btn.key
        size=(42 if self.opts['large_icons'] else 34)*self.scale
        small=b<105*self.scale
        top=10 if small else 16
        p.save()
        p.translate(14,top)
        p.setBrush(shade(accent,33))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(R(0,0,size,size),9,9)
        if k in self.icons and not self.icons[k].isNull():
            p.drawImage(R(0,0,size,size),self.icons[k])
        else:
            p.scale(size/44,size/44)
            p.setPen(G.QPen(Color(accent),2.2,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            def line(*v):
                p.drawPolyline(G.QPolygonF([C.QPointF(x,y) for x,y in zip(v[::2],v[1::2])]))
            def oval(x,y,r):p.drawEllipse(R(x-r,y-r,r*2,r*2))
            if k in self.info:self.app.trace_icon(k,line,oval)
            else:
                p.translate(6,6)
                for coords in TOOLS[k][2].split(';'):line(*map(int,coords.split()))
        p.restore()
        main=k in self.info
        title,subtitle,desc=self.info[k][:3] if main else (TOOLS[k][0],'EDIE · '+next(g for g in GROUPS if k in GROUPS[g]),TOOLS[k][1])
        x=24+size
        label(p,self,x,top-3,w-x-(48 if main else 15),22*self.scale,title,16,True)
        label(p,self,x,top+18*self.scale,w-x-22,20*self.scale,subtitle,12,False,accent)
        if not small:
            label(p,self,17,top+43*self.scale,w-34,24*self.scale,desc,12,False,'#d0e1f7')
        state='Abrir  ›' if main else 'Ir a la herramienta  ›'
        if main and self.active:state='En ejecución' if self.active==k else 'Otro estudio abierto'
        label(p,self,18,b-32,w-80,25,state,12,True,accent)

    def paintEvent(self,event):
        p=G.QPainter(self)
        try:
            w,b=self.width(),self.height()
            p.setRenderHint(G.QPainter.Antialiasing)
            p.fillRect(self.rect(),Color('#081426'))
            p.drawImage(self.area,self.back)
            if self.custom:p.fillRect(self.rect(),shade('#031124',max(145,self.config['wallpaper_dim']*2.55)))
            left=self.left
            p.setPen(shade('#d6eeff',55))
            p.setBrush(shade('#081428',203))
            p.drawRoundedRect(R(10,10,left-20,b-55),19,19)
            title={'star':'Favoritos','recent':'Recientes','alltools':'Catálogo EDIE','home':'Estudios'}[self.section]
            if self.search.text():title='Resultados'
            label(p,self,left+12,66,w-left-224,43,title+'   /   '+str(len(self.keys)),20,True)
            label(p,self,w-215,70,188,34,'Liquid   ·   '+self.opts['profile'],12,True,self.accent,Qt.AlignRight)
            if self.section=='home':
                tabs=list(self.tabs.values())
                i=min(len(tabs)-1,int(self.slide))
                a=tabs[i].geometry()
                z=tabs[min(i+1,len(tabs)-1)].geometry()
                u=self.slide-i
                p.setBrush(shade('#07162e',193))
                p.setPen(shade('#d9eeff',48))
                p.drawRoundedRect(R(left+9,self.tab_y-2,w-left-34,40),20,20)
                p.setBrush(shade(self.accent,57))
                p.setPen(shade(self.accent,145))
                p.drawRoundedRect(R(a.x()+(z.x()-a.x())*u+1,self.tab_y+1,a.width()+(z.width()-a.width())*u-2,34),17,17)
            if not self.keys:
                msg='Marca la estrella de un estudio para añadirlo.' if self.section=='star' else 'Abre un estudio para verlo aquí.' if self.section=='recent' else 'Sin coincidencias. Prueba otra categoría o búsqueda.'
                label(p,self,left+22,207,w-left-45,50,msg,14)
            p.fillRect(0,b-37,w,37,shade('#061225',214))
            status=tr('Listo')+'   ·   '+tr('Local')+'   ·   '+('Internal' if language()=='en' else 'Interna')+' '+INTERNAL_VERSION
            if self.active:status=self.info[self.active][0]+'   ·   '+str(int(time.monotonic()-self.started))+' s'
            label(p,self,23,b-37,w-341,37,self.toast or status,12,True,self.accent)
            label(p,self,w-317,b-37,295,37,self.summary,12,False,'#c6d7ed',Qt.AlignRight)
        finally:p.end()
