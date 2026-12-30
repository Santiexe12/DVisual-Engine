"""Workspace controller for classic Tk and Qt, including the optional Fluid dashboard."""
from __future__ import annotations
import os,sys,subprocess,tkinter as tk
from tkinter import ttk,filedialog,messagebox
from dvisual_i18n import language,set_language,tr,message,install_ui
from pathlib import Path
from .model import Store,THEMES
from .custom import placement
from .media import Music,photo
from .board import Board
from .amateur import read_mode,choose,title,tr2
from .guide import open_tour,auto_tour
from .palette import contrast,readable,mix,STUDIO_ACCENTS
ROOT=Path(__file__).resolve().parents[1]
HOME=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"DVisualDesktop"
INFO={
 "voice":("Voice","Voces y diálogos","Escribe un diálogo, elige una voz y genera audio WAV en tu equipo.","#d3a4f2"),
 "npc":("NPC Drawer","Personajes del escenario (NPC)","Importa un mapa y diseña por dónde caminan los personajes y cuándo realizan sus actividades.","#75d4ac"),
 "folder_optimizer":("Folder Optimizer","Organización de archivos","Analiza carpetas, revisa un plan y organiza archivos sin perder el control de los cambios.","#72c5b3"),
 "asset":("Asset","Biblioteca de recursos","Encuentra modelos, imágenes, sonidos y animaciones de tu biblioteca.","#73c9e8"),
 "character":("Character","Creación de personajes","Crea humanos 3D y ajusta el rostro, el cuerpo, la ropa y los materiales.","#81aaff"),
 "motion":("Motion","Captura de movimiento","Convierte una grabación del cuerpo y las manos en una toma de movimiento.","#66d3c1"),
 "animation":("Animation","Edición de movimiento","Adapta movimientos a tu personaje y corrige los clips antes de exportarlos.","#b3a0fb"),
 "facial":("Facial","Expresiones del rostro","Anima el rostro y ajusta las formas de la boca al hablar.","#f1aeba"),
 "optimization":("Optimization","Modelos más ligeros","Reduce geometría y texturas, y crea niveles de detalle (LOD) para tu juego.","#e8bc78"),
}
def open_directory(path):
    p=Path(path)
    if not p.is_dir():raise FileNotFoundError("La carpeta ya no existe.")
    if os.name=="nt":os.startfile(str(p))
    elif sys.platform=="darwin":subprocess.Popen(["open",str(p)])
    else:subprocess.Popen(["xdg-open",str(p)])
class Workspace:
    def __init__(self,root,controller,store=None):
        install_ui()
        self.root=root;self.controller=controller;self.store=store or Store(HOME/"workspace.json")
        self.music=Music(self.store.assets);self.music.configure(self.store.state["layout"]["music"]);self.resume_music=False;self.editor=None;self.board=None;self.redraw_job=None;self.redraw_reset=False;self.closing=False
        self.update_action=None
        self.page="home";self.category="all";self.settings_win=None;self.query=tk.StringVar();self.buttons=[];self.nav={};self.columns=2;self.last_active=object()
        self.root.title("D’Visual Engine — Workspace | Beta 0.31.0 · "+("Qt" if getattr(tk,"_DV_QT",False) else "Clásico"))
        self.root.geometry(f"{min(1320,max(840,root.winfo_screenwidth()-60))}x{min(850,max(590,root.winfo_screenheight()-100))}")
        self.root.minsize(820,590)
        self.root.protocol("WM_DELETE_WINDOW",self.close)
        self.query.trace_add("write",self.filter_change)
        self.render_shell();self.tick()
        self.root.bind("<F1>",lambda e:self.guide())
        self.root.bind("<Control-f>",lambda e:self.focus_search())
        from .project_hub.workflow_ui import drops
        def import_files(paths=None):
            self.open_project_hub()
            self.hub.guard(lambda:self.hub.flow.add(paths))
        drops(root,import_files)
        if hasattr(root,"q"):
            from .project_hub.viewer import capture
            capture(root.q)
        root.bind('<Control-i>',lambda e:import_files())
        root.bind('<Control-p>',lambda e:self.open_project_hub())
        self.hud_home=self.store.path.parent if hasattr(self.store,'path') else HOME
        def welcome(mode):
            if mode=='amateur':auto_tour(self.root,"home",self.hud_home,self.c,self.guide_font)
        mode=read_mode(self.hud_home)
        if mode:welcome(mode)
        else:self.root.after_idle(lambda:choose(self.root,self.hud_home,welcome))
        if self.music.settings["autoplay"]:self.music.play()
    @property
    def c(self):
        c=THEMES[self.store.state["theme"]].copy();accent=self.store.state["layout"]["accent"]
        if accent:c["accent"]=readable(accent,c["bg"]);c["button"]=accent;c["button_hover"]=mix(accent,contrast(accent),.09)
        return c
    def font(self,size,bold=False):
        layout=self.store.state["layout"];return (layout["font"],max(8,round(size*layout["font_scale"]/100)),"bold" if bold else "normal")
    def label(self,parent,text,size=11,color=None,bold=False,bg=None,**kw):
        return tk.Label(parent,text=text,font=self.font(size,bold),bg=bg or self.c["bg"],fg=color or self.c["text"],**kw)
    def button(self,parent,text,action,primary=False,bg=None,**kw):
        c=self.c;color=bg or (c["button"] if primary else c["panel_hover"])
        fg=contrast(color) if primary else readable(c["text"],color)
        hover=mix(color,fg,.10) if primary else c["active"]
        return tk.Button(parent,text=text,command=action,font=self.font(10,True),bg=color,fg=fg,activebackground=hover,activeforeground=contrast(hover) if primary else readable(fg,hover),disabledforeground=c["muted"],relief="flat",bd=0,highlightthickness=1,highlightcolor=c["accent"],highlightbackground=color,padx=12,pady=7,cursor="hand2",**kw)
    def icon(self,parent,key,color,bg,size=44):
        custom="" if key=="edie" else self.store.state["layout"]["tiles"][key]["icon"]
        if custom:
            try:
                img=photo(parent,self.store.assets.path(custom),size,size);label=tk.Label(parent,image=img,bg=bg,bd=0);label.image=img;return label
            except Exception:pass
        # Simple original line icons drawn directly on native canvas; no icon font dependency.
        cv=tk.Canvas(parent,width=size,height=size,bg=bg,highlightthickness=0);s=size/44
        def line(*coords):cv.create_line(*(v*s for v in coords),fill=color,width=2,capstyle="round",joinstyle="round")
        def oval(x,y,r):cv.create_oval((x-r)*s,(y-r)*s,(x+r)*s,(y+r)*s,outline=color,width=2)
        self.trace_icon(key,line,oval)
        return cv
    @staticmethod
    def trace_icon(key,line,oval):
        if key=="edie":
            line(6,14,38,14,38,34,6,34,6,14);line(15,14,15,8,29,8,29,14);line(6,22,38,22);line(20,21,20,26,24,26,24,21)
        elif key=="character":oval(22,13,6);line(9,33,10,28,15,24,29,24,34,28,35,33)
        elif key=="motion":oval(22,9,4);line(22,14,22,25,14,36);line(22,25,31,36);line(9,18,22,15,35,18)
        elif key=="animation":line(9,13,35,13,35,34,9,34,9,13);line(9,13,17,7,35,7,35,13);line(19,19,19,28,27,23.5,19,19)
        elif key=="facial":line(10,15,10,9,16,9);line(28,9,34,9,34,15);line(10,28,10,34,16,34);line(28,34,34,34,34,28);oval(17,19,1.5);oval(27,19,1.5);line(17,26,22,28,27,26)
        elif key=="optimization":line(9,13,22,6,35,13,22,20,9,13,9,28,22,36,35,28,35,13);line(22,20,22,36)
        elif key=="voice":line(6,22,11,22,15,10,20,34,25,15,29,28,34,22,38,22)
        elif key=="npc":oval(10,31,3);oval(25,10,3);oval(34,29,3);line(10,31,10,18,25,10,34,29)
        elif key=="folder_optimizer":line(7,13,17,13,21,17,36,17,36,34,7,34,7,13);line(14,24,30,24);line(14,29,25,29)
        elif key=="asset":line(7,13,17,13,21,17,36,17,36,34,7,34,7,13);line(12,24,31,24);line(12,29,25,29)
    def guide_font(self,size,weight="normal"):
        return (self.store.state["layout"]["font"],max(9,round(size*min(120,self.store.state["layout"]["font_scale"])/100)),weight)
    def guide(self,key="home"):
        return open_tour(self.root,key,self.store.path.parent if hasattr(self.store,"path") else HOME,self.c,self.guide_font)
    def render_shell(self):
        if self.redraw_job is not None:
            self.root.after_cancel(self.redraw_job);self.redraw_job=None
        self.redraw_reset=False
        if self.board:self.board.close()
        self.board=None
        if getattr(self,"fluid",None):self.fluid.shutdown()
        self.fluid=None
        for child in self.root.winfo_children():
            if not isinstance(child,tk.Toplevel):child.destroy()
        c=self.c;self.root.configure(bg=c["bg"])
        if getattr(tk,"_DV_QT",False):tk.apply_theme(c,self.font(10))
        style=ttk.Style(self.root);style.theme_use("clam")
        style.configure("Vertical.TScrollbar",background=c["panel_hover"],troughcolor=c["bg"],bordercolor=c["bg"],arrowcolor=c["muted"],lightcolor=c["panel"],darkcolor=c["panel"])
        style.configure("TProgressbar",background=c["accent"],troughcolor=c["panel"])
        try:
            self.root._icon=tk.PhotoImage(file=str(ROOT/"desktop/DVisual_Logo_128.png"));self.root.iconphoto(True,self.root._icon)
            self.logo=tk.PhotoImage(file=str(ROOT/"desktop/DVisual_Logo_64.png")).subsample(2,2)
        except tk.TclError:self.logo=None
        if self.store.state["theme"]=="liquid" and getattr(tk,"_DV_QT",False) and self.page!="projects":
            from .fluid import Dashboard
            frame=tk.Frame(self.root,bg=c["bg"])
            frame.pack(fill="both",expand=True)
            self.fluid=Dashboard(frame.q,self,INFO)
            self.fluid.show()
            return
        shell=tk.Frame(self.root,bg=c["bg"]);shell.pack(fill="both",expand=True)
        side_width=max(194,round(194*self.store.state["layout"]["font_scale"]/100))
        side=tk.Frame(shell,bg=c["sidebar"],width=side_width,highlightbackground=c["border"],highlightthickness=1);side.pack(side="left",fill="y");side.pack_propagate(False)
        self.sidebar=side
        brand=tk.Frame(side,bg=c["sidebar"]);brand.pack(fill="x",padx=13,pady=(13,12))
        if self.logo:tk.Label(brand,image=self.logo,bg=c["sidebar"],bd=0).pack(side="left",padx=(0,8))
        name=tk.Frame(brand,bg=c["sidebar"]);name.pack(side="left")
        self.label(name,"D’VISUAL",14,bold=True,bg=c["sidebar"]).pack(anchor="w")
        self.label(name,"Engine",10,color=c["muted"],bg=c["sidebar"]).pack(anchor="w")
        self.nav={}
        for key,title in [("home","Inicio"),("studios","Estudios"),("projects","Proyectos")]:
            b=self.button(side,title,lambda k=key:self.navigate(k),anchor="w",bg=c["sidebar"]);b.configure(pady=4,padx=10);b.pack(fill="x",padx=8,pady=1);self.nav[key]=b
        self.button(side,tr2("Gestionar · Ctrl+P","Manage · Ctrl+P"),self.open_project_hub,primary=True).pack(fill="x",padx=8,pady=3)
        tools=tk.Frame(side,bg=c["sidebar"]);tools.pack(fill="x",padx=8,pady=2)
        self.icon(tools,"edie",c["accent"],c["sidebar"],24).pack(side="left")
        self.tools_button=self.button(tools,"Herramientas",self.open_tools,bg=c["sidebar"],anchor="w")
        self.tools_button.configure(padx=4,pady=4)
        self.tools_button.pack(side="left",fill="x",expand=True)
        # Footer remains fixed while the list of nine studies scrolls independently.
        bottom=tk.Frame(side,bg=c["sidebar"]);bottom.pack(side="bottom",fill="x",padx=8,pady=(5,8))
        tk.Frame(bottom,bg=c["border"],height=1).pack(fill="x",pady=(0,5))
        self.status=self.label(bottom,"",9,color=c["green"],bg=c["sidebar"],anchor="w",wraplength=side_width-26,justify="left");self.status.pack(fill="x",padx=5,pady=(2,4))
        self.diag=self.button(bottom,"Diagnóstico",self.diagnostics,bg=c["sidebar"],anchor="w");self.diag.configure(pady=4,padx=7);self.diag.pack(fill="x")
        self.label(bottom,"Beta 0.31.0 · "+("Qt" if getattr(tk,"_DV_QT",False) else "Clásico"),8,color=c["muted"],bg=c["sidebar"]).pack(anchor="w",padx=5,pady=(3,0))
        tk.Frame(side,bg=c["border"],height=1).pack(fill="x",padx=12,pady=(8,6))
        self.label(side,"ACCESO A ESTUDIOS",8,color=c["muted"],bold=True,bg=c["sidebar"]).pack(anchor="w",padx=13,pady=(0,3))
        studio_area=tk.Frame(side,bg=c["sidebar"]);studio_area.pack(fill="both",expand=True)
        sidecv=tk.Canvas(studio_area,bg=c["sidebar"],highlightthickness=0,width=side_width-20)
        self.side_canvas=sidecv
        sidescroll=ttk.Scrollbar(studio_area,orient="vertical",command=sidecv.yview)
        sidecv.pack(side="left",fill="both",expand=True);sidescroll.pack(side="right",fill="y")
        sidecv.configure(yscrollcommand=sidescroll.set)
        links=tk.Frame(sidecv,bg=c["sidebar"]);self.side_links=links
        li=sidecv.create_window(0,0,anchor="nw",window=links)
        links.bind("<Configure>",lambda e:sidecv.configure(scrollregion=sidecv.bbox(li)))
        sidecv.bind("<Configure>",lambda e:sidecv.itemconfigure(li,width=e.width))
        self.side_launch=[];self.side_by_key={}
        for key in self.store.state["layout"]["studio_order"]:
            row=tk.Frame(links,bg=c["sidebar"]);row.pack(fill="x",padx=4,pady=1)
            raw=self.store.state["layout"]["tiles"][key]["accent"] or STUDIO_ACCENTS[key]
            self.icon(row,key,readable(raw,c["sidebar"],3),c["sidebar"],22).pack(side="left",padx=(6,0))
            b=self.button(row,INFO[key][0],lambda k=key:self.launch(k),bg=c["sidebar"],anchor="w");b.configure(pady=3,padx=5)
            b.pack(side="left",fill="x",expand=True);self.side_launch.append(b);self.side_by_key[key]=b
        main=tk.Frame(shell,bg=c["bg"]);main.pack(side="left",fill="both",expand=True)
        bar=tk.Frame(main,bg=c["sidebar"]);bar.pack(fill="x",padx=0,pady=0)
        self.page_label=self.label(bar,"Inicio",13,bold=True,bg=c["sidebar"]);self.page_label.pack(side="left",padx=18,pady=11)
        b=self.button(bar,"Ajustes",self.open_settings,bg=c["panel_hover"]);b.configure(pady=4,padx=9);b.pack(side="right",padx=(4,12),pady=7)
        self.theme_button=self.button(bar,"Temas",self.open_themes,bg=c["active"])
        self.theme_button.configure(pady=4,padx=9)
        self.theme_button.pack(side="right",padx=3,pady=7)
        b=self.button(bar,"Ayuda · F1",self.guide,bg=c["sidebar"]);b.configure(pady=4,padx=9);b.pack(side="right",pady=7)
        self.music_btn=self.button(bar,"Música",self.toggle_music,bg=c["sidebar"]);self.music_btn.configure(pady=4,padx=8);self.music_btn.pack(side="right",padx=3,pady=7)
        tk.Frame(main,height=1,bg=c["border"]).pack(fill="x")
        self.viewport=tk.Canvas(main,bg=c["bg"],highlightthickness=0)
        scrollbar=ttk.Scrollbar(main,orient="vertical",command=self.viewport.yview)
        scrollbar.pack(side="right",fill="y");self.viewport.pack(side="left",fill="both",expand=True)
        self.buttons=[];self.board=Board(self,self.viewport,INFO)
        self.wall_canvas=self.viewport # compatibility: actual wallpaper canvas, not a banner
        def scrolled(a,b):
            if self.board and self.board.cv is self.viewport and scrollbar.winfo_exists():
                scrollbar.set(a,b);self.board.move_background()
        self.viewport.configure(yscrollcommand=scrolled)
        self.viewport.bind("<Configure>",lambda e:self.schedule_render(90))
        def wheel(e):
            target=self.root.winfo_containing(e.x_root,e.y_root)
            if target is None:return
            delta=-1 if e.num==4 else 1 if e.num==5 else -int(e.delta/120)
            delta=delta or (-1 if e.delta>0 else 1)
            def inside(widget,container):
                while widget is not None:
                    if widget is container:return True
                    widget=getattr(widget,"master",None)
                return False
            if inside(target,self.viewport):
                self.viewport.yview_scroll(delta,"units");return "break"
            elif inside(target,sidecv) or inside(target,links):
                sidecv.yview_scroll(delta,"units");return "break"
        self.root.bind_all("<MouseWheel>",wheel);self.root.bind_all("<Button-4>",wheel);self.root.bind_all("<Button-5>",wheel)
        self.update_nav()
        self.update_status();self.schedule_render(0)
    def schedule_render(self,delay=80,*,reset=False):
        # Board.render removes QGraphicsProxyWidgets, including the emitting button.
        # Run outside the mouse/keyboard callback and wait for any mouse grab to end.
        # All callers share one timer; a pending navigation reset survives coalescing.
        if self.closing or not self.board or not self.root.winfo_exists():return
        self.redraw_reset=self.redraw_reset or reset
        if self.redraw_job is not None:self.root.after_cancel(self.redraw_job)
        board=self.board
        def draw():
            self.redraw_job=None
            if self.closing or self.board is not board or not board.cv.winfo_exists():return
            if getattr(tk,"_DV_QT",False) and board.cv.q.scene().mouseGrabberItem() is not None:
                self.redraw_job=self.root.after(40,draw)
                return
            reset=self.redraw_reset;self.redraw_reset=False
            board.render(reset=reset)
        self.redraw_job=self.root.after(delay,draw)
    def update_nav(self):
        c=self.c
        for key,b in self.nav.items():
            selected=key==self.page
            b.config(bg=c["active"] if selected else c["sidebar"],fg=readable(c["accent"] if selected else c["text"],c["active"] if selected else c["sidebar"]))
        if hasattr(self,"page_label"):self.page_label.config(text={"home":"Inicio","studios":"Estudios","projects":"Proyectos"}[self.page])
    def navigate(self,page):
        if self.store.state["theme"]=="liquid" and getattr(tk,"_DV_QT",False) and (self.page=="projects")!=(page=="projects"):
            self.page=page
            self.category="all"
            self.query.set("")
            self.root.after(0,self.render_shell)
            return
        self.page=page;self.category="all";self.query.set("");self.render_page()
    def filter_category(self,key):
        if self.category==key:return
        self.category=key
        self.schedule_render(0)
    def reset_filters(self):
        self.category="all";self.query.set("");self.render_page()
    def focus_search(self):
        if self.fluid:
            self.fluid.search.setFocus()
            return "break"
        if self.page=="projects":
            self.navigate("studios")
            if self.store.state["theme"]=="liquid" and getattr(tk,"_DV_QT",False):
                self.root.after(1,self.focus_search)
                return "break"
        self.board.focus_search()
        return "break"
    def open_themes(self):
        from .themes import Gallery
        if self.editor and self.editor.win.winfo_exists():
            self.editor.win.lift()
            messagebox.showinfo("Temas","Aplica o cancela los cambios del editor primero.",parent=self.editor.win)
            return
        if getattr(self,"gallery",None) and self.gallery.win.winfo_exists():
            self.gallery.win.lift()
            return
        self.gallery=Gallery(self)
    def open_settings(self):
        if self.settings_win and self.settings_win.winfo_exists():self.settings_win.lift();return
        c=self.c;w=tk.Toplevel(self.root);w.title("Ajustes de DVisual");w.transient(self.root);w.configure(bg=c["bg"]);w.geometry("470x650");self.settings_win=w
        self.label(w,"Ajustes y herramientas",16,bold=True).pack(anchor="w",padx=16,pady=(15,8))
        self.label(w,"Idioma / Language",11,bold=True).pack(anchor="w",padx=16,pady=(4,2))
        bar=tk.Frame(w,bg=c["bg"]);bar.pack(fill="x",padx=16,pady=(1,8))
        for code,name in (("es","Español"),("en","English")):
            btn=self.button(bar,name,lambda k=code:self.change_language(k,w),primary=language()==code)
            btn.pack(side="left",fill="x",expand=True,padx=(0,5))
        self.label(w,"Se aplica a Inicio y a los estudios que abras después.",9,color=c["muted"],wraplength=390).pack(anchor="w",padx=16,pady=(0,4))
        def action(fn):
            if self.update_action and self.update_action.busy:return
            w.destroy();self.settings_win=None;fn()
        rows=[(tr2("Modo de interfaz · ","Interface mode · ")+title(read_mode(self.hud_home)),lambda:choose(self.root,self.hud_home,lambda mode:self.open_settings())),("Personalizar interfaz",self.open_editor),("Diagnóstico y reparación",self.diagnostics),("Abrir registros",lambda:self.open_dir(HOME/"logs")),("Siguiente pista",self.next_music),("Primeros pasos",self.guide)]
        for label,fn in rows:
            b=self.button(w,label,lambda f=fn:action(f),anchor="w");b.pack(fill="x",padx=16,pady=3)
            if fn==self.diagnostics and self.controller.active():b.config(state="disabled")
        from desktop.internal_update import read_version
        from .update_ui import UpdateAction
        if self.update_action is None:
            self.update_action=UpdateAction(self,ROOT)
        update_status=self.label(w,"",9,color=c["muted"],wraplength=395)
        update_button=self.button(w,tr2("Buscar actualización","Check for updates"),
                                  lambda:self.update_action.start(w,update_button,update_status),anchor="w")
        update_button.pack(fill="x",padx=16,pady=(8,3))
        update_status.pack(anchor="w",padx=16,pady=(0,4))
        self.button(w,"Cerrar",lambda:None if self.update_action.busy else w.destroy()).pack(anchor="e",padx=16,pady=7)
        self.label(w,tr2("Versión interna ","Internal version ")+read_version(ROOT),9,color=c["muted"]).pack(anchor="w",padx=16,pady=(0,12))
    def change_language(self,code,window):
        if self.update_action and self.update_action.busy:return
        if code==language():return
        if self.controller.active():
            messagebox.showinfo("Idioma / Language","Guarda y cierra primero el estudio actual.",parent=window);return
        # Do not destroy another live editor or dialog; they may hold unsaved changes.
        other=[c for c in self.root.winfo_children() if isinstance(c,tk.Toplevel) and c is not window and c.winfo_exists()]
        if other:
            messagebox.showinfo("Idioma / Language","Cierra las otras ventanas antes de cambiar el idioma.",parent=window);return
        try:set_language(code)
        except OSError as e:
            messagebox.showerror("Idioma / Language",message("No se pudo guardar la preferencia. Puedes continuar.\n"+str(e)),parent=window);return
        if getattr(tk,"_DV_QT",False):
            from qtui.bridge import refresh_locale
            refresh_locale()
        window.destroy();self.settings_win=None
        self.root.title("D’Visual Engine — Workspace | Beta 0.31.0 · "+tr("Qt" if getattr(tk,"_DV_QT",False) else "Clásico"))
        self.render_shell()
        self.open_settings()

    def filter_change(self,*_):
        if self.page in ("home","studios") and self.board:self.schedule_render(85)
    def render_page(self):
        if self.fluid:return self.fluid.refresh()
        self.update_nav()
        self.schedule_render(0,reset=True)
    def render_cards(self):
        self.schedule_render(0)
    def open_tools(self):
        if self.update_action and self.update_action.busy:return
        from edie.panel import Panel
        if getattr(self,"tools",None) and self.tools.w.winfo_exists():
            self.tools.w.lift()
            return
        self.tools=Panel(self)
    def open_project_hub(self):
        if self.update_action and self.update_action.busy:return
        from .project_hub.ui import Hub
        if getattr(self,"hub",None) and self.hub.w.winfo_exists():self.hub.w.lift();return
        self.hub=Hub(self)
    def add_project(self):
        p=filedialog.askdirectory(parent=self.root,title="Fijar carpeta de proyecto",mustexist=True)
        if p:
            try:self.store.add_project(p);self.render_page()
            except (OSError,ValueError) as e:messagebox.showerror("Proyectos",str(e),parent=self.root)
    def remove_project(self,p):
        if messagebox.askyesno("Quitar acceso","¿Quitar este acceso? No se eliminarán archivos.",parent=self.root):
            try:self.store.remove_project(p);self.render_page()
            except OSError as e:messagebox.showerror("Proyectos",str(e),parent=self.root)
    def open_dir(self,p):
        try:open_directory(p)
        except OSError as e:messagebox.showerror("Carpeta",str(e),parent=self.root)
    def change_theme(self,t):
        try:self.store.set_theme(t);self.render_shell()
        except OSError as e:messagebox.showerror("Apariencia",str(e),parent=self.root)
    def open_editor(self):
        from .editor import Editor
        if self.editor and self.editor.win.winfo_exists():self.editor.win.lift();return
        self.editor=Editor(self)
    def appearance_changed(self):
        self.music.configure(self.store.state["layout"]["music"]);self.render_shell()
    def toggle_music(self):
        if self.music.active:self.music.stop();self.resume_music=False
        elif not self.music.settings["tracks"]:self.open_editor();self.editor.notebook.select(2)
        elif self.controller.active() and self.music.settings["pause_in_studio"]:self.notice("Cierra el estudio o desactiva la pausa automática.")
        else:self.music.play(self.music.index)
        self.update_music()
    def next_music(self):
        if self.music.active:
            self.music.next()
        else:self.toggle_music()
        self.update_music()
    def update_music(self):
        if hasattr(self,"music_btn") and self.music_btn.winfo_exists():self.music_btn.configure(text="Pausar música" if self.music.active else "Música")
    def launch(self,key):
        if self.update_action and self.update_action.busy:return
        if self.controller.active():
            self.notice("Cierra el estudio actual antes de abrir otro.");return
        try:
            if self.controller.open(key):
                if self.music.active and self.music.settings["pause_in_studio"]:self.resume_music=True;self.music.stop()
                try:self.store.record_launch(key)
                except OSError as e:messagebox.showwarning("Configuración",str(e),parent=self.root)
        except (OSError,ValueError) as e:messagebox.showerror("No se pudo abrir",str(e),parent=self.root)
        self.update_status()
    def diagnostics(self):
        if self.update_action and self.update_action.busy:return
        if hasattr(self.controller,"tools") and not self.controller.active():self.controller.tools(self.root)
        elif not hasattr(self.controller,"tools"):self.notice("Abre DVisualStudio.exe para utilizar Diagnóstico.")
        else:self.notice("Cierra el estudio antes de ejecutar el diagnóstico.")
    def notice(self,text):
        # Routine HUD feedback is visual, not a modal system alert.
        if self.fluid:return self.fluid.notify(text)
        self.status.configure(text=text,fg=self.c["muted"])
    def update_status(self):
        if self.fluid:return self.fluid.refresh()
        active=self.controller.active();self.status.configure(text=f"En ejecución · {INFO[active][0]}" if active else "● Listo · local",fg=self.c["accent"] if active else self.c["green"])
        for b in self.buttons+self.side_launch+[self.diag]:
            if b.winfo_exists():b.config(state="disabled" if active else "normal")
        for key,b in self.side_by_key.items():
            if b.winfo_exists():b.config(bg=self.c["active"] if active==key else self.c["sidebar"])
    def tick(self):
        self.music.poll();self.update_music()
        if self.music.error and self.music.error!=getattr(self,"last_music_error",None):
            self.last_music_error=self.music.error;messagebox.showwarning("Música",self.music.error,parent=self.root)
        elif not self.music.error:self.last_music_error=None
        active=self.controller.active()
        if active!=self.last_active:
            self.last_active=active;self.update_status()
            if not active and self.resume_music:self.resume_music=False;self.music.play(self.music.index)
            if not active and self.page=="home":self.render_page()
        if self.fluid:self.fluid.stats()
        self.root.after(500,self.tick)
    def close(self):
        if self.update_action and self.update_action.busy:
            self.notice(tr2("Espera a que termine la actualización.","Wait for the update to finish."))
            return
        if getattr(getattr(self,'hub',None),'busy',False):
            self.notice(tr2("Espera a que termine la operación o cancélala desde Gestionar.","Wait for the operation or cancel it in Manage."))
            return
        if self.controller.active():self.notice("Cierra primero el estudio para conservar tus cambios.")
        else:
            self.closing=True
            if self.fluid:self.fluid.shutdown()
            if self.board:self.board.close()
            if self.redraw_job is not None:
                self.root.after_cancel(self.redraw_job);self.redraw_job=None
            self.redraw_reset=False
            self.music.stop();self.root.destroy()
