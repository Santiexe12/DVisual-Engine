"""One immutable platform-specific runtime per installation, shared by isolated workers."""
from pathlib import Path
import os,sys,hashlib,subprocess

ROOT=Path(__file__).resolve().parent
RUNTIME=ROOT/'runtime'
MANIFEST=ROOT/'RUNTIME_SHA256.txt'
INSTALL_SOURCE=ROOT/'.install-source'
def active():
    return (os.name=='nt' or sys.platform.startswith('linux')) and (RUNTIME/'BUNDLE.json').is_file()
def python(gui=False):
    return RUNTIME/('pythonw.exe' if gui else 'python.exe') if os.name=='nt' else RUNTIME/'bin/python3.11'
def env():
    result={k:v for k,v in os.environ.items() if k.upper() not in ('PYTHONHOME','PYTHONPATH','PYTHONSTARTUP','PYTHONUSERBASE','TCL_LIBRARY','TK_LIBRARY','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','QT_QPA_PLATFORM','QML2_IMPORT_PATH','QML_IMPORT_PATH','QT_STYLE_OVERRIDE')}
    result.update(PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',PYTHONUTF8='1',
                  PATH=os.pathsep.join((str(RUNTIME/'media/bin'),str(RUNTIME),result.get('PATH',''))))
    if sys.platform.startswith('linux'):
        result['PATH']=os.pathsep.join((str(RUNTIME/'media/bin'),str(RUNTIME/'bin'),result.get('PATH','')))
    return result

def entries():
    with MANIFEST.open(encoding='utf8') as stream:
        for line in stream:
            digest,name=line.rstrip('\r\n').split('  ',1)
            p=Path(name)
            if not name.startswith('runtime/') or p.is_absolute() or '..' in p.parts or ':' in name or '\\' in name or len(digest)!=64:
                raise ValueError('Inventario de componentes inválido')
            yield name,digest

def verify(cancel=None):
    failures=[]
    for name,digest in entries():
        if cancel and cancel():raise InterruptedError('Comprobación cancelada')
        p=ROOT/name
        try:
            if not p.is_file() or (sys.platform.startswith('linux') and not p.resolve().is_relative_to(RUNTIME.resolve())):
                failures.append(name);continue
            with p.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=digest:failures.append(name)
        except (OSError,RuntimeError):failures.append(name)
    return failures

def repair(parent):
    import tkinter as tk
    from tkinter import filedialog,messagebox
    if sys.platform.startswith('linux'):
        if (ROOT/'.online-ready').is_file():
            if not messagebox.askyesno('Reparar DVisual','Se verificará y descargará un entorno privado nuevo. Se conservarán tus proyectos. Cierra los otros estudios antes de continuar.',parent=parent):return
            try:subprocess.Popen(['/usr/bin/dvisual-studio','--repair'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            except OSError as exc:messagebox.showerror('Reparación',str(exc),parent=parent)
            return
        messagebox.showinfo('Reparar DVisual','Reinstala el paquete .deb de DVisual Studio desde el gestor de aplicaciones. Tus proyectos y modelos se conservan. Puedes seleccionar el paquete local ahora.',parent=parent)
        chosen=filedialog.askopenfilename(parent=parent,filetypes=[('Paquete DVisual (*.deb)','*.deb')])
        if not chosen:return
        p=Path(chosen)
        if p.suffix.lower()!='.deb' or not p.is_file():
            messagebox.showerror('Reparación','Selecciona un paquete .deb local válido.',parent=parent);return
        try:subprocess.Popen(['xdg-open',str(p.resolve())],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except OSError as exc:messagebox.showerror('Reparación',str(exc),parent=parent)
        return
    p=None
    try:
        candidate=Path(INSTALL_SOURCE.read_text(encoding='utf-8-sig').strip())
        if candidate.name=='DVisualStudio_Setup.exe' and candidate.is_file() and (candidate.parent/'DVisualStudio_payload.zip').is_file():
            p=candidate
    except (ValueError,OSError):pass
    if p is None:
        messagebox.showinfo('Reparar DVisual','Selecciona DVisualStudio_Setup.exe de esta versión, junto a su paquete original. Tus proyectos se conservan.',parent=parent)
        chosen=filedialog.askopenfilename(parent=parent,filetypes=[('Instalador DVisual','DVisualStudio_Setup.exe')])
        if not chosen:return
        p=Path(chosen)
    if p.name!='DVisualStudio_Setup.exe' or not (p.parent/'DVisualStudio_payload.zip').is_file():
        messagebox.showerror('Reparación','Falta el paquete original junto al instalador.',parent=parent)
        return
    try:
        subprocess.Popen([str(p)],cwd=p.parent,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        messagebox.showinfo('Reparación','El instalador se ha iniciado. Cierra DVisual y sus estudios antes de reparar la instalación.',parent=parent)
    except OSError as exc:messagebox.showerror('Reparación',str(exc),parent=parent)
