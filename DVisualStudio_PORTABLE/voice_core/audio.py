"""Bounded PCM16 WAV tools, no third-party imports in the UI process."""
import array,math,os,sys,wave,shutil,subprocess,signal
from pathlib import Path
from .backend.protocol import VoiceError,MAX_SECONDS

def inspect(path):
    with wave.open(str(path),'rb') as w:
        if w.getnchannels()!=1 or w.getsampwidth()!=2 or w.getcomptype()!='NONE':raise VoiceError('AUDIO_INVALID','Se requiere WAV PCM16 mono')
        rate=w.getframerate();frames=w.getnframes()
        if not 8000<=rate<=192000 or not 0<frames<=rate*MAX_SECONDS:raise VoiceError('AUDIO_INVALID','Frecuencia/duración inválida')
        return dict(rate=rate,frames=frames,duration=frames/rate,format='PCM16 mono')
def samples(b):
    a=array.array('h');a.frombytes(b)
    if sys.byteorder!='little':a.byteswap()
    return a
def bytes16(a):
    if sys.byteorder!='little':a.byteswap()
    return a.tobytes()
def waveform(path,columns=480):
    info=inspect(path);columns=max(1,min(1200,int(columns)));step=max(1,math.ceil(info['frames']/columns));out=[]
    with wave.open(str(path),'rb') as w:
        while True:
            remaining=step;lo=32767;hi=-32768;count=0
            while remaining:
                a=samples(w.readframes(min(remaining,8192)))
                if not a:break
                remaining-=len(a);count+=len(a);lo=min(lo,min(a));hi=max(hi,max(a))
            if not count:break
            out.append((lo/32768,hi/32768))
    return info,out
def peak_normalize(source,dest):
    info=inspect(source);peak=0
    with wave.open(str(source),'rb') as w:
        while True:
            a=samples(w.readframes(8192))
            if not a:break
            peak=max(peak,abs(min(a)),abs(max(a)))
    if not peak:raise VoiceError('AUDIO_INVALID','Audio silencioso')
    gain=min(8,32767*10**(-1/20)/peak)
    with wave.open(str(source),'rb') as w,wave.open(str(dest),'wb') as o:
        o.setparams(w.getparams())
        while True:
            a=samples(w.readframes(8192))
            if not a:break
            b=array.array('h',(max(-32768,min(32767,round(x*gain))) for x in a));o.writeframesraw(bytes16(b))
    return inspect(dest)

class Player:
    def __init__(self):self.proc=None;self.native=None;self.paused=False;self.volume=75
    def set_volume(self,value):
        self.volume=max(0,min(100,int(float(value))))
        if self.native:self.native.volume=self.volume
    def play(self,path):
        self.stop();inspect(path)
        if os.name=='nt':
            from .backend.win_audio import WaveOut
            self.native=WaveOut(Path(path).resolve(),self.volume)
        else:
            exe=shutil.which('ffplay')
            if not exe:raise VoiceError('IO_ERROR','No se encontró ffplay para reproducción Linux')
            self.proc=subprocess.Popen([exe,'-nodisp','-autoexit','-loglevel','error','-volume',str(self.volume),str(Path(path).resolve())],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    def pause(self):
        if self.native:self.native.pause()
        elif self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGCONT if self.paused else signal.SIGSTOP);self.paused=not self.paused
    def stop(self):
        if self.native:self.native.stop();self.native=None
        if self.proc:
            if self.proc.poll() is None:
                if self.paused:self.proc.send_signal(signal.SIGCONT)
                self.proc.terminate()
                try:self.proc.wait(timeout=.5)
                except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
            self.proc=None
        self.paused=False
