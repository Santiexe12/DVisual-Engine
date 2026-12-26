"""User-approved Qt activation in a dedicated local venv. No other environment changed."""
import os,sys,subprocess,struct,venv,traceback
from pathlib import Path
HOME=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"DVisualDesktop"
TARGET=HOME/"envs"/"qt-ui"
LOG=HOME/"logs"/"qt-setup.log"
ROOT=Path(__file__).resolve().parents[1]
FLAGS=getattr(subprocess,"CREATE_NO_WINDOW",0)
PYTHON=Path(sys.executable)
if os.name=="nt" and PYTHON.name.lower()=="pythonw.exe" and PYTHON.with_name("python.exe").is_file():PYTHON=PYTHON.with_name("python.exe")
QT_PIN="PySide6-Essentials==6.8.3"
def setup(offline=False):
    if sys.version_info[:2]!=(3,11) or struct.calcsize("P")!=8:raise RuntimeError("Se necesita Python 3.11 x64 para instalar el entorno Qt.")
    LOG.parent.mkdir(parents=True,exist_ok=True);TARGET.parent.mkdir(parents=True,exist_ok=True)
    py=TARGET/"Scripts/python.exe" if os.name=="nt" else TARGET/"bin/python"
    env={k:v for k,v in os.environ.items() if k not in ("PYTHONHOME","PYTHONPATH")}
    with LOG.open("a",encoding="utf-8",errors="replace") as log:
        if not py.is_file():subprocess.run([str(PYTHON),"-m","venv",str(TARGET)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,creationflags=FLAGS)
        args=[str(py),"-m","pip","--isolated","install","--only-binary=:all:","--disable-pip-version-check"]
        if offline:
            wheelhouse=ROOT/"wheelhouse"
            if not wheelhouse.is_dir():raise RuntimeError("No hay wheelhouse local.")
            args.extend(["--no-index","--find-links",str(wheelhouse)])
        else:args.extend(["--index-url","https://pypi.org/simple"])
        subprocess.run(args+[QT_PIN],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,creationflags=FLAGS)
        subprocess.run([str(py),"-c","from PySide6.QtWidgets import QApplication,QLabel; a=QApplication([]); print(QLabel('Qt OK').text())"],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,creationflags=FLAGS)
def main():
    sys.path.insert(0,str(ROOT))
    from dvisual_i18n import install_ui
    install_ui()
    from bundled_runtime import active
    if active():
        import tkinter as tk
        from tkinter import messagebox
        root=tk.Tk();root.withdraw()
        messagebox.showinfo('Qt','Qt ya está incluido. Abre DVisualStudio.exe.',parent=root)
        root.destroy()
        return 0
    import tkinter as tk
    from tkinter import messagebox
    root=tk.Tk();root.withdraw()
    offline=(ROOT/"wheelhouse").is_dir()
    prompt=("Se instalará Qt usando paquetes locales." if offline else "Se descargará Qt (decenas de MB). Requiere conexión a Internet.")+"\nSe usará un entorno exclusivo; no se modifican Blender, proyectos ni otros Python. ¿Continuar?"
    if not messagebox.askyesno("Activar interfaz Qt",prompt,parent=root):root.destroy();return 0
    root.deiconify();root.title("D’Visual Studio — Preparación Qt");tk.Label(root,text="Preparando Qt. Espera a que termine…",padx=20,pady=20).pack();root.update()
    import threading,queue
    result=queue.Queue()
    def work():
        try:setup(offline);result.put(None)
        except Exception as e:result.put(str(e))
    def poll():
        try:error=result.get_nowait()
        except queue.Empty:root.after(120,poll);return
        if error:messagebox.showerror("Qt",error+"\nRegistro: "+str(LOG),parent=root)
        else:
            if messagebox.askyesno("Qt","Interfaz Qt lista. ¿Abrir DVisual Studio ahora?",parent=root):
                try:
                    if os.name=="nt":os.startfile(str(ROOT/"DVisualStudio.exe"))
                    else:subprocess.Popen([str(PYTHON),str(ROOT/"desktop_manager.py")],cwd=ROOT,creationflags=FLAGS)
                except OSError as exc:messagebox.showerror("Qt",str(exc),parent=root)
        root.destroy()
    root.protocol("WM_DELETE_WINDOW",lambda:None);threading.Thread(target=work,daemon=True).start();root.after(120,poll);root.mainloop();return 0
if __name__=="__main__":raise SystemExit(main())
