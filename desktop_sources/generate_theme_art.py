"""Generate the original Alpha 0.21 procedural theme artwork (NumPy/Pillow)."""
from pathlib import Path
OUT=Path(__file__).resolve().parents[1]/"DVisualStudio_PORTABLE/workspace/art"
OUT.mkdir(parents=True,exist_ok=True)
from PIL import Image,ImageDraw
import numpy as np
rng=np.random.default_rng(21)
def rgb(h):return np.array(list(bytes.fromhex(h)),float)
def grad(t,a,b):return rgb(a)+(rgb(b)-rgb(a))*np.clip(t,0,1)[...,None]
for name in ('deep_ocean','nebula','graphite','light_studio','liquid'):
 w,h=(1440,900) if name=='liquid' else (900,240)
 y,x=np.mgrid[:h,:w];y=y/h;x=x/w
 if name=='liquid':
  a=grad(x+.48*y,'060d21','191a50')
  for X,Y,R,col in [(.23,.34,.37,'0b557b'),(.86,.41,.34,'44287a'),(.51,.96,.35,'063d65')]:
   a+=np.exp(-((x-X)**2+(y-Y)**2)/R**2)[...,None]*rgb(col)
  for i,col in enumerate(['1ecaff','819fff','976dff','64e8ff']):
   z=y-(.34+.12*i+.2*np.sin(5*x+i*.87)-.22*x)
   a+=rgb(col)*(.5*np.exp(-abs(z)*24)+.36*np.exp(-abs(z)*350)+.18*np.exp(-abs(z)*7)*(z>0))[...,None]
   a*=np.where(z<0,.95,.87)[...,None]
 elif name=='deep_ocean':
  a=grad(y,'03699d','021831')
  for i in range(9):
   z=y-.1*i-.14*np.sin(6*x+i*.66)
   a=np.where((z>0)[...,None],grad(z*4,'1baecb','041433')*(1-i*.06),a)
 elif name=='nebula':
  a=grad(x,'180c34','352663')
  for X,Y,R,c in [(.34,.42,.31,'4741ad'),(.74,.62,.32,'a53791')]:
   a+=np.exp(-((x-X)**2+(y-Y)**2)/R**2)[...,None]*rgb(c)
  a[rng.random(y.shape)<.004]+=150
  r=np.hypot(x-.64,(y-.72)*h/w)
  a=np.where((r<.156)[...,None],grad((.156-r)*28,'ffc7f4','1a0d39'),a)
 elif name=='graphite':
  t=(x+y*.17)% .132
  a=grad(t/.132,'141820','637184')+np.where(t[...,None]<.003,75,0)
  a*=np.where((x-y*.25>.28)[...,None],1,.55)
 else:
  a=grad(y,'8ad2ff','fff8d9')
  a[np.hypot(x-.7,(y-.36)*h/w)<.063]=rgb('fff8da')
  for i,c in enumerate(['b4d3e7','7da6cd','537ba7','305786']):
   a[y>.42+i*.14+.21*np.sin(10*x+1.4*i)+.025*np.cos(65*x)]=rgb(c)
 im=Image.fromarray(np.uint8(np.clip(a,0,255)))
 if name=='liquid':im.save(OUT/'glass.jpg',quality=93);im=im.crop((0,70,w,454))
 im.resize((304,80),Image.Resampling.LANCZOS).save(OUT/(name+'.png'))
