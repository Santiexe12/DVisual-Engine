# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared 31.3 presentation tokens; no project data or engine dependencies."""
from __future__ import annotations
from .palette import mix, readable, contrast

from pathlib import Path
from desktop.internal_update import read_version

INTERNAL_VERSION = read_version(Path(__file__).resolve().parents[1])

def button_colors(c, bg=None, fg=None, hover=None):
    """Preserve custom colors while keeping every interactive state readable."""
    bg = bg or c["panel_hover"]
    fg = readable(fg or c["text"], bg)
    hover = hover or mix(bg, c["accent"], .14)
    pressed = mix(hover, contrast(hover), .10)
    return dict(bg=bg, fg=fg, hover=hover, hover_fg=readable(fg, hover),
                pressed=pressed, pressed_fg=readable(fg, pressed),
                border=mix(bg, c["accent"], .30),
                focus=readable(c["accent"], bg, 3),
                disabled=c["panel"], disabled_fg=readable(c["muted"], c["panel"]))

def qt_stylesheet(c):
    """One theme for native Qt controls and the Tk-compatible cross-platform UI."""
    b=button_colors(c); field=c["panel"]; focus=readable(c["accent"], field, 3)
    handle=readable(c["muted"], c["bg"], 3)
    selected=readable(c["text"], c["active"])
    return f"""
QWidget {{color:{c['text']}; background:{c['bg']};}}
QLabel {{border:none;}}
QGroupBox {{border:1px solid {c['border']}; border-radius:8px; margin-top:10px; font-weight:600;}}
QGroupBox::title {{subcontrol-origin:margin; subcontrol-position:top left; left:10px; padding:0 4px; color:{c['text']};}}
QLineEdit,QTextEdit,QPlainTextEdit,QAbstractSpinBox,QComboBox {{
 background:{field}; color:{c['text']}; border:1px solid {c['border']}; border-radius:7px; padding:5px 7px;
 selection-background-color:{c['active']}; selection-color:{selected};}}
QLineEdit:focus,QTextEdit:focus,QPlainTextEdit:focus,QAbstractSpinBox:focus,QComboBox:focus,QTreeView:focus,QListView:focus {{border-color:{focus};}}
QLineEdit:disabled,QAbstractSpinBox:disabled,QComboBox:disabled,QTextEdit:disabled {{color:{b['disabled_fg']}; background:{c['bg']};}}
QComboBox QAbstractItemView {{background:{field}; color:{c['text']}; selection-background-color:{c['active']}; selection-color:{selected}; border:1px solid {focus};}}
QPushButton,QToolButton {{
 background:{b['bg']}; color:{b['fg']}; border:1px solid {b['border']}; border-radius:7px; padding:5px 10px; font-weight:600;}}
QPushButton:hover:enabled,QToolButton:hover:enabled {{background:{b['hover']}; color:{b['hover_fg']}; border-color:{b['focus']};}}
QPushButton:pressed,QToolButton:pressed,QToolButton:checked {{background:{b['pressed']}; color:{b['pressed_fg']}; border-color:{b['focus']};}}
QPushButton:focus,QToolButton:focus {{border:1px solid {b['focus']};}}
QPushButton:disabled,QToolButton:disabled {{background:{b['disabled']}; color:{b['disabled_fg']}; border-color:{c['border']};}}
QCheckBox,QRadioButton {{spacing:7px; padding:3px 2px;}}
QCheckBox::indicator,QRadioButton::indicator {{width:14px; height:14px; background:{field}; border:1px solid {handle}; border-radius:3px;}}
QRadioButton::indicator {{border-radius:8px;}}
QCheckBox::indicator:checked,QRadioButton::indicator:checked {{background:{focus}; border:2px solid {field};}}
QCheckBox::indicator:indeterminate {{background:{focus}; border:4px solid {field};}}
QCheckBox::indicator:hover,QRadioButton::indicator:hover {{border-color:{focus};}}
QCheckBox::indicator:disabled,QRadioButton::indicator:disabled {{border-color:{c['border']};}}
QCheckBox:focus,QRadioButton:focus {{border:1px solid {focus}; border-radius:4px;}}
QCheckBox:disabled,QRadioButton:disabled {{color:{b['disabled_fg']};}}
QTabWidget::pane {{border:1px solid {c['border']}; border-radius:7px; top:-1px;}}
QTabBar::tab {{background:{c['sidebar']}; color:{c['muted']}; border:1px solid {c['border']}; border-bottom:2px solid transparent; padding:7px 12px; margin-right:3px; border-top-left-radius:7px; border-top-right-radius:7px;}}
QTabBar::tab:selected {{background:{c['active']}; color:{selected}; border-bottom:2px solid {focus};}}
QTabBar::tab:hover:!selected {{background:{b['hover']}; color:{b['hover_fg']};}}
QTreeView,QListView,QTableView {{background:{field}; alternate-background-color:{mix(field,c['bg'],.28)}; color:{c['text']}; border:1px solid {c['border']}; border-radius:6px; selection-background-color:{c['active']}; selection-color:{selected}; outline:0;}}
QTreeView::item,QListView::item,QTableView::item {{padding:3px 4px;}}
QTreeView::item:hover,QListView::item:hover,QTableView::item:hover {{background:{c['panel_hover']};}}
QTreeView::item:selected,QListView::item:selected,QTableView::item:selected {{background:{c['active']}; color:{selected};}}
QHeaderView::section {{background:{c['sidebar']}; color:{c['text']}; padding:7px; border:0; border-bottom:1px solid {c['border']}; border-right:1px solid {c['border']}; font-weight:600;}}
QScrollBar:vertical {{width:12px; background:{c['bg']}; margin:0;}}
QScrollBar:horizontal {{height:12px; background:{c['bg']}; margin:0;}}
QScrollBar::handle {{background:{mix(handle,c['bg'],.35)}; border-radius:5px; min-width:24px; min-height:24px;}}
QScrollBar::handle:hover {{background:{handle};}}
QScrollBar::add-line,QScrollBar::sub-line {{width:0; height:0;}}
QScrollBar::add-page,QScrollBar::sub-page {{background:transparent;}}
QSlider::groove:horizontal {{height:5px; background:{c['border']}; border-radius:2px;}}
QSlider::handle:horizontal {{width:15px; margin:-5px 0; background:{focus}; border-radius:7px;}}
QSlider::handle:horizontal:hover {{background:{readable(c['text'],field,3)};}}
QProgressBar {{background:{field}; color:{c['text']}; border:1px solid {c['border']}; border-radius:5px; text-align:center;}}
QProgressBar::chunk {{background:{c['accent']}; border-radius:4px;}}
QSplitter::handle {{background:{c['border']};}}
QSplitter::handle:hover {{background:{focus};}}
QMenu {{background:{field}; border:1px solid {c['border']}; padding:5px;}}
QMenu::item {{padding:6px 18px; border-radius:4px;}}
QMenu::item:selected {{background:{c['active']}; color:{selected};}}
QMenu::item:disabled {{color:{b['disabled_fg']};}}
QMenu::separator {{height:1px; background:{c['border']}; margin:4px 8px;}}
QToolTip {{color:{c['text']}; background:{field}; border:1px solid {focus}; padding:4px;}}
"""

def apply_ttk(root,c,font,base=None):
    """Style secondary windows too, without adding dependencies to classic Tk."""
    from tkinter import ttk
    base=base or c['bg']; b=button_colors(c)
    primary=button_colors(c,c['button'],contrast(c['button']),c['button_hover'])
    s=ttk.Style(root);s.theme_use('clam')
    s.configure('.',font=font(10),background=base,foreground=c['text'],fieldbackground=c['panel'],bordercolor=c['border'],
                lightcolor=c['border'],darkcolor=c['border'],troughcolor=c['bg'],selectbackground=c['active'],selectforeground=readable(c['text'],c['active']),insertcolor=c['text'],arrowcolor=c['muted'])
    for name in ('TFrame','TLabel','TCheckbutton','TRadiobutton','TLabelframe','TLabelframe.Label'):
        s.configure(name,background=base,foreground=c['text'])
    for prefix,k in (('Panel','panel'),('Sidebar','sidebar')):
        s.configure(prefix+'.TFrame',background=c[k])
    s.configure('Muted.TLabel',background=base,foreground=c['muted'],font=font(9))
    s.configure('Title.TLabel',background=base,foreground=c['text'],font=font(17,'bold'))
    for name in ('Section.TLabel','Header.TLabel'):
        s.configure(name,background=base,foreground=c['text'],font=font(12,'bold'))
    for name,colors in [('TButton',b),('Accent.TButton',primary),('Danger.TButton',button_colors(c,c['panel_hover'],c['danger']))]:
        s.configure(name,background=colors['bg'],foreground=colors['fg'],padding=(9,5),borderwidth=1,relief='flat',font=font(10,'bold'))
        s.map(name,background=[('disabled',colors['disabled']),('pressed',colors['pressed']),('active',colors['hover'])],
              foreground=[('disabled',colors['disabled_fg']),('pressed',colors['pressed_fg']),('active',colors['hover_fg'])],
              bordercolor=[('focus',colors['focus']),('active',colors['focus'])])
    for name in ('TEntry','TCombobox','TSpinbox'):
        s.configure(name,fieldbackground=c['panel'],background=c['panel_hover'],foreground=c['text'],padding=5)
        s.map(name,fieldbackground=[('disabled',c['bg']),('readonly',c['panel'])],foreground=[('disabled',c['muted']),('readonly',c['text'])],bordercolor=[('focus',c['accent'])])
    for name in ('TCheckbutton','TRadiobutton'):
        s.configure(name,padding=3)
        s.map(name,background=[('active',c['panel_hover'])],foreground=[('disabled',c['muted'])])
    s.configure('TNotebook',background=c['bg'],borderwidth=0,tabmargins=(0,2,0,0))
    s.configure('TNotebook.Tab',background=c['sidebar'],foreground=c['muted'],padding=(11,6))
    s.map('TNotebook.Tab',background=[('selected',c['active']),('active',c['panel_hover'])],foreground=[('selected',c['text']),('active',c['text'])])
    s.configure('Treeview',background=c['panel'],fieldbackground=c['panel'],foreground=c['text'],rowheight=max(24,round(29*font(10)[1]/10)),borderwidth=1)
    s.configure('Treeview.Heading',background=c['sidebar'],foreground=c['text'],padding=(6,7),font=font(9,'bold'))
    s.map('Treeview',background=[('selected',c['active'])],foreground=[('selected',readable(c['text'],c['active']))])
    s.map('Treeview.Heading',background=[('active',c['panel_hover'])])
    for orient in ('Horizontal','Vertical'):
        s.configure(orient+'.TScrollbar',background=mix(c['muted'],c['bg'],.35),troughcolor=c['bg'],arrowcolor=c['muted'],bordercolor=c['bg'])
        s.configure(orient+'.TProgressbar',background=c['accent'],troughcolor=c['panel'])
        s.configure(orient+'.TScale',background=c['panel_hover'],troughcolor=c['bg'])
        s.configure(orient+'.TPanedwindow',background=c['border'],sashthickness=6)
    s.configure('TProgressbar',background=c['accent'],troughcolor=c['panel'])
    s.configure('Sash',sashthickness=6,background=c['border'])
    return s


def command_strip(root,c,height=38,padx=10,tray=None,**pack):
    """Responsive horizontal overflow; no polling timers or copied callbacks."""
    import tkinter as tk
    from tkinter import ttk
    slot=tk.Frame(root,bg=c['bg'],height=1);slot.pack(fill='x',padx=padx,**pack)
    outer=tk.Frame(slot,bg=c['bg']);outer.pack(fill='x',pady=(2,3))
    if tray is not None:tray.append(outer)
    if getattr(tk,"_DV_QT",False):
        # Real QScrollArea, not nested QGraphicsProxyWidgets: embedded
        # forms can paint blank in some Qt5/Qt6 drivers. Widgets keep their
        # original Tk-compatible wrappers and event callbacks.
        from qtui.binding import W,Qt
        area=W.QScrollArea(outer.q);area.setFrameShape(W.QFrame.NoFrame)
        area.setWidgetResizable(True);area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        area.setSizeAdjustPolicy(W.QAbstractScrollArea.AdjustIgnored)
        area.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Fixed)
        layout=W.QVBoxLayout(outer.q);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0);layout.addWidget(area)
        frame=ttk.Frame(outer);area.setWidget(frame.q);frame.q.show()
        pending=[None];signature=[None]
        def refresh():
            pending[0]=None
            if not frame.winfo_exists() or not outer.winfo_exists():return
            requested=frame.q.sizeHint();needed=max(1,requested.width())
            h=max(height,requested.height());available=max(1,area.width())
            overflow=needed>available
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

def scroll_panel(parent,c):
    """Vertical panel for dense inspectors: preserve controls at short heights."""
    import tkinter as tk
    from tkinter import ttk
    if getattr(tk,"_DV_QT",False):
        from qtui.binding import W,Qt,C
        area=W.QScrollArea(parent.q);area.setFrameShape(W.QFrame.NoFrame)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        area.setSizeAdjustPolicy(W.QAbstractScrollArea.AdjustIgnored)
        area.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        layout=W.QVBoxLayout(parent.q);layout.setContentsMargins(0,0,0,0);layout.addWidget(area)
        body=ttk.Frame(parent,padding=4);area.setWidget(body.q);body.q.show()
        class Reflow(C.QObject):
            def eventFilter(self,obj,event):
                if event.type()==C.QEvent.LayoutRequest:
                    self.refresh()
                return False
            def refresh(self):
                size=body.q.sizeHint()
                if size.height()>0 and body.q.minimumHeight()!=size.height():
                    body.q.setMinimumHeight(size.height())
        listener=Reflow(body.q);body.q.installEventFilter(listener)
        body._dv_scroll_listener=listener;body._dv_scroll_area=area
        parent.after_idle(listener.refresh)
        return body
    canvas=tk.Canvas(parent,bg=c['bg'],highlightthickness=0,width=1)
    scrollbar=ttk.Scrollbar(parent,orient='vertical',command=canvas.yview)
    scrollbar.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
    canvas.configure(yscrollcommand=scrollbar.set)
    body=ttk.Frame(canvas,padding=4);item=canvas.create_window(0,0,window=body,anchor='nw')
    def reflow(*_):
        if canvas.winfo_exists() and body.winfo_exists():
            canvas.itemconfigure(item,width=max(1,canvas.winfo_width()),height=max(canvas.winfo_height(),body.winfo_reqheight()))
            canvas.configure(scrollregion=canvas.bbox(item))
    body.bind('<Configure>',reflow,add='+');canvas.bind('<Configure>',reflow,add='+')
    return body
