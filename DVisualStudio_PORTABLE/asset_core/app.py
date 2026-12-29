"""Native Asset Studio: library inspection, suggestions, explicit safe export."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import threading,queue,os
from pathlib import Path
from . import core
from workspace.studio import StudioLook

class App:
    def __init__(self,r):
        self.r=r;self.look=StudioLook('asset');self.look.style(r);self.look.size(r,1250,750,850,550)
        r.title("D’Visual — Asset Studio");self.items=[];self.slots={};self.active_slot=None;self.rows={};self.q=queue.Queue();self.cancel=threading.Event();self.busy=False
        self.library=tk.StringVar();self.query=tk.StringVar();self.kind=tk.StringVar(value='Todos');self.rig=tk.BooleanVar();self.budget=tk.StringVar(value='');self.status=tk.StringVar(value='Abre una carpeta con recursos o archivos ZIP.')
        self.include=tk.BooleanVar(value=True);self.job=None
        self.look.masthead(r,self);top=self.look.commands(r)
        self.scan_btn=ttk.Button(top,text='Abrir biblioteca',style='Accent.TButton',command=self.choose_library);self.scan_btn.pack(side='left',padx=5)
        self.project_btn=ttk.Button(top,text='Leer proyecto Godot',command=self.choose_project);self.project_btn.pack(side='left',padx=5)
        self.stop=ttk.Button(top,text='Cancelar análisis',command=self.cancel.set,state='disabled');self.stop.pack(side='right')
        ttk.Label(r,textvariable=self.library,style='Muted.TLabel',padding=(12,0)).pack(fill='x')
        pane=ttk.Panedwindow(r,orient='horizontal');pane.pack(fill='both',expand=True,padx=12,pady=10)
        left=ttk.Frame(pane,padding=8);center=ttk.Frame(pane,padding=8);right=ttk.Frame(pane,padding=8)
        pane.add(left,weight=1);pane.add(center,weight=4);pane.add(right,weight=2);self.look.panels(pane)
        ttk.Label(left,text='Buscar recursos',style='Section.TLabel').pack(anchor='w')
        ttk.Entry(left,textvariable=self.query,width=19).pack(fill='x',pady=8)
        ttk.Label(left,text='Tipo').pack(anchor='w');ttk.Combobox(left,textvariable=self.kind,values=['Todos','modelo','imagen','sonido','animacion'],state='readonly',width=16).pack(fill='x',pady=5)
        ttk.Checkbutton(left,text='Solo con esqueleto',variable=self.rig).pack(anchor='w',pady=5)
        ttk.Label(left,text='Máx. triángulos (opcional)').pack(anchor='w');ttk.Entry(left,textvariable=self.budget,width=14).pack(fill='x',pady=5)
        ttk.Separator(left).pack(fill='x',pady=12)
        ttk.Label(left,text='Referencias del proyecto',style='Section.TLabel').pack(anchor='w')
        frame=ttk.Frame(left);frame.pack(fill='both',expand=True,pady=(6,0));self.slotlist=ttk.Treeview(frame,show='tree',selectmode='browse',height=10);self.slotlist.column('#0',width=190,stretch=True)
        sc=ttk.Scrollbar(frame,command=self.slotlist.yview);self.slotlist.configure(yscrollcommand=sc.set);sc.pack(side='right',fill='y');self.slotlist.pack(fill='both',expand=True)
        self.slotlist.bind('<<TreeviewSelect>>',self.select_slot)
        ttk.Label(center,text='Biblioteca',style='Section.TLabel').pack(anchor='w',pady=(0,8))
        table=ttk.Frame(center);table.pack(fill='both',expand=True)
        self.table=ttk.Treeview(table,columns=('type','tris','score'),show='tree headings',selectmode='browse')
        self.table.heading('#0',text='Archivo');self.table.column('#0',width=220,minwidth=100)
        for key,title,width in [('type','Tipo',85),('tris','Triángulos',85),('score','Afinidad',65)]:
            self.table.heading(key,text=title);self.table.column(key,width=width,minwidth=45,stretch=False)
        sb=ttk.Scrollbar(table,command=self.table.yview);sb.pack(side='right',fill='y');self.table.configure(yscrollcommand=sb.set);self.table.pack(fill='both',expand=True)
        self.table.bind('<<TreeviewSelect>>',self.details)
        ttk.Label(right,text='Información del recurso',style='Section.TLabel').pack(anchor='w')
        c=self.look.c
        self.detail=tk.Text(right,width=29,height=10,wrap='word',bg=c['panel'],fg=c['text'],insertbackground=c['text'],bd=0,padx=8,pady=8,state='disabled',font=self.look.font(10));self.detail.pack(fill='both',expand=True,pady=8)
        ttk.Checkbutton(right,text='Incluir mapas PBR del grupo',variable=self.include).pack(anchor='w')
        self.export_btn=ttk.Button(right,text='Copiar recurso a carpeta',style='Accent.TButton',command=self.copy,state='disabled');self.export_btn.pack(fill='x',pady=5)
        self.report_btn=ttk.Button(right,text='Guardar catálogo JSON',command=self.report,state='disabled');self.report_btn.pack(fill='x',pady=5)
        bottom=ttk.Frame(r,padding=(12,2,12,10));bottom.pack(fill='x');ttk.Label(bottom,textvariable=self.status).pack(side='left',fill='x',expand=True)
        self.progress=ttk.Progressbar(bottom,length=180,mode='determinate');self.progress.pack(side='right')
        for var in (self.query,self.kind,self.rig,self.budget):var.trace_add('write',self.schedule)
        r.protocol('WM_DELETE_WINDOW',self.close);r.after(100,self.poll)
    def schedule(self,*_):
        if self.job:self.r.after_cancel(self.job)
        self.job=self.r.after(200,self.refresh)
    def choose_library(self):
        p=filedialog.askdirectory(parent=self.r,title='Selecciona la biblioteca')
        if p:self.start(p)
    def start(self,p):
        if self.busy:return
        self.library.set(str(p));self.cancel.clear();self.set_busy(True);self.status.set('Buscando y analizando recursos…')
        def work():
            try:self.q.put(('scan',core.scan(p,lambda a,b:self.q.put(('progress',(a,b))),self.cancel)))
            except Exception as e:self.q.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def set_busy(self,b):
        self.busy=b
        for x in (self.scan_btn,self.project_btn,self.export_btn,self.report_btn):x.configure(state='disabled' if b else 'normal')
        self.stop.configure(state='normal' if b else 'disabled')
        if not b:self.export_btn.configure(state='normal' if self.table.selection() else 'disabled');self.report_btn.configure(state='normal' if self.items else 'disabled')
    def poll(self):
        try:
            while True:
                k,v=self.q.get_nowait()
                if k=='progress':self.progress.configure(maximum=max(v[1],1),value=v[0]);self.status.set(f'Analizando {v[0]} de {v[1]}')
                elif k=='scan':
                    self.set_busy(False)
                    if not self.cancel.is_set():
                        self.items,warnings=v;self.refresh()
                        if warnings:messagebox.showwarning('Avisos de análisis','\n'.join(warnings[:12]),parent=self.r)
                    else:self.status.set('Análisis cancelado; se conserva la biblioteca anterior.')
                elif k=='slots':
                    self.set_busy(False);self.slots=v;self.active_slot=None;self.slotlist.delete(*self.slotlist.get_children())
                    for n,(key,slot) in enumerate(sorted(v.items())):self.slotlist.insert('', 'end',iid=str(n),text=('✓ ' if slot['have'] else '○ ')+key)
                    self.slot_keys=sorted(v);self.status.set(f'{len(v)} referencias encontradas (solo lectura).')
                elif k=='copy':self.set_busy(False);self.status.set('Copiado a '+str(v));messagebox.showinfo('Exportación',str(v),parent=self.r)
                elif k=='error':self.set_busy(False);self.status.set('Operación interrumpida.');messagebox.showerror('Asset Studio',v,parent=self.r)
        except queue.Empty:pass
        self.r.after(100,self.poll)
    def choose_project(self):
        p=filedialog.askdirectory(parent=self.r,title='Carpeta que contiene project.godot')
        if not p:return
        self.set_busy(True);self.stop.configure(state='disabled');self.status.set('Leyendo referencias estáticas…')
        def work():
            try:self.q.put(('slots',core.godot_catalog(p)))
            except Exception as e:self.q.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def select_slot(self,*_):
        sel=self.slotlist.selection()
        if not sel:return
        s=self.slots[self.slot_keys[int(sel[0])]];self.active_slot=s;self.query.set(s['name']);self.kind.set('imagen' if s['kind'] in ('imagen','textura') else s['kind']);self.rig.set(False)
    def refresh(self):
        self.job=None
        try:budget=int(self.budget.get() or 0);assert budget>=0
        except (ValueError,AssertionError):self.status.set('Introduce un límite entero positivo.');return
        results=core.rank(self.items,self.query.get(),self.kind.get(),self.rig.get(),budget,self.active_slot if self.active_slot and self.query.get()==self.active_slot['name'] else None)
        self.table.delete(*self.table.get_children());self.rows={}
        for n,(score,i,why) in enumerate(results):
            key=str(n);self.rows[key]=(i,why);self.table.insert('','end',iid=key,text=i.name,values=(i.kind,i.info.get('tris','—'),score))
        self.status.set(f'{len(results)} de {len(self.items)} recursos · Afinidad por nombre y diccionario')
        self.export_btn.configure(state='disabled');self.report_btn.configure(state='normal' if self.items and not self.busy else 'disabled')
        self.set_details('')
    def set_details(self,text):
        self.detail.configure(state='normal');self.detail.delete('1.0','end');self.detail.insert('1.0',text);self.detail.configure(state='disabled')
    def details(self,*_):
        selected=self.table.selection()
        if not selected:return
        i,why=self.rows[selected[0]];f=i.info
        lines=[i.name,i.key,'',f'Tamaño: {i.length/1024/1024:.2f} MB',f'Conceptos: {", ".join(i.strong) or "—"}',why]
        for k,title in [('size','Medidas estimadas'),('tris','Triángulos estimados'),('skinned','Esqueleto'),('animations','Animaciones'),('pixels','Resolución'),('seconds','Duración (s)'),('materials','Materiales'),('error','Aviso')]:
            if k in f:lines.append(title+': '+str(f[k] if f[k] is not None else 'No disponible'))
        if i.kind=='imagen':lines+=['Mapa: '+i.map,'Grupo PBR:']+[x.map+' · '+x.name for x in i.maps]
        self.set_details('\n'.join(lines));self.export_btn.configure(state='disabled' if self.busy else 'normal')
    def copy(self):
        sel=self.table.selection()
        if self.busy or not sel:return
        i=self.rows[sel[0]][0];dest=filedialog.askdirectory(parent=self.r,title='Carpeta de destino (se creará subcarpeta nueva)')
        if not dest:return
        include=self.include.get();self.set_busy(True);self.stop.configure(state='disabled')
        def work():
            try:self.q.put(('copy',core.export(i,dest,include)))
            except Exception as e:self.q.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def report(self):
        p=filedialog.asksaveasfilename(parent=self.r,defaultextension='.json',filetypes=[('JSON','*.json')])
        if p:
            try:core.report(self.items,p);self.status.set('Catálogo guardado.')
            except OSError as e:messagebox.showerror('Error',str(e),parent=self.r)
    def close(self):
        if self.busy:messagebox.showinfo('Asset Studio','Espera a que termine o cancela el análisis.',parent=self.r);return
        self.r.destroy()
def main():
    # Optional when this core is distributed independently of DVisual Engine.
    from pathlib import Path as _LocalePath
    import sys as _locale_sys
    _locale_root=next((p for p in _LocalePath(__file__).resolve().parents if (p/"dvisual_i18n").is_dir()),None)
    if _locale_root is not None:
        if str(_locale_root) not in _locale_sys.path:_locale_sys.path.insert(0,str(_locale_root))
        from dvisual_i18n import install_ui
        install_ui()
    r=tk.Tk();app=App(r)
    if os.environ.get("DV_HANDOFF_ASSET"):
        path=Path(os.environ["DV_HANDOFF_ASSET"]);item=core.Item(path,length=path.stat().st_size);item.info=core.legacy._read_info(item);core.legacy._classify(item);app.items=[item];app.library.set(str(path));app.refresh()
        rows=app.table.get_children()
        if rows:app.table.selection_set(rows[0]);app.details()
    elif os.environ.get("DV_NATIVE_PROJECT"):
        app.library.set(os.environ["DV_NATIVE_PROJECT"]);app.status.set("Biblioteca seleccionada; abre la biblioteca para analizarla.")
    r.mainloop()
if __name__=='__main__':main()
