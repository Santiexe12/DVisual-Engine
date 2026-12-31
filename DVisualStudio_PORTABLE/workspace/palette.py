"""Small design-token helpers shared by Workspace and studio HUDs."""
from __future__ import annotations
from math import cos,sin,pi

STUDIO_ACCENTS={
    "character":"#83b3ff","motion":"#61dac8","animation":"#c2a8ff",
    "facial":"#f3a7c5","voice":"#d6a8f3","npc":"#75d4ac",
    "optimization":"#efc581","asset":"#77cce9","folder_optimizer":"#78c5b8",
}
def channels(color):
    return tuple(int(color[i:i+2],16) for i in (1,3,5))
def mix(a,b,weight):
    w=max(0.,min(1.,weight))
    return "#"+"".join(f"{round(x*(1-w)+y*w):02x}" for x,y in zip(channels(a),channels(b)))
def luminance(color):
    def linear(x):
        x=x/255
        return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4
    return sum(k*linear(v) for k,v in zip((.2126,.7152,.0722),channels(color)))
def ratio(a,b):
    x,y=sorted((luminance(a),luminance(b)))
    return (y+.05)/(x+.05)
def contrast(color):
    return "#10151d" if ratio("#10151d",color)>=ratio("#ffffff",color) else "#ffffff"
def readable(color,bg,minimum=4.5):
    if ratio(color,bg)>=minimum:return color
    target=contrast(bg)
    if ratio(target,bg)<minimum:
        target=max(("#000000","#ffffff"),key=lambda candidate:ratio(candidate,bg))
    for n in range(1,21):
        out=mix(color,target,n/20)
        if ratio(out,bg)>=minimum:return out
    return target
def rounded_points(x,y,w,h,r=10):
    """A small native polygon, no images or rendering dependency."""
    r=max(0,min(r,w/2,h/2))
    points=[]
    for cx,cy,a in ((x+w-r,y+r,-pi/2),(x+w-r,y+h-r,0),(x+r,y+h-r,pi/2),(x+r,y+r,pi)):
        for i in range(5):
            t=a+i*pi/8;points.extend((cx+r*cos(t),cy+r*sin(t)))
    return points

def studio_colors(c,key,custom=None):
    c=dict(c);raw=custom or STUDIO_ACCENTS[key]
    a=readable(raw,c["sidebar"],4.5)
    c["accent"]=a
    # Explicit user colors still drive the main action exactly.
    c["button"]=custom or mix(raw,c["bg"],.51 if luminance(c["bg"])<.3 else .20)
    c["button_hover"]=mix(c["button"],contrast(c["button"]),.09)
    c["active"]=mix(c["panel"],raw,.23)
    c["on_button"]=contrast(c["button"])
    return c
