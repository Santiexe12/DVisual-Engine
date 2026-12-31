"""W2 LEGO workspace editor: explicit draft, drag-to-reorder, portable themes."""
from __future__ import annotations
import copy,tkinter as tk,zipfile
from tkinter import ttk,filedialog,messagebox,colorchooser
from pathlib import Path
from .custom import STUDIOS,defaults,clean,placement,move
from .model import THEMES,style
from .media import image_data,photo
from .wallpaper import wallpaper_photo,alpha_png
TITLES={'deep_ocean':'Deep Ocean','graphite':'Graphite','nebula':'Nebula','light_studio':'Light Studio','liquid':'Liquid Theme UI'}
class Editor:
    def __init__(self,app):
        self.app=app;self.store=app.store;self.draft=copy.deepcopy(self.store.state['layout']);self.theme=self.store.state['theme'];self.styles={};self.selected=STUDIOS[0];self.drag=None;self.photos=[]
        self.win=tk.Toplevel(app.root);self.win.title('DVisual Engine · Personalizar interfaz');self.win.geometry('950x690');self.win.minsize(760,550);self.win.transient(app.root);self.win.protocol('WM_DELETE_WINDOW',self.cancel)
        self.build()
    def build(self):
        w=self.win;c=THEMES[self.theme];w.configure(bg=c['bg']);self.c=c
        for child in w.winfo_children():child.destroy()
        bar=tk.Frame(w,bg=c['sidebar']);bar.pack(fill='x');tk.Label(bar,text='Personalizar interfaz',font=('Segoe UI',16,'bold'),fg=c['text'],bg=c['sidebar']).pack(side='left',padx=16,pady=12)
        ttk.Button(bar,text='Aplicar y guardar',command=self.apply,style='Accent.TButton').pack(side='right',padx=10);ttk.Button(bar,text='Cancelar',command=self.cancel).pack(side='right')
        self.notebook=ttk.Notebook(w);self.notebook.pack(fill='both',expand=True,padx=12,pady=10)
        self.layout=ttk.Frame(self.notebook);self.appearance=ttk.Frame(self.notebook);self.sound=ttk.Frame(self.notebook)
        self.notebook.add(self.layout,text='  Distribución  ');self.notebook.add(self.appearance,text='  Apariencia y fondos  ');self.notebook.add(self.sound,text='  Música  ')
        self.build_layout();self.build_appearance();self.build_sound()
        footer=ttk.Frame(w);footer.pack(fill='x',padx=12,pady=(0,12));ttk.Button(footer,text='Importar tema…',command=self.import_theme).pack(side='left');ttk.Button(footer,text='Exportar tema…',command=self.export_theme).pack(side='left',padx=7);ttk.Button(footer,text='Restaurar distribución y tema',command=self.reset).pack(side='right')
    def build_layout(self):
        f=self.layout;left=ttk.Frame(f,padding=10);left.pack(side='left',fill='both',expand=True);right=ttk.Frame(f,padding=10);right.pack(side='right',fill='y')
        ttk.Label(left,text='Arrastra una pieza sobre otra para cambiar su posición.').pack(anchor='w',pady=(0,8))
        board=ttk.Frame(left);board.pack(fill='both',expand=True);self.canvas=tk.Canvas(board,bg=self.c['bg'],highlightthickness=0,width=470,height=420);scroll=ttk.Scrollbar(board,orient='vertical',command=self.canvas.yview);scroll.pack(side='right',fill='y');self.canvas.configure(yscrollcommand=scroll.set);self.canvas.pack(side='left',fill='both',expand=True);self.canvas.bind('<Configure>',lambda e:self.preview());self.canvas.bind('<ButtonPress-1>',self.press);self.canvas.bind('<B1-Motion>',self.motion);self.canvas.bind('<ButtonRelease-1>',self.release)
        ttk.Label(right,text='Columnas del tablero').pack(anchor='w');self.cols=tk.StringVar(value=str(self.draft['columns']));cb=ttk.Combobox(right,textvariable=self.cols,values=['1','2','3'],state='readonly',width=20);cb.pack(fill='x');cb.bind('<<ComboboxSelected>>',lambda e:self.change_columns())
        ttk.Separator(right).pack(fill='x',pady=12);ttk.Label(right,text='Pieza seleccionada').pack(anchor='w');self.piece=tk.StringVar(value=self.selected);cb=ttk.Combobox(right,textvariable=self.piece,values=list(STUDIOS),state='readonly',width=20);cb.pack(fill='x');cb.bind('<<ComboboxSelected>>',lambda e:self.select(self.piece.get()))
        self.span=tk.StringVar();self.height=tk.StringVar();self.vis=tk.BooleanVar();self.group=tk.StringVar()
        for text,var,values in [('Ancho (celdas)',self.span,['1','2','3']),('Altura',self.height,['Compacta','Normal','Grande'])]:
            ttk.Label(right,text=text).pack(anchor='w',pady=(8,0));cb=ttk.Combobox(right,textvariable=var,values=values,state='readonly',width=20);cb.pack(fill='x');cb.bind('<<ComboboxSelected>>',lambda e:self.tile_change())
        ttk.Checkbutton(right,text='Mostrar en tablero',variable=self.vis,command=self.tile_change).pack(anchor='w',pady=8)
        ttk.Label(right,text='Etiqueta de grupo').pack(anchor='w');entry=ttk.Entry(right,textvariable=self.group,width=22);entry.pack(fill='x');self.group.trace_add('write',lambda *_:self.tile_change() if not getattr(self,'loading',False) else None)
        ttk.Button(right,text='Cambiar icono…',command=lambda:self.import_image('icon')).pack(fill='x',pady=(12,2));ttk.Button(right,text='Restaurar icono',command=self.reset_icon).pack(fill='x');ttk.Button(right,text='Color de la pieza…',command=lambda:self.choose_color(True)).pack(fill='x',pady=(8,2));ttk.Button(right,text='Restaurar color',command=lambda:self.reset_color(True)).pack(fill='x')
        row=ttk.Frame(right);row.pack(fill='x',pady=12);ttk.Button(row,text='← Antes',command=lambda:self.shift(-1)).pack(side='left');ttk.Button(row,text='Después →',command=lambda:self.shift(1)).pack(side='right')
        self.select(self.selected)
    def select(self,key):
        self.selected=key;t=self.draft['tiles'][key];self.loading=True;self.piece.set(key);self.span.set(str(t['span']));self.height.set({'compact':'Compacta','normal':'Normal','large':'Grande'}[t['height']]);self.vis.set(t['visible']);self.group.set(t['group']);self.loading=False;self.preview()
    def tile_change(self):
        if getattr(self,'loading',False):return
        t=self.draft['tiles'][self.selected];t.update(span=int(self.span.get()),height={'Compacta':'compact','Normal':'normal','Grande':'large'}[self.height.get()],visible=self.vis.get(),group=self.group.get()[:32]);self.preview()
    def change_columns(self):self.draft['columns']=int(self.cols.get());self.preview()
    def shift(self,n):
        o=self.draft['studio_order'];i=o.index(self.selected);j=max(0,min(len(o)-1,i+n));o[i],o[j]=o[j],o[i];self.preview()
    def preview(self):
        cv=self.canvas;cv.delete('all');self.photos=[];cols=self.draft['columns'];width=max(200,cv.winfo_width());gap=8;cw=(width-(cols+1)*gap)/cols;self.rects={};c=self.c
        plan=placement(self.draft['studio_order'],self.draft['tiles'],cols);row_heights={}
        for k,r,_,_ in plan:row_heights[r]=max(row_heights.get(r,0),{'compact':52,'normal':68,'large':90}[self.draft['tiles'][k]['height']])
        for k,r,col,span in plan:
            t=self.draft['tiles'][k];x=gap+col*(cw+gap);y=gap+sum(row_heights[i]+gap for i in range(r));x2=x+span*cw+(span-1)*gap;y2=y+{'compact':52,'normal':68,'large':90}[t['height']];self.rects[k]=(x,y,x2,y2)
            accent=t['accent'] or c['accent'];cv.create_rectangle(x,y,x2,y2,fill=c['panel'] if t['visible'] else c['sidebar'],outline=accent if k==self.selected else c['border'],width=3 if k==self.selected else 1)
            offset=12
            if t['icon']:
                try:im=photo(cv,self.store.assets.path(t['icon']),28,28);self.photos.append(im);cv.create_image(x+20,y+24,image=im);offset=38
                except Exception:pass
            cv.create_text(x+offset,y+18,anchor='w',text=k.title(),fill=c['text'],font=('Segoe UI',10,'bold'));cv.create_text(x+offset,y+36,anchor='w',text=(t['group'] or ('Visible' if t['visible'] else 'Oculto'))[:18],fill=c['muted'],font=('Segoe UI',8))
        cv.configure(scrollregion=cv.bbox('all'))
    def hit(self,x,y):return next((k for k,(a,b,c,d) in self.rects.items() if a<=x<=c and b<=y<=d),None)
    def press(self,e):
        k=self.hit(self.canvas.canvasx(e.x),self.canvas.canvasy(e.y))
        if k:self.select(k);self.drag=k;self.canvas.configure(cursor='fleur')
    def motion(self,e):
        if self.drag:
            self.canvas.delete('ghost');self.canvas.create_rectangle(self.canvas.canvasx(e.x)-28,self.canvas.canvasy(e.y)-16,self.canvas.canvasx(e.x)+28,self.canvas.canvasy(e.y)+16,outline=self.c['accent'],dash=(4,3),width=2,tags='ghost')
    def release(self,e):
        k=self.hit(self.canvas.canvasx(e.x),self.canvas.canvasy(e.y))
        if self.drag and k:self.draft['studio_order']=move(self.draft['studio_order'],self.drag,k)
        self.drag=None;self.canvas.configure(cursor='');self.preview()
    def build_appearance(self):
        f=ttk.Frame(self.appearance,padding=15);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Tema base').pack(anchor='w');self.theme_var=tk.StringVar(value=TITLES[self.theme]);cb=ttk.Combobox(f,textvariable=self.theme_var,values=list(TITLES.values()),state='readonly');cb.pack(anchor='w',pady=(2,12));cb.bind('<<ComboboxSelected>>',lambda e:self.change_theme())
        row=ttk.Frame(f);row.pack(fill='x');ttk.Button(row,text='Color de acento…',command=lambda:self.choose_color(False)).pack(side='left');ttk.Button(row,text='Restaurar acento',command=lambda:self.reset_color(False)).pack(side='left',padx=6)
        row=ttk.Frame(f);row.pack(fill='x',pady=12);ttk.Label(row,text='Tipografía').pack(side='left');self.font=tk.StringVar(value=self.draft['font']);cb=ttk.Combobox(row,textvariable=self.font,values=['Segoe UI','Arial','Calibri','Verdana','Tahoma'],state='readonly',width=15);cb.pack(side='left',padx=8);cb.bind('<<ComboboxSelected>>',lambda e:self.draft.update(font=self.font.get()));self.scale=tk.IntVar(value=self.draft['font_scale']);ttk.Label(row,text='Escala %').pack(side='left');ttk.Spinbox(row,from_=85,to=125,textvariable=self.scale,width=5,command=self.update_scale).pack(side='left',padx=6);self.scale.trace_add('write',lambda *_:self.update_scale())
        ttk.Separator(f).pack(fill='x',pady=8);ttk.Label(f,text='Fondo del espacio de trabajo · pantalla completa').pack(anchor='w');row=ttk.Frame(f);row.pack(fill='x',pady=6);ttk.Button(row,text='Importar imagen…',command=lambda:self.import_image('wallpaper')).pack(side='left');ttk.Button(row,text='Quitar fondo',command=self.reset_wallpaper).pack(side='left',padx=6)
        modes={'cover':'Rellenar (recortar)','contain':'Ajustar (imagen completa)','stretch':'Estirar'}
        display_modes={v:k for k,v in modes.items()}
        row=ttk.Frame(f);row.pack(fill='x',pady=4);ttk.Label(row,text='Encuadre').pack(side='left')
        self.fit=tk.StringVar(value=modes[self.draft['wallpaper_mode']]);cb=ttk.Combobox(row,textvariable=self.fit,values=list(modes.values()),state='readonly',width=25);cb.pack(side='left',padx=8)
        cb.bind('<<ComboboxSelected>>',lambda e:(self.draft.update(wallpaper_mode=display_modes[self.fit.get()]),self.wall_preview()))
        for key,label,lo,hi in [('wallpaper_dim','Oscurecer / teñir fondo',0,85),('panel_opacity','Opacidad de tarjetas',55,100)]:
            row=ttk.Frame(f);row.pack(fill='x',pady=3);ttk.Label(row,text=label,width=24).pack(side='left')
            var=tk.IntVar(value=self.draft[key]);value=ttk.Label(row,text=str(var.get())+'%',width=5);value.pack(side='right')
            def change(v,k=key,lab=value):
                n=round(float(v));self.draft[k]=n;lab.configure(text=str(n)+'%');self.schedule_wall_preview()
            ttk.Scale(row,from_=lo,to=hi,variable=var,command=change).pack(side='left',fill='x',expand=True,padx=6)
        self.animated=tk.BooleanVar(value=self.draft['animate_background']);ttk.Checkbutton(f,text='Animar GIF (desactiva para ahorrar recursos)',variable=self.animated,command=lambda:self.draft.update(animate_background=self.animated.get())).pack(anchor='w')
        self.wall=tk.Canvas(f,bg=self.c['bg'],height=100,highlightthickness=1,highlightbackground=self.c['border']);self.wall.pack(fill='both',expand=True,pady=8);self.wall.bind('<Configure>',lambda e:self.schedule_wall_preview());self.wall_preview()
    def update_scale(self):
        try:self.draft['font_scale']=max(85,min(125,self.scale.get()))
        except tk.TclError:pass
    def change_theme(self):
        self.styles[self.theme]=style(self.draft)
        self.theme=next(k for k,v in TITLES.items() if v==self.theme_var.get())
        self.draft.update(self.styles.get(self.theme,style(self.store.for_theme(self.theme))))
        self.win.after(0,self.refresh_appearance)
    def refresh_appearance(self):
        self.build()
        self.notebook.select(1)
    def choose_color(self,tile):
        old=self.draft['tiles'][self.selected]['accent'] if tile else self.draft['accent'];_,value=colorchooser.askcolor(old or self.c['accent'],parent=self.win)
        if value:
            if tile:self.draft['tiles'][self.selected]['accent']=value
            else:self.draft['accent']=value
            self.preview();self.wall_preview()
    def reset_color(self,tile):
        if tile:self.draft['tiles'][self.selected]['accent']=None
        else:self.draft['accent']=None
        self.preview();self.wall_preview()
    def import_image(self,kind):
        p=filedialog.askopenfilename(parent=self.win,filetypes=[('Imágenes','*.png *.gif *.jpg *.jpeg *.ico *.svg *.webp'),('Todos','*.*')]);
        if not p:return
        try:
            data,ext=image_data(p,kind,self.win);key=self.store.assets.put(data,ext)
            if kind=='icon':self.draft['tiles'][self.selected]['icon']=key;self.preview()
            else:self.draft['wallpaper']=key;self.wall_preview()
        except Exception as e:messagebox.showerror('Imagen',str(e),parent=self.win)
    def reset_icon(self):self.draft['tiles'][self.selected]['icon']=None;self.preview()
    def reset_wallpaper(self):self.draft['wallpaper']=None;self.wall_preview()
    def schedule_wall_preview(self):
        if getattr(self,'wall_preview_job',None) is not None:
            try:self.win.after_cancel(self.wall_preview_job)
            except tk.TclError:pass
        def draw():
            self.wall_preview_job=None;self.wall_preview()
        self.wall_preview_job=self.win.after(110,draw)
    def wall_preview(self):
        if not hasattr(self,'wall') or not self.wall.winfo_exists():return
        cv=self.wall;cv.delete('all');w=max(10,cv.winfo_width());h=max(10,cv.winfo_height());cv.configure(bg=self.c['bg']);self.wall_image=None;self.wall_preview_images=[]
        if self.draft['wallpaper']:
            try:
                self.wall_image,x,y=wallpaper_photo(cv,self.store.assets.path(self.draft['wallpaper']),w,h,self.draft['wallpaper_mode'],base=self.c['bg'])
                cv.create_image(x,y,anchor='nw',image=self.wall_image)
                dim=tk.PhotoImage(master=cv,data=alpha_png(w,h,self.c['bg'],self.draft['wallpaper_dim']/100),format='png')
                self.wall_preview_images.append(dim);cv.create_image(0,0,anchor='nw',image=dim)
                pw=max(1,min(190,w//2));ph=max(1,min(55,h-12));panel=tk.PhotoImage(master=cv,data=alpha_png(pw,ph,self.c['panel'],self.draft['panel_opacity']/100),format='png')
                self.wall_preview_images.append(panel);cv.create_image(6,6,anchor='nw',image=panel)
                if pw>90 and ph>24:cv.create_text(14,14,anchor='nw',text='Vista de tarjeta',fill=self.c['text'],font=('Segoe UI',10,'bold'))
            except (OSError,ValueError,tk.TclError,EOFError):cv.create_text(w/2,h/2,text='Imagen no disponible',fill=self.c['text'])
        else:cv.create_text(w/2,h/2,text='Fondo del tema',fill=self.c['text'])
    def build_sound(self):
        f=ttk.Frame(self.sound,padding=15);f.pack(fill='both',expand=True);m=self.draft['music']
        ttk.Label(f,text='Lista de música local · no se envía audio a internet.').pack(anchor='w');self.tracks=tk.Listbox(f,height=9);self.tracks.pack(fill='both',expand=True,pady=8);self.refresh_tracks()
        row=ttk.Frame(f);row.pack(fill='x');ttk.Button(row,text='Añadir MP3 / WAV / OGG…',command=self.add_tracks).pack(side='left');ttk.Button(row,text='Quitar',command=self.remove_track).pack(side='left',padx=6);ttk.Button(row,text='↑',command=lambda:self.shift_track(-1)).pack(side='left');ttk.Button(row,text='↓',command=lambda:self.shift_track(1)).pack(side='left')
        self.volume=tk.IntVar(value=m['volume']);ttk.Label(f,text='Volumen independiente (0–100)').pack(anchor='w',pady=(14,0));ttk.Scale(f,from_=0,to=100,variable=self.volume,command=lambda v:m.update(volume=round(float(v)))).pack(fill='x')
        for k,text in [('loop','Repetir lista'),('autoplay','Reproducir al iniciar'),('pause_in_studio','Detener mientras hay un estudio abierto')]:
            var=tk.BooleanVar(value=m[k]);ttk.Checkbutton(f,text=text,variable=var,command=lambda k=k,v=var:m.update({k:v.get()})).pack(anchor='w',pady=3)
        ttk.Label(f,text='Aplica los cambios y utiliza ▶ Música en el menú para escuchar. MP3/WAV: Windows nativo; OGG: FFplay local.',wraplength=650).pack(anchor='w',pady=8)
    def refresh_tracks(self):
        self.tracks.delete(0,'end')
        for t in self.draft['music']['tracks']:self.tracks.insert('end',t['name'])
    def add_tracks(self):
        files=filedialog.askopenfilenames(parent=self.win,filetypes=[('Audio local','*.mp3 *.wav *.ogg')]);m=self.draft['music']['tracks']
        for file in files:
            try:
                p=Path(file)
                if len(m)>=30:raise ValueError('Máximo 30 canciones.')
                if p.stat().st_size>40*1024*1024:raise ValueError('Máximo 40 MB por canción.')
                a=self.store.assets.put(p.read_bytes(),p.suffix.lower()[1:]);
                if not any(x['asset']==a for x in m):m.append({'asset':a,'name':p.name})
            except Exception as e:messagebox.showerror('Audio',str(e),parent=self.win)
        self.refresh_tracks()
    def remove_track(self):
        if self.tracks.curselection():self.draft['music']['tracks'].pop(self.tracks.curselection()[0]);self.refresh_tracks()
    def shift_track(self,n):
        if not self.tracks.curselection():return
        m=self.draft['music']['tracks'];i=self.tracks.curselection()[0];j=max(0,min(len(m)-1,i+n));m[i],m[j]=m[j],m[i];self.refresh_tracks();self.tracks.selection_set(j)
    def import_theme(self):
        p=filedialog.askopenfilename(parent=self.win,filetypes=[('Tema DVisual','*.dvtheme *.zip')]);
        if p:
            try:self.theme,self.draft=self.store.assets.import_theme(p);self.build()
            except (OSError,ValueError,zipfile.BadZipFile,RuntimeError) as e:messagebox.showerror('Tema',str(e),parent=self.win)
    def export_theme(self):
        p=filedialog.asksaveasfilename(parent=self.win,defaultextension='.dvtheme',filetypes=[('Tema DVisual','*.dvtheme')]);
        if p:
            try:self.store.assets.export(p,self.theme,self.draft)
            except (OSError,ValueError) as e:messagebox.showerror('Tema',str(e),parent=self.win)
    def reset(self):
        if messagebox.askyesno('Restaurar','¿Restaurar apariencia y disposición? No afecta proyectos.',parent=self.win):self.theme='deep_ocean';self.draft=defaults();self.build()
    def apply(self):
        try:self.store.set_appearance(self.theme,self.draft);self.app.appearance_changed();self.cancel()
        except (OSError,ValueError) as e:messagebox.showerror('Apariencia',str(e),parent=self.win)
    def cancel(self):
        if getattr(self,'wall_preview_job',None) is not None:
            self.win.after_cancel(self.wall_preview_job);self.wall_preview_job=None
        self.win.destroy()
