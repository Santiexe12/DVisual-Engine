#!/usr/bin/env python3
"""Instala el tema principal y la variante. Conserva las opciones ya guardadas."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'modules/media'))
import media_core as core
if __name__=='__main__':
    try:
        path=sys.argv[1] if len(sys.argv)>1 else input('Ruta de la carpeta con project.godot: ')
        root=core.root_path(path.strip().strip('"'))
        backup=core.apply(root,core.load_state(root))
        print('Música global e integración de cargas instaladas.' if backup else 'Ya estaba instalado.')
        print('Respaldo:',backup or 'sin cambios')
        print('Abre Godot y espera la importación de los recursos.')
    except Exception as e:
        print('ERROR:',e);sys.exit(1)
