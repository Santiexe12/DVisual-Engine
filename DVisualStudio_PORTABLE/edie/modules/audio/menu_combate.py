import array
import io
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import wave
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from eventos import catalog
from studio_ui import Listing
from storage import snapshot
from conectar import install, write_atomic

TIMBRES = ("Grito de cacería", "Pulso eléctrico", "Golpe grave")
# Nombres cotidianos; cada estilo elige automáticamente los parámetros.
PRESETS = {
    "Impacto fuerte": (TIMBRES[2], 140, .55),
    "Alerta de peligro": (TIMBRES[1], 310, .75),
    "Grito de cacería (sintético)": (TIMBRES[0], 210, .8),
    "Recompensa brillante": (TIMBRES[1], 440, .45),
    "Golpe oscuro": (TIMBRES[2], 85, 1.0),
    "Aviso corto": (TIMBRES[1], 260, .24),
}
PITCHES = {"Grave": .65, "Normal": 1, "Agudo": 1.55}
LENGTHS = {"Corto": .55, "Normal": 1, "Largo": 1.8}


def sintetizar(timbre, tono, duracion):
    rate = 22050
    pcm = array.array("h")
    rng = random.Random(19)
    phase = noise = 0.0
    for i in range(round(rate*duracion)):
        t = i/rate
        u = t/duracion
        noise = .72*noise + .28*rng.uniform(-1,1)
        if timbre == TIMBRES[0]:
            freq = tono*(.62+.86*math.sin(math.pi*u)+.04*math.sin(46*t))
        elif timbre == TIMBRES[1]:
            freq = tono*(1+int(u*4)*.35)
        else:
            freq = tono*(.25+.88*math.exp(-13*u))
        phase += math.tau*freq/rate
        v = math.sin(phase)
        if timbre == TIMBRES[0]:
            v = .58*v+.27*math.sin(phase*3)+noise*.6
        elif timbre == TIMBRES[1]:
            v = (.7*v+.25*math.sin(2*phase))*(.65+.35*math.cos(38*t))
        else:
            v = (.85*v+.9*noise*math.exp(-10*u))*math.exp(-3*u)
        envelope = min(1,t/.015)*(1-u)**.85
        pcm.append(int(26000*envelope*max(-1,min(1,v))))
    if sys.byteorder != "little": pcm.byteswap()
    out = io.BytesIO()
    with wave.open(out,"wb") as stream:
        stream.setparams((1,2,rate,0,"NONE",""))
        stream.writeframes(pcm.tobytes())
    return out.getvalue()

def main(parent=None, project_provider=None):
    root=parent if parent is not None else tk.Tk()
    if parent is None:
        root.title("D´evil Studio · Audio")
        root.minsize(850, 570)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(0, weight=1)
    panel=ttk.Frame(root,padding=16)
    panel.grid(sticky="nsew")
    project=None
    imported=None
    player=None
    temp=tempfile.TemporaryDirectory()
    preview=Path(temp.name)/"prueba.wav"
    events,_=catalog()
    category=tk.StringVar(value="Todos")
    search=tk.StringVar()
    name=tk.StringVar(value="")
    preset=tk.StringVar(value="Impacto fuerte")
    pitch=tk.StringVar(value="Normal")
    duration=tk.StringVar(value="Normal")
    visible_keys=[]
    selected=None
    status=tk.StringVar(value="Conecta el proyecto para guardar tus sonidos.")
    source=tk.StringVar(value="Sonido creado por el programa")
    def action(fn):
        def run():
            try: fn()
            except Exception as exc: messagebox.showerror("Sonidos de combate",str(exc))
        return run
    def key():
        if selected is None: raise ValueError("Elige primero un anuncio de la lista.")
        return selected
    def target():
        if not project: raise ValueError("Primero selecciona project.godot.")
        return project.parent/"audio/sfx/combate"/(key()+".wav")
    def info(*_):
        if project and selected is not None:
            status.set(("Personalizado" if target().is_file() else "Original del juego")+" · "+name.get())
    def connect():
        nonlocal project, events
        path=project_provider() if project_provider is not None else filedialog.askopenfilename(title="Selecciona project.godot de Zombodiac",filetypes=[("Proyecto Godot","project.godot")])
        if not path and project_provider is not None: raise ValueError("Selecciona un proyecto en Herramientas antes de abrir Audio Studio.")
        if path:
            candidate=Path(path)
            if not messagebox.askyesno("Conectar Audio Studio","Cierra Godot. ¿Aplicar los cambios de audio con respaldo?"):return
            report=install(candidate)
            project=candidate
            events,_=catalog(project.parent)
            categories.configure(values=["Todos"]+list(dict.fromkeys(v[0] for v in events.values())))
            category.set("Todos")
            refresh()
            messagebox.showinfo("Conexión",report)
    def reset_source(*_):
        nonlocal imported
        imported=None
        source.set("Sonido creado por el programa")
    def choose():
        nonlocal imported
        path=filedialog.askopenfilename(filetypes=[("Audio WAV PCM","*.wav")])
        if path:
            data=Path(path).read_bytes()
            with wave.open(io.BytesIO(data)) as f:
                if not f.getnframes() or f.getnchannels() not in (1,2) or f.getsampwidth() != 2 or f.getframerate() > 48000 or f.getnframes()/f.getframerate()>10: raise ValueError("Usa WAV PCM de 16 bits, mono o estéreo, máximo 48 kHz y 10 segundos.")
            imported=data
            source.set("Archivo elegido: "+Path(path).name)
    def draft():
        if imported is not None: return imported
        timbre, hz, seconds = PRESETS[preset.get()]
        return sintetizar(timbre, hz*PITCHES[pitch.get()], seconds*LENGTHS[duration.get()])
    def stop():
        nonlocal player
        if os.name=="nt":
            import winsound
            winsound.PlaySound(None,0)
        elif player and player.poll() is None:
            player.terminate()
            player.wait()
        player=None
    def play(data):
        nonlocal player
        stop()
        preview.write_bytes(data)
        if os.name=="nt":
            import winsound
            winsound.PlaySound(str(preview),winsound.SND_FILENAME|winsound.SND_ASYNC)
        else:
            cmd=next((c for c in ("afplay","aplay","paplay","ffplay") if shutil.which(c)),None)
            if not cmd: raise ValueError("Para escuchar la prueba instala un reproductor como ffplay.")
            player=subprocess.Popen([cmd]+(["-nodisp","-autoexit","-loglevel","quiet"] if cmd=="ffplay" else [])+[str(preview)])
    def save():
        wanted=key()
        if not project:
            connect()
            if not project:return
        if selected != wanted:
            raise ValueError("El anuncio cambió al conectar. Selecciónalo de nuevo antes de guardar.")
        dest=target()
        if dest.exists() and not messagebox.askyesno("Cambiar sonido", "¿Reemplazar el sonido guardado de este anuncio?"):
            return
        dest.parent.mkdir(parents=True,exist_ok=True)
        snapshot(dest)
        write_atomic(dest,draft())
        info()
        status.set("Guardado · "+name.get()+". Reimporta en Godot y reinicia el juego.")
    def restore():
        dest=target()
        if dest.exists() and messagebox.askyesno("Restaurar","¿Quitar el audio personalizado de este evento?"):
            snapshot(dest)
            dest.unlink()
        info()
    def saved():
        if not target().exists():raise ValueError("Este evento usa el sonido original. Guarda primero un sonido personalizado.")
        play(target().read_bytes())
    def export():
        path=filedialog.asksaveasfilename(defaultextension=".wav",initialfile=key()+".wav",filetypes=[("Audio WAV","*.wav")])
        if path: Path(path).write_bytes(draft()); status.set("WAV exportado: "+Path(path).name)
    ttk.Label(panel,text="AUDIO · Ponle sonido a cada anuncio",font=("Segoe UI",17,"bold")).pack(anchor="w")
    ttk.Label(panel,text="Elige el anuncio, el sonido que quieres y guárdalo.").pack(anchor="w",pady=(2,8))
    ttk.Button(panel,text="Conectar juego (solo una vez por proyecto)",command=action(connect)).pack(anchor="w")
    body=ttk.Frame(panel);body.pack(fill="both",expand=True,pady=(10,4))
    body.columnconfigure(0,weight=1,uniform="audio");body.columnconfigure(1,weight=1,uniform="audio");body.rowconfigure(0,weight=1)
    left=ttk.LabelFrame(body,text="1. ¿Qué anuncio quieres cambiar?",padding=10)
    left.grid(row=0,column=0,sticky="nsew",padx=(0,6))
    right=ttk.LabelFrame(body,text="2. Elige un sonido",padding=10)
    right.grid(row=0,column=1,sticky="nsew",padx=(6,0))
    ttk.Label(left,text="Busca por nombre (ej. muerte instantánea)").pack(anchor="w")
    ttk.Entry(left,textvariable=search).pack(fill="x",pady=(3,6))
    categories=ttk.Combobox(left,textvariable=category,state="readonly",values=["Todos"]+list(dict.fromkeys(v[0] for v in events.values())))
    categories.pack(fill="x",pady=(0,6))
    listframe=ttk.Frame(left);listframe.pack(fill="both",expand=True)
    scroll=ttk.Scrollbar(listframe,orient="vertical");scroll.pack(side="right",fill="y")
    listing=Listing(listframe,height=8,exportselection=False,yscrollcommand=scroll.set,activestyle="none",font=("Segoe UI",10),selectbackground="#405b77",selectforeground="white")
    listing.pack(side="left",fill="both",expand=True);scroll.configure(command=listing.yview)
    def pick_event(*_):
        nonlocal selected
        sel=listing.curselection()
        if not sel or sel[0]>=len(visible_keys): return
        k=visible_keys[sel[0]]
        if k != selected:
            selected=k
            name.set(events[k][1])
            reset_source()
        info()
    def refresh(*_):
        nonlocal selected, visible_keys
        import unicodedata
        def norm(text): return ''.join(c for c in unicodedata.normalize('NFD',text.lower()) if not unicodedata.combining(c))
        query=norm(search.get().strip())
        visible_keys=[k for k,(group,title) in events.items() if (category.get()=="Todos" or group==category.get()) and query in norm(title)]
        listing.delete(0,"end")
        for k in visible_keys: listing.insert("end",events[k][1])
        if visible_keys:
            i=visible_keys.index(selected) if selected in visible_keys else 0
            listing.selection_set(i);listing.see(i);pick_event()
        else:
            selected=None;name.set("Sin resultados");reset_source();status.set("No hay anuncios que coincidan con la búsqueda.")
    categories.bind("<<ComboboxSelected>>",refresh)
    search.trace_add("write",refresh)
    listing.bind("<<ListboxSelect>>",pick_event)
    ttk.Label(right,textvariable=name,font=("Segoe UI",13,"bold"),wraplength=350).pack(anchor="w",pady=(0,10))
    ttk.Button(right,text="Usar mi propio audio WAV…",command=action(choose)).pack(fill="x")
    ttk.Label(right,text="O crea un efecto con un estilo listo:").pack(anchor="w",pady=(12,3))
    styles=ttk.Combobox(right,textvariable=preset,values=list(PRESETS),state="readonly")
    styles.pack(fill="x");styles.bind("<<ComboboxSelected>>",reset_source)
    def simple_choice(label,var,values):
        line=ttk.Frame(right);line.pack(fill="x",pady=(8,0))
        ttk.Label(line,text=label,width=12).pack(side="left")
        box=ttk.Combobox(line,textvariable=var,values=list(values),state="readonly")
        box.pack(side="left",fill="x",expand=True)
        box.bind("<<ComboboxSelected>>",reset_source)
    simple_choice("Tono",pitch,PITCHES)
    simple_choice("Duración",duration,LENGTHS)
    ttk.Label(right,textvariable=source,wraplength=320).pack(anchor="w",pady=(10,4))
    listen=ttk.Frame(right);listen.pack(fill="x",pady=(2,5))
    ttk.Button(listen,text="Escuchar sonido",command=action(lambda:play(draft()))).pack(side="left",fill="x",expand=True)
    ttk.Button(listen,text="Detener",command=action(stop)).pack(side="left",padx=(4,0))
    ttk.Label(right,text="3. Aplica el sonido",font=("Segoe UI",11,"bold")).pack(anchor="w",pady=(8,4))
    ttk.Button(right,text="Guardar en el juego",command=action(save)).pack(fill="x")
    ttk.Button(right,text="Exportar WAV (sin juego)",command=action(export)).pack(fill="x",pady=(5,0))
    other=ttk.Frame(panel);other.pack(fill="x",pady=(2,0))
    ttk.Button(other,text="Escuchar guardado",command=action(saved)).pack(side="left")
    ttk.Button(other,text="Restaurar sonido original",command=action(restore)).pack(side="left",padx=5)
    ttk.Label(panel,textvariable=status,wraplength=780).pack(anchor="w",pady=5)
    refresh()
    def cleanup():
        stop()
        temp.cleanup()
    def reset_project():
        nonlocal project, events
        stop()
        project=None
        events,_=catalog()
        category.set("Todos")
        categories.configure(values=["Todos"]+list(dict.fromkeys(v[0] for v in events.values())))
        search.set("")
        reset_source()
        refresh()
        status.set("Proyecto cambiado. Activa la integración de audio para guardar.")
    def close():
        cleanup()
        root.destroy()
    if parent is None:
        root.protocol("WM_DELETE_WINDOW",close)
        root.mainloop()
    else:
        return {"reset_project":reset_project,"cleanup":cleanup}
if __name__=="__main__": main()
