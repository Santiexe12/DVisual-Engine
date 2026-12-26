"""Integración no destructiva de música global y pantallas de carga para Godot 4."""
from pathlib import Path
from datetime import datetime
import hashlib, json, io, os, re, tempfile
from PIL import Image, ImageOps

BASE = Path(__file__).resolve().parent
TRACKS = BASE / 'tracks'
MAIN = 'audio/devil_music/Zombodiac_Marea_Negra.ogg'
VARIANT = 'audio/devil_music/Zombodiac_Marea_Negra_Variante.ogg'
STATE = '.devil_media/settings.json'
CONFIG = 'scripts/devil_media_config.gd'
MARK = 'const DEVIL_MEDIA := preload("res://scripts/devil_media_config.gd")'
OLD_DYNAMIC = '\tadd_child(preload("res://scripts/mundo2/musica_mar.gd").new())'
ORIGINAL_LANCHA = '\tMusic.play(Music.SURFACE_TRACK)'
DEFAULT = dict(main=MAIN, variant=VARIANT, active='main' if (TRACKS/Path(MAIN).name).is_file() else 'original', gain=0.0, images=[], seconds=3.6, include_original=False, shuffle=False)


def digest(data): return hashlib.sha256(data).hexdigest()
def root_path(path):
    p=Path(path).expanduser().resolve()
    if p.is_file() and p.name=='project.godot': p=p.parent
    if not (p/'project.godot').is_file(): raise ValueError('Selecciona la carpeta que contiene project.godot.')
    return p


def asset_path(rel):
    if not isinstance(rel,str) or not re.fullmatch(r'(audio/devil_music|ui/devil_carga)/[A-Za-z0-9_.-]+',rel) or '..' in rel:
        raise ValueError('Ruta de recurso no válida: '+str(rel))
    return rel


def load_state(root):
    s=dict(DEFAULT,images=[])
    if (root/STATE).is_file():
        saved=json.loads((root/STATE).read_text(encoding='utf-8'))
        if not isinstance(saved,dict): raise ValueError('Configuración Devil Studio inválida.')
        s.update({k:saved[k] for k in DEFAULT if k in saved})
    return validate(s)


def validate(s):
    s=dict(s)
    for k in ('main','variant'):
        asset_path(s[k])
        if not s[k].startswith('audio/devil_music/') or Path(s[k]).suffix.lower() not in ('.ogg','.wav','.mp3'): raise ValueError('Formato de música inválido.')
    if s['active'] not in ('main','variant','original'): raise ValueError('Modo de música inválido.')
    s['gain']=round(float(s['gain']),2)
    s['seconds']=round(float(s['seconds']),2)
    if not -24 <= s['gain'] <= 6 or not 2 <= s['seconds'] <= 20: raise ValueError('Volumen o intervalo fuera de rango.')
    if not isinstance(s['images'],list) or len(s['images'])>12: raise ValueError('Máximo 12 imágenes.')
    s['images']=list(dict.fromkeys(asset_path(p) for p in s['images']))
    if any(not p.startswith('ui/devil_carga/') or not p.endswith('.jpg') for p in s['images']): raise ValueError('Imagen inválida.')
    for k in ('include_original','shuffle'): s[k]=bool(s[k])
    return s


def clean_name(path):
    return re.sub(r'[^A-Za-z0-9_-]+','_',Path(path).stem).strip('_')[:42] or 'recurso'


def import_track(path):
    p=Path(path); ext=p.suffix.lower(); data=p.read_bytes()
    if ext not in ('.ogg','.wav','.mp3') or not data: raise ValueError('Usa audio OGG, WAV o MP3.')
    if ext=='.ogg' and (not data.startswith(b'OggS') or b'\x01vorbis' not in data[:65536]): raise ValueError('Godot requiere OGG Vorbis, no Opus.')
    if ext=='.wav' and (data[:4]!=b'RIFF' or data[8:12]!=b'WAVE'): raise ValueError('WAV inválido.')
    if ext=='.mp3' and not (data.startswith(b'ID3') or (len(data)>2 and data[0]==255 and data[1]&224==224)): raise ValueError('MP3 inválido.')
    return 'audio/devil_music/'+clean_name(p)+'_'+digest(data)[:16]+ext,data


def import_image(path):
    with Image.open(path) as im:
        im=ImageOps.exif_transpose(im).convert('RGB')
        # Conserva proporción; Godot aplica recorte cover. Limita memoria móvil.
        im.thumbnail((1280,1280),Image.Resampling.LANCZOS)
        if min(im.size)<32: raise ValueError('Imagen demasiado pequeña.')
        out=io.BytesIO(); im.save(out,'JPEG',quality=91,optimize=True)
    data=out.getvalue()
    return 'ui/devil_carga/'+clean_name(path)+'_'+digest(data)[:16]+'.jpg',data


def patch_once(text, old, new, label):
    if new in text: return text
    if text.count(old)!=1: raise ValueError(f'{label}: punto de integración distinto; no se modificará el proyecto.')
    return text.replace(old,new,1)


def add_header(text, label):
    return patch_once(text,'extends Node\n','extends Node\n\n'+MARK+'\n',label)


def patch_music(text):
    text=add_header(text,'music.gd')
    # Retira únicamente la modificación manual exacta de la entrega previa.
    for name in ('Zombodiac_Marea_Negra.ogg','Zombodiac_Marea_Negra_Variante.ogg'):
        text=text.replace('func play(path: String) -> void:\n\tpath = "res://audio/'+name+'"\n','func play(path: String) -> void:\n',1)
    text=patch_once(text,'func play(path: String) -> void:\n\tpath = _resolve(path)', '''func play(path: String) -> void:
	# Devil Studio: una sola pista para todos los mundos, menú y cargas.
	var devil_track: String = DEVIL_MEDIA.TRACK
	if not devil_track.is_empty() and ResourceLoader.exists(devil_track):
		path = devil_track
	path = _resolve(path)''','music.gd / play')
    text=patch_once(text,'\t_player.volume_db = VOLUME_DB + MEZCLA.db("musica", path.get_file().get_basename())', '''	_player.volume_db = VOLUME_DB + MEZCLA.db("musica", path.get_file().get_basename())
	if not devil_track.is_empty() and path == devil_track:
		_player.volume_db += DEVIL_MEDIA.GAIN_DB''','music.gd / mezcla')
    return text


def patch_loader(text):
    text=add_header(text,'loader.gd')
    text=patch_once(text,'\t_shots = _find_shots()\n\t_shots.shuffle()', '''	_shots = _find_devil_shots()
	if _shots.is_empty():
		_shots = _find_shots()
		_shots.shuffle()
	elif DEVIL_MEDIA.INCLUDE_ORIGINAL:
		for old_shot in _find_shots():
			if not _shots.has(old_shot):
				_shots.append(old_shot)
	if DEVIL_MEDIA.SHUFFLE and not DEVIL_MEDIA.SHOTS.is_empty():
		_shots.shuffle()''','loader.gd / diapositivas')
    text=patch_once(text,'\t_slide_timer = SLIDE_TIME','\t_slide_timer = DEVIL_MEDIA.SLIDE_SECONDS','loader.gd / intervalo')
    text=patch_once(text,'func _find_shots() -> Array[Texture2D]:', '''func _find_devil_shots() -> Array[Texture2D]:
	var found: Array[Texture2D] = []
	for path: String in DEVIL_MEDIA.SHOTS:
		if ResourceLoader.exists(path):
			var texture := load(path) as Texture2D
			if texture:
				found.append(texture)
	return found


func _find_shots() -> Array[Texture2D]:''','loader.gd / catálogo')
    text=patch_once(text,'func _save_shot(file_name: String) -> void:\n','''func _save_shot(file_name: String) -> void:
	# No capturar partidas si el artista eligió usar solo sus imágenes.
	if not DEVIL_MEDIA.SHOTS.is_empty() and not DEVIL_MEDIA.INCLUDE_ORIGINAL:
		return
''','loader.gd / capturas automáticas')
    return text


def config_text(s):
    track='' if s['active']=='original' else 'res://'+s[s['active']]
    b=lambda x: 'true' if x else 'false'
    shots=', '.join(json.dumps('res://'+p,ensure_ascii=False) for p in s['images'])
    return f'''extends RefCounted
## Generado por D´evil Studio 1.2. Editar desde la herramienta.
const TRACK: String = {json.dumps(track)}
const GAIN_DB: float = {float(s['gain'])}
const SHOTS: Array[String] = [{shots}]
const INCLUDE_ORIGINAL: bool = {b(s['include_original'])}
const SHUFFLE: bool = {b(s['shuffle'])}
const SLIDE_SECONDS: float = {float(s['seconds'])}
'''


def encoded_script(path, transform):
    raw=path.read_bytes(); bom=raw.startswith(b'\xef\xbb\xbf'); newline='\r\n' if b'\r\n' in raw else '\n'
    text=raw.decode('utf-8-sig').replace('\r\n','\n')
    new=transform(text).replace('\n',newline).encode('utf-8')
    return (b'\xef\xbb\xbf' if bom else b'')+new


def atomic_write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.devil_tmp_')
    try:
        with os.fdopen(fd,'wb') as f: f.write(data)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def safe_dest(root,rel):
    p=root/rel
    if not p.resolve().is_relative_to(root): raise ValueError('Ruta fuera del proyecto: '+rel)
    return p


def transaction(root,changes):
    pending={rel:data for rel,data in changes.items() if not safe_dest(root,rel).is_file() or safe_dest(root,rel).read_bytes()!=data}
    if not pending: return None
    safe_dest(root,'.devil_media/backups')
    backup=root/'.devil_media'/'backups'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup.mkdir(parents=True); (backup/'.gdignore').touch()
    previous={}
    for rel in pending:
        p=safe_dest(root,rel)
        previous[rel]=p.read_bytes() if p.exists() else None
        if previous[rel] is not None: atomic_write(backup/'before'/rel,previous[rel])
    manifest={rel:{'existed':previous[rel] is not None,'after':digest(data)} for rel,data in pending.items()}
    atomic_write(backup/'manifest.json',json.dumps(manifest,indent=2).encode())
    written=[]
    try:
        for rel,data in pending.items():
            dest=safe_dest(root,rel)
            if (dest.read_bytes() if dest.exists() else None)!=previous[rel]:raise ValueError('Edición simultánea de '+rel)
            atomic_write(dest,data); written.append(rel)
    except Exception:
        for rel in reversed(written):
            p=safe_dest(root,rel)
            if previous[rel] is None: p.unlink(missing_ok=True)
            else: atomic_write(p,previous[rel])
        atomic_write(backup/'FAILED',b'rollback')
        raise
    return backup


def apply(root,s,assets=None):
    root=root_path(root); s=validate(s); assets=assets or {}; changes={}
    # Only use files supplied by the local project/user. Historical bundled tracks
    # are optional and never required or copied when unselected.
    active = None if s['active']=='original' else s[s['active']]
    for rel in dict.fromkeys([s['main'],s['variant'],*s['images']]):
        asset_path(rel)
        dest=safe_dest(root,rel)
        if rel in assets:
            if dest.exists() and dest.read_bytes()!=assets[rel]: raise ValueError('Colisión de recurso: '+rel)
            changes[rel]=assets[rel]
        elif not dest.is_file():
            source=TRACKS/Path(rel).name
            if rel in (MAIN,VARIANT) and source.is_file() and rel==active:
                changes[rel]=source.read_bytes()
            elif rel==active or rel in s['images'] or rel not in (MAIN,VARIANT):
                raise ValueError('Recurso no encontrado: '+rel+'. Importa un archivo propio/autorizado o conserva la música original.')
            # An unassigned inactive historical slot is legitimate.
    changes['scripts/music.gd']=encoded_script(root/'scripts/music.gd',patch_music)
    changes['scripts/loader.gd']=encoded_script(root/'scripts/loader.gd',patch_loader)
    # Desactiva la anterior extensión de 7 pistas sin tocar otros cambios del nivel.
    level=root/'scripts/lancha_level.gd'
    if level.is_file():
        def patch_level(t):
            if OLD_DYNAMIC not in t: return t
            if t.count(OLD_DYNAMIC)!=1 or ORIGINAL_LANCHA in t: raise ValueError('Integración musical anterior ambigua en lancha_level.gd.')
            return t.replace(OLD_DYNAMIC,ORIGINAL_LANCHA,1)
        changes['scripts/lancha_level.gd']=encoded_script(level,patch_level)
    changes[CONFIG]=config_text(s).encode('utf-8')
    changes[STATE]=json.dumps(s,ensure_ascii=False,indent=2).encode('utf-8')
    changes['.devil_media/.gdignore']=b''
    return transaction(root,changes)


def restore_latest(root):
    root=root_path(root); base=root/'.devil_media'/'backups'
    candidates=sorted((p for p in base.glob('*') if (p/'manifest.json').is_file() and not (p/'FAILED').exists() and not (p/'RESTORED').exists()),reverse=True)
    if not candidates: raise ValueError('No hay respaldos pendientes de restaurar.')
    backup=candidates[0]; manifest=json.loads((backup/'manifest.json').read_text())
    # Nunca deshacer si el usuario modificó el archivo después de guardar.
    for rel,meta in manifest.items():
        p=safe_dest(root,rel)
        if not p.is_file() or digest(p.read_bytes())!=meta['after']: raise ValueError('Cambió desde el respaldo: '+rel+'. No se restauró nada.')
        if meta['existed'] and not (backup/'before'/rel).is_file(): raise ValueError('Respaldo incompleto.')
    current={rel:safe_dest(root,rel).read_bytes() for rel in manifest}
    done=[]
    try:
        for rel,meta in manifest.items():
            p=safe_dest(root,rel)
            if meta['existed']: atomic_write(p,(backup/'before'/rel).read_bytes())
            else: p.unlink()
            done.append(rel)
        atomic_write(backup/'RESTORED',b'ok')
    except Exception:
        for rel in done: atomic_write(safe_dest(root,rel),current[rel])
        raise
    return backup
