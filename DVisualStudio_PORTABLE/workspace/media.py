"""Local media for workspace. Tk-native PNG/GIF; optional converters for other formats."""
from __future__ import annotations
import os,sys,shutil,subprocess,struct,io
from pathlib import Path
import tkinter as tk
from .custom import MAX_ASSET

def image_data(path,kind,root):
    p=Path(path);ext=p.suffix.lower()
    if p.stat().st_size>MAX_ASSET:raise ValueError('Imagen superior a 40 MB.')
    raw=p.read_bytes();limit=2048 if kind=='wallpaper' else 512
    # Pillow is optional; do not force network installs for a UI feature.
    try:
        from PIL import Image,ImageOps
    except ImportError:Image=None
    if ext=='.svg':
        # Optional SVG converter: forbid external references and active content.
        import xml.etree.ElementTree as ET,re
        if len(raw)>1024*1024 or re.search(rb'<!\s*(DOCTYPE|ENTITY)',raw,re.I):raise ValueError('SVG no seguro o demasiado grande.')
        tree=ET.fromstring(raw)
        allowed={'svg','g','path','rect','circle','ellipse','line','polyline','polygon','defs','linearGradient','radialGradient','stop','title','desc','clipPath'}
        for node in tree.iter():
            if node.tag.split('}')[-1] not in allowed:raise ValueError('SVG contiene elementos no admitidos.')
            for k,v in node.attrib.items():
                if k.split('}')[-1] in ('href','style') or k.split('}')[-1].startswith('on') or ('url(' in v.lower() and not re.fullmatch(r'url\(#[\w.-]+\)',v)):raise ValueError('SVG contiene referencias no admitidas.')
        try:import cairosvg
        except ImportError:raise ValueError('SVG requiere CairoSVG local. Usa PNG si no está instalado.')
        raw=cairosvg.svg2png(bytestring=raw,output_width=limit,output_height=limit);ext='.png'
    if ext=='.gif' and kind=='wallpaper':
        if len(raw)>10*1024*1024 or len(raw)<10:raise ValueError('GIF máximo 10 MB.')
        w,h=struct.unpack_from('<HH',raw,6)
        if not 0<w<=1024 or not 0<h<=768:raise ValueError('GIF máximo 1024 × 768.')
        tk.PhotoImage(master=root,data=raw,format='gif -index 0')
        return raw,'gif'
    if Image is not None:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width*im.height>24_000_000:raise ValueError('Imagen superior a 24 megapíxeles.')
            im=ImageOps.exif_transpose(im).convert('RGBA');im.thumbnail((limit,limit));out=io.BytesIO();im.save(out,format='PNG');return out.getvalue(),'png'
    if ext not in ('.png','.gif'):raise ValueError('Este formato requiere Pillow local. Puedes importar PNG sin dependencias.')
    if ext=='.png':
        if raw[:8]!=b'\x89PNG\r\n\x1a\n' or len(raw)<24:raise ValueError('PNG inválido.')
        w,h=struct.unpack_from('>II',raw,16)
    else:w,h=struct.unpack_from('<HH',raw,6)
    if not 0<w<=4096 or not 0<h<=4096 or w*h>12_000_000:raise ValueError('Imagen demasiado grande.')
    im=tk.PhotoImage(master=root,data=raw);factor=max(1,(max(w,h)+limit-1)//limit)
    if factor>1:im=im.subsample(factor,factor)
    return bytes(im.tk.call(str(im),'data','-format','png')),'png'

def photo(root,path,width,height,frame=0):
    p=Path(path)
    if p.stat().st_size>MAX_ASSET:raise ValueError('Imagen demasiado grande')
    try:
        from PIL import Image,ImageTk
        with Image.open(p) as im:
            if im.width*im.height>24_000_000:raise ValueError('Imagen demasiado grande')
            if p.suffix=='.gif':im.seek(frame)
            im=im.convert('RGBA');im.thumbnail((max(1,width),max(1,height)));return ImageTk.PhotoImage(im,master=root)
    except ImportError:pass
    # Header bounds protect native Tk on imported packages too.
    with p.open('rb') as f:header=f.read(24)
    if p.suffix=='.gif':w,h=struct.unpack_from('<HH',header,6)
    else:w,h=struct.unpack_from('>II',header,16)
    if not 0<w<=4096 or not 0<h<=4096 or w*h>12_000_000:raise ValueError('Imagen demasiado grande.')
    fmt=f'gif -index {frame}' if p.suffix=='.gif' else 'png'
    im=tk.PhotoImage(master=root,file=str(p),format=fmt);factor=max(1,(im.width()+max(1,width)-1)//max(1,width),(im.height()+max(1,height)-1)//max(1,height));return im.subsample(factor,factor) if factor>1 else im

class Music:
    """One background player, no shell, no remote URLs, explicit close/poll."""
    def __init__(self,assets):
        self.assets=assets;self.proc=None;self.native=False;self.index=0;self.active=False;self.error='';self.settings={};self.paused=False
        self.ffplay=shutil.which('ffplay')
        if os.name=='nt':
            import ctypes
            self.winmm=ctypes.WinDLL('winmm');self.winmm.mciSendStringW.argtypes=[ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_uint,ctypes.c_void_p];self.winmm.mciSendStringW.restype=ctypes.c_uint
    def mci(self,cmd):
        import ctypes
        buf=ctypes.create_unicode_buffer(256);err=self.winmm.mciSendStringW(cmd,buf,256,None)
        if err:
            msg=ctypes.create_unicode_buffer(256);self.winmm.mciGetErrorStringW(err,msg,256);raise RuntimeError(msg.value or str(err))
        return buf.value
    def stop(self):
        self.active=False;self.paused=False
        if self.native:
            try:self.mci('close dvisual_workspace_music')
            except RuntimeError:pass
            self.native=False
        if self.proc:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:self.proc.wait(timeout=1)
                except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
            self.proc=None
    def configure(self,settings):
        old=self.settings;was=self.active;idx=self.index
        self.settings=settings
        if old!=settings and was:self.play(min(idx,max(0,len(settings['tracks'])-1)))
    def play(self,index=0):
        self.stop();self.error='';tracks=self.settings.get('tracks',[])
        if not tracks:return False
        self.index=index%len(tracks);p=self.assets.path(tracks[self.index]['asset']);volume=self.settings['volume']
        if not p.is_file():self.error='Archivo de música no disponible.';return False
        try:
            if os.name=='nt' and p.suffix in ('.mp3','.wav'):
                try:
                    if '"' in str(p):raise ValueError('Ruta de audio inválida')
                    self.mci(f'open "{p}" alias dvisual_workspace_music');self.native=True
                    self.mci(f'setaudio dvisual_workspace_music volume to {volume*10}');self.mci('play dvisual_workspace_music');self.active=True;return True
                except (RuntimeError,ValueError):self.stop()
            if not self.ffplay:raise RuntimeError('Este formato necesita FFplay local; prueba MP3/WAV en Windows o instala FFmpeg con FFplay.')
            self.proc=subprocess.Popen([self.ffplay,'-nodisp','-autoexit','-loglevel','error','-volume',str(volume),'-i',str(p)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0));self.active=True;return True
        except (OSError,RuntimeError,ValueError) as e:self.error=str(e);self.stop();return False
    def next(self):
        return self.play(self.index+1)
    def poll(self):
        if not self.active:return
        try:
            if self.native:done=self.mci('status dvisual_workspace_music mode')=='stopped'
            else:
                rc=self.proc.poll();done=rc is not None
                if done and rc!=0:self.stop();self.error='No se pudo reproducir el audio.';return
            if done:
                n=len(self.settings.get('tracks',[]))
                if self.index+1<n or self.settings.get('loop'):self.next()
                else:self.stop()
        except (OSError,RuntimeError) as e:self.stop();self.error=str(e)
