"""Copias recuperables de archivos que EDIE reemplaza."""
from pathlib import Path
import shutil,uuid

def snapshot(path):
    path=Path(path)
    if path.is_file():
        backup=path.with_name(path.name+'.'+uuid.uuid4().hex[:10]+'.bak')
        shutil.copy2(path,backup)
        return backup

def save_clip(path,data):
    from hud_install import write
    if not data:raise ValueError('El archivo de animación está vacío.')
    snapshot(path)
    write(path,data)
    return path
