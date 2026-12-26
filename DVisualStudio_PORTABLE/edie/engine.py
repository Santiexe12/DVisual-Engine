"""Lectura local de proyectos con la estructura de EDIE."""
from pathlib import Path
import json
import tempfile
import shutil
from . import catalogo_assets, catalogo_audio, extraer_frases


def scan(root):
    root = Path(root)
    if not (root/'project.godot').is_file() and not any((root / key).is_dir() for key in ('assets','audio','scripts')):
        raise ValueError('Elige la raíz del juego con scripts, assets o audio.')
    found, info = extraer_frases.extract(root) if (root/'scripts').is_dir() else ([], {})
    assets = catalogo_assets.build(root)
    audio = catalogo_audio.build(root, assets, info)
    def rows(slots):
        for key, item in sorted(slots.items()):
            target = item['have'] or item['folder']/item['name']
            yield (item.get('section',item['kind']).capitalize(), key,
                   'Disponible' if item['have'] else 'Falta', str(target.relative_to(root)),
                   str(item.get('group','')), str(item['desc']))
    visuals = {k:v for k,v in assets.items() if v['kind'] != 'sonido'}
    phrases = [(info[k]['quien'], text, 'Disponible' if audio['voces/'+k]['have'] else 'Falta',
                source, k, '') for k,text,source in found]
    return [list(rows(visuals)), list(rows(audio)), phrases]


def export(folder, section, rows):
    # Separate destination for each export. Never replace project files.
    dest = Path(tempfile.mkdtemp(prefix=('Recursos-','Audio-','Dialogos-')[section],dir=folder))
    try:
        if section == 2:
            data = {r[4]:{'texto':r[1],'quien':r[0]} for r in rows}
            (dest/'frases.txt').write_text(''.join(k+'\n' for k in data),encoding='utf-8')
            filename = 'frases_info.json'
        else:
            data = [dict(zip(('tipo','clave','estado','ruta','grupo','descripcion'),r)) for r in rows]
            filename = ('recursos.json','audio.json')[section]
        (dest/filename).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    except Exception:
        shutil.rmtree(dest,ignore_errors=True)
        raise
    return dest
