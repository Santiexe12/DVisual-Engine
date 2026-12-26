"""First-run and on-demand guides; UI-only, local per-user markers."""
from __future__ import annotations
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox

# Every card describes an existing control or a real prerequisite, not an automatic action.
GUIDES = {
    "home": ("Bienvenido a D’Visual Engine", (
        ("Tu espacio creativo", "Nueve estudios para crear personajes, movimiento, voces, escenarios y preparar recursos para tus juegos.", "Cada estudio tiene sus propias herramientas. No necesitas conocerlos todos para comenzar."),
        ("Elige lo que quieres crear", "Character crea personajes; Motion captura movimiento; Animation edita clips; Facial trabaja el rostro; Voice genera diálogos.", "Si ya tienes modelos, puedes empezar directamente en Animation, Asset u Optimization."),
        ("Organiza tu mundo y tus archivos", "NPC Drawer permite diseñar rutas y horarios. Asset te ayuda a encontrar recursos. Optimization prepara modelos y Folder Optimizer organiza carpetas.", "Folder Optimizer siempre requiere revisar el plan antes de aplicar cambios."),
        ("Empieza con tu primer proyecto", "En Inicio puedes abrir un estudio o fijar la carpeta de tu juego en Proyectos. Fijar una carpeta es solo un acceso directo: no modifica sus archivos.", "Los estudios conservan sus propios formatos. Guarda y exporta en cada editor."),
        ("Aprende a tu ritmo", "Encontrarás una Guía rápida en cada estudio. Puedes abrirla con F1 y volver a este recorrido desde Primeros pasos.", "Algunos estudios requieren Python, Blender, cámaras o modelos locales. Si falta algo, DVisual te indicará cómo prepararlo."),
    )),
    "character": ("Character Studio · Primeros pasos", (
        ("Crea tu personaje", "Pulsa Nuevo para crear un humano o Abrir para continuar un proyecto. También puedes elegir Importar modelo si ya tienes uno.", "Para crear humanos editables necesitas Blender y MPFB; Configurar MPFB y Elegir Blender te ayudan a prepararlos."),
        ("Define el aspecto", "Usa Forma para ajustar cuerpo y rostro. En Rig y pose selecciona el esqueleto (rig: conjunto de huesos que mueve al personaje). Ropa y Materiales cambian su apariencia.", "Arrastra en el visor para orbitar, usa la rueda para acercarte y comprueba la figura desde varios ángulos."),
        ("Prepara el personaje para tu juego", "En Exportar selecciona el formato y las opciones disponibles. Revisa el informe y guarda los archivos en una carpeta de salida.", "GLB/FBX sirven para otros editores; comprueba escala, huesos y materiales en el motor de destino."),
    )),
    "motion": ("Motion Studio · Primeros pasos", (
        ("Graba o usa un vídeo", "En Capturar elige Detectar cámaras o Importar vídeos. Selecciona cámara principal, calidad Ligero para comenzar y postura. Pulsa Grabar y después Detener y guardar.", "Mantén buena iluminación y el cuerpo visible. Instalar modelos prepara los datos de detección cuando falten."),
        ("Procesa la captura", "En Procesar pulsa Procesar movimiento. Las etapas muestran qué se está calculando. Si usas dos cámaras, calibra y sincroniza antes de reconstruir.", "Sin calibración se estima la profundidad; no es una medición 3D exacta."),
        ("Revisa y comparte", "En Revisar reproduce el esqueleto y recorre la toma. En Exportar guarda un clip y selecciona canonical, GLB o FBX según lo que necesites.", "Canonical conserva los datos; GLB/FBX requieren Blender y personaje compatible. También puedes pasar la toma a Animation."),
    )),
    "animation": ("Animation Studio · Primeros pasos", (
        ("Abre una toma y un personaje", "Crea o abre un proyecto en la cabecera. Usa Importar toma (o Toma de Motion cuando esté disponible) e Importar personaje.", "El retargeting transfiere el movimiento de un esqueleto a otro; ambos deben ser compatibles."),
        ("Ajusta y comprueba el movimiento", "Pulsa Transferir movimiento, revisa el visor y la línea de tiempo. Usa las herramientas de ajustes, rig y objetos según el clip.", "Revisa pies, manos, orientación y contactos antes de exportar. Deshacer y Rehacer permiten corregir ajustes."),
        ("Exporta el clip", "Selecciona el clip, consulta Informe y pulsa Exportar. Completa las opciones de formato y destino.", "Guarda el proyecto y comprueba el resultado en el motor. Conserva la toma original."),
    )),
    "facial": ("Facial Studio · Primeros pasos", (
        ("Crea un proyecto facial", "Pulsa Nuevo o Abrir. En Origen y captura selecciona la fuente de expresiones disponible e importa el audio o los datos compatibles.", "Puedes editar manualmente sin preparar una cámara. Los modelos de captura requieren su propia configuración."),
        ("Da vida al rostro", "Selecciona el personaje compatible y revisa el mapeo de expresiones. Ajusta las curvas y los visemas (formas de la boca al hablar) en la línea de tiempo.", "Importar una voz no crea automáticamente todos los movimientos de boca; revísalos y ajústalos."),
        ("Evalúa antes de exportar", "Guarda ajustes, pulsa Evaluar y comprueba la duración, la reproducción y el mapeo. Pulsa Exportar cuando el proyecto esté listo.", "Para GLB/FBX confirma el mapeo y selecciona el clip corporal si corresponde."),
    )),
    "optimization": ("Optimization Studio · Primeros pasos", (
        ("Prepara una copia de tus modelos", "Crea o abre un proyecto y añade los recursos 3D compatibles. Configura Blender si lo necesitas. Empieza analizando los originales.", "El análisis te permite conocer geometría, texturas y materiales antes de reducirlos."),
        ("Elige cuánto reducir", "Aplica un perfil o ajusta los parámetros de reducción. Un LOD es una versión del modelo con menos detalle para usarla a distancia.", "Protege piezas importantes y compara Original con Resultado en el visor. Menos polígonos no siempre significa mejor calidad."),
        ("Valida y exporta", "Comprueba el resultado y el registro de cada recurso. Exporta a una carpeta de salida y comprueba los archivos en el motor de juego.", "No reemplaces tus modelos originales hasta verificar escala, materiales y apariencia."),
    )),
    "asset": ("Asset Studio · Primeros pasos", (
        ("Abre tu biblioteca", "Pulsa Abrir biblioteca y elige la carpeta de modelos, imágenes, sonidos o animaciones. Leer proyecto Godot permite examinar recursos de un proyecto.", "El análisis se realiza sobre los archivos locales; no necesitas moverlos."),
        ("Encuentra el recurso adecuado", "Usa Buscar recursos, Tipo y los filtros disponibles. Selecciona un resultado para revisar sus detalles, materiales y recomendaciones.", "Revisa el formato, tamaño y compatibilidad con tu juego. Una sugerencia no garantiza que el modelo esté listo."),
        ("Lleva los recursos a tu proyecto", "Selecciona los recursos que necesites y usa las opciones de exportación o catálogo. Elige el destino y revisa los archivos asociados.", "La exportación copia recursos; no elimina el original. Conserva las licencias de los recursos."),
    )),
    "folder_optimizer": ("Folder Optimizer · Primeros pasos", (
        ("Analiza sin modificar archivos", "Pulsa Examinar, selecciona una carpeta y luego Analizar. Filtra los resultados por tipo, tamaño o extensión. Usa Modo Godot solo para un proyecto Godot.", "Analizar no mueve ni borra archivos. Empieza por una carpeta pequeña o una copia."),
        ("Revisa un plan antes de aplicar", "Selecciona solo los archivos que quieras organizar. Elige acción y destino, y pulsa Previsualizar plan. Comprueba las rutas y los posibles riesgos.", "No actives una acción irreversible si no tienes una copia. En Godot cierra el editor antes de aplicar los cambios permitidos."),
        ("Aplica con control y recupera", "Confirma únicamente el plan revisado. Usa Historial para consultar y restaurar las operaciones reversibles o recuperar pendientes.", "Purgar elimina datos de forma definitiva; no es lo mismo que cuarentena. No lo uses para tu primera prueba."),
    )),
    "npc": ("NPC Drawer · Primeros pasos", (
        ("Importa el mapa de tu mundo", "Pulsa Importar para crear un proyecto desde un plano o escenario compatible, o Abrir para continuar uno existente. Usa Escala para calibrar distancias y revisa las capas del mapa.", "La escala y los niveles son importantes para que las rutas correspondan al escenario real."),
        ("Diseña rutas y rutinas", "Usa las herramientas de dibujo para crear rutas y zonas. Finaliza el trazo con Enter o Terminar trazo. En la biblioteca crea entidades y configura horarios y grupos.", "El inspector muestra las propiedades del elemento seleccionado. Usa la simulación para revisar cómo cambian las rutinas con el tiempo."),
        ("Exporta el diseño", "Guarda el proyecto y revisa las validaciones antes de exportar los datos. El adaptador Godot permite conectar rutas y agendas con el juego.", "Las interacciones, reservas, física e IA del videojuego siguen dependiendo de tus controladores."),
    )),
    "voice": ("Voice Studio · Primeros pasos", (
        ("Prepara el motor de voz", "Pulsa Preparar motor y selecciona el modelo de idioma. Si aún no tienes los archivos, revisa el espacio y confirma la descarga o elige archivos locales.", "El motor funciona en CPU. La primera carga puede tardar; comprueba su estado en Diagnóstico. No se envía tu texto a la red."),
        ("Genera una frase", "Selecciona el modelo y una voz oficial o usa Añadir preset. Escribe una frase corta y pulsa Generar. Escucha el resultado con los controles de reproducción.", "Ajusta el texto y regenera si lo necesitas; no hay clonación de voces. Los hilos de CPU controlan el trabajo local."),
        ("Guarda y exporta el diálogo", "Usa Guardar línea para agregar la frase, revisa Diálogos y guarda tu proyecto. Pulsa Exportar para obtener WAV y los archivos de diálogo.", "Importa el WAV en Facial Studio si necesitas animar la boca; la sincronización facial se ajusta allí."),
    )),
}

class Progress:
    """One marker per guide, so independent studio processes never overwrite each other."""
    def __init__(self, home):
        self.root=Path(home)/"primeros_pasos_v1"
    def seen(self,key):
        if key not in GUIDES:raise ValueError(key)
        return (self.root/(key+".done")).is_file()
    def mark(self,key):
        if key not in GUIDES:raise ValueError(key)
        self.root.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(prefix=".guide-",dir=self.root)
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as f:f.write("1\n")
            os.replace(name,self.root/(key+".done"))
        finally:
            if os.path.exists(name):os.unlink(name)

class Tour:
    def __init__(self,root,key,home,colors,font,on_finish=None):
        self.root=root;self.key=key;self.progress=Progress(home);self.colors=colors;self.font=font;self.index=0;self.on_finish=on_finish;self.finished=False
        title,self.cards=GUIDES[key]
        c=colors;self.win=tk.Toplevel(root);w=self.win
        w.withdraw();w.title(title);w.configure(bg=c["bg"]);w.transient(root)
        self.width=min(640,max(300,root.winfo_screenwidth()-56));self.wrap=self.width-70
        w.geometry(f"{self.width}x{min(470,max(370,root.winfo_screenheight()-80))}")
        w.minsize(min(460,self.width),min(350,root.winfo_screenheight()-90))
        # Explicitly use the original UI theme and a stable, accessibility-friendly font.
        self.head=tk.Label(w,text=title,bg=c["bg"],fg=c["text"],font=font(14,"bold"),anchor="w",wraplength=self.wrap,justify="left")
        self.head.pack(fill="x",padx=22,pady=(17,2))
        self.step=tk.Label(w,bg=c["bg"],fg=c["accent"],font=font(10,"bold"),anchor="w")
        self.step.pack(fill="x",padx=22,pady=(0,10))
        self.bar=ttk.Progressbar(w,maximum=len(self.cards),mode="determinate");self.bar.pack(fill="x",padx=22)
        # Footer is reserved first: next/skip remain reachable even on short screens.
        foot=tk.Frame(w,bg=c["bg"]);foot.pack(side="bottom",fill="x",padx=22,pady=14)
        self.skip=ttk.Button(foot,text="Omitir guía",command=lambda:self.finish(True));self.skip.pack(side="left")
        self.next=ttk.Button(foot,text="Siguiente",style="Accent.TButton",command=self.advance);self.next.pack(side="right")
        self.prev=ttk.Button(foot,text="Anterior",command=self.back);self.prev.pack(side="right",padx=6)
        box=tk.Frame(w,bg=c["panel"],highlightbackground=c["border"],highlightthickness=1);box.pack(fill="both",expand=True,padx=22,pady=(14,0))
        self.title=tk.Label(box,bg=c["panel"],fg=c["text"],font=font(17,"bold"),anchor="w",justify="left",wraplength=self.wrap-12);self.title.pack(fill="x",padx=16,pady=(15,7))
        self.body=tk.Label(box,bg=c["panel"],fg=c["text"],font=font(11,"normal"),anchor="nw",justify="left",wraplength=self.wrap-12);self.body.pack(fill="x",padx=16)
        self.tip=tk.Label(box,bg=c["panel"],fg=c["muted"],font=font(10,"normal"),anchor="nw",justify="left",wraplength=self.wrap-12);self.tip.pack(fill="x",padx=16,pady=(13,10))
        w.protocol("WM_DELETE_WINDOW",lambda:self.finish(False))
        w.bind("<Escape>",lambda e:self.finish(False));w.bind("<Right>",lambda e:self.advance());w.bind("<Left>",lambda e:self.back())
        # Reflow text when resized. No recurring loop.
        def resize(e):
            wrap=max(180,e.width-32)
            for label in (self.title,self.body,self.tip):label.configure(wraplength=wrap)
        box.bind("<Configure>",resize)
        # The guide is an owned, non-blocking tool window. No modal grab:
        # the user can practice in the studio while following the cards.
        self.render();w.deiconify();w.lift();self.next.focus_set()
    def render(self):
        title,body,tip=self.cards[self.index];self.step.config(text=f"Paso {self.index+1} de {len(self.cards)}");self.bar.configure(value=self.index+1)
        self.title.config(text=title);self.body.config(text=body);self.tip.config(text="Ten en cuenta: "+tip)
        self.prev.config(state="disabled" if self.index==0 else "normal")
        self.next.config(text=("Empezar" if self.key=="home" else "Empezar a trabajar") if self.index==len(self.cards)-1 else "Siguiente")
    def back(self):
        if self.finished:return
        if self.index>0:self.index-=1;self.render()
    def advance(self):
        if self.finished:return
        if self.index+1==len(self.cards):self.finish(True)
        else:self.index+=1;self.render()
    def finish(self,remember):
        if self.finished:return
        self.finished=True
        if remember:
            try:self.progress.mark(self.key)
            except OSError as e:messagebox.showwarning("Primeros pasos","No se pudo guardar la preferencia. Puedes continuar.\n"+str(e),parent=self.win)
        # Closing a guide must never close its owner or quit an event loop.
        if self.win.winfo_exists():
            self.win.withdraw();self.win.destroy()
        callback,self.on_finish=self.on_finish,None
        if callback and self.root.winfo_exists():callback()

def open_tour(root,key,home,colors,font,on_finish=None):
    old=getattr(root,"_dv_tour",None)
    if old and old.win.winfo_exists():old.win.lift();return old
    root._dv_tour=Tour(root,key,home,colors,font,on_finish)
    return root._dv_tour

def auto_tour(root,key,home,colors,font):
    if os.environ.get("DV_GUIDED_UI")!="1" or Progress(home).seen(key):return
    def show():
        if root.winfo_exists() and not Progress(home).seen(key):open_tour(root,key,home,colors,font)
    root.after(450,show)
