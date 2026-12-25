"""Generic, read-only library index; reviewed additive export. No game scripts modified."""
from __future__ import annotations
import os, re, json, tempfile, shutil, zipfile, threading
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from .legacy import biblioteca_assets as legacy, diccionario_assets as dic, catalogo_assets
MAX_BYTES=128*1024*1024
MAX_ITEMS=15000
EXT=legacy.MODEL_EXT|legacy.IMAGE_EXT|legacy.SOUND_EXT
MAPS={'normal':legacy.MAP_WORDS['normal'],'color':legacy.MAP_WORDS['color'],
      'rugosidad':['roughness','rough','rgh'],'metálico':['metallic','metalness','metal'],
      'oclusión':['ao','ambient occlusion','ambientocclusion','occlusion'],'altura':['height','displacement','disp','bump'],
      'emisión':['emission','emissive'],'opacidad':['opacity','alpha'],'combinado':['orm','arm'],'especular':['specular','spec','gloss']}
def safe_relative(name):
    name=unquote(name)
    p=PurePosixPath(name)
    if not name or '\\' in name or ':' in name or any(ord(c)<32 or c in '<>"|?*' for c in name) or p.is_absolute() or any(x in ('.','..') or x.endswith(('.', ' ')) or re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',x) for x in p.parts) or not p.parts:
        raise ValueError('Ruta no segura: '+name)
    return p

def stamp(p):
    st=p.stat();return st.st_size,st.st_mtime_ns

class Item(legacy.Item):
    def __init__(self, source, member='', length=0):
        super().__init__(source,member);self.length=length;self.stamp=stamp(source);self.maps=[]
    def read(self):
        if stamp(self.source)!=self.stamp:raise ValueError('Archivo cambiado; analiza de nuevo.')
        if self.length>MAX_BYTES:raise ValueError('Archivo mayor de 128 MB.')
        if self.member:
            with zipfile.ZipFile(self.source) as z:
                i=z.getinfo(self.member)
                if i.file_size!=self.length:raise ValueError('Tamaño cambiado.')
                with z.open(i) as f: data=f.read(MAX_BYTES+1)
        else:
            with self.source.open('rb') as f:data=f.read(MAX_BYTES+1)
        if len(data)!=self.length or len(data)>MAX_BYTES:raise ValueError('Tamaño inválido.')
        return data

def scan(root, progress=lambda *_:None, cancel=None):
    root=Path(root).resolve()
    if not root.is_dir():raise ValueError('Selecciona una biblioteca existente.')
    cancel=cancel or threading.Event()
    items=[];warnings=[]
    def add(path,member,length):
        if len(items)>=MAX_ITEMS:raise ValueError('Límite de 15.000 recursos; elige una subcarpeta.')
        items.append(Item(path,member,length))
    for path in root.rglob('*'):
        if cancel.is_set():return [],['Cancelado.']
        if path.is_symlink() or not path.is_file() or any(x in ('.godot','.git','.venv','__pycache__') for x in path.relative_to(root).parts):continue
        if not path.resolve().is_relative_to(root):continue
        ext=path.suffix.lower()
        if ext in EXT:add(path,'',path.stat().st_size)
        elif ext=='.zip':
            try:
                with zipfile.ZipFile(path) as z:
                    names=set()
                    for i in z.infolist():
                        if cancel.is_set():return [],['Cancelado.']
                        if i.is_dir() or PurePosixPath(i.filename).suffix.lower() not in EXT:continue
                        try:safe_relative(i.filename)
                        except ValueError: warnings.append('Ruta omitida: '+i.filename);continue
                        if i.filename in names:raise ValueError('ZIP con nombres duplicados: '+path.name)
                        names.add(i.filename)
                        if (i.external_attr>>16)&0o170000==0o120000:continue
                        add(path,i.filename,i.file_size)
            except (OSError,zipfile.BadZipFile) as e:warnings.append(path.name+': '+str(e))
    groups={}
    for n,item in enumerate(items,1):
        if cancel.is_set():return [],['Cancelado.']
        try:
            item.info=legacy._read_info(item)
            if item.ext in legacy.IMAGE_EXT and not item.info.get('pixels'):item.info.setdefault('error','Resolución no disponible para este formato.')
            if item.ext in legacy.MODEL_EXT and not item.info.get('has_mesh') and not item.info.get('animations') and not item.info.get('error'):item.info['error']='No se pudo confirmar geometría.'
            legacy._classify(item)
            if item.kind=='modelo' and not item.info.get('has_mesh') and item.info.get('animations'):item.kind='animacion'
        except Exception as e:
            item.info={'error':str(e)};legacy._classify(item)
        if item.kind=='imagen':
            name=' '+dic.normalize(Path(item.name).stem)+' '
            item.map=next((k for k,words in MAPS.items() if k!='color' and any(' '+w+' ' in name for w in words)), 'color')
            groups.setdefault((item.folder_key,item.set_key),[]).append(item)
        if n%10==0 or n==len(items):progress(n,len(items))
    for members in groups.values():
        for i in members:
            i.maps=members
            if i.map=='color':i.partner=next((x for x in members if x.map=='normal'),None)
    return items,warnings

def rank(items,query,kind='Todos',rig=False,budget=0,slot=None):
    query=query.strip();concepts=set(dic.concepts(query)[0]);tokens=set(dic.normalize(query).split());out=[]
    matcher=legacy.Matcher({slot['key']:slot}) if slot else None
    for i in items:
        if kind!='Todos' and i.kind!=kind:continue
        if rig and not i.info.get('skinned'):continue
        if budget and (i.kind=='modelo' and (not i.info.get('tris') or i.info['tris']>budget)):continue
        name=dic.normalize(Path(i.name).stem);words=set(name.split())
        strong=concepts.intersection(i.strong);weak=concepts.intersection(i.weak)
        score=(40 if query and dic.normalize(query) in name else 0)+12*len(tokens&words)+18*len(strong)+5*len(weak)
        why=[]
        if matcher:
            bonus,reasons=matcher.score(i,slot['key'])
            if bonus<legacy.MIN_SCORE and not score:continue
            if bonus>0:score+=bonus;why+=reasons
        if query and not score:continue
        if strong:why.append('conceptos: '+', '.join(sorted(strong)))
        if weak:why.append('contexto: '+', '.join(sorted(weak)))
        if tokens&words:why.append('nombre coincide')
        out.append((score,i,', '.join(why)))
    return sorted(out,key=lambda x:(-x[0],x[1].name.casefold(),x[1].key))

def godot_catalog(project):
    project=Path(project).resolve()
    if not (project/'project.godot').is_file():raise ValueError('No hay project.godot.')
    slots=catalogo_assets.build(project)
    # Generic literal res:// references, in addition to legacy conventions.
    for p in project.rglob('*'):
        if p.suffix not in ('.gd','.tscn','.tres') or p.is_symlink() or any(q in ('.godot','.git') for q in p.relative_to(project).parts):continue
        if not p.is_file() or not p.resolve().is_relative_to(project) or p.stat().st_size>4*1024*1024:continue
        for rel in set(re.findall(r'res://([^"\s\']+)',p.read_text(encoding='utf-8',errors='replace'))):
            try:rel=safe_relative(rel).as_posix()
            except ValueError:continue
            fp=project/rel;ext=fp.suffix.lower()
            if ext not in EXT:continue
            if any(v['folder']/ (v['name']+ext)==fp for v in slots.values()):continue
            kind='modelo' if ext in legacy.MODEL_EXT else 'sonido' if ext in legacy.SOUND_EXT else 'textura'
            slots[rel]={'key':rel,'kind':kind,'name':fp.stem,'folder':fp.parent,'desc':'Referencia estática','size':None,'rigged':False,'repeated':False,'have':fp if fp.is_file() else None}
    return slots

def report(items,path):
    data=[{'nombre':i.name,'fuente':i.key,'tipo':i.kind,'bytes':i.length,'mapa':i.map if i.kind=='imagen' else None,'datos':i.info,'conceptos':i.strong,'notas':i.notes} for i in items]
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf-8')

def dependencies(item,data):
    if item.ext=='.obj':
        if re.search(rb'(?mi)^\s*mtllib\s+',data):raise ValueError('OBJ con MTL externo: convierte a GLB o copia manualmente su paquete.')
        return []
    if item.ext not in ('.gltf','.glb'):return []
    if item.ext=='.glb':
        import struct
        size=struct.unpack_from('<I',data,12)[0];doc=json.loads(data[20:20+size])
    else:doc=json.loads(data)
    return [e['uri'] for k in ('buffers','images') for e in doc.get(k,[]) if isinstance(e.get('uri'),str) and not e['uri'].startswith('data:')]

def export(item,dest,include_pbr=True):
    """Stage all files; reserve a fresh folder, never overwrite an existing export."""
    dest=Path(dest).resolve()
    if not dest.is_dir():raise ValueError('Elige una carpeta existente.')
    name=safe_relative(item.name).name
    stage=Path(tempfile.mkdtemp(prefix='.dvisual-',dir=dest))
    used=set()
    def put(rel,data):
        rel=safe_relative(rel);key=rel.as_posix().casefold()
        if key in used:raise ValueError('Nombre duplicado: '+str(rel))
        used.add(key);p=stage.joinpath(*rel.parts);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    try:
        data=item.read();put(name,data)
        for uri in dict.fromkeys(dependencies(item,data)):
            u=urlsplit(uri)
            if u.scheme or u.netloc or u.query or u.fragment:raise ValueError('Dependencia externa no local: '+uri)
            rel=safe_relative(u.path)
            if item.member:
                inner=(PurePosixPath(item.member).parent/rel).as_posix()
                with zipfile.ZipFile(item.source) as z:
                    i=z.getinfo(inner)
                    if i.file_size>MAX_BYTES or (i.external_attr>>16)&0o170000==0o120000:raise ValueError('Dependencia no segura.')
                    dep=z.read(i)
            else:
                p=item.source.parent.joinpath(*rel.parts).resolve()
                if not p.is_relative_to(item.source.parent.resolve()) or p.stat().st_size>MAX_BYTES:raise ValueError('Dependencia no segura.')
                dep=p.read_bytes()
            put(rel.as_posix(),dep)
        if include_pbr and item.kind=='imagen':
            for other in item.maps:
                if other is not item:put(other.name,other.read())
        # reserve an exclusive directory name before moving contents; cleanup on failure
        stem=Path(name).stem or 'asset'
        for n in range(1,10000):
            final=dest/(stem if n==1 else f'{stem}_{n}')
            try:final.mkdir();break
            except FileExistsError:continue
        else:raise ValueError('No hay nombre de exportación libre.')
        try:
            for p in stage.iterdir():p.rename(final/p.name)
        except Exception:
            shutil.rmtree(final);raise
        return final
    finally:shutil.rmtree(stage,ignore_errors=True)
