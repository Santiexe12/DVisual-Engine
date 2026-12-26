from pathlib import Path
import os,sys,subprocess,uuid,json
import tkinter as tk
from tkinter import filedialog,messagebox
from .catalog import GROUPS,TOOLS
from dvisual_i18n import tr

class Deck:
    def __init__(self,panel):
        self.panel=panel
        h=self.host=panel.host
        self.w=w=tk.Toplevel(panel.w)
        self.c=c=h.c
        w.title("D’Visual · Taller EDIE")
        w.configure(bg=c["bg"])
        w.geometry(f'{min(840,w.winfo_screenwidth()-40)}x{min(590,w.winfo_screenheight()-60)}')
        w.minsize(700,455)
        w.protocol("WM_DELETE_WINDOW",self.close)
        self.proc=None
        bar=tk.Frame(w,bg=c["bg"])
        bar.pack(fill="x",padx=12,pady=8)
        self.tabs=[]
        for title in GROUPS:
            b=h.button(bar,title,lambda t=title:self.switch(t))
            b.configure(padx=8,pady=5)
            b.pack(side="left",padx=2)
            self.tabs.append(b)
        self.state=h.label(w,"",10,color=c["muted"],anchor="w")
        self.state.pack(fill="x",padx=16,pady=4)
        self.rows=[]
        for i in range(4):
            row=tk.Frame(w,bg=c['panel'])
            row.pack(fill='both',expand=True,padx=14,pady=3)
            icon=tk.Canvas(row,width=34,height=34,bg=c['panel'],highlightthickness=0)
            icon.pack(side='left',padx=12)
            b=h.button(row,'Abrir',lambda idx=i:self.start(idx),primary=True)
            b.pack(side='right',padx=12)
            title=h.label(row,'',11,bold=True,bg=c['panel'],anchor='w')
            title.pack(fill='x',pady=(8,1))
            desc=h.label(row,'',9,bg=c['panel'],color=c['muted'],anchor='w',justify='left',wraplength=470)
            desc.pack(fill='x',pady=(0,5))
            self.rows.append((icon,title,desc,b))
        foot=tk.Frame(w,bg=c['bg'])
        foot.pack(fill='x',padx=14,pady=8)
        self.prepare=h.button(foot,'Preparar dependencias',lambda:self.launch('prepare',[]))
        self.prepare.pack(side='right')
        self.status=h.label(foot,'',9,anchor='w',wraplength=430,justify='left')
        self.status.pack(side='left',fill='x',expand=True)
        self.switch(next(iter(GROUPS)))
    def close(self):
        if self.proc is not None:
            self.status.configure(text="Cierra la herramienta o espera a que termine.")
            return
        self.w.destroy()
    def switch(self,group):
        self.keys=list(GROUPS[group])
        for tab,name in zip(self.tabs,GROUPS):
            tab.configure(bg=self.c['active' if name==group else 'panel_hover'])
        for (icon,title,desc,b),key in zip(self.rows,self.keys):
            name,helptext,art=TOOLS[key]
            icon.delete("all")
            for line in art.split(';'):
                icon.create_line(*map(int,line.split()),fill=self.c['accent'],width=2)
            title.configure(text=name)
            desc.configure(text=helptext)
            b.configure(text='Exportar' if key.startswith('generar_') else 'Abrir')
        self.state.configure(text=('Proyecto · '+self.panel.folder.name if self.panel.folder else 'Selecciona el proyecto desde EDIE'))
    def start(self,index):
        key=self.keys[index]
        args=[]
        if key=='inspect_fbx':
            source=filedialog.askopenfilename(parent=self.w,title='Inspeccionar FBX binario',filetypes=[('Modelo FBX','*.fbx')])
            if not source:return
            args.append(source)
        elif key.startswith('generar_'):
            if key=='generar_voces':
                source=filedialog.askopenfilename(parent=self.w,title='Selecciona frases.txt exportado desde Diálogos',filetypes=[('Frases','*.txt')])
                if not source:return
                args.append(source)
            dest=filedialog.askdirectory(parent=self.w,title='Crear una carpeta nueva con el resultado')
            if not dest:return
            args.append(dest)
        elif key not in ('batch','combat') and (not self.panel.folder or not (self.panel.folder/'project.godot').is_file()):
            messagebox.showinfo('Proyecto necesario','Elige la carpeta que contiene project.godot en EDIE.',parent=self.w)
            return
        if key in ('install_test_rooms','hud_install') and not messagebox.askyesno('Vincular scripts',f'Se modificarán scripts con respaldo en {self.panel.folder}. Cierra Godot antes de continuar. ¿Aplicar?',parent=self.w):return
        self.launch(key,args)
    def launch(self,key,args):
        if self.proc is not None:return
        from bundled_runtime import active,python
        if not active() and key=='prepare' and not messagebox.askyesno('Dependencias','¿Crear un entorno privado de EDIE y descargar NumPy, Pillow y pygame-ce con pip? No cambia el Python global.',parent=self.w):return
        try:
            state=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'DVisualDesktop'/'edie'
            state.mkdir(parents=True,exist_ok=True)
            self.result=state/(uuid.uuid4().hex+'.json')
            self.key=key
            cmd=[str(python()) if active() else sys.executable,'-I','-B',str(Path(__file__).with_name('worker.py')),key,str(self.result),str(self.panel.folder or ''),*map(str,args)]
            with (state/'edie.log').open('w',encoding='utf8') as log:
                self.proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except OSError as ex:
            messagebox.showerror('EDIE',str(ex),parent=self.w)
            return
        self.panel.choose.configure(state='disabled')
        self.panel.refresh.configure(state='disabled')
        for *_,b in self.rows:b.configure(state='disabled')
        self.prepare.configure(state='disabled')
        self.status.configure(text=tr('En ejecución')+' · '+tr(TOOLS[key][0] if key in TOOLS else 'Preparar dependencias'))
        self.w.after(300,self.poll)
    def poll(self):
        if self.proc.poll() is None:
            self.w.after(300,self.poll)
            return
        self.proc=None
        self.panel.choose.configure(state='normal')
        self.panel.refresh.configure(state='normal' if self.panel.folder else 'disabled')
        for *_,b in self.rows:b.configure(state='normal')
        self.prepare.configure(state='normal')
        try:
            ok,msg=json.loads(self.result.read_text(encoding='utf8'))
            self.result.unlink()
        except (OSError,ValueError):
            ok,msg=False,'El proceso se interrumpió. Consulta '+str(self.result.parent/'edie.log')
        self.status.configure(text='Finalizado' if ok else 'Revisa el diagnóstico')
        if msg:(messagebox.showinfo if ok else messagebox.showerror)('EDIE',msg,parent=self.w)
