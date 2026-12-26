import json, os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from threading import Thread
from queue import SimpleQueue, Empty
from .engine import scan, export


class Panel:
    limit = 80
    def __init__(self, host):
        self.host = host
        self.w = w = tk.Toplevel(host.root)
        w.title('D’Visual  ·  Herramientas EDIE')
        w.geometry(f'{min(960,w.winfo_screenwidth()-45)}x{min(640,w.winfo_screenheight()-75)}')
        w.minsize(700,440)
        c = host.c
        w.configure(bg=c['bg'])
        self.section = self.page = 0
        self.data = [[],[],[]]
        self.folder = None
        w.protocol('WM_DELETE_WINDOW',self.close)
        self.busy = False
        self.only_missing = False
        self.query = tk.StringVar()
        def row():
            r = tk.Frame(w,bg=c['bg'])
            r.pack(fill='x',padx=16,pady=4)
            return r
        def action(parent,text,cmd,primary=False,side='left'):
            b = host.button(parent,text,cmd,primary=primary)
            b.configure(padx=9,pady=5)
            b.pack(side=side,padx=2)
            return b
        top = row()
        host.icon(top,'edie',c['accent'],c['bg'],34).pack(side='left')
        host.label(top,'EDIE · Zombodia',14,bold=True).pack(side='left',padx=6)
        self.choose = action(top,'Elegir proyecto',self.select,True,'right')
        self.refresh = action(top,'Actualizar',lambda:self.load(self.folder),False,'right')
        self.refresh.configure(state='disabled')
        self.workshop = action(top,'Taller',self.open_deck,False,'right')
        self.path = host.label(row(),'Elige la carpeta raíz del juego con scripts, assets o audio.',10,color=c['muted'],anchor='w')
        self.path.pack(fill='x')
        bar = row()
        self.tabs = [action(bar,t,lambda i=i:self.switch(i)) for i,t in enumerate(('Recursos','Audio','Diálogos'))]
        self.save = action(bar,'Exportar lista',self.save_rows,True,'right')
        search = row()
        host.label(search,'Buscar',10).pack(side='left',padx=4)
        self.missing = action(search,'Solo faltantes',self.toggle,False,'right')
        tk.Entry(search,textvariable=self.query,font=host.font(10),bg=c['panel'],fg=c['text'],
                 insertbackground=c['text']).pack(side='left',fill='x',expand=True,padx=6)
        self.stats = host.label(row(),'',10,anchor='w',color=c['muted'])
        self.stats.pack(fill='x')
        bottom = tk.Frame(w,bg=c['bg'])
        bottom.pack(side='bottom',fill='x',padx=16,pady=8)
        self.next = action(bottom,'Siguiente',lambda:self.move(1),False,'right')
        self.prev = action(bottom,'Anterior',lambda:self.move(-1),False,'right')
        self.position = host.label(bottom,'',10,anchor='w')
        self.position.pack(side='left')
        area = tk.Frame(w,bg=c['bg'])
        area.pack(fill='both',expand=True,padx=16)
        self.tree = t = ttk.Treeview(area,columns=('kind','key','state','path','group','desc'),show='headings',height=6)
        for orient,side,fill,cmd in [('horizontal','bottom','x',t.xview),('vertical','right','y',t.yview)]:
            scroll = ttk.Scrollbar(area,orient=orient,command=cmd)
            scroll.pack(side=side,fill=fill)
            t.configure(**{fill+'scrollcommand':scroll.set})
        t.pack(fill='both',expand=True)
        for key,width in zip(('kind','key','state','path','group','desc'),(150,275,110,250,200,300)):
            t.column(key,width=width,minwidth=80,stretch=False)
        t.bind('<Double-1>',self.detail)
        t.bind('<Return>',self.detail)
        self.query.trace_add('write',self.filter)
        self.switch(0)
        local=Path(os.environ.get('LOCALAPPDATA',Path.home()))
        self.last_file=local/'DVisualDesktop'/'edie'/'project.txt'
        try:
            if self.last_file.is_file():
                last=Path(self.last_file.read_text(encoding='utf8'))
            else:
                old=Path(os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')/'DevilStudio/settings.json'
                last=Path(json.loads(old.read_text(encoding='utf8'))['project']).parent
            if last.is_absolute() and (last/'project.godot').is_file():self.load(last)
        except (OSError,ValueError,TypeError,KeyError):pass

    def close(self):
        deck=getattr(self,"deck",None)
        if deck and deck.w.winfo_exists() and deck.proc is not None:
            deck.w.lift()
            deck.close()
            return
        self.w.destroy()

    def open_deck(self):
        from .deck import Deck
        if getattr(self,'deck',None) and self.deck.w.winfo_exists():
            self.deck.w.lift()
        else:
            self.deck=Deck(self)

    def select(self):
        folder = filedialog.askdirectory(parent=self.w,title='Raíz del proyecto Godot')
        if folder:
            self.load(Path(folder))

    def load(self,folder):
        if self.busy or not folder:
            return
        if getattr(self,'deck',None) and self.deck.w.winfo_exists():
            if self.deck.proc is not None:return
            for *_,button in self.deck.rows:button.configure(state='disabled')
            self.deck.prepare.configure(state='disabled')
        self.busy = True
        self.workshop.configure(state='disabled')
        self.choose.configure(state='disabled')
        self.refresh.configure(state='disabled')
        self.path.configure(text='Analizando '+folder.name+'…')
        self.data = [[],[],[]]
        self.filter()
        result = SimpleQueue()
        def run():
            try:
                result.put((scan(folder),None))
            except Exception as exc:
                result.put((None,str(exc)))
        def poll():
            if not self.w.winfo_exists():
                return
            try:
                data,error = result.get_nowait()
            except Empty:
                self.w.after(60,poll)
                return
            self.busy = False
            self.workshop.configure(state='normal')
            self.choose.configure(state='normal')
            self.folder = folder if error is None or (folder/'project.godot').is_file() else None
            if self.folder and (folder/'project.godot').is_file():
                try:
                    self.last_file.parent.mkdir(parents=True,exist_ok=True)
                    self.last_file.write_text(str(folder),encoding='utf8')
                except OSError:pass
            if getattr(self,'deck',None) and self.deck.w.winfo_exists():
                for *_,button in self.deck.rows:button.configure(state='normal')
                self.deck.prepare.configure(state='normal')
                self.deck.state.configure(text='Proyecto · '+folder.name if self.folder else 'Selecciona un proyecto')
            self.refresh.configure(state='normal')
            if error is not None:
                self.path.configure(text='No se pudo analizar '+folder.name)
                messagebox.showerror('Herramientas EDIE',error,parent=self.w)
                return
            self.path.configure(text=str(folder) if len(str(folder))<72 else '…'+str(folder)[-70:])
            self.data = data
            self.switch(self.section)
        Thread(target=run,daemon=True).start()
        self.w.after(60,poll)

    def switch(self,index):
        self.section = index
        for i,b in enumerate(self.tabs):
            b.configure(bg=self.host.c['active' if i==index else 'panel_hover'],relief='sunken' if i==index else 'flat')
        self.headings = ('Personaje','Frase','Voz','Guion','Nombre de archivo','Notas') if index==2 else ('Tipo','Recurso','Estado','Ruta en el juego','Grupo','Descripción')
        for key,title in zip(('kind','key','state','path','group','desc'),self.headings):
            self.tree.heading(key,text=title)
        self.only_missing = False
        self.query.set('')
        self.filter()

    def toggle(self):
        self.only_missing = not self.only_missing
        self.filter()

    def filter(self,*args):
        q = self.query.get().casefold().strip()
        rows = self.data[self.section]
        self.visible = [r for r in rows if (not self.only_missing or r[2]=='Falta') and (not q or q in ' '.join(r).casefold())]
        missing = sum(r[2]=='Falta' for r in rows)
        self.stats.configure(text=f'{len(rows)} en total    ·    {len(rows)-missing} disponibles    ·    {missing} faltantes    ·    {len(self.visible)} en la lista')
        self.missing.configure(text='Ver todos' if self.only_missing else 'Solo faltantes')
        self.save.configure(state='normal' if self.visible else 'disabled')
        self.page = 0
        self.move(0)

    def move(self,delta):
        self.page += delta
        start = self.page*self.limit
        end = min(start+self.limit,len(self.visible))
        self.prev.configure(state='normal' if start else 'disabled')
        self.next.configure(state='normal' if end<len(self.visible) else 'disabled')
        self.position.configure(text=f'{start+1}–{end}   ·   Doble clic para ver detalles' if end else ('Analizando…' if self.busy else 'Sin resultados'))
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        for i in range(start,end):
            self.tree.insert('','end',iid=str(i),values=self.visible[i])
        self.tree.yview('moveto',0)

    def detail(self,event):
        selected = self.tree.selection()
        if selected:
            r = self.visible[int(selected[0])]
            messagebox.showinfo('Detalles','\n'.join(f'{h} · {v}' for h,v in zip(self.headings,r) if v),parent=self.w)

    def save_rows(self):
        folder = filedialog.askdirectory(parent=self.w,title='Crear una carpeta con la lista filtrada')
        if folder:
            try:
                dest = export(folder,self.section,self.visible)
            except OSError as exc:
                messagebox.showerror('Exportación',str(exc),parent=self.w)
                return
            messagebox.showinfo('Exportación',f'{len(self.visible)} registros guardados en\n{dest}',parent=self.w)
