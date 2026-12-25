"""W2: validated portable appearance state; never includes projects or executable code."""
from __future__ import annotations
import copy, hashlib, json, re, zipfile, os, tempfile
from pathlib import Path
STUDIOS=('character','motion','animation','facial','optimization','asset','folder_optimizer','npc','voice')
THEME_KEYS=('deep_ocean','graphite','nebula','light_studio','liquid')
ASSET_RE=re.compile(r'^[0-9a-f]{64}\.(png|gif|wav|mp3|ogg)$')
MAX_ASSET=40*1024*1024
MAX_PACKAGE=160*1024*1024
HEX=re.compile(r'^#[0-9a-fA-F]{6}$')

def defaults():
    return {'studio_order':list(STUDIOS),'columns':2,'tiles':{k:{'span':1,'height':'normal','visible':True,'icon':None,'accent':None,'group':''} for k in STUDIOS},'wallpaper':None,'wallpaper_mode':'cover','wallpaper_dim':30,'panel_opacity':76,'animate_background':False,'font':'Segoe UI','font_scale':100,'accent':None,'music':{'tracks':[],'volume':35,'loop':True,'autoplay':False,'pause_in_studio':True}}

def asset_id(x, kinds):
    return x if isinstance(x,str) and ASSET_RE.fullmatch(x) and x.rsplit('.',1)[1] in kinds else None

def color(x):return x if isinstance(x,str) and HEX.fullmatch(x) else None

def clean(raw):
    d=defaults()
    if not isinstance(raw,dict):return d
    order=raw.get('studio_order')
    if isinstance(order,list) and all(isinstance(x,str) for x in order) and len(order)==len(set(order)) and set(order)<=set(STUDIOS):d['studio_order']=list(order)+[k for k in STUDIOS if k not in order]
    if type(raw.get('columns')) is int and raw['columns'] in (1,2,3):d['columns']=raw['columns']
    tiles=raw.get('tiles')
    if isinstance(tiles,dict):
        for k,t in d['tiles'].items():
            x=tiles.get(k)
            if not isinstance(x,dict):continue
            if type(x.get('span')) is int and x['span'] in (1,2,3):t['span']=x['span']
            if x.get('height') in ('compact','normal','large'):t['height']=x['height']
            if type(x.get('visible')) is bool:t['visible']=x['visible']
            t['icon']=asset_id(x.get('icon'),('png',));t['accent']=color(x.get('accent'))
            if isinstance(x.get('group'),str):t['group']=' '.join(x['group'].split())[:32]
    # Keep at least one card visible. Sidebar always includes all studios.
    if not any(t['visible'] for t in d['tiles'].values()):d['tiles'][STUDIOS[0]]['visible']=True
    d['wallpaper']=asset_id(raw.get('wallpaper'),('png','gif'))
    if raw.get('wallpaper_mode') in ('cover','contain','stretch'):d['wallpaper_mode']=raw['wallpaper_mode']
    for k,lo,hi in (('wallpaper_dim',0,85),('panel_opacity',55,100)):
        if type(raw.get(k)) is int and lo<=raw[k]<=hi:d[k]=raw[k]
    d['animate_background']=raw.get('animate_background') is True
    if raw.get('font') in ('Segoe UI','Arial','Calibri','Verdana','Tahoma'):d['font']=raw['font']
    if type(raw.get('font_scale')) is int and 85<=raw['font_scale']<=125:d['font_scale']=raw['font_scale']
    d['accent']=color(raw.get('accent'))
    m=raw.get('music')
    if isinstance(m,dict):
        tracks=m.get('tracks')
        if isinstance(tracks,list):
            for t in tracks[:30]:
                if not isinstance(t,dict):continue
                a=asset_id(t.get('asset'),('wav','mp3','ogg'))
                if a and not any(x['asset']==a for x in d['music']['tracks']):
                    name=t.get('name');d['music']['tracks'].append({'asset':a,'name':str(name)[:120] if isinstance(name,str) else a})
        if type(m.get('volume')) is int and 0<=m['volume']<=100:d['music']['volume']=m['volume']
        for k in ('loop','autoplay','pause_in_studio'):
            if type(m.get(k)) is bool:d['music'][k]=m[k]
    return d

def placement(order,tiles,columns):
    """Stable row-major grid. Spans clamp to current responsive column count."""
    row=col=0;out=[]
    for key in order:
        span=min(columns,max(1,tiles[key]['span']))
        if col+span>columns:row+=1;col=0
        out.append((key,row,col,span));col+=span
        if col==columns:row+=1;col=0
    return out

def move(order,key,target):
    order=list(order)
    if key!=target and key in order and target in order:
        i=order.index(target);order.remove(key);order.insert(i,key)
    return order

def referenced(layout):
    a={layout['wallpaper'],*(t['icon'] for t in layout['tiles'].values()),*(t['asset'] for t in layout['music']['tracks'])}
    return sorted(x for x in a if x)

class Assets:
    def __init__(self,root):self.root=Path(root)
    def path(self,key):
        if not isinstance(key,str) or not ASSET_RE.fullmatch(key):raise ValueError('Recurso no válido')
        return self.root/key
    def put(self,data,ext):
        if not data or len(data)>MAX_ASSET:raise ValueError('Recurso vacío o superior a 40 MB.')
        if ext not in ('png','gif','wav','mp3','ogg'):raise ValueError('Formato no admitido.')
        key=hashlib.sha256(data).hexdigest()+'.'+ext;p=self.path(key)
        self.root.mkdir(parents=True,exist_ok=True)
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=key[:64]:
            fd,tmp=tempfile.mkstemp(dir=self.root)
            try:
                with os.fdopen(fd,'wb') as f:f.write(data)
                os.replace(tmp,p)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
        return key
    def export(self,path,theme,layout):
        layout=clean(layout);assets=referenced(layout)
        if sum(self.path(a).stat().st_size for a in assets)>MAX_PACKAGE:raise ValueError('Tema demasiado grande (160 MB).')
        path=Path(path);fd,tmp=tempfile.mkstemp(dir=path.parent);os.close(fd)
        try:
            with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
                z.writestr('theme.json',json.dumps({'format':'dvisual-workspace-1','theme':theme,'layout':layout},ensure_ascii=False,indent=2))
                for a in assets:
                    data=self.path(a).read_bytes()
                    if hashlib.sha256(data).hexdigest()!=a[:64]:raise ValueError('Recurso dañado: '+a)
                    z.writestr('assets/'+a,data)
            os.replace(tmp,path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    def import_theme(self,path):
        with zipfile.ZipFile(path) as z:
            infos=z.infolist();names=[i.filename for i in infos]
            if len(names)!=len(set(names)) or len(names)>40 or sum(i.file_size for i in infos)>MAX_PACKAGE or any(i.file_size>MAX_ASSET for i in infos):raise ValueError('Paquete demasiado grande o ambiguo.')
            if 'theme.json' not in names or z.getinfo('theme.json').file_size>65536:raise ValueError('Falta descriptor de tema válido.')
            doc=json.loads(z.read('theme.json'))
            if not isinstance(doc,dict) or doc.get('format')!='dvisual-workspace-1' or doc.get('theme') not in THEME_KEYS:raise ValueError('Tema incompatible.')
            layout=clean(doc.get('layout'));assets=referenced(layout)
            if set(names)!={'theme.json',*('assets/'+a for a in assets)}:raise ValueError('El paquete contiene rutas o archivos inesperados.')
            # Check every hash before writing any assets; never extract arbitrary paths.
            for a in assets:
                if hashlib.sha256(z.read('assets/'+a)).hexdigest()!=a[:64]:raise ValueError('Recurso dañado: '+a)
            for a in assets:self.put(z.read('assets/'+a),a.rsplit('.',1)[1])
            # Imported audio never starts without user opt-in.
            layout['music']['autoplay']=False
            return doc['theme'],layout
