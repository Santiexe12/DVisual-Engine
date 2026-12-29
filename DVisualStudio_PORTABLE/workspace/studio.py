"""W3 shared desktop appearance. Only UI state; never changes project or render data."""
from __future__ import annotations
import json, os, tempfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk, font as tkfont
from .model import Store, THEMES
from .media import photo
from .palette import studio_colors,contrast,readable,mix

ROOT=Path(__file__).resolve().parents[1]
NAMES={'voice':'Voice','npc':'NPC Drawer','folder_optimizer':'Folder Optimizer','character':'Character','motion':'Motion','animation':'Animation','facial':'Facial','optimization':'Optimization','asset':'Asset'}
DESCRIPTIONS={'voice':'SÍNTESIS Y DIÁLOGOS','npc':'RUTAS Y POBLACIÓN','folder_optimizer':'ORGANIZACIÓN DE ARCHIVOS','character':'PERSONAJES Y MATERIALES','motion':'CAPTURA Y RECONSTRUCCIÓN','animation':'EDICIÓN Y TRANSFERENCIA','facial':'EXPRESIONES Y VOZ','optimization':'GEOMETRÍA Y RECURSOS','asset':'BIBLIOTECA Y RECURSOS'}

class StudioLook:
    def __init__(self,key,home=None):
        self.key=key
        self.home=Path(home) if home is not None else Path(os.environ.get('LOCALAPPDATA',Path.home()))/'DVisualDesktop'
        self.reload()
    def reload(self):
        self.store=Store(self.home/'workspace.json');self.layout=self.store.state['layout'];self.theme=self.store.state['theme']
        accent=self.layout['tiles'][self.key]['accent'] or self.layout['accent']
        self.c=studio_colors(THEMES[self.theme],self.key,accent)
    def font(self,size=10,weight='normal'):
        return (self.layout['font'],max(8,round(size*self.layout['font_scale']/100)),weight)
    def style(self,root,frame_role='bg'):
        c=self.c;
        if getattr(tk,"_DV_QT",False):tk.apply_theme(c,self.font())
        s=ttk.Style(root);s.theme_use('clam');base=c[frame_role]
        root.configure(bg=c['bg'])
        for name in ('TkDefaultFont','TkTextFont','TkMenuFont','TkHeadingFont','TkCaptionFont','TkSmallCaptionFont','TkIconFont','TkTooltipFont'):
            try:
                f=tkfont.nametofont(name,root=root);f.configure(family=self.layout['font'],size=self.font(10)[1])
            except tk.TclError:pass
        root.option_add('*TCombobox*Listbox.background',c['panel']);root.option_add('*TCombobox*Listbox.foreground',c['text']);root.option_add('*TCombobox*Listbox.selectBackground',c['active']);root.option_add('*TCombobox*Listbox.selectForeground',c['text'])
        s.configure('.',font=self.font(),background=base,foreground=c['text'],fieldbackground=c['panel'],bordercolor=c['border'],lightcolor=c['border'],darkcolor=c['border'],troughcolor=c['bg'],selectbackground=c['active'],selectforeground=c['text'],insertcolor=c['text'],arrowcolor=c['muted'])
        for name in ('TFrame','TLabel','TCheckbutton','TRadiobutton','TLabelframe','TLabelframe.Label'):
            s.configure(name,background=base,foreground=c['text'])
        s.configure('Panel.TFrame',background=c['panel']);s.configure('Muted.TLabel',background=base,foreground=c['muted'],font=self.font(9));s.configure('Title.TLabel',background=base,foreground=c['text'],font=self.font(16,'bold'))
        for name in ('Section.TLabel','Header.TLabel'):s.configure(name,background=base,foreground=c['text'],font=self.font(12,'bold'))
        s.configure('TButton',background=c['panel_hover'],foreground=c['text'],padding=(8,4),borderwidth=1,relief='flat',font=self.font(10,'bold'))
        s.map('TButton',background=[('disabled',c['panel']),('pressed',c['active']),('active',c['active'])],foreground=[('disabled',c['muted']),('!disabled',c['text'])],bordercolor=[('focus',c['accent'])])
        s.configure('Accent.TButton',background=c['button'],foreground=c['on_button'],padding=(9,4),borderwidth=1,font=self.font(10,'bold'))
        s.map('Accent.TButton',background=[('disabled',c['panel']),('active',c['button_hover'])],foreground=[('disabled',c['muted']),('active',contrast(c['button_hover'])),('!disabled',c['on_button'])],bordercolor=[('focus',c['accent'])])
        for name in ('TEntry','TCombobox','TSpinbox'):
            s.configure(name,fieldbackground=c['panel'],background=c['panel_hover'],foreground=c['text'],padding=4)
            s.map(name,fieldbackground=[('disabled',c['bg']),('readonly',c['panel'])],foreground=[('disabled',c['muted']),('readonly',c['text'])],bordercolor=[('focus',c['accent'])])
        s.configure('TNotebook',background=c['bg'],borderwidth=0,tabmargins=(0,2,0,0));s.configure('TNotebook.Tab',background=c['panel'],foreground=c['muted'],padding=(10,5))
        s.map('TNotebook.Tab',background=[('selected',c['active']),('active',c['active'])],foreground=[('selected',c['text']),('active',c['text'])])
        s.configure('Treeview',background=c['panel'],fieldbackground=c['panel'],foreground=c['text'],rowheight=max(22,round(27*self.layout['font_scale']/100)),borderwidth=0)
        s.configure('Treeview.Heading',background=c['sidebar'],foreground=c['muted'],padding=(5,6),font=self.font(9,'bold'));s.map('Treeview',background=[('selected',c['active'])],foreground=[('selected',c['text'])]);s.map('Treeview.Heading',background=[('active',c['panel_hover'])])
        for orient in ('Horizontal','Vertical'):
            s.configure(orient+'.TScrollbar',background=c['panel_hover'],troughcolor=c['bg'],arrowcolor=c['muted'],bordercolor=c['bg'])
            s.configure(orient+'.TProgressbar',background=c['accent'],troughcolor=c['panel'])
            s.configure(orient+'.TScale',background=c['panel_hover'],troughcolor=c['bg'])
            s.configure(orient+'.TPanedwindow',background=c['border'],sashthickness=6)
        s.configure('Sash',sashthickness=6,background=c['border'])
        try:
            logo=tk.PhotoImage(master=root,file=str(ROOT/'desktop/DVisual_Logo_128.png'));root.iconphoto(False,logo);root._dv_window_icon=logo
        except (OSError,tk.TclError):pass
    def brand(self,parent):
        """Consistent studio identity with help independent of the command shelf."""
        c=self.c;box=tk.Frame(parent,bg=c['sidebar'],padx=7,pady=3)
        tk.Frame(box,bg=c['accent'],width=3).pack(side='left',fill='y',padx=(0,8))
        icon=self.layout['tiles'][self.key]['icon']
        try:
            img=photo(box,self.store.assets.path(icon),30,30) if icon else tk.PhotoImage(master=box,file=str(ROOT/'desktop/DVisual_Logo_64.png')).subsample(2,2)
        except Exception:
            try:img=tk.PhotoImage(master=box,file=str(ROOT/'desktop/DVisual_Logo_64.png')).subsample(2,2)
            except Exception:img=None
        if img is not None:
            box._dv_icon=img;tk.Label(box,image=img,bg=c['sidebar'],bd=0).pack(side='left',padx=(0,8))
        text=tk.Frame(box,bg=c['sidebar']);text.pack(side='left')
        tk.Label(text,text=NAMES[self.key]+('' if self.key in ('folder_optimizer','npc') else ' Studio'),bg=c['sidebar'],fg=c['text'],font=self.font(14,'bold'),anchor='w').pack(fill='x')
        try:
            from .project_hub.registry import active_project
            reg=active_project();description=('Proyecto: '+reg.open_project()['display_name'][:35]) if reg else DESCRIPTIONS[self.key].capitalize()
        except (ValueError,OSError):description='Proyecto no disponible'
        tk.Label(text,text=description,bg=c['sidebar'],fg=c['muted'],font=self.font(9),anchor='w').pack(fill='x')
        from .guide import open_tour,auto_tour
        root=parent.winfo_toplevel()
        if hasattr(root,"q"):
            from .project_hub.viewer import capture
            capture(root.q)
        def guide_font(size,weight='normal'):
            return (self.layout['font'],max(9,round(size*min(120,self.layout['font_scale'])/100)),weight)
        def show_guide():open_tour(root,self.key,self.home,self.c,guide_font)
        box.pack(side='left',padx=(7,8))
        b=tk.Button(parent,text='Guía · F1',command=show_guide,bg=c['panel_hover'],fg=readable(c['accent'],c['panel_hover']),activebackground=c['active'],activeforeground=readable(c['accent'],c['active']),font=self.font(10,'bold'),relief='flat',bd=0,padx=9,pady=5,cursor='hand2',highlightthickness=1,highlightcolor=c['accent'])
        b.pack(side='right',padx=12,pady=5)
        root.bind('<F1>',lambda e:show_guide(),add='+')
        from .amateur import read_mode
        if read_mode(self.home)!='pro':auto_tour(root,self.key,self.home,self.c,guide_font)
        return box
    def masthead(self,root,editor=None):
        c=self.c
        shell=tk.Frame(root,bg=c['sidebar']);shell.pack(fill='x')
        top=tk.Frame(shell,bg=c['sidebar']);top.pack(fill='x',pady=3)
        self.brand(top)
        if editor is not None:
            from .amateur import Shelf
            Shelf(self,root,shell,editor)
        tk.Frame(shell,height=1,bg=c['border']).pack(fill='x')
        return top
    def commands(self,root,padx=10):
        """A real command row with horizontal overflow when the host is narrower.
        The editor keeps its exact existing buttons, callbacks and state.
        """
        c=self.c;slot=tk.Frame(root,bg=c['bg'],height=1);slot.pack(fill='x',padx=padx)
        outer=tk.Frame(slot,bg=c['bg']);outer.pack(fill='x',pady=(2,3))
        if hasattr(root,'_dv_shelf'):root._dv_shelf.trays.append(outer)
        height=max(32,round(38*self.layout['font_scale']/100))
        if getattr(tk,"_DV_QT",False):
            # Real QScrollArea, not nested QGraphicsProxyWidgets: embedded
            # forms can paint blank in some Qt5/Qt6 drivers. Widgets keep their
            # original Tk-compatible wrappers and event callbacks.
            from qtui.binding import W,Qt
            area=W.QScrollArea(outer.q);area.setFrameShape(W.QFrame.NoFrame)
            area.setWidgetResizable(True);area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            area.setSizeAdjustPolicy(W.QAbstractScrollArea.AdjustIgnored)
            layout=W.QVBoxLayout(outer.q);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0);layout.addWidget(area)
            frame=ttk.Frame(outer);area.setWidget(frame.q);frame.q.show()
            pending=[None];signature=[None]
            def refresh():
                pending[0]=None
                if not frame.winfo_exists() or not outer.winfo_exists():return
                requested=frame.q.sizeHint();needed=max(1,requested.width())
                h=max(height,requested.height());available=max(1,area.width())
                overflow=needed>available+1
                sig=(needed,h,available,overflow)
                if sig==signature[0]:return
                signature[0]=sig
                frame.q.setMinimumSize(needed,h)
                area.setFixedHeight(h+(area.horizontalScrollBar().sizeHint().height()+2 if overflow else 0))
                outer.q.updateGeometry()
            def schedule(*_):
                if pending[0] is None:pending[0]=outer.after_idle(refresh)
            outer.bind('<Configure>',schedule,add='+');frame.bind('<Configure>',schedule,add='+')
            frame._dv_command_area=area;frame._dv_refresh_commands=schedule
            outer.after(80,refresh)
            return frame
        canvas=tk.Canvas(outer,height=height,width=1,bg=c['bg'],highlightthickness=0,bd=0)
        canvas.pack(fill='x')
        frame=ttk.Frame(canvas);item=canvas.create_window(0,0,anchor='nw',window=frame,height=height,width=1)
        scroll=ttk.Scrollbar(outer,orient='horizontal',command=canvas.xview)
        canvas.configure(xscrollcommand=scroll.set)
        seen=[None];pending=[None];shown=[False]
        def refresh():
            pending[0]=None
            if not canvas.winfo_exists() or not frame.winfo_exists():return
            available=max(1,canvas.winfo_width());needed=max(1,frame.winfo_reqwidth())
            h=max(height,frame.winfo_reqheight());width=max(needed,available)
            sig=(available,needed,h)
            if sig==seen[0]:return
            seen[0]=sig
            canvas.configure(height=h,scrollregion=(0,0,width,h))
            canvas.itemconfigure(item,width=width,height=h)
            overflow=needed>available+2
            if overflow and not shown[0]:
                scroll.pack(fill='x');shown[0]=True
            elif not overflow and shown[0]:
                scroll.pack_forget();shown[0]=False;canvas.xview_moveto(0)
        def schedule(*_):
            if pending[0] is None:pending[0]=outer.after_idle(refresh)
        outer.bind('<Configure>',schedule,add='+');frame.bind('<Configure>',schedule,add='+')
        canvas.bind('<Configure>',schedule,add='+')
        canvas.bind('<Shift-MouseWheel>',lambda e:canvas.xview_scroll(-1 if e.delta>0 else 1,'units'),add='+')
        # Inspectable by UI tests, with no recurring timer.
        frame._dv_command_canvas=canvas;frame._dv_command_scroll=scroll;frame._dv_refresh_commands=schedule
        outer.after(80,refresh)
        return frame
    def size(self,root,width,height,minw,minh):
        # Do not resize the actual 3D framebuffer or DPI. Clamp only initial window size.
        sw,sh=root.winfo_screenwidth(),root.winfo_screenheight();w=max(320,min(width,sw-36));h=max(280,min(height,sh-90))
        root.minsize(min(minw,w),min(minh,h));root.geometry(f'{w}x{h}')
    def panels(self,pane,default_ratios=None):
        """Save user sash drags; no recurring callbacks and no project modifications."""
        path=self.home/'studio_panels.json';key=self.key;pending=[None]
        def read():
            try:
                d=json.loads(path.read_text(encoding='utf8'));return d if isinstance(d,dict) else {}
            except (OSError,ValueError):return {}
        restoring=[False]
        def standard(count):
            return default_ratios if default_ratios and len(default_ratios)==count else ((.53,) if count==1 else (.22,.75))
        def apply_sizes(ratios):
            w=pane.winfo_width();restoring[0]=True
            try:
                if getattr(tk,"_DV_QT",False):
                    edges=(0.,*ratios,1.);usable=max(1,w-pane.q.handleWidth()*len(ratios))
                    pane.q.setSizes([max(1,round(usable*(b-a))) for a,b in zip(edges,edges[1:])])
                else:
                    for i,x in enumerate(ratios):pane.sashpos(i,round(x*w))
            finally:restoring[0]=False
        def restore():
            if not pane.winfo_exists():return
            ratios=read().get(key);count=len(pane.panes())-1;w=pane.winfo_width()
            if w<100 or count<1:return
            if not isinstance(ratios,list) or len(ratios)!=count or not all(type(x) in (int,float) and .08<=x<=.92 for x in ratios) or ratios!=sorted(ratios):
                ratios=standard(count)
            apply_sizes(ratios)
        def save():
            pending[0]=None
            if not pane.winfo_exists():return
            w=pane.winfo_width();count=len(pane.panes())-1
            if w<100 or count<1:return
            ratios=[round(pane.sashpos(i)/w,4) for i in range(count)]
            if not all(.08<=x<=.92 for x in ratios):return
            d=read();d[key]=ratios;write(d)
        def write(d):
            tmp=None
            try:
                path.parent.mkdir(parents=True,exist_ok=True);fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.panels-')
                with os.fdopen(fd,'w',encoding='utf8') as f:json.dump(d,f)
                os.replace(tmp,path)
            except OSError:pass
            finally:
                if tmp and os.path.exists(tmp):os.unlink(tmp)
        def release(e):
            if restoring[0]:return
            if pending[0] is not None:pane.after_cancel(pending[0])
            pending[0]=pane.after_idle(save)
        def reset(e=None):
            if pending[0] is not None:pane.after_cancel(pending[0]);pending[0]=None
            d=read();d.pop(key,None);write(d)
            apply_sizes(standard(len(pane.panes())-1))
            return 'break'
        pane.bind('<ButtonRelease-1>',release,add='+');pane.winfo_toplevel().bind('<Control-Alt-0>',reset,add='+');
        # Restore when geometry has been realized (once), not on every resize.
        def ready(e):
            if e.width>100:pane.unbind('<Configure>',token);pane.after(160,restore)
        token=pane.bind('<Configure>',ready,add='+')
