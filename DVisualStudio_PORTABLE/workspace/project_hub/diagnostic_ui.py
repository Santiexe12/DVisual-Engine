import tkinter as tk
from tkinter import ttk,messagebox
import queue,threading,os
from pathlib import Path
from dvisual_i18n import message, tr

_STATUS_LABELS={"READY":"Listo","BLOCKED":"Bloqueado","WARNING":"Advertencia","UNKNOWN":"Desconocido","NOT_RUN":"No ejecutado"}
def status_label(value):
    label=_STATUS_LABELS.get(value)
    return f"{tr(label)} ({value})" if label else value
from .diagnostics import inspect,repair_intent
from ..hud import command_strip
from ..model import THEMES,Store
from ..amateur import tr2

class DiagnosticWindow:
    def __init__(self,parent,controller,manager):
        self.ctl=controller;self.manager=manager;self.w=tk.Toplevel(parent);self.w.title("Diagnóstico · DVisual");self.w.geometry("780x500");self.w.minsize(620,380)
        self.q=queue.Queue();self.cancel=threading.Event();self.busy=False;self.rows=[]
        header=ttk.Frame(self.w,padding=10);header.pack(fill="x")
        ttk.Label(header,text=tr2("Estado del sistema","System status"),style="Title.TLabel").pack(anchor="w")
        colors=THEMES[Store(Path(os.environ.get("LOCALAPPDATA",Path.home()))/"DVisualDesktop"/"workspace.json").state["theme"]]
        top=command_strip(self.w,colors,padx=10)
        self.scope=tk.StringVar(value="suite")
        ttk.Combobox(top,textvariable=self.scope,values=["suite","python","publicación",*manager.SPECS],state="readonly",width=23).pack(side="left")
        self.btn=ttk.Button(top,text="Comprobar",command=lambda:self.start(False),style="Accent.TButton");self.btn.pack(side="left",padx=4)
        self.deep=ttk.Button(top,text="Verificar a fondo",command=lambda:self.start(True));self.deep.pack(side="left")
        self.stop=ttk.Button(top,text="Cancelar",command=self.cancel.set,state="disabled",style="Danger.TButton");self.stop.pack(side="left",padx=4)
        self.repair=ttk.Button(top,text="Preparar / reparar",command=self.do_repair);self.repair.pack(side="left",padx=4)
        self.status=tk.StringVar(value="Selecciona qué comprobar. No se iniciarán motores.");ttk.Label(self.w,textvariable=self.status,padding=9).pack(fill="x")
        self.out=tk.Text(self.w,wrap="word");self.out.pack(fill="both",expand=True,padx=10,pady=8)
        ttk.Button(self.w,text="Copiar resultado sin rutas",command=self.copy).pack(anchor="e",padx=10,pady=6)
        self.w.protocol("WM_DELETE_WINDOW",self.close)
    def start(self,deep):
        if self.busy:return
        if self.scope.get()=="publicación" and self.ctl.active():
            self.status.set("Cierra el estudio activo antes de las pruebas de publicación.")
            return
        self.rows=[]
        self.busy=True;self.cancel.clear();self.stop.configure(state="normal");self.repair.configure(state="disabled");scope=self.scope.get();self.out.delete("1.0","end")
        self.status.set("Pruebas sin proyectos ni descargas; pueden aparecer ventanas de prueba." if scope=="publicación" else "Comprobando…")
        def work():
            try:
                progress=lambda a,b:self.q.put(("progress",(a,b)))
                if scope=="publicación":
                    from release_check import diagnostic
                    rows=diagnostic(self.manager,self.cancel.is_set,progress)
                else:rows=inspect(scope,self.manager,deep,self.cancel.is_set,progress)
                self.q.put(("done",rows))
            except Exception as e:self.q.put(("error",str(e)))
        threading.Thread(target=work,daemon=True).start();self.w.after(100,self.poll)
    def poll(self):
        while True:
            try:k,v=self.q.get_nowait()
            except queue.Empty:break
            if k=="progress":self.status.set("Comprobados %d de %d"%v);continue
            self.busy=False;self.stop.configure(state="disabled");self.repair.configure(state="normal")
            if k=="error":self.status.set(v);return
            self.rows=v;self.status.set("Diagnóstico finalizado · "+str(sum(r["status"]=="READY" for r in v))+" correctas · "+str(sum(r["status"] not in ("READY","NOT_RUN","WARNING","UNKNOWN") for r in v))+" errores")
            for row in v:self.out.insert("end",f'{status_label(row["status"])} · {message(row["summary"])}\n{message(row["next_action"])}\n{row["issue_code"]} · {message(row["technical_detail"])}\n\n')
        if self.busy:self.w.after(100,self.poll)
    def copy(self):
        msg="\n".join(f'{r["status"]} · {r["issue_code"]} · {message(r["summary"])} · {message(r["next_action"])}' for r in self.rows)
        self.w.clipboard_clear();self.w.clipboard_append(msg);self.status.set("Resultado copiado")
    def do_repair(self):
        if self.busy or self.ctl.active():return
        from bundled_runtime import active,repair
        if active():repair(self.w);return
        scope=self.scope.get()
        if not messagebox.askyesno("Preparar entorno privado","¿Crear un candidato nuevo y validarlo sin modificar el entorno anterior?",parent=self.w):return
        offline=(self.manager.ROOT/"wheelhouse").is_dir()
        online=not offline and messagebox.askyesno("Descarga","No hay paquetes locales. ¿Autorizar descarga de dependencias fijadas por hash?",parent=self.w)
        try:intent=repair_intent(scope,self.manager,True,online)
        except Exception as e:self.status.set(str(e));return
        import subprocess
        manager=self.manager
        with (manager.LOG/(scope+"-startup.log")).open("a",encoding="utf8") as f:
            self.ctl.processes[scope]=subprocess.Popen([manager.PYTHON,str(manager.ROOT/"desktop_manager.py"),"--module",scope,"--repair"],cwd=manager.ROOT,stdout=f,stderr=subprocess.STDOUT,creationflags=manager.FLAGS)
        self.w.destroy()
    def close(self):
        if self.busy:self.cancel.set();self.status.set("Cancelando…");return
        self.w.destroy()
