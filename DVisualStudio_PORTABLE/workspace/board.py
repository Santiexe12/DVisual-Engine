"""Canvas-first launcher page. No full-size opaque content window hides wallpaper."""
from __future__ import annotations
from dvisual_i18n import localized_search
import tkinter as tk
from tkinter import font as tkfont
from .custom import placement
from .wallpaper import SurfaceCache,wallpaper_photo
from .palette import mix,readable,rounded_points,STUDIO_ACCENTS
import unicodedata

CATEGORIES=(
    ("all","Todos",()),
    ("creation","Personajes y voz",("character","facial","voice")),
    ("motion","Movimiento",("motion","animation")),
    ("world","Escenarios",("npc",)),
    ("resources","Recursos",("optimization","asset","folder_optimizer")),
)
SEARCH_WORDS={
    "character":"humano persona ropa avatar rig esqueleto modelado personaje 3d human person clothing avatar rig skeleton modeling character",
    "motion":"mocap cámara video grabar captura cuerpo manos camera video recording capture body hands",
    "animation":"retarget clip esqueleto movimiento fbx glb skeleton movement animation",
    "facial":"cara rostro boca labios visemas lipsync expresion face mouth lips expression",
    "voice":"tts texto voz audio wav dialogo sintetizar speech text voice dialogue synthesize",
    "npc":"mapa población rutas horarios navegación personaje no jugador map population routes schedule navigation nonplayer",
    "optimization":"lod rendimiento móvil reducir poligonos texturas performance mobile reduce polygons textures",
    "asset":"biblioteca modelo sonido recurso imagen library model sound assets image",
    "folder_optimizer":"carpetas limpiar duplicados cuarentena restaurar godot folders clean duplicates quarantine restore",
}
def normalize(text):
    return "".join(x for x in unicodedata.normalize("NFKD",text.casefold()) if not unicodedata.combining(x))
def matching_keys(layout,info,category,query):
    q=normalize(query.strip());allowed=next((ks for k,_,ks in CATEGORIES if k==category),())
    return [k for k in layout["studio_order"] if (not allowed or k in allowed) and (layout["tiles"][k]["visible"] or bool(q)) and all(word in normalize(" ".join(localized_search(s) for s in info[k][:3])+" "+SEARCH_WORDS[k]+" "+layout["tiles"][k]["group"]) for word in q.split())]

def grid_geometry(width, preferred, wallpaper, scale=100):
    """Margins and responsive card widths, without changing saved LEGO order."""
    margin=24 if width>=700 else 14
    available=max(200,width-2*margin)
    # On wide screens keep a little room for artwork; cards never fill the whole photo.
    content=min(available, max(850,round(available*.81))) if wallpaper and available>=1150 else available
    unit=scale/100
    cols=min(preferred,3 if content>=940*unit else 2 if content>=(620 if wallpaper else 558)*unit else 1)
    return margin,content,cols

def title_for(key,info):return info[key][0] if key in ("folder_optimizer","npc") else info[key][0]+" Studio"

class Board:
    def __init__(self,app,canvas,info):
        self.app=app;self.cv=canvas;self.info=info;self.surfaces=SurfaceCache(canvas)
        self.widgets=[];self.images=[];self.bg_image=None;self.bg_offset=(0,0);self.bg_item=None;self.dimmer=None
        self.bgw=0;self.bgh=0;self.bg_key=None;self.frame=0;self.job=None;self.bg_error=None
        c=app.c
        self.search=tk.Entry(canvas,textvariable=app.query,bg=c["panel"],fg=c["text"],insertbackground=c["text"],font=app.font(11),relief="flat",highlightthickness=1,highlightbackground=c["border"],highlightcolor=c["accent"])
        self.search.bind('<Escape>',lambda e:app.query.set(''))
        self.fonts={}
    def close(self):
        if self.job is not None:
            try:self.cv.after_cancel(self.job)
            except tk.TclError:pass
            self.job=None
    def move_background(self):
        """Wallpaper is viewport-fixed while document controls scroll."""
        if self.bg_item:
            y=self.cv.canvasy(0)
            self.cv.coords(self.bg_item,self.bg_offset[0],y+self.bg_offset[1])
        if self.dimmer:self.cv.coords(self.dimmer,0,self.cv.canvasy(0))
    def background(self,w,h,restart=False):
        lay=self.app.store.state['layout'];key=lay['wallpaper']
        sig=(key,w,h,lay['wallpaper_mode'],lay['wallpaper_dim'],self.app.c['bg'])
        if not restart and sig==self.bg_key:return
        self.close();self.bg_key=sig;self.bgw=w;self.bgh=h;self.frame=0
        self.cv.delete('wallpaper');self.bg_item=self.dimmer=None;self.bg_image=None;self.dim_image=None;self.bg_error=None
        if not key:return
        try:
            self._paint_frame()
            if lay['animate_background'] and key.endswith('.gif'):self.job=self.cv.after(220,self.advance)
        except (OSError,ValueError,tk.TclError,EOFError) as e:
            self.cv.delete('wallpaper');self.bg_item=self.dimmer=None;self.bg_error='Fondo no disponible. Revisa la imagen en Personalizar HUD.'
    def _paint_frame(self):
        lay=self.app.store.state['layout'];path=self.app.store.assets.path(lay['wallpaper']);w,h=self.bgw,self.bgh
        image,x,y=wallpaper_photo(self.cv,path,w,h,lay['wallpaper_mode'],self.frame,self.app.c['bg'])
        self.bg_image=image;self.bg_offset=(x,y)
        if self.bg_item:self.cv.itemconfigure(self.bg_item,image=image)
        else:self.bg_item=self.cv.create_image(x,y,anchor='nw',image=image,tags=('wallpaper','wallpaper_image'));self.cv.tag_lower(self.bg_item)
        if lay['wallpaper_dim'] and not self.dimmer:
            self.dim_image=self.surfaces.get(w,h,self.app.c['bg'],lay['wallpaper_dim']/100)
            self.dimmer=self.cv.create_image(0,0,anchor='nw',image=self.dim_image,tags=('wallpaper','wallpaper_dim'))
            self.cv.tag_raise(self.dimmer,self.bg_item)
        self.move_background()
    def advance(self):
        self.job=None
        if not self.cv.winfo_exists():return
        try:
            self.frame+=1
            try:self._paint_frame()
            except (EOFError,tk.TclError):
                self.frame=0;self._paint_frame()
            self.job=self.cv.after(240,self.advance)
        except (OSError,ValueError,tk.TclError,EOFError):pass
    @property
    def colors(self):return self.app.c
    def font(self,size,bold=False):
        key=(size,bold)
        if key not in self.fonts:self.fonts[key]=tkfont.Font(root=self.cv,font=self.app.font(size,bold))
        return self.fonts[key]
    def tw(self,text,size=11,bold=False):return self.font(size,bold).measure(text)
    def lines(self,text,width,size=11,bold=False):
        f=self.font(size,bold);width=max(12,width);result=[]
        for line in str(text).split('\n'):
            row=''
            for word in line.split():
                if f.measure((row+' '+word).strip())<=width:row=(row+' '+word).strip();continue
                if row:result.append(row);row=''
                while word and f.measure(word)>width:
                    n=max(1,min(len(word),int(len(word)*width/max(1,f.measure(word)))))
                    while n>1 and f.measure(word[:n])>width:n-=1
                    result.append(word[:n]);word=word[n:]
                row=word
            result.append(row)
        return '\n'.join(result)
    def text_height(self,text,width,size=11,bold=False):
        return self.font(size,bold).metrics('linespace')*max(1,len(self.lines(text,width,size,bold).splitlines()))
    def text(self,x,y,text,size=11,bold=False,color=None,width=None):
        if width:text=self.lines(text,width,size,bold)
        return self.cv.create_text(x,y,text=text,anchor='nw',font=self.font(size,bold),fill=color or self.colors['text'],tags='page')
    def panel(self,x,y,w,h,color=None,opacity=None,border=True):
        w=max(1,round(w));h=max(1,round(h));c=self.colors;lay=self.app.store.state['layout'];fill=color or c['panel']
        a=(lay['panel_opacity']/100 if lay['wallpaper'] else 1) if opacity is None else opacity
        if a>=.999 or not lay['wallpaper']:
            self.cv.create_polygon(*rounded_points(x,y,w,h,13),fill=fill,outline=c["border"] if border else fill,width=1,tags="page")
        else:
            im=self.surfaces.get(w,h,fill,a);self.images.append(im);self.cv.create_image(x,y,anchor='nw',image=im,tags='page')
        if border and lay['wallpaper'] and a<.999:self.cv.create_rectangle(x,y,x+w,y+h,outline=c['border'],width=1,tags='page')
    def button(self,x,y,label,action,primary=False,width=None,height=None,accent=None,launch=False):
        b=self.app.button(self.cv,label,action,primary,bg=accent)
        # Make buttons compact rather than giant purple bars.
        b.configure(padx=8,pady=3)
        width=width or max(75,b.winfo_reqwidth());height=height or max(30,b.winfo_reqheight())
        self.cv.create_window(x,y,anchor='nw',window=b,width=width,height=height,tags='page')
        self.widgets.append(b)
        if launch:self.app.buttons.append(b)
        return width,height
    def icon(self,x,y,key,accent,size=36):
        lay=self.app.store.state['layout'];custom=lay['tiles'][key]['icon']
        if custom:
            try:
                from .media import photo
                im=photo(self.cv,self.app.store.assets.path(custom),size,size);self.images.append(im)
                self.cv.create_image(x+size/2,y+size/2,image=im,tags='page');return
            except (OSError,ValueError,tk.TclError):pass
        # Draw existing native line icon in a small chip, independent of card transparency.
        widget=self.app.icon(self.cv,key,accent,mix(self.colors['panel'],accent,.10),size);self.widgets.append(widget)
        self.cv.create_window(x,y,anchor='nw',window=widget,width=size,height=size,tags='page')
    def focus_search(self):
        if not self.search.winfo_exists():return
        ids=self.cv.find_withtag("search_box")
        if ids:
            region=self.cv.bbox(ids[0])
            if region:
                full=max(self.cv.winfo_height(),self.content_height)
                y0=self.cv.canvasy(0);y1=y0+self.cv.winfo_height()
                if region[1]<y0 or region[3]>y1:self.cv.yview_moveto(max(0,(region[1]-15)/full))
        self.search.focus_set()
    def hero(self,x,y,cw):
        app=self.app;c=self.colors;lay=app.store.state["layout"]
        latest=next((r["studio"] for r in app.store.state["recent_launches"] if lay["tiles"][r["studio"]]["visible"]),None)
        key=latest or ("character" if lay["tiles"]["character"]["visible"] else next(k for k in lay["studio_order"] if lay["tiles"][k]["visible"]))
        name=title_for(key,self.info);accent=readable(lay["tiles"][key]["accent"] or STUDIO_ACCENTS[key],c["panel"],3)
        start_label="Continuar" if latest else "Abrir estudio"
        large=cw>=530*self.app.store.state["layout"]["font_scale"]/100
        split=int(cw*.57) if large else cw
        pad=18;tw=split-pad*2
        heading="Bienvenido a D’Visual Engine"
        desc="Crea personajes, animaciones, voces y recursos para tu próximo videojuego."
        htitle=self.text_height(heading,tw,22,True);hdesc=self.text_height(desc,tw,11)
        left_h=pad+htitle+7+hdesc+12+34+pad
        right_w=cw-split if large else cw
        right_tw=max(70,right_w-(85 if large else 90))
        right_heading=self.text_height(name,right_tw,15,True);right_sub=self.text_height(self.info[key][1],right_tw,10)
        right_h=18+self.text_height("Último estudio" if latest else "Recomendado para empezar",max(70,right_w-43),9,True)+7+max(42,right_heading+5+right_sub)+10+34+16
        small_btn=max(110,self.tw(start_label,10,True)+28)
        small_width=max(70,cw-20-76-small_btn-22)
        compact_h=max(88,18+self.text_height("Último estudio" if latest else "Recomendado para empezar",small_width,9,True)+self.text_height(name,small_width,15,True)+self.text_height(self.info[key][1],small_width,10)+15)
        if not large and cw>=360:hh=left_h+compact_h+13
        else:hh=max(left_h,right_h) if large else left_h+right_h+8
        self.panel(x,y,cw,hh,color=c["panel"],opacity=max(.76,lay["panel_opacity"]/100))
        # The right card is a purposeful resume area, not a decorative banner.
        rx=x+split+5 if large else x+10;ry=y+9 if large else y+left_h-1
        rw=cw-split-15 if large else cw-20;rh=hh-18 if large else (compact_h if cw>=360 else right_h-6)
        self.panel(rx,ry,rw,rh,color=mix(c["panel"],c["accent"],.11),opacity=.94)
        self.text(x+pad,y+pad,heading,22,True,width=tw)
        self.text(x+pad,y+pad+htitle+7,desc,11,color=c["muted"],width=tw)
        bw=min(tw,max(132,self.tw("Primeros pasos",10,True)+26))
        self.button(x+pad,y+left_h-pad-34,"Primeros pasos",app.guide,True,width=bw,height=34)
        # Distinct second action with native module icon.
        eyebrow="Último estudio" if latest else "Recomendado para empezar"
        compact=not large and cw>=360
        rtw=max(70,rw-70-(small_btn+12 if compact else 0))
        if compact:
            self.icon(rx+14,ry+(rh-39)/2,key,accent,39)
            self.text(rx+62,ry+10,eyebrow,9,True,readable(c["accent"],mix(c["panel"],c["accent"],.11)),width=rtw)
            iy=ry+12+self.text_height(eyebrow,rtw,9,True)
            self.text(rx+62,iy,name,15,True,width=rtw)
            self.text(rx+62,iy+self.text_height(name,rtw,15,True)+3,self.info[key][1],10,color=c["muted"],width=rtw)
            self.button(rx+rw-small_btn-12,ry+(rh-34)/2,start_label,lambda:app.launch(key),True,width=small_btn,height=34,launch=True)
        else:
            self.text(rx+14,ry+11,eyebrow,9,True,readable(c["accent"],mix(c["panel"],c["accent"],.11)),width=rw-28)
            iy=ry+11+self.text_height(eyebrow,rw-28,9,True)+8
            self.icon(rx+14,iy,key,accent,39)
            self.text(rx+62,iy,name,15,True,width=rtw)
            self.text(rx+62,iy+self.text_height(name,rtw,15,True)+3,self.info[key][1],10,color=c["muted"],width=rtw)
            bw2=min(rw-28,max(108,self.tw(start_label,10,True)+28))
            self.button(rx+14,ry+rh-45,start_label,lambda:app.launch(key),True,width=bw2,height=33,launch=True)
        return y+hh+16
    def filters(self,x,y,cw):
        c=self.colors;app=self.app;cv=self.cv
        keys=matching_keys(app.store.state["layout"],self.info,app.category,app.query.get())
        heading="Estudios"
        if app.category!="all" or app.query.get().strip():heading=f"Resultados ({len(keys)})"
        th=self.text_height(heading,cw-24,17,True)
        search_w=max(120,min(290,int(cw*.47)))
        wide=cw-search_w>=self.tw(heading,17,True)+43
        search_h=max(34,self.font(10).metrics("linespace")+14)
        sy=y if wide else y+th+6
        if app.store.state["layout"]["wallpaper"]:
            self.panel(x-3,y-5,cw+6,(sy-y)+search_h+10,color=c["bg"],opacity=.95,border=False)
        self.text(x,y+3,heading,17,True,width=cw-20 if not wide else cw-search_w-24)
        sx=x+cw-search_w if wide else x
        if not wide:search_w=cw
        self.panel(sx,sy,search_w,search_h,color=c["panel"],opacity=.97)
        self.text(sx+10,sy+(search_h-self.font(10).metrics("linespace"))/2,"⌕",11,True,c["muted"])
        # The search label is always visible on compact screens, even without placeholder APIs.
        label_w=max(45,self.tw("Buscar",9)+9)
        self.text(sx+27,sy+(search_h-self.font(9).metrics("linespace"))/2,"Buscar",9,color=c["muted"])
        clear_w=30 if app.query.get() else 0
        cv.create_window(sx+27+label_w,sy+2,anchor="nw",window=self.search,width=max(40,search_w-33-label_w-clear_w),height=search_h-4,tags=("page","search_box"))
        if clear_w:self.button(sx+search_w-clear_w-1,sy+2,"×",lambda:app.query.set(""),width=clear_w,height=search_h-4)
        y=sy+search_h+10
        # Wrap category buttons naturally rather than clipping in narrower windows.
        xx=x;bh=max(30,self.font(10,True).metrics("linespace")+13)
        for key,label,_ in CATEGORIES:
            bw=min(cw,max(60,self.tw(label,10,True)+25))
            if xx+bw>x+cw+1:xx=x;y+=bh+6
            active=app.category==key
            self.button(xx,y,label,lambda k=key:app.filter_category(k),primary=active,width=bw,height=bh,accent=c["active"] if active else c["panel_hover"])
            xx+=bw+6
        y+=bh+12
        return y,keys
    def render(self,reset=False):
        cv=self.cv;app=self.app;c=self.colors;lay=app.store.state["layout"]
        if not cv.winfo_exists():return
        w,h=cv.winfo_width(),cv.winfo_height()
        if w<50 or h<50:return
        old_y=max(0,cv.canvasy(0))
        search_focused=cv.focus_get()==self.search
        cursor=self.search.index("insert") if search_focused else 0
        cv.delete("page")
        for widget in self.widgets:widget.destroy()
        self.widgets=[];self.images=[];app.buttons=[]
        self.background(w,h)
        x,cw,cols=grid_geometry(w,lay["columns"],bool(lay["wallpaper"]),lay["font_scale"]);app.columns=cols
        y=17
        for message in filter(None,(app.store.warning,self.bg_error)):
            hh=self.text_height(message,cw-28,10)+20;self.panel(x,y,cw,hh)
            self.text(x+14,y+10,message,10,color=c["danger"],width=cw-28);y+=hh+10
        if app.page=="home":
            y=self.hero(x,y,cw)
        elif app.page=="projects":
            title="Tus proyectos";sub="Gestiona proyectos, recursos y transferencias entre estudios."
            hh=self.text_height(title,cw-28,22,True)+self.text_height(sub,cw-28,11)+29
            self.panel(x,y,cw,hh,color=c["bg"],opacity=.86,border=False)
            self.text(x+12,y+5,title,22,True,width=cw-24)
            self.text(x+12,y+9+self.text_height(title,cw-24,22,True),sub,11,color=c["muted"],width=cw-24);y+=hh+12
        if app.page=="projects":
            self.button(x,y,"Gestionar proyecto DVisual",app.open_project_hub,True,width=245,height=36);y+=48
        if app.page in ("home","studios"):
            y,keys=self.filters(x,y,cw)
            if not keys:
                self.panel(x,y,cw,90);self.text(x+13,y+9,"No hay estudios con esos filtros.",11,color=c["muted"],width=cw-26)
                self.button(x+13,y+43,"Limpiar filtros",app.reset_filters,width=max(130,self.tw("Limpiar filtros",10,True)+25),height=31);y+=103
            else:y=self.cards(x,y,cw,cols,keys)+14
        if app.page in ('home','projects'):
            rows=app.store.state['projects'][:3] if app.page=='home' else app.store.state['projects']
            sh=max(43,self.font(14,True).metrics('linespace')+17)
            self.panel(x,y,cw,sh,color=c['bg'],opacity=.82,border=False)
            self.text(x+12,y+10,'Proyectos fijados' if app.page=='home' else 'Mis carpetas',14,True)
            bw=max(112,self.tw('+ Añadir carpeta',10,True)+24);self.button(x+cw-bw-8,y+5,'+ Añadir carpeta',app.add_project,True,width=bw,height=sh-10)
            y+=sh+8
            if not rows:
                empty='Fija una carpeta de tu juego para volver a ella desde DVisual. No se modificarán sus archivos.';hh=self.text_height(empty,cw-26,10)+24;self.panel(x,y,cw,hh);self.text(x+13,y+11,empty,10,color=c['muted'],width=cw-26);y+=hh+9
            for item in rows:
                p=item['path'];bw=max(95,self.tw('Abrir carpeta',10,True)+21);remove=app.page=='projects';rw=64 if remove else 0
                avail=max(80,cw-bw-rw-47);hh=max(64,self.text_height(item['name'],avail,12,True)+self.text_height(p,avail,9)+23)
                self.panel(x,y,cw,hh);self.text(x+12,y+9,item['name'],12,True,width=avail)
                self.text(x+12,y+12+self.text_height(item['name'],avail,12,True),p,9,color=c['muted'],width=avail)
                self.button(x+cw-bw-rw-15,y+(hh-30)//2,'Abrir carpeta',lambda p=p:app.open_dir(p),width=bw,height=30)
                if remove:self.button(x+cw-rw-7,y+(hh-30)//2,'Quitar',lambda p=p:app.remove_project(p),width=rw,height=30)
                y+=hh+8
            if app.page=='home' and len(app.store.state['projects'])>3:
                self.button(x,y,'Ver todos los proyectos',lambda:app.navigate('projects'));y+=44
        y+=18
        self.content_height=max(y,h)
        cv.configure(scrollregion=(0,0,w,self.content_height))
        cv.yview_moveto(0 if reset else old_y/max(1,self.content_height))
        self.move_background()
        if search_focused and app.page!="projects":self.search.focus_set();self.search.icursor(cursor)
        app.update_status()
    def cards(self,x,y,cw,cols,keys):
        cv=self.cv;app=self.app;c=self.colors;lay=app.store.state["layout"];tiles=lay["tiles"];gap=14;cell=(cw-(cols-1)*gap)/cols
        p=placement(keys,tiles,cols);heights={};details={}
        action_h=max(33,self.font(10,True).metrics("linespace")+14)
        for key,row,col,span in p:
            t=tiles[key];width=cell*span+gap*(span-1);_,subtitle,desc,_=self.info[key];name=title_for(key,self.info)
            avail=width-77
            hd=self.text_height(name,avail,13,True)
            if t["group"]:hd+=3+self.text_height(t["group"],avail,9)
            if t["height"]!="compact":hd+=3+self.text_height(subtitle,avail,10)
            hd=max(42,hd)
            body=self.text_height(desc,width-30,10)+9 if t["height"]!="compact" else 0
            hh=14+hd+9+body+action_h+13+(22 if t["height"]=="large" else 0)
            heights[row]=max(heights.get(row,0),hh);details[key]=(hd,body)
        row_y={};v=y
        for row in sorted(heights):row_y[row]=v;v+=heights[row]+gap
        for key,row,col,span in p:
            t=tiles[key];name=title_for(key,self.info);_,subtitle,desc,_=self.info[key]
            accent=readable(t["accent"] or STUDIO_ACCENTS[key],c["panel"],3)
            xx=x+col*(cell+gap);yy=row_y[row];width=cell*span+gap*(span-1);hh=heights[row];hd,body=details[key]
            self.panel(xx,yy,width,hh)
            cv.create_line(xx+2,yy+18,xx+2,yy+hh-18,fill=accent,width=3,capstyle="round",tags="page")
            self.icon(xx+14,yy+14,key,accent,40)
            tx=xx+64;ty=yy+13;avail=width-77
            self.text(tx,ty,name,13,True,width=avail);ty+=self.text_height(name,avail,13,True)+3
            if t["group"]:
                self.text(tx,ty,t["group"],9,color=readable(accent,c["panel"]),width=avail);ty+=self.text_height(t["group"],avail,9)+3
            if t["height"]!="compact":self.text(tx,ty,subtitle,10,color=c["muted"],width=avail)
            if body:self.text(xx+15,yy+17+hd,desc,10,color=c["muted"],width=width-30)
            ay=yy+hh-action_h-10
            cv.create_line(xx+13,ay-6,xx+width-13,ay-6,fill=c["border"],width=1,tags="page")
            bwidth=max(94,self.tw("Abrir",10,True)+30)
            guide_w=max(70,self.tw("Guía",10,True)+24)
            if width>=bwidth+guide_w+32:self.button(xx+12,ay,"Guía",lambda k=key:app.guide(k),width=guide_w,height=action_h)
            # Per-tile custom colors are honored; default actions use a quieter studio-specific tone.
            ac=t["accent"] or mix(c["panel"],STUDIO_ACCENTS[key],.60)
            self.button(xx+width-bwidth-12,ay,"Abrir",lambda k=key:app.launch(k),True,width=bwidth,height=action_h,accent=ac,launch=True)
        return v
