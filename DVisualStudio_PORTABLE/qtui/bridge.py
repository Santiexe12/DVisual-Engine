"""Presentation compatibility adapter for D'Visual's existing Tk UI controllers.
All displayed widgets, graphics items, dialogs and event dispatch are Qt objects.
This is a bounded, application-specific interface, not a general Tcl interpreter.
"""
from __future__ import annotations
import base64, itertools, math, os, re, sys, traceback, types, weakref
from pathlib import Path
from .binding import C,G,W,Qt,exec_dialog,BINDING
from dvisual_i18n import tr, message, language
class TclError(RuntimeError):pass
ROOT=None
APP=None
BASE_QSS=None
WIDGETS=weakref.WeakValueDictionary()
IMAGE_REGISTRY=weakref.WeakValueDictionary()
_ids=itertools.count(1)
_STYLE={}
_STYLE_MAP={}
_GLOBAL=[]
_DV_TRANSLATOR=None
_IDLE_FLUSH=False
def refresh_locale():
    global _DV_TRANSLATOR
    if APP is None:return
    if _DV_TRANSLATOR is not None:APP.removeTranslator(_DV_TRANSLATOR)
    _DV_TRANSLATOR=C.QTranslator(APP)
    try:
        path=(C.QLibraryInfo.path(C.QLibraryInfo.LibraryPath.TranslationsPath) if hasattr(C.QLibraryInfo,"path") else C.QLibraryInfo.location(C.QLibraryInfo.TranslationsPath))
        if _DV_TRANSLATOR.load("qtbase_"+language(), path):
            APP.installTranslator(_DV_TRANSLATOR)
    except (AttributeError,RuntimeError):
        pass
def app():
    global APP,BASE_QSS
    if APP is None:
        if os.name=="nt":
            from desktop.win_identity import safe_process_identity
            safe_process_identity()
        APP=W.QApplication.instance() or W.QApplication(sys.argv[:1])
        APP.setApplicationName("io.dvisual.Studio" if sys.platform.startswith("linux") else "D’Visual Engine")
        APP.setApplicationDisplayName("D’Visual Engine")
        if sys.platform.startswith("linux"):
            APP.setDesktopFileName("io.dvisual.Studio")
        logo=Path(__file__).resolve().parents[1]/"desktop/DVisual.ico"
        if logo.is_file():APP.setWindowIcon(G.QIcon(str(logo)))
        APP.setStyle("Fusion")
        refresh_locale()
        # A studio owns the event loop, not its transient guides or detached
        # graphics proxies. Only closing/destroying the Tk root ends it.
        APP.setQuitOnLastWindowClosed(False)
        APP.setFont(G.QFont("Segoe UI",10))
        BASE_QSS="""
QWidget { color:#edf2fc; background:#111827; }
QLineEdit,QTextEdit,QPlainTextEdit,QAbstractSpinBox,QComboBox,QTreeView,QListView { background:#172337; border:1px solid #35445c; border-radius:6px; padding:4px; selection-background-color:#365e92; }
QPushButton,QToolButton { background:#24344b; border:1px solid #364a66; border-radius:6px; padding:5px 10px; font-weight:600; }
QPushButton:hover,QToolButton:hover { background:#354c6b; border-color:#729dd9; }
QPushButton:pressed { background:#1e3049; }
QPushButton:disabled { color:#8794a6; background:#192536; border-color:#29374c; }
QTabWidget::pane { border:1px solid #34445d; border-radius:5px; }
QTabBar::tab { background:#192538; color:#adbcd0; min-width:42px; padding:6px 10px; margin-right:3px; border-top-left-radius:6px; border-top-right-radius:6px; }
QTabBar::tab:selected { background:#30496d; color:#f2f6fb; border-bottom:2px solid #78a9f4; }
QHeaderView::section { background:#1b283b; color:#bccde2; padding:7px; border:0; border-right:1px solid #304159; }
QScrollBar:vertical { width:11px; background:#141e2b; margin:0; }
QScrollBar:horizontal { height:11px; background:#141e2b; margin:0; }
QScrollBar::handle { background:#415470; border-radius:5px; min-width:22px; min-height:22px; }
QLineEdit:focus,QTextEdit:focus,QAbstractSpinBox:focus,QComboBox:focus,QTreeView:focus { border-color:#729dd9; }
QPushButton:focus,QToolButton:focus { border-color:#729dd9; }
QTabBar::tab:hover:!selected { background:#354c6b; }
QScrollBar::add-line,QScrollBar::sub-line { width:0;height:0; }
QSlider::groove:horizontal { height:5px;background:#3b4a61;border-radius:2px; }
QSlider::handle:horizontal { width:15px; margin:-5px 0; background:#82aceb; border-radius:7px; }
QProgressBar { background:#1e2b41;border:0;border-radius:4px;text-align:center; }
QProgressBar::chunk { background:#578cd1;border-radius:4px; }
QSplitter::handle { background:#354359; }
QSplitter::handle:hover { background:#729dd9; }
QMenu { background:#202e43;border:1px solid #3e506b;padding:5px; }
QMenu::item { padding:5px 20px; } QMenu::item:selected {background:#3a5478;}
QToolTip {color:#f2f6fb;background:#25344c;border:1px solid #537194;}
""";APP.setStyleSheet(BASE_QSS)
    return APP

def apply_theme(colors,font=None):
    q=app()
    replacements={"#edf2fc":colors["text"],"#111827":colors["bg"],"#172337":colors["panel"],"#35445c":colors["border"],"#365e92":colors["active"],"#24344b":colors["panel_hover"],"#364a66":colors["border"],"#354c6b":colors["active"],"#729dd9":colors["accent"],"#1e3049":colors["active"],"#8794a6":colors["muted"],"#192536":colors["panel"],"#29374c":colors["border"],"#34445d":colors["border"],"#192538":colors["sidebar"],"#adbcd0":colors["muted"],"#30496d":colors["active"],"#f2f6fb":colors["text"],"#78a9f4":colors["accent"],"#1b283b":colors["sidebar"],"#bccde2":colors["muted"],"#304159":colors["border"],"#141e2b":colors["bg"],"#415470":colors["panel_hover"],"#3b4a61":colors["border"],"#82aceb":colors["accent"],"#1e2b41":colors["panel"],"#578cd1":colors["accent"],"#354359":colors["border"],"#202e43":colors["panel"],"#3e506b":colors["border"],"#3a5478":colors["active"],"#25344c":colors["panel"],"#537194":colors["border"]}
    q.setStyleSheet(re.sub(r"#[a-fA-F0-9]{6}",lambda m:replacements.get(m[0],m[0]),BASE_QSS))
    if font:q.setFont(qfont(font))

def report(exc):
    traceback.print_exc()
    if ROOT and ROOT.winfo_exists() and callable(getattr(ROOT,"report_callback_exception",None)):
        ROOT.report_callback_exception(type(exc),exc,exc.__traceback__)
def invoke(fn,*args):
    try:return fn(*args)
    except Exception as e:report(e)
def pair(v):
    if isinstance(v,(tuple,list)):return (int(float(v[0])),int(float(v[-1])))
    try:return (int(float(v)),int(float(v)))
    except (ValueError,TypeError):return (0,0)
def number(v,d=0):
    try:return int(float(v))
    except (ValueError,TypeError):return d
def flat(values):
    if len(values)==1 and not isinstance(values[0],(str,int,float)):
        try:return tuple(values[0])
        except TypeError:pass
    return tuple(values)
def qfont(value=None):
    if isinstance(value,Font):return value.q
    if isinstance(value,(tuple,list)):
        f=G.QFont(str(value[0]),abs(number(value[1],10)) if len(value)>1 else 10)
        if len(value)>2:f.setBold("bold" in str(value[2]));f.setItalic("italic" in str(value[2]))
        return f
    return app().font()
class Variable:
    default=""
    def __init__(self,master=None,value=None,name=None):
        self.v=self.cast(self.default if value is None else value);self.callbacks={};self.observers={}
    def cast(self,x):return x
    def get(self):return self.v
    def set(self,v):
        self.v=self.cast(v)
        for fn in list(self.observers.values()):invoke(fn,self.v)
        for fn in list(self.callbacks.values()):invoke(fn,"","","write")
    def trace_add(self,mode,callback):
        k=str(next(_ids));self.callbacks[k]=callback;return k
    def trace_remove(self,mode,key):self.callbacks.pop(key,None)
class StringVar(Variable):
    def cast(self,x):return str(x)
class BooleanVar(Variable):
    default=False
    def cast(self,x):return x not in (False,0,"0","false","False","",None)
class DoubleVar(Variable):
    default=0.0
    def cast(self,x):return float(x)
class IntVar(Variable):
    default=0
    def cast(self,x):return int(float(x))
class Font:
    def __init__(self,root=None,font=None,**kw):
        self.q=G.QFont(qfont(font));self.configure(**kw)
    def configure(self,**kw):
        if "family" in kw:self.q.setFamily(kw["family"])
        if "size" in kw:self.q.setPointSize(abs(number(kw["size"],10)))
        if "weight" in kw:self.q.setBold(kw["weight"]=="bold")
    config=configure
    def measure(self,text):return G.QFontMetrics(self.q).horizontalAdvance(str(text))
    def metrics(self,key=None):
        m=G.QFontMetrics(self.q);d={"linespace":m.height(),"ascent":m.ascent(),"descent":m.descent(),"fixed":0};return d if key is None else d[key]
def nametofont(name,root=None):return Font()
class PackLayout(W.QLayout):
    """Order-preserving dock layout using Qt QWidgetItem geometry."""
    def __init__(self,parent):
        super().__init__(parent);self.entries=[];self.setContentsMargins(0,0,0,0)
    def addItem(self,item):self.entries.append((item,{}))
    def count(self):return len(self.entries)
    def itemAt(self,i):return self.entries[i][0] if 0<=i<len(self.entries) else None
    def takeAt(self,i):return self.entries.pop(i)[0] if 0<=i<len(self.entries) else None
    def add(self,widget,options):
        self.remove(widget)
        self.addChildWidget(widget.q)
        item=W.QWidgetItem(widget.q)
        idx=len(self.entries)
        for k,delta in (("before",0),("after",1)):
            ref=options.get(k)
            if ref:
                idx=next((i+delta for i,(it,o) in enumerate(self.entries) if it.widget()==ref.q),idx)
        self.entries.insert(idx,(item,options));self.invalidate()
    def remove(self,widget):
        self.entries=[(i,o) for i,o in self.entries if i.widget()!=widget.q];self.invalidate()
    def _hint(self,minimum=False):
        w=h=0
        for item,o in reversed(self.entries):
            widget=item.widget()
            if widget.isHidden():continue
            s=item.minimumSize() if minimum else self.preferred(item);x,y=pair(o.get("padx",0)),pair(o.get("pady",0));iw=s.width()+sum(x)+2*number(o.get("ipadx"));ih=s.height()+sum(y)+2*number(o.get("ipady"))
            if o.get("side","top") in ("left","right"):w+=iw;h=max(h,ih)
            else:w=max(w,iw);h+=ih
        margins=self.contentsMargins();return C.QSize(w+margins.left()+margins.right(),h+margins.top()+margins.bottom())
    def preferred(self,item):
        q=item.widget();w=WIDGETS.get(q.objectName());s=item.sizeHint()
        if w is not None:
            if w.kind=="Canvas":
                s=C.QSize(*w._qt_size)
            elif w.kind=="Text" and "height" in w.opts:
                s=C.QSize(max(100,s.width()),max(28,number(w.opts["height"])*18+8))
            elif w.kind=="Treeview" and "height" in w.opts:
                s=C.QSize(s.width(),max(40,number(w.opts["height"])*25+28))
            elif w.kind=="Frame" and w.opts.get("width"):
                s.setWidth(max(s.width(),number(w.opts["width"])))
        return s
    def sizeHint(self):return self._hint()
    def minimumSize(self):return self._hint(True)
    def setGeometry(self,rect):
        super().setGeometry(rect)
        mar=self.contentsMargins();r=rect.adjusted(mar.left(),mar.top(),-mar.right(),-mar.bottom())
        entries=[(it,o) for it,o in self.entries if not it.widget().isHidden()]
        for n,(it,o) in enumerate(entries):
            q=it.widget();s=self.preferred(it);minimum=it.minimumSize();px,py=pair(o.get("padx",0)),pair(o.get("pady",0));side=o.get("side","top");horizontal=side in ("left","right")
            need=(s.width()+sum(px)+2*number(o.get("ipadx")) if horizontal else s.height()+sum(py)+2*number(o.get("ipady")))
            dim=r.width() if horizontal else r.height()
            remaining=entries[n+1:]
            # Keep room for following docks; expandable docks share free space.
            def axis_need(item,opt):
                z=self.preferred(item);return (z.width()+sum(pair(opt.get("padx",0)))) if horizontal else (z.height()+sum(pair(opt.get("pady",0))))
            same=lambda opt:(opt.get("side","top") in ("left","right"))==horizontal
            reserve=sum(axis_need(i,a) for i,a in remaining if same(a))
            cross=max([axis_need(i,a) for i,a in remaining if not same(a)]+[0])
            if o.get("expand"):
                exp=1+sum(bool(a.get("expand")) for i,a in remaining if same(a))
                need+=max(0,dim-need-reserve-cross)//exp
            take=max(0,min(dim,need))
            if horizontal:
                pos=r.left() if side=="left" else r.right()-take+1
                parcel=C.QRect(pos,r.top(),take,r.height())
                if side=="left":r.adjust(take,0,0,0)
                else:r.adjust(0,0,-take,0)
            else:
                pos=r.top() if side=="top" else r.bottom()-take+1
                parcel=C.QRect(r.left(),pos,r.width(),take)
                if side=="top":r.adjust(0,take,0,0)
                else:r.adjust(0,0,0,-take)
            parcel.adjust(px[0],py[0],-px[1],-py[1])
            fill=o.get("fill","none");ww=max(0,parcel.width() if fill in ("x","both") else min(parcel.width(),s.width()+2*number(o.get("ipadx"))));hh=max(0,parcel.height() if fill in ("y","both") else min(parcel.height(),s.height()+2*number(o.get("ipady"))))
            anchor=o.get("anchor","center");xx=parcel.x()+(0 if "w" in anchor else max(0,parcel.width()-ww) if "e" in anchor and anchor!="center" else max(0,parcel.width()-ww)//2);yy=parcel.y()+(0 if "n" in anchor and anchor!="center" else max(0,parcel.height()-hh) if "s" in anchor else max(0,parcel.height()-hh)//2)
            it.setGeometry(C.QRect(xx,yy,ww,hh))
class EventFilter(C.QObject):
    def __init__(self,widget):super().__init__(widget.q);self.w=weakref.ref(widget)
    def eventFilter(self,obj,e):
        w=self.w()
        if w is None or w.dead:return False
        t=e.type();seq=[]
        pointer=t in (C.QEvent.MouseButtonPress,C.QEvent.MouseButtonRelease,C.QEvent.MouseButtonDblClick,C.QEvent.MouseMove,C.QEvent.Wheel)
        if pointer and w.kind in ("Canvas","Treeview") and obj is w.q:return False
        if t==C.QEvent.Resize:
            if w.kind=="Canvas":w._region()
            seq=["<Configure>"]
        elif t==C.QEvent.Show:seq=["<Expose>"] if "<Expose>" in w.bindings else []
        elif t==C.QEvent.Close:
            fn=w.protocols.get("WM_DELETE_WINDOW")
            if not w._destroying:
                if fn:e.ignore();invoke(fn);return True
                if isinstance(w,Window):e.ignore();w.destroy();return True
        elif t in (C.QEvent.MouseButtonPress,C.QEvent.MouseButtonRelease,C.QEvent.MouseButtonDblClick):
            b={Qt.LeftButton:1,Qt.MiddleButton:2,Qt.RightButton:3}.get(e.button(),0)
            if t==C.QEvent.MouseButtonPress:seq=[f"<ButtonPress-{b}>",f"<Button-{b}>",f"<{b}>"]
            elif t==C.QEvent.MouseButtonRelease:seq=[f"<ButtonRelease-{b}>"]
            else:seq=[f"<Double-{b}>",f"<Double-Button-{b}>",f"<Double-ButtonPress-{b}>"]
        elif t==C.QEvent.MouseMove:
            for b,k in ((Qt.LeftButton,1),(Qt.MiddleButton,2),(Qt.RightButton,3)):
                if e.buttons()&b:seq.append(f"<B{k}-Motion>")
            seq.append("<Motion>")
        elif t==C.QEvent.Wheel:seq=["<MouseWheel>"]
        elif t==C.QEvent.FocusOut:seq=["<FocusOut>"]
        elif t==C.QEvent.FocusIn:seq=["<FocusIn>"]
        elif t==C.QEvent.Enter:seq=["<Enter>"]
        elif t==C.QEvent.Leave:seq=["<Leave>"]
        elif t==C.QEvent.KeyPress:
            k=e.key();key={Qt.Key_Return:"Return",Qt.Key_Enter:"Return",Qt.Key_Escape:"Escape",Qt.Key_Delete:"Delete",Qt.Key_Left:"Left",Qt.Key_Right:"Right",Qt.Key_Up:"Up",Qt.Key_Down:"Down",Qt.Key_Space:"space",Qt.Key_Backspace:"BackSpace"}.get(k,e.text() or G.QKeySequence(k).toString())
            mod=e.modifiers();prefix=("Control-" if mod&Qt.ControlModifier else "")+("Alt-" if mod&Qt.AltModifier else "")+("Shift-" if mod&Qt.ShiftModifier else "")
            if mod&Qt.ControlModifier and 65<=k<=90:key=chr(k)
            if prefix:key=key.lower() if len(key)==1 else key
            seq=[f"<{prefix}{key}>","<KeyPress>","<Key>"]
        elif t==C.QEvent.KeyRelease:seq=["<KeyRelease>"]
        if not seq:return False
        ev=w.event(e)
        targets=[w]+([w.winfo_toplevel()] if w.winfo_toplevel()!=w and t in (C.QEvent.KeyPress,C.QEvent.KeyRelease) else [])
        for target in targets:
            for key in seq:
                if target.emit(key,ev)=="break":return True
        for key in seq:
            for owner,sequence,fn in list(_GLOBAL):
                if owner.winfo_exists() and sequence==key and invoke(fn,ev)=="break":return True
        # A graphics-view mouse event is already handled by the controller.
        # Consume it before Qt propagates it to the outer view/parent.
        if pointer and w.kind=="Canvas" and any(w.bindings.get(k) for k in seq):
            if t==C.QEvent.MouseButtonPress:w.q.setFocus()
            e.accept();return True
        return False
class Widget:
    kind="Widget"
    def __init__(self,master=None,**opts):
        app();self.master=master if master is not None else ROOT;self.children=[];self.bindings={};self.protocols={};self.timers={};self.dead=False;self._destroying=False;self.opts={};self._layout=None;self._vars=[];self.name="qt"+str(next(_ids));self.q=self.make(self.master.q if self.master is not None else None)
        self.q.setObjectName(self.name);WIDGETS[self.name]=self
        if self.master:self.master.children.append(self)
        self.filter=EventFilter(self);self.q.installEventFilter(self.filter)
        # Some existing controller subclasses use "configure(event)" as a callback.
        # Invoke the actual adapter class initializer, not an application override.
        ctor=next(k for k in type(self).__mro__ if k.__module__==__name__ and "configure" in k.__dict__)
        ctor.configure(self,**opts)
    def make(self,parent):return W.QWidget(parent)
    def __str__(self):return self.name
    def event(self,e=None,**kw):
        p=C.QPoint(0,0);glob=G.QCursor.pos();state=0;delta=0;key=""
        if e is not None:
            if hasattr(e,"position"):p=e.position().toPoint()
            elif hasattr(e,"pos"):p=e.pos()
            if hasattr(e,"globalPosition"):glob=e.globalPosition().toPoint()
            elif hasattr(e,"globalPos"):glob=e.globalPos()
            if hasattr(e,"modifiers"):
                m=e.modifiers();state=(1 if m&Qt.ShiftModifier else 0)|(4 if m&Qt.ControlModifier else 0)|(8 if m&Qt.AltModifier else 0)
            if hasattr(e,"angleDelta"):delta=e.angleDelta().y()
            if hasattr(e,"text"):key=e.text()
        return types.SimpleNamespace(**dict(widget=self,x=p.x(),y=p.y(),x_root=glob.x(),y_root=glob.y(),width=self.winfo_width(),height=self.winfo_height(),state=state,delta=delta,keysym=key,char=key,num=0)|kw)
    def emit(self,key,event=None):
        for fn in list(self.bindings.get(key,{}).values()):
            if invoke(fn,event or self.event())=="break":return "break"
    def bind(self,seq,fn,add=None):
        key=str(next(_ids));d=self.bindings.setdefault(seq,{})
        if add!="+":d.clear()
        d[key]=fn;return key
    def unbind(self,seq,token=None):
        if token:self.bindings.get(seq,{}).pop(token,None)
        else:self.bindings.pop(seq,None)
    def bind_all(self,seq,fn,add=None):
        if add!="+":_GLOBAL[:]=[r for r in _GLOBAL if r[1]!=seq]
        _GLOBAL.append((self,seq,fn))
    def unbind_all(self,seq):_GLOBAL[:]=[r for r in _GLOBAL if r[1]!=seq]
    def event_generate(self,seq,**kw):return self.emit(seq,self.event(**kw))
    def link(self,var,fn):
        if var is None:return
        key=self.name+str(len(self._vars));var.observers[key]=fn;self._vars.append((var,key));fn(var.get())
    def configure(self,cnf=None,**kw):
        if isinstance(cnf,str):return self.opts.get(cnf)
        if isinstance(cnf,dict):kw={**cnf,**kw}
        self.opts.update(kw)
        q=self.q
        if "state" in kw:q.setEnabled(kw["state"]!="disabled")
        if "font" in kw and q.font()!=qfont(kw["font"]):q.setFont(qfont(kw["font"]))
        if "cursor" in kw:
            q.setCursor({"hand2":Qt.PointingHandCursor,"fleur":Qt.SizeAllCursor,"crosshair":Qt.CrossCursor,"watch":Qt.WaitCursor}.get(kw["cursor"],Qt.ArrowCursor))
        if self.kind in ("Frame","Canvas","LabelFrame","Window"):
            if "width" in kw and number(kw["width"])>0:q.setMinimumWidth(min(240,number(kw["width"]))) if self.kind!="Canvas" else None
            if "height" in kw and number(kw["height"])>0:q.setMinimumHeight(min(180,number(kw["height"]))) if self.kind!="Canvas" else None
        self.restyle()
        return None
    config=configure
    def cget(self,k):return self.opts.get(k,"")
    def __getitem__(self,k):return self.cget(k)
    def __setitem__(self,k,v):self.configure(**{k:v})
    def restyle(self):
        s=_STYLE.get(".",{}).copy();klass={"Button":"TButton","Label":"TLabel","Frame":"TFrame","Entry":"TEntry","Combobox":"TCombobox","Text":"TEntry","Treeview":"Treeview"}.get(self.kind,"")
        s.update(_STYLE.get(klass,{}));s.update(_STYLE.get(self.opts.get("style",""),{}));s.update(self.opts)
        css=[]
        bg=s.get("bg",s.get("background"));fg=s.get("fg",s.get("foreground"))
        if bg and isinstance(bg,str):css.append("background-color:"+bg)
        if fg and isinstance(fg,str):css.append("color:"+fg)
        if self.kind=="Button":
            px=pair(s.get("padx",8));py=pair(s.get("pady",4))
            css.extend(("border-radius:6px",f"padding:{max(2,py[0])}px {max(4,px[0])}px"))
            if s.get("anchor")=="w":css.append("text-align:left")
            elif s.get("anchor")=="e":css.append("text-align:right")
            if s.get("relief")=="flat" and number(s.get("bd"),0)==0:css.append("border:1px solid transparent")
            if self.kind=="Button" and "borderwidth" in s and number(s["borderwidth"])>0 and "relief" not in self.opts:css.append("border-width:1px")
        if css:
            rule="#"+self.name
            sheet=rule+" {"+";".join(css)+"}"
            if self.kind=="Button":
                maps=dict(_STYLE_MAP.get("TButton",{}));maps.update(_STYLE_MAP.get(self.opts.get("style",""),{}))
                def mapped(option,state):
                    return next((v[-1] for v in maps.get(option,()) if isinstance(v,(tuple,list)) and len(v)>=2 and state in v[:-1]),None)
                hover=s.get("activebackground") or mapped("background","active")
                hoverfg=s.get("activeforeground") or mapped("foreground","active")
                disabled=s.get("disabledforeground") or mapped("foreground","disabled")
                disabled_bg=mapped("background","disabled") if not self.opts.get("bg") else None
                if hover or hoverfg:
                    sheet+=rule+":hover:enabled {"+(";".join(([f"background-color:{hover}"] if hover else [])+([f"color:{hoverfg}"] if hoverfg else [])))+"}"
                if disabled or disabled_bg:sheet+=rule+":disabled {"+(";".join(([f"color:{disabled}"] if disabled else [])+([f"background-color:{disabled_bg}"] if disabled_bg else [])))+"}"
                if s.get("highlightcolor"):sheet+=rule+":focus {border-color:"+s["highlightcolor"]+";}"
            if self.q.styleSheet()!=sheet:self.q.setStyleSheet(sheet)
        elif self.q.styleSheet():self.q.setStyleSheet("")
        if "font" in s and self.q.font()!=qfont(s["font"]):self.q.setFont(qfont(s["font"]))
    def _manager(self,mode):
        if self._layout is None:
            self._layout=PackLayout(self.q) if mode=="pack" else W.QGridLayout(self.q)
            if mode=="pack":
                p=self.opts.get("padding",0);x=pair(p);self._layout.setContentsMargins(x[0],x[0],x[1],x[1])
            else:self._layout.setContentsMargins(0,0,0,0);self._layout.setSpacing(3)
        if mode=="pack" and not isinstance(self._layout,PackLayout):raise TclError("No mezclar pack y grid")
        return self._layout
    def pack(self,**kw):
        if self.master is None:return
        self.q.show();self.master._manager("pack").add(self,kw)
    def pack_forget(self):
        if self.master and isinstance(self.master._layout,PackLayout):self.master._layout.remove(self)
        self.q.hide()
    forget=pack_forget
    def pack_propagate(self,value=True):pass
    def grid(self,**kw):
        if self.master is None:return
        l=self.master._manager("grid");row=number(kw.get("row"));col=number(kw.get("column"));sticky=kw.get("sticky","")
        align=Qt.Alignment(0)
        if "n" in sticky and "s" not in sticky:align|=Qt.AlignTop
        if "s" in sticky and "n" not in sticky:align|=Qt.AlignBottom
        if "w" in sticky and "e" not in sticky:align|=Qt.AlignLeft
        if "e" in sticky and "w" not in sticky:align|=Qt.AlignRight
        l.addWidget(self.q,row,col,number(kw.get("rowspan"),1),number(kw.get("columnspan"),1),align);self.q.show()
    def grid_forget(self):
        if self.master and self.master._layout:self.master._layout.removeWidget(self.q)
        self.q.hide()
    grid_remove=grid_forget
    def rowconfigure(self,i,weight=0,**kw):self._manager("grid").setRowStretch(i,weight)
    grid_rowconfigure=rowconfigure
    def columnconfigure(self,i,weight=0,**kw):self._manager("grid").setColumnStretch(i,weight)
    grid_columnconfigure=columnconfigure
    def after(self,ms,fn=None,*args):
        if fn is None or self.dead:return
        token=str(next(_ids));timer=C.QTimer(self.q);timer.setSingleShot(True)
        def fire():
            self.timers.pop(token,None);timer.deleteLater()
            if not self.dead:invoke(fn,*args)
        timer.timeout.connect(fire);self.timers[token]=timer;timer.start(max(0,number(ms)));return token
    def after_idle(self,fn,*args):return self.after(0,fn,*args)
    def after_cancel(self,token):
        timer=self.timers.pop(token,None)
        if timer:timer.stop();timer.deleteLater()
    def destroy(self):
        if self.dead:return
        self._destroying=True;self.dead=True
        for k in list(self.timers):self.after_cancel(k)
        for var,key in self._vars:var.observers.pop(key,None)
        for child in list(self.children):child.destroy()
        _GLOBAL[:]=[r for r in _GLOBAL if r[0]!=self]
        if self.master:
            if self in self.master.children:self.master.children.remove(self)
            if isinstance(self.master._layout,PackLayout):self.master._layout.remove(self)
        self.q.hide();self.q.deleteLater()
    def winfo_children(self):return [w for w in self.children if not w.dead]
    def winfo_exists(self):return not self.dead
    def winfo_width(self):return self.q.width()
    def winfo_height(self):return self.q.height()
    def winfo_reqwidth(self):return max(1,self.q.sizeHint().width())
    def winfo_reqheight(self):return max(1,self.q.sizeHint().height())
    def winfo_screenwidth(self):return app().primaryScreen().availableGeometry().width()
    def winfo_screenheight(self):return app().primaryScreen().availableGeometry().height()
    def winfo_toplevel(self):
        p=self
        while p.master and not isinstance(p,Window):p=p.master
        return p
    def winfo_ismapped(self):return self.q.isVisible()
    def winfo_id(self):return int(self.q.winId())
    def winfo_visualid(self):return 0
    def winfo_pointerx(self):return G.QCursor.pos().x()
    def winfo_pointery(self):return G.QCursor.pos().y()
    def winfo_containing(self,x,y):
        obj=app().widgetAt(C.QPoint(x,y))
        while obj is not None:
            if obj.objectName() in WIDGETS:return WIDGETS[obj.objectName()]
            obj=obj.parentWidget()
    def winfo_fpixels(self,x):return app().primaryScreen().logicalDotsPerInch() if x=="1i" else float(x)
    def focus_set(self):self.q.setFocus()
    focus=focus_set
    def focus_get(self):
        obj=app().focusWidget()
        while obj is not None:
            if obj.objectName() in WIDGETS:return WIDGETS[obj.objectName()]
            obj=obj.parentWidget()
    def update(self):app().processEvents()
    def update_idletasks(self):
        # Tk's idle flush must not dispatch input, timers, or deferred deletion.
        # Re-entering those callbacks during a shell rebuild can destroy widgets
        # which are still being configured by the outer callback.
        global _IDLE_FLUSH
        if self.dead or _IDLE_FLUSH:return
        _IDLE_FLUSH=True
        try:
            for event in (C.QEvent.PolishRequest,C.QEvent.LayoutRequest,C.QEvent.UpdateRequest):
                C.QCoreApplication.sendPostedEvents(None,event)
        finally:_IDLE_FLUSH=False
    def lift(self):self.q.raise_()
    def lower(self):self.q.lower()
    def protocol(self,k,fn):self.protocols[k]=fn
    def option_add(self,*a,**kw):pass
    def instate(self,states,callback=None,*args,**kwargs):
        active=self.state()
        ok=all((name[1:] not in active) if name.startswith('!') else (name in active) for name in states)
        if callback is None:return ok
        if ok:return callback(*args,**kwargs)
    def state(self,states=None):
        if states is None:return () if self.q.isEnabled() else ("disabled",)
        for s in states:
            if s=="disabled":self.q.setEnabled(False)
            elif s=="!disabled":self.q.setEnabled(True)
    @property
    def tk(self):return self
    def call(self,*a):
        if a[:2]==("tk","scaling"):return 1
        if a and a[0] in IMAGE_REGISTRY:return IMAGE_REGISTRY[a[0]].call(*a)
        raise TclError("Operación Tcl no admitida por Qt: "+str(a[:2]))
class Window(Widget):
    kind="Window"
    def __init__(self,master=None,**kw):
        super().__init__(master,**kw)
        self.q.setWindowFlag(Qt.Dialog if self.master is not None else Qt.Window,True)
        self.q.setAttribute(Qt.WA_QuitOnClose,self.master is None)
        self.q.resize(1100,740)
        if os.name=="nt" and self.master is None:
            from desktop.win_identity import safe_bind_window
            safe_bind_window(int(self.q.winId()))
        self.q.show()
    def title(self,text=None):
        if text is None:return self.q.windowTitle()
        self.q.setWindowTitle(message(str(text)))
    def geometry(self,s=None):
        if s is None:return f"{self.q.width()}x{self.q.height()}+{self.q.x()}+{self.q.y()}"
        m=re.match(r"(\d+)x(\d+)(?:\+(-?\d+)\+(-?\d+))?",str(s))
        if m:self.q.resize(int(m[1]),int(m[2]));self.q.move(int(m[3]),int(m[4])) if m[3] else None
    def minsize(self,w,h):self.q.setMinimumSize(w,h)
    def resizable(self,w,h):self.q.setSizePolicy(W.QSizePolicy.Expanding if w else W.QSizePolicy.Fixed,W.QSizePolicy.Expanding if h else W.QSizePolicy.Fixed)
    def iconphoto(self,default,*images):
        if images:self.q.setWindowIcon(G.QIcon(images[0].pix))
    def withdraw(self):self.q.hide()
    def deiconify(self):self.q.show()
    def transient(self,parent):
        # Tk transient expresses ownership, not an implicit grab. The Qt
        # dialog is already parented to its owner at construction.
        if self.q.parentWidget() is not parent.q:
            visible=self.q.isVisible()
            self.q.setParent(parent.q,Qt.Dialog)
            self.q.setAttribute(Qt.WA_QuitOnClose,False)
            if visible:self.q.show()
    def grab_set(self):self.q.setWindowModality(Qt.ApplicationModal)
    def grab_release(self):self.q.setWindowModality(Qt.NonModal)
    def wait_window(self,w=None):
        target=w or self
        if target.dead or self.dead:return
        loop=C.QEventLoop()
        timer=C.QTimer();timer.timeout.connect(lambda:loop.quit() if target.dead or self.dead else None);timer.start(20)
        (getattr(loop,"exec",None) or loop.exec_)();timer.stop()
    def mainloop(self):return (getattr(app(),"exec",None) or app().exec_)()
    def destroy(self):
        super().destroy()
        if self is ROOT:app().quit()
class Tk(Window):
    def __init__(self,**kw):
        global ROOT
        ROOT=None;super().__init__(None,**kw);self.master=None;ROOT=self
class Toplevel(Window):pass
class GLHost(W.QWidget):
    def __init__(self,p):
        super().__init__(p)
        self.setAttribute(Qt.WA_NativeWindow,True)
        self.setAttribute(Qt.WA_NoSystemBackground,True)
        if os.name=="nt":self.setAttribute(Qt.WA_PaintOnScreen,True)
    def paintEngine(self):return None if os.name=="nt" else super().paintEngine()
class Frame(Widget):
    kind="Frame"
    def make(self,p):
        return GLHost(p) if type(self).__name__=="Viewport" and "character_core.live" in type(self).__module__ else W.QWidget(p)
class LabelFrame(Frame):
    kind="LabelFrame"
    def make(self,p):return W.QGroupBox(p)
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "text" in kw:self.q.setTitle(message(str(kw["text"])))
    config=configure
def alignment(anchor):
    a=Qt.AlignVCenter|Qt.AlignHCenter
    if anchor in ("w","nw","sw"):a=(a&~Qt.AlignHCenter)|Qt.AlignLeft
    if anchor in ("e","ne","se"):a=(a&~Qt.AlignHCenter)|Qt.AlignRight
    if anchor in ("n","nw","ne"):a=(a&~Qt.AlignVCenter)|Qt.AlignTop
    if anchor in ("s","sw","se"):a=(a&~Qt.AlignVCenter)|Qt.AlignBottom
    return a
class Label(Widget):
    kind="Label"
    def make(self,p):return W.QLabel(p)
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "text" in kw:self.q.setText(message(str(kw["text"])))
        if "textvariable" in kw:self.link(kw["textvariable"],lambda v:self.q.setText(message(str(v))))
        if "image" in kw:
            im=kw["image"]
            self.q.setPixmap(im.pix) if im else self.q.setPixmap(G.QPixmap())
            if im:self.q.setTextFormat(Qt.PlainText)
        if "anchor" in kw:self.q.setAlignment(alignment(kw["anchor"]))
        if "wraplength" in kw:self.q.setWordWrap(bool(kw["wraplength"]));self.q.setMaximumWidth(number(kw["wraplength"],16777215) or 16777215)
        if "width" in kw and number(kw["width"])>0:self.q.setMinimumWidth(min(500,number(kw["width"])*7))
    config=configure
class Button(Widget):
    kind="Button"
    def make(self,p):
        q=W.QPushButton(p);q.clicked.connect(lambda _:invoke(self.opts.get("command",lambda:None)));return q
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "text" in kw:self.q.setText(message(str(kw["text"])))
        if "image" in kw and kw["image"]:self.q.setIcon(G.QIcon(kw["image"].pix))
        if "width" in kw and number(kw["width"])>0:self.q.setMinimumWidth(min(600,number(kw["width"])*8))
    config=configure
    def invoke(self):self.q.click()
class Entry(Widget):
    kind="Entry"
    def make(self,p):
        q=W.QLineEdit(p);q.textEdited.connect(lambda v:self.opts["textvariable"].set(v) if "textvariable" in self.opts else None);return q
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "textvariable" in kw:self.link(kw["textvariable"],lambda v:self.q.setText(str(v)))
        if "width" in kw and number(kw["width"])>0:self.q.setMaximumWidth(max(80,number(kw["width"])*10+20))
        if "state" in kw:self.q.setReadOnly(kw["state"]=="readonly")
    config=configure
    def get(self):return self.q.text()
    def _set(self,text):
        self.q.setText(text)
        if "textvariable" in self.opts:self.opts["textvariable"].set(text)
    def index(self,k):
        if k=="end":return len(self.get())
        if k=="insert":return self.q.cursorPosition()
        return number(k)
    def delete(self,first,last=None):
        a=self.index(first);b=a+1 if last is None else self.index(last);self._set(self.get()[:a]+self.get()[b:])
    def insert(self,index,s):
        i=self.index(index);self._set(self.get()[:i]+str(s)+self.get()[i:])
    def icursor(self,i):self.q.setCursorPosition(self.index(i))
    def selection_range(self,first,last):self.q.setSelection(self.index(first),self.index(last)-self.index(first))
    select_range=selection_range
class Checkbutton(Widget):
    kind="Checkbutton"
    def make(self,p):
        q=W.QCheckBox(p);q.clicked.connect(self.changed);return q
    def changed(self,state):
        v=self.opts.get("variable")
        if v:v.set(self.opts.get("onvalue",True) if state else self.opts.get("offvalue",False))
        invoke(self.opts.get("command",lambda:None))
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "text" in kw:self.q.setText(message(str(kw["text"])))
        if "variable" in kw:self.link(kw["variable"],lambda v:self.q.setChecked(v==self.opts.get("onvalue",True)))
    config=configure
    def invoke(self):self.q.click()
class Combobox(Widget):
    kind="Combobox"
    def make(self,p):
        q=W.QComboBox(p);q.setEditable(True);q.activated.connect(self.activated);q.editTextChanged.connect(self.edited);return q
    def edited(self,s):
        if self.opts.get("state")!="readonly" and not self.q.signalsBlocked() and "textvariable" in self.opts:
            v=self.opts["textvariable"]
            if v.get()!=s:v.set(s)
    def activated(self,i):
        if "textvariable" in self.opts:self.opts["textvariable"].set(self.get())
        self.emit("<<ComboboxSelected>>")
    def _set(self,s):
        prev=self.q.blockSignals(True)
        try:
            idx=self.q.findData(str(s)) if self.opts.get("state")=="readonly" else self.q.findText(str(s))
            if idx<0 and not self.q.isEditable():self.q.setCurrentIndex(-1)
            elif idx<0:self.q.setEditText(str(s))
            else:self.q.setCurrentIndex(idx)
        finally:self.q.blockSignals(prev)
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        q=self.q;blocked=q.blockSignals(True)
        try:
            if "values" in kw:
                value=self.opts.get("textvariable");txt=value.get() if value else self.get()
                q.clear()
                for x in kw["values"]:
                    raw=str(x);q.addItem(tr(raw) if self.opts.get("state")=="readonly" else raw,raw)
                self._set(txt)
            if "state" in kw:q.setEditable(kw["state"]!="readonly")
            if "textvariable" in kw:self.link(kw["textvariable"],self._set)
            if "width" in kw:q.setMinimumContentsLength(min(40,number(kw["width"],15)));q.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        finally:q.blockSignals(blocked)
    config=configure
    def get(self):
        if self.opts.get("state")=="readonly" and self.q.currentIndex()>=0:
            raw=self.q.currentData()
            return self.q.currentText() if raw is None else raw
        return self.q.currentText()
    def set(self,v):
        self._set(v)
        if "textvariable" in self.opts:self.opts["textvariable"].set(v)
    def current(self,i=None):
        if i is None:return self.q.currentIndex()
        self.set(self.q.itemData(i) if self.opts.get("state")=="readonly" else self.q.itemText(i))
class Spinbox(Widget):
    kind="Entry"
    def make(self,p):
        q=W.QSpinBox(p);q.valueChanged.connect(self.changed);return q
    def changed(self,n):
        v=self.opts.get("textvariable")
        if v is not None:v.set(n)
        if self.opts.get("command"):invoke(self.opts["command"])
    def _set(self,v):
        old=self.q.blockSignals(True)
        try:self.q.setValue(number(v,self.q.value()))
        finally:self.q.blockSignals(old)
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        old=self.q.blockSignals(True)
        try:
            self.q.setRange(number(self.opts.get("from_",0)),number(self.opts.get("to",100)))
            if "increment" in kw:self.q.setSingleStep(number(kw["increment"],1))
            if "textvariable" in kw:self.link(kw["textvariable"],self._set)
            if "width" in kw:self.q.setMaximumWidth(max(65,number(kw["width"])*10+20))
        finally:self.q.blockSignals(old)
    config=configure
    def get(self):return str(self.q.value())
    def set(self,v):self.q.setValue(number(v))
class Scale(Widget):
    kind="Scale"
    def make(self,p):
        q=W.QSlider(Qt.Horizontal,p);q.setRange(0,1000);q.valueChanged.connect(self.changed);return q
    def bounds(self):return float(self.opts.get("from_",0)),float(self.opts.get("to",100))
    def changed(self,n):
        a,b=self.bounds();v=a+(b-a)*n/1000
        if self.opts.get("variable"):self.opts["variable"].set(v)
        if self.opts.get("command"):invoke(self.opts["command"],str(v))
    def _set(self,v):
        a,b=self.bounds();old=self.q.blockSignals(True);self.q.setValue(round(1000*(float(v)-a)/(b-a)) if a!=b else 0);self.q.blockSignals(old)
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if kw.get("orient")=="vertical":self.q.setOrientation(Qt.Vertical)
        if "variable" in kw:self.link(kw["variable"],self._set)
        if "value" in kw:self._set(kw["value"])
    config=configure
    def get(self):
        a,b=self.bounds();return a+(b-a)*self.q.value()/1000
    def set(self,v):
        self._set(v)
        if self.opts.get("variable"):self.opts["variable"].set(v)
        if self.opts.get("command"):invoke(self.opts["command"],str(v))
class Text(Widget):
    kind="Text"
    def make(self,p):
        q=W.QPlainTextEdit(p)
        q.verticalScrollBar().valueChanged.connect(lambda _:self._scroll("y"))
        q.horizontalScrollBar().valueChanged.connect(lambda _:self._scroll("x"))
        return q
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "height" in kw:self.q.setMinimumHeight(max(28,number(kw["height"])*16));self.q.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Expanding)
        if "wrap" in kw:self.q.setLineWrapMode(W.QPlainTextEdit.NoWrap if kw["wrap"]=="none" else W.QPlainTextEdit.WidgetWidth)
        if "state" in kw:self.q.setEnabled(True);self.q.setReadOnly(kw["state"]=="disabled")
    config=configure
    def _pos(self,k):
        t=self.q.toPlainText()
        if k in ("end","end-1c"):return len(t)
        if k=="insert":return self.q.textCursor().position()
        if isinstance(k,str) and "." in k:
            a,b=k.split(".",1);lines=t.splitlines(True)
            return sum(map(len,lines[:max(0,number(a)-1)]))+number(b)
        return number(k)
    def get(self,first="1.0",last="end"):return self.q.toPlainText()[self._pos(first):self._pos(last)]
    def delete(self,first,last=None):
        s=self.q.toPlainText();a=self._pos(first);b=self._pos(last) if last else a+1;self.q.setPlainText(s[:a]+s[b:])
    def insert(self,i,text,*tags):
        c=self.q.textCursor();c.setPosition(min(self._pos(i),len(self.q.toPlainText())));c.insertText(str(text));self.q.setTextCursor(c)
    def see(self,i):self.q.moveCursor(G.QTextCursor.End);self.q.ensureCursorVisible()
    def _bar(self,axis):return self.q.verticalScrollBar() if axis=="y" else self.q.horizontalScrollBar()
    def _scroll(self,axis):
        b=self._bar(axis);total=max(1,b.maximum()+b.pageStep())
        if self.opts.get(axis+"scrollcommand"):invoke(self.opts[axis+"scrollcommand"],b.value()/total,min(1,(b.value()+b.pageStep())/total))
    def _view(self,axis,*args):
        b=self._bar(axis);total=max(1,b.maximum()+b.pageStep())
        if args:
            if args[0]=="moveto":b.setValue(round(float(args[1])*total))
            else:b.setValue(b.value()+number(args[1])*b.singleStep())
        return b.value()/total,min(1,(b.value()+b.pageStep())/total)
    def xview(self,*a):return self._view("x",*a)
    def yview(self,*a):return self._view("y",*a)
class Progressbar(Widget):
    kind="Progressbar"
    def make(self,p):
        q=W.QProgressBar(p);q.setRange(0,100);q.setTextVisible(False);return q
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "mode" in kw and kw["mode"]=="indeterminate":self.q.setRange(0,0)
        elif "maximum" in kw:self.q.setRange(0,number(kw["maximum"],100))
        if "value" in kw:self.q.setValue(number(kw["value"]))
        if "variable" in kw:self.link(kw["variable"],lambda x:self.q.setValue(number(x)))
    config=configure
    def start(self,interval=None):self.q.setRange(0,0)
    def stop(self):self.q.setRange(0,number(self.opts.get("maximum",100),100));self.q.setValue(0)
class Scrollbar(Widget):
    kind="Scrollbar"
    def make(self,p):
        q=W.QScrollBar(Qt.Vertical,p);q.setRange(0,1000);q.valueChanged.connect(lambda n:invoke(self.opts.get("command",lambda *a:None),"moveto",n/1000));return q
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "orient" in kw:self.q.setOrientation(Qt.Horizontal if kw["orient"]=="horizontal" else Qt.Vertical)
    config=configure
    def set(self,a,b):
        q=self.q;prev=q.blockSignals(True)
        q.setPageStep(max(1,round((float(b)-float(a))*1000)));q.setRange(0,max(0,1000-q.pageStep()));q.setValue(round(float(a)*1000));q.blockSignals(prev)
class Separator(Widget):
    kind="Separator"
    def make(self,p):
        q=W.QFrame(p);q.setFrameShape(W.QFrame.HLine);q.setMinimumHeight(2);return q
class Notebook(Widget):
    kind="Notebook"
    def make(self,p):
        q=W.QTabWidget(p);q.currentChanged.connect(lambda i:self.emit("<<NotebookTabChanged>>"));self.tabs_list=[];return q
    def add(self,child,**kw):self.tabs_list.append(child);self.q.addTab(child.q,tr(str(kw.get("text",""))));child.q.show()
    def tabs(self):return tuple(str(w) for w in self.tabs_list)
    def select(self,i=None):
        if i is None:
            n=self.q.currentIndex();return str(self.tabs_list[n]) if 0<=n<len(self.tabs_list) else ""
        if isinstance(i,Widget):i=self.tabs_list.index(i)
        elif isinstance(i,str) and i in self.tabs():i=self.tabs().index(i)
        self.q.setCurrentIndex(number(i))
    def index(self,i):
        if i=="current":return self.q.currentIndex()
        if i=="end":return len(self.tabs_list)
        if isinstance(i,Widget):return self.tabs_list.index(i)
        return number(i)
    def forget(self,i):
        i=self.index(i);self.q.removeTab(i);self.tabs_list.pop(i)
class Panedwindow(Widget):
    kind="Panedwindow"
    def make(self,p):
        self.pane_list=[];q=W.QSplitter(Qt.Horizontal,p);q.setChildrenCollapsible(False);q.setHandleWidth(6);return q
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "orient" in kw:self.q.setOrientation(Qt.Vertical if kw["orient"]=="vertical" else Qt.Horizontal)
    config=configure
    def add(self,w,weight=1,**kw):
        self.pane_list.append(w);self.q.addWidget(w.q);self.q.setStretchFactor(self.q.count()-1,weight);w.q.show()
    def insert(self,i,w,weight=1,**kw):
        i=number(i);self.pane_list.insert(i,w);self.q.insertWidget(i,w.q);self.q.setStretchFactor(i,weight);w.q.show()
    def forget(self,w):
        if isinstance(w,str):w=WIDGETS[w]
        if w in self.pane_list:self.pane_list.remove(w);w.q.hide();w.q.setParent(None)
    def panes(self):return tuple(str(w) for w in self.pane_list)
    def sashpos(self,i,pos=None):
        sizes=self.q.sizes()
        if i>=len(sizes)-1:return 0
        current=sum(sizes[:i+1])+self.q.handleWidth()*i
        if pos is None:return current
        delta=number(pos)-current;sizes[i]=max(1,sizes[i]+delta);sizes[i+1]=max(1,sizes[i+1]-delta);self.q.setSizes(sizes);return pos
    def bind(self,seq,fn,add=None):
        token=super().bind(seq,fn,add)
        if seq=="<ButtonRelease-1>":
            self.q.splitterMoved.connect(lambda *a:self.emit(seq))
        return token
class Treeview(Widget):
    kind="Treeview"
    def make(self,p):
        self.nodes={};self.columns=[];self.headings={};self.colattrs={};self.tags={};self._selected_event=False
        q=W.QTreeWidget(p);q.setRootIsDecorated(False);q.setAlternatingRowColors(False);q.setSelectionMode(W.QAbstractItemView.ExtendedSelection);q.setUniformRowHeights(True);q.itemSelectionChanged.connect(self._changed)
        q.header().sectionClicked.connect(lambda i:invoke(self.headings.get(self.columns[i],{}).get("command",lambda:None)) if i<len(self.columns) else None)
        q.verticalScrollBar().valueChanged.connect(lambda _:self._scroll("y"));q.horizontalScrollBar().valueChanged.connect(lambda _:self._scroll("x"))
        q.viewport().setMouseTracking(True)
        return q
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.q.viewport().installEventFilter(self.filter)
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "columns" in kw or "show" in kw:
            cols=self.opts.get("columns",());show=self.opts.get("show","tree headings")
            self.columns=(["#0"] if "tree" in show else [])+list(cols);self.q.setColumnCount(max(1,len(self.columns)));self.q.setHeaderLabels([str(x) if x!="#0" else "" for x in self.columns]);self.q.setRootIsDecorated("#0" in self.columns)
        if "selectmode" in kw:self.q.setSelectionMode(W.QAbstractItemView.SingleSelection if kw["selectmode"]=="browse" else W.QAbstractItemView.NoSelection if kw["selectmode"]=="none" else W.QAbstractItemView.ExtendedSelection)
        if "height" in kw:self.q.setMinimumHeight(min(200,max(40,number(kw["height"])*22)))
    config=configure
    def heading(self,k,**kw):
        self.headings.setdefault(k,{}).update(kw)
        if k in self.columns and "text" in kw:self.q.headerItem().setText(self.columns.index(k),tr(str(kw["text"])))
    def column(self,k,**kw):
        self.colattrs.setdefault(k,{}).update(kw)
        if k in self.columns:
            i=self.columns.index(k)
            if "width" in kw:self.q.setColumnWidth(i,max(20,number(kw["width"])))
    def insert(self,parent,index,iid=None,**kw):
        iid=str(iid or next(_ids))
        if iid in self.nodes:raise TclError("ID duplicado "+iid)
        item=W.QTreeWidgetItem();item.setData(0,Qt.UserRole,iid)
        self.nodes[iid]=(item,dict(kw))
        par=self.nodes[parent][0] if parent in self.nodes else None
        if par is not None:par.addChild(item) if index=="end" else par.insertChild(number(index),item)
        else:self.q.addTopLevelItem(item) if index=="end" else self.q.insertTopLevelItem(number(index),item)
        self.item(iid,**kw);return iid
    def item(self,iid,option=None,**kw):
        item,info=self.nodes[iid];info.update(kw)
        if kw:
            vals=list(info.get("values",()))
            if "#0" in self.columns:vals.insert(0,info.get("text",""))
            for i,v in enumerate(vals[:len(self.columns)]):item.setText(i,str(v))
            if "open" in kw:item.setExpanded(bool(kw["open"]))
            for t in info.get("tags",()):
                for i in range(len(self.columns)):
                    style=self.tags.get(t,{})
                    if style.get("foreground"):item.setForeground(i,G.QBrush(G.QColor(style["foreground"])))
                    if style.get("background"):item.setBackground(i,G.QBrush(G.QColor(style["background"])))
        return info.get(option,"") if option else {**info,"values":tuple(info.get("values",()))}
    def tag_configure(self,t,**kw):self.tags.setdefault(t,{}).update(kw)
    def get_children(self,parent=""):
        p=self.nodes[parent][0] if parent else self.q.invisibleRootItem()
        return tuple(p.child(i).data(0,Qt.UserRole) for i in range(p.childCount()))
    def exists(self,iid):return iid in self.nodes
    def delete(self,*ids):
        ids=flat(ids)
        b=self.q.blockSignals(True)
        try:
            for iid in ids:
                if iid not in self.nodes:continue
                for kid in self.get_children(iid):self.delete(kid)
                item,_=self.nodes.pop(iid);p=item.parent() or self.q.invisibleRootItem();p.removeChild(item)
        finally:self.q.blockSignals(b)
    def selection(self):return tuple(i.data(0,Qt.UserRole) for i in self.q.selectedItems())
    def selection_set(self,*ids):
        ids=flat(ids);before=set(self.selection());b=self.q.blockSignals(True)
        try:
            self.q.clearSelection()
            for key in ids:
                if key in self.nodes:self.nodes[key][0].setSelected(True)
        finally:self.q.blockSignals(b)
        if before!=set(self.selection()):self.after_idle(self._changed)
    def _changed(self):self.emit("<<TreeviewSelect>>")
    def identify_row(self,y):
        i=self.q.itemAt(4,number(y));return i.data(0,Qt.UserRole) if i else ""
    def focus(self,iid=None):
        if iid is not None:self.q.setCurrentItem(self.nodes[iid][0])
        i=self.q.currentItem();return i.data(0,Qt.UserRole) if i else ""
    def see(self,iid):self.q.scrollToItem(self.nodes[iid][0])
    def _bar(self,axis):return self.q.verticalScrollBar() if axis=="y" else self.q.horizontalScrollBar()
    def _scroll(self,axis):
        b=self._bar(axis);total=b.maximum()+b.pageStep()
        if self.opts.get(axis+"scrollcommand"):invoke(self.opts[axis+"scrollcommand"],b.value()/max(1,total),min(1,(b.value()+b.pageStep())/max(1,total)))
    def _view(self,axis,*args):
        b=self._bar(axis);total=b.maximum()+b.pageStep()
        if args:
            if args[0]=="moveto":b.setValue(round(float(args[1])*total))
            else:b.setValue(b.value()+number(args[1])*b.singleStep())
        return b.value()/max(1,total),min(1,(b.value()+b.pageStep())/max(1,total))
    def xview(self,*args):return self._view("x",*args)
    def yview(self,*args):return self._view("y",*args)
class Listbox(Widget):
    kind="Listbox"
    def make(self,p):
        q=W.QListWidget(p);q.itemSelectionChanged.connect(lambda:self.emit("<<ListboxSelect>>"));return q
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "height" in kw:self.q.setMinimumHeight(number(kw["height"])*18)
    config=configure
    def insert(self,index,*items):
        if index=="end":self.q.addItems([str(x) for x in items])
        else:
            for i,x in enumerate(items):self.q.insertItem(number(index)+i,str(x))
    def delete(self,first,last=None):
        a=number(first);b=self.q.count()-1 if last=="end" else number(last,a)
        for i in range(b,a-1,-1):self.q.takeItem(i)
    def curselection(self):return tuple(self.q.row(i) for i in self.q.selectedItems())
    def selection_set(self,i,last=None):
        for j in range(number(i),number(last,number(i))+1):
            if self.q.item(j):self.q.item(j).setSelected(True)
    def get(self,i):return self.q.item(i).text()
class PhotoImage:
    def __init__(self,master=None,file=None,data=None,format=None,width=0,height=0,image=None,**kw):
        app();self.name="img"+str(next(_ids));IMAGE_REGISTRY[self.name]=self
        if image is not None:
            import io
            out=io.BytesIO();image.save(out,format="PNG");data=out.getvalue()
        im=G.QImage()
        if file or data is not None:
            if isinstance(data,str):
                try:data=base64.b64decode(data)
                except Exception:data=data.encode()
            if format and format.lower().startswith("gif"):
                reader=G.QImageReader(str(file)) if file else G.QImageReader()
                buf=None
                if not file:
                    buf=C.QBuffer();buf.setData(C.QByteArray(bytes(data)));buf.open(C.QIODevice.ReadOnly);reader.setDevice(buf)
                i=number(str(format).split()[-1]) if "-index" in str(format) else 0
                for _ in range(i+1):
                    im=reader.read()
                    if im.isNull():raise TclError("Fin GIF")
            elif file:im.load(str(file))
            else:
                im.loadFromData(bytes(data))
                if im.isNull():
                    try:im.loadFromData(base64.b64decode(data))
                    except Exception:pass
            if im.isNull():raise TclError("Imagen inválida")
        else:
            im=G.QImage(max(1,number(width,1)),max(1,number(height,1)),G.QImage.Format_ARGB32);im.fill(Qt.transparent)
        self.pix=G.QPixmap.fromImage(im)
    def __str__(self):return self.name
    @property
    def tk(self):return self
    def width(self):return self.pix.width()
    def height(self):return self.pix.height()
    def subsample(self,x,y=None):
        out=PhotoImage();out.pix=self.pix.scaled(max(1,self.width()//max(1,x)),max(1,self.height()//max(1,y or x)),Qt.IgnoreAspectRatio,Qt.SmoothTransformation);return out
    def zoom(self,x,y=None):
        out=PhotoImage();out.pix=self.pix.scaled(self.width()*x,self.height()*(y or x));return out
    def call(self,*args):
        if len(args)>1 and args[1]=="data":
            fmt="PPM" if "ppm" in args else "PNG"
            buf=C.QBuffer();buf.open(C.QIODevice.WriteOnly);self.pix.toImage().save(buf,fmt);return bytes(buf.data())
        raise TclError("Comando de imagen no admitido")
    def write(self,path,format="png"):self.pix.save(str(path),format.upper())
    def put(self,color,to=None):
        painter=G.QPainter(self.pix);coords=to or (0,0,self.width(),self.height());x,y,r,b=coords;painter.fillRect(x,y,r-x,b-y,G.QColor(color));painter.end()
def pil_photo(image=None,master=None,**kw):return PhotoImage(master=master,image=image,**kw)
def _coords(args):
    if len(args)==1:
        try:args=tuple(args[0])
        except TypeError:pass
    if args and isinstance(args[0],(tuple,list)):
        args=tuple(v for p in args for v in p)
    return tuple(float(v) for v in args)
def pen(color,width=1,dash=None):
    if not color:return G.QPen(Qt.NoPen)
    p=G.QPen(G.QColor(str(color)));p.setWidthF(float(width));p.setCapStyle(Qt.RoundCap);p.setJoinStyle(Qt.RoundJoin)
    if dash:
        try:p.setDashPattern([float(v) for v in dash])
        except (TypeError,ValueError):p.setStyle(Qt.DashLine)
    return p
def brush(color):return G.QBrush(G.QColor(str(color))) if color else G.QBrush(Qt.NoBrush)
class Canvas(Widget):
    kind="Canvas"
    def make(self,p):
        self._qt_items={};self._qt_order=[];self._scrollregion=None;self._qt_size=(1,1)
        q=W.QGraphicsView(p);self._qscene=W.QGraphicsScene(q);q.setScene(self._qscene);q.setAlignment(Qt.AlignLeft|Qt.AlignTop);q.setFrameShape(W.QFrame.NoFrame);q.setRenderHint(G.QPainter.Antialiasing);q.setRenderHint(G.QPainter.SmoothPixmapTransform)
        q.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);q.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff);q.setMouseTracking(True);q.viewport().setMouseTracking(True)
        q.verticalScrollBar().valueChanged.connect(lambda _:self._scroll("y"));q.horizontalScrollBar().valueChanged.connect(lambda _:self._scroll("x"))
        return q
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.q.viewport().installEventFilter(self.filter)
        self.q.setMinimumSize(12,12)
    def configure(self,cnf=None,**kw):
        super().configure(cnf,**kw)
        if "bg" in kw or "background" in kw:self._qscene.setBackgroundBrush(brush(kw.get("bg",kw.get("background"))))
        if "scrollregion" in kw:
            reg=kw["scrollregion"]
            if reg:self._scrollregion=tuple(reg);self._region()
        if "width" in kw or "height" in kw:
            # Canvas preferred dimensions, not a forced maximum.
            w=number(self.opts.get("width"),150);h=number(self.opts.get("height"),90)
            self._qt_size=(w,h);self.q.resize(w,h);self.q.setMinimumSize(min(w,70),min(h,40))
            if w<=64 and h<=64:self.q.setFixedSize(w,h)
    config=configure
    def _region(self):
        if self.dead:return
        if self._scrollregion:
            a,b,c,d=self._scrollregion;r=C.QRectF(a,b,max(c-a,self.q.viewport().width()),max(d-b,self.q.viewport().height()))
        else:r=C.QRectF(0,0,max(1,self.q.viewport().width()),max(1,self.q.viewport().height()))
        if self._qscene.sceneRect()!=r:self._qscene.setSceneRect(r)
    def winfo_width(self):return self.q.viewport().width()
    def winfo_height(self):return self.q.viewport().height()
    def winfo_id(self):
        return int(self.q.viewport().winId())
    def native_gl(self,enabled):
        if os.name=="nt":
            v=self.q.viewport()
            v.setAttribute(Qt.WA_NativeWindow,True)
            v.setAttribute(Qt.WA_NoSystemBackground,bool(enabled))
            v.setAttribute(Qt.WA_PaintOnScreen,bool(enabled))
            v.setUpdatesEnabled(not enabled)
    def winfo_reqwidth(self):return self._qt_size[0]
    def winfo_reqheight(self):return self._qt_size[1]
    def _rect(self,co):return C.QRectF(co[0],co[1],co[2]-co[0],co[3]-co[1]).normalized()
    def _anchor(self,item,co,kw):
        r=item.boundingRect();a=kw.get("anchor","center");x=0 if a in ("w","nw","sw") else r.width() if a in ("e","ne","se") else r.width()/2;y=0 if a in ("n","nw","ne") else r.height() if a in ("s","sw","se") else r.height()/2;item.setPos(co[0]-x,co[1]-y)
    def _new(self,kind,args,kw):
        co=_coords(args)
        if kind=="rectangle" or kind=="oval":
            item=W.QGraphicsRectItem(self._rect(co)) if kind=="rectangle" else W.QGraphicsEllipseItem(self._rect(co));item.setPen(pen(kw.get("outline","black"),kw.get("width",1),kw.get("dash")));item.setBrush(brush(kw.get("fill")))
        elif kind=="line" or kind=="polygon":
            pts=[C.QPointF(co[i],co[i+1]) for i in range(0,len(co)-1,2)]
            if kind=="line":
                path=G.QPainterPath()
                if pts:
                    path.moveTo(pts[0])
                    for point in pts[1:]:path.lineTo(point)
                item=W.QGraphicsPathItem(path);item.setPen(pen(kw.get("fill","black"),kw.get("width",1),kw.get("dash")))
            else:item=W.QGraphicsPolygonItem(G.QPolygonF(pts));item.setPen(pen(kw.get("outline"),kw.get("width",1),kw.get("dash")));item.setBrush(brush(kw.get("fill")))
        elif kind=="text":
            item=W.QGraphicsTextItem(message(str(kw.get("text",""))));item.document().setDocumentMargin(0);item.setFont(qfont(kw.get("font")));item.setDefaultTextColor(G.QColor(kw.get("fill","black")));item.setTextWidth(number(kw.get("width"),-1) or -1);self._anchor(item,co,kw)
        elif kind=="image":
            im=kw.get("image");item=W.QGraphicsPixmapItem(im.pix if im else G.QPixmap());self._anchor(item,co,kw)
        elif kind=="window":
            child=kw["window"]
            # Never show a detached QWidget as a native top-level window:
            # the HUD rebuilds proxies on input, which otherwise steals focus.
            child.q.hide();child.q.setParent(None);child.q.setAttribute(Qt.WA_QuitOnClose,False)
            item=W.QGraphicsProxyWidget();item.setWidget(child.q)
            size=child.q.sizeHint();item.resize(number(kw.get("width"),max(1,size.width())),number(kw.get("height"),max(1,size.height())));self._anchor(item,co,kw)
        else:raise TclError("Canvas: "+kind)
        id=next(_ids);self._qt_items[id]=(item,kind,co,dict(kw));self._qt_order.append(id);self._qscene.addItem(item);item.setZValue(len(self._qt_order));item.setVisible(kw.get("state")!="hidden")
        if kind=="window" and kw.get("state")!="hidden":kw["window"].q.show()
        return id
    def create_rectangle(self,*args,**kw):return self._new("rectangle",args,kw)
    def create_oval(self,*args,**kw):return self._new("oval",args,kw)
    def create_line(self,*args,**kw):return self._new("line",args,kw)
    def create_polygon(self,*args,**kw):return self._new("polygon",args,kw)
    def create_text(self,*args,**kw):return self._new("text",args,kw)
    def create_image(self,*args,**kw):return self._new("image",args,kw)
    def create_window(self,*args,**kw):return self._new("window",args,kw)
    def _find(self,k):
        if k=="all":return list(self._qt_order)
        if isinstance(k,int):return [k] if k in self._qt_items else []
        return [i for i in self._qt_order if k in self._tags(self._qt_items[i][3].get("tags",()))]
    @staticmethod
    def _tags(x):return tuple(x.split()) if isinstance(x,str) else tuple(x)
    def find_all(self):return tuple(self._qt_order)
    def find_withtag(self,k):return tuple(self._find(k))
    def delete(self,*tags):
        for tag in tags:
            for i in self._find(tag):
                item,kind,co,kw=self._qt_items.pop(i)
                if kind=="window":
                    child=kw["window"]
                    try:child.q.hide();item.setWidget(None);child.q.hide();child.q.setParent(self.q)
                    except RuntimeError:pass
                self._qscene.removeItem(item);self._qt_order.remove(i)
    def coords(self,k,*args):
        ids=self._find(k)
        if not ids:return []
        if not args:return list(self._qt_items[ids[0]][2])
        new=_coords(args)
        for i in ids:
            item,kind,co,kw=self._qt_items[i]
            self._qt_items[i]=(item,kind,new,kw)
            if kind in ("text","image","window"):self._anchor(item,new,kw)
            elif kind in ("rectangle","oval"):item.setRect(self._rect(new))
            elif kind=="line":
                pp=G.QPainterPath()
                if len(new)>=2:
                    pp.moveTo(new[0],new[1])
                    for a in range(2,len(new)-1,2):pp.lineTo(new[a],new[a+1])
                item.setPath(pp)
            elif kind=="polygon":item.setPolygon(G.QPolygonF([C.QPointF(new[j],new[j+1]) for j in range(0,len(new)-1,2)]))
    def itemconfigure(self,k,**opts):
        for i in self._find(k):
            item,kind,co,kw=self._qt_items[i];kw.update(opts)
            if kind=="image" and "image" in opts:item.setPixmap(opts["image"].pix);self._anchor(item,co,kw)
            if kind=="text":
                if "text" in opts:item.setPlainText(message(str(opts["text"])))
                if "fill" in opts:item.setDefaultTextColor(G.QColor(opts["fill"]))
                self._anchor(item,co,kw)
            if kind=="window":
                if "width" in opts or "height" in opts:item.resize(number(kw.get("width"),int(item.size().width())),number(kw.get("height"),int(item.size().height())));self._anchor(item,co,kw)
            if kind=="line" and any(k in opts for k in ("fill","width","dash")):item.setPen(pen(kw.get("fill","black"),kw.get("width",1),kw.get("dash")))
            if kind in ("rectangle","oval","polygon"):
                if any(k in opts for k in ("outline","width","dash")):item.setPen(pen(kw.get("outline"),kw.get("width",1),kw.get("dash")))
                if "fill" in opts:item.setBrush(brush(kw.get("fill")))
            if "state" in opts:item.setVisible(opts["state"]!="hidden")
    itemconfig=itemconfigure
    def bbox(self,k="all"):
        ids=self._find(k)
        if not ids:return None
        r=self._qt_items[ids[0]][0].sceneBoundingRect()
        for i in ids[1:]:r=r.united(self._qt_items[i][0].sceneBoundingRect())
        return (math.floor(r.left()),math.floor(r.top()),math.ceil(r.right()),math.ceil(r.bottom()))
    def _z(self):
        for n,i in enumerate(self._qt_order):self._qt_items[i][0].setZValue(n)
    def tag_raise(self,k,above=None):
        ids=self._find(k);self._qt_order=[i for i in self._qt_order if i not in ids];n=len(self._qt_order)
        if above is not None:
            a=self._find(above);n=max([self._qt_order.index(i)+1 for i in a if i in self._qt_order]+[0])
        self._qt_order[n:n]=ids;self._z()
    def tag_lower(self,k,below=None):
        ids=self._find(k);self._qt_order=[i for i in self._qt_order if i not in ids];n=0
        if below is not None:
            a=self._find(below);n=min([self._qt_order.index(i) for i in a if i in self._qt_order]+[len(self._qt_order)])
        self._qt_order[n:n]=ids;self._z()
    def canvasx(self,x):return self.q.mapToScene(C.QPoint(number(x),0)).x()
    def canvasy(self,y):return self.q.mapToScene(C.QPoint(0,number(y))).y()
    def _bar(self,axis):return self.q.verticalScrollBar() if axis=="y" else self.q.horizontalScrollBar()
    def _view(self,axis,*args):
        bar=self._bar(axis);total=max(1,bar.maximum()-bar.minimum()+bar.pageStep())
        if args:
            if args[0]=="moveto":bar.setValue(bar.minimum()+round(float(args[1])*total))
            elif args[0]=="scroll":bar.setValue(bar.value()+number(args[1])*(bar.pageStep() if args[2]=="pages" else 36))
        start=(bar.value()-bar.minimum())/total;return start,min(1,start+bar.pageStep()/total)
    def _scroll(self,axis):
        if self.opts.get(axis+"scrollcommand"):invoke(self.opts[axis+"scrollcommand"],*self._view(axis))
    def xview(self,*a):return self._view("x",*a)
    def yview(self,*a):return self._view("y",*a)
    def yview_moveto(self,v):return self.yview("moveto",v)
    def xview_moveto(self,v):return self.xview("moveto",v)
    def yview_scroll(self,n,kind):return self.yview("scroll",n,kind)
    def xview_scroll(self,n,kind):return self.xview("scroll",n,kind)
    def destroy(self):
        # Detach embedded controls before Qt deletes their proxy.
        self.delete("all");super().destroy()
class Menu(Widget):
    kind="Menu"
    def make(self,p):return W.QMenu(p)
    def add_command(self,label,command,**kw):self.q.addAction(tr(str(label)),lambda:invoke(command))
    def add_separator(self):self.q.addSeparator()
    def tk_popup(self,x,y):self.q.popup(C.QPoint(number(x),number(y)))
    def grab_release(self):pass
class Style:
    def __init__(self,master=None):self.master=master
    def theme_use(self,name=None):return "Fusion"
    def configure(self,k,**kw):_STYLE.setdefault(k,{}).update(kw);return _STYLE[k]
    def map(self,k,**kw):_STYLE_MAP.setdefault(k,{}).update(kw)
_localize_message=message
def _parent(kw):return kw.get("parent").q if kw.get("parent") is not None else ROOT.q if ROOT and ROOT.winfo_exists() else None
def _filter(filetypes):
    if not filetypes:return tr("Todos")+" (*)"
    return ";;".join(str(tr(label))+" ("+" ".join(pattern if isinstance(pattern,(list,tuple)) else str(pattern).split())+")" for label,pattern in filetypes)
def askopenfilename(**kw):return W.QFileDialog.getOpenFileName(_parent(kw),tr(kw.get("title","Abrir archivo")),kw.get("initialdir",""),_filter(kw.get("filetypes")))[0]
def askopenfilenames(**kw):return tuple(W.QFileDialog.getOpenFileNames(_parent(kw),tr(kw.get("title","Abrir archivos")),kw.get("initialdir",""),_filter(kw.get("filetypes")))[0])
def asksaveasfilename(**kw):
    initial=str(Path(kw.get("initialdir") or ".")/kw.get("initialfile",""))
    path=W.QFileDialog.getSaveFileName(_parent(kw),tr(kw.get("title","Guardar")),initial,_filter(kw.get("filetypes")))[0]
    if path and kw.get("defaultextension") and not Path(path).suffix:path+=kw["defaultextension"]
    return path
def askdirectory(**kw):return W.QFileDialog.getExistingDirectory(_parent(kw),tr(kw.get("title","Seleccionar carpeta")),kw.get("initialdir",""))
def askstring(title,prompt,**kw):
    s,ok=W.QInputDialog.getText(_parent(kw),tr(title),message(prompt),W.QLineEdit.Normal,str(kw.get("initialvalue") or ""));return s if ok else None
def askinteger(title,prompt,**kw):
    n,ok=W.QInputDialog.getInt(_parent(kw),tr(title),message(prompt),number(kw.get("initialvalue"),0),number(kw.get("minvalue"),-2147483647),number(kw.get("maxvalue"),2147483647));return n if ok else None
def askfloat(title,prompt,**kw):
    n,ok=W.QInputDialog.getDouble(_parent(kw),tr(title),message(prompt),float(kw.get("initialvalue") or 0),float(kw.get("minvalue",-1e12)),float(kw.get("maxvalue",1e12)),8);return n if ok else None
def askcolor(color=None,**kw):
    c=W.QColorDialog.getColor(G.QColor(color or kw.get("initialcolor") or "#ffffff"),_parent(kw),tr(kw.get("title","Elegir color")));return ((c.red(),c.green(),c.blue()),c.name()) if c.isValid() else (None,None)
def showinfo(title,message,**kw):return W.QMessageBox.information(_parent(kw),tr(title),_localize_message(message))
def showwarning(title,message,**kw):return W.QMessageBox.warning(_parent(kw),tr(title),_localize_message(message))
def showerror(title,message,**kw):return W.QMessageBox.critical(_parent(kw),tr(title),_localize_message(message))
def askyesno(title,message,**kw):return W.QMessageBox.question(_parent(kw),tr(title),_localize_message(message),W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)==W.QMessageBox.Yes
def askyesnocancel(title,message,**kw):
    r=W.QMessageBox.question(_parent(kw),tr(title),_localize_message(message),W.QMessageBox.Yes|W.QMessageBox.No|W.QMessageBox.Cancel,W.QMessageBox.Cancel);return None if r==W.QMessageBox.Cancel else r==W.QMessageBox.Yes
def install():
    """Explicit process-local import adapter. No system Python modifications."""
    # Import PIL's real ImageTk before replacing Tk. Adapt only photo construction.
    try:
        from PIL import ImageTk
        ImageTk.PhotoImage=pil_photo
    except ImportError:pass
    def module(name,items):
        mod=types.ModuleType(name);mod.__dict__.update(items);sys.modules[name]=mod;return mod
    controls={k:v for k,v in globals().items() if k in ("Tk","Toplevel","Frame","LabelFrame","Label","Button","Entry","Checkbutton","Combobox","Spinbox","Scale","Text","Progressbar","Scrollbar","Separator","Notebook","Panedwindow","Treeview","Listbox","Canvas","Menu","PhotoImage","StringVar","BooleanVar","IntVar","DoubleVar","TclError","Widget")}
    tk=module("tkinter",{**controls,"END":"end","BOTH":"both","LEFT":"left","RIGHT":"right","TOP":"top","BOTTOM":"bottom","VERTICAL":"vertical","HORIZONTAL":"horizontal","NORMAL":"normal","DISABLED":"disabled","__path__":[],"TkVersion":8.6,"Misc":Widget,"BaseWidget":Widget,"_DV_QT":True,"apply_theme":apply_theme})
    ttk=module("tkinter.ttk",{**controls,"Style":Style,"Labelframe":LabelFrame,"PanedWindow":Panedwindow})
    children={"ttk":ttk,"font":module("tkinter.font",{"Font":Font,"nametofont":nametofont}),"filedialog":module("tkinter.filedialog",{k:globals()[k] for k in ("askopenfilename","askopenfilenames","asksaveasfilename","askdirectory")}),"messagebox":module("tkinter.messagebox",{k:globals()[k] for k in ("showinfo","showwarning","showerror","askyesno","askyesnocancel")}),"simpledialog":module("tkinter.simpledialog",{k:globals()[k] for k in ("askstring","askinteger","askfloat")}),"colorchooser":module("tkinter.colorchooser",{"askcolor":askcolor}),"scrolledtext":module("tkinter.scrolledtext",{"ScrolledText":Text})}
    tk.__dict__.update(children)
    return tk
