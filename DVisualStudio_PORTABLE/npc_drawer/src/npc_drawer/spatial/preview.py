"""Real orthographic tiled renderer: affine raster/vector/tile and triangle z-buffer.
No renderer process, no monolithic map image. Output is a bounded viewport."""
from __future__ import annotations
import hashlib,math,os,time
from collections import OrderedDict
from pathlib import Path
from io import BytesIO
import numpy as np
from PIL import Image,ImageDraw,ImageColor,ImageEnhance
from ..core.coordinates import screen_from_plane,finite_array
from ..core.errors import check,Job,NDError
from ..core.safeio import canonical,atomic_write,linklike
from ..importers.raster import image_open
from .index import SpatialIndex

class TileCache:
    def __init__(self,budget=128*1024**2,directory=None):
        self.budget=int(budget);self.memory=OrderedDict();self.bytes=0;self.hits=0;self.misses=0
        self.directory=Path(directory) if directory else None
        if self.directory:
            self.directory.mkdir(parents=True,exist_ok=True);check(not linklike(self.directory),"UNSAFE_PATH","Caché enlazada")
    def get(self,key,size):
        if key in self.memory:
            self.hits+=1;im=self.memory.pop(key);self.memory[key]=im;return im
        p=self.directory/(key+".png") if self.directory else None
        if p and p.is_file() and not linklike(p) and p.stat().st_size<=4*1024**2:
            try:
                with Image.open(p) as im:
                    if im.size==size and im.format=="PNG":
                        a=im.convert("RGBA");self.hits+=1;self.put(key,a,disk=False);return a
            except (OSError,ValueError):p.unlink(missing_ok=True)
        self.misses+=1;return None
    def put(self,key,im,disk=True):
        cost=im.width*im.height*4
        if cost>self.budget:return
        if key in self.memory:
            old=self.memory.pop(key);self.bytes-=old.width*old.height*4
        self.memory[key]=im;self.bytes+=cost
        while self.bytes>self.budget:
            _,old=self.memory.popitem(last=False);self.bytes-=old.width*old.height*4
        if self.directory and disk:
            buf=BytesIO();im.save(buf,"PNG");atomic_write(self.directory/(key+".png"),buf.getvalue())
    def prune_disk(self):
        if not self.directory:return
        p=[p for p in self.directory.glob("*.png") if not linklike(p)];p.sort(key=lambda x:x.stat().st_mtime,reverse=True)
        n=0
        for f in p:
            n+=f.stat().st_size
            if n>self.budget:f.unlink(missing_ok=True)

def plane_matrix(t):
    m=t.matrix;return np.array([[m[0,0],m[0,2],m[0,3]],[m[2,0],m[2,2],m[2,3]],[0,0,1.]])
def points2(p,m):
    a=np.asarray(p,np.float64);return (a@m[:2,:2].T+m[:2,2]).tolist()
def rgba(c,opacity=1.):
    if c in (None,"none"):return None
    try:x=ImageColor.getrgb(str(c))
    except ValueError:return None
    return tuple(x[:3])+(round(255*max(0,min(1,opacity))*(x[3]/255 if len(x)>3 else 1)),)
def warp(target,img,source_rect,m,opacity=1.,nearest=False):
    x0,y0,x1,y1=source_rect
    if x1<=x0 or y1<=y0:return
    p=np.array(points2([[x0,y0],[x1,y0],[x0,y1],[x1,y1]],m))
    a=np.maximum(np.floor(p.min(0)).astype(int),[0,0]);b=np.minimum(np.ceil(p.max(0)).astype(int),target.size)
    if np.any(b<=a):return
    inv=np.linalg.inv(m);scaled=np.diag([img.width/(x1-x0),img.height/(y1-y0),1.])
    off=np.eye(3);off[:2,2]=[-x0,-y0];local=np.eye(3);local[:2,2]=a
    u=scaled@off@inv@local
    crop=img.transform(tuple((b-a).tolist()),Image.Transform.AFFINE,tuple(u[:2,:].ravel()),resample=Image.Resampling.NEAREST if nearest else Image.Resampling.BILINEAR,fillcolor=(0,0,0,0))
    if opacity<1:crop.putalpha(crop.getchannel("A").point(lambda x:int(x*opacity)))
    target.alpha_composite(crop,tuple(a.tolist()))

class PreviewRenderer:
    def __init__(self,doc,cache=None,job=None):
        self.doc=doc;self.job=job or Job();self.cache=cache or TileCache(doc.limits.cache_bytes)
        self.index=SpatialIndex(doc,self.job);self.images=OrderedDict();self.image_bytes=0
    def _image(self,key,contrast=1.):
        k=(key,contrast)
        if k in self.images:
            im=self.images.pop(k);self.images[k]=im;return im
        with image_open(self.doc.path(key),self.doc.limits) as src:
            try:im=src.convert("RGBA")
            except OSError as exc:raise NDError("IMAGE_INVALID","Imagen de vista truncada") from exc
        if contrast!=1:
            a=im.getchannel("A");im=ImageEnhance.Contrast(im.convert("RGB")).enhance(contrast).convert("RGBA");im.putalpha(a)
        cost=im.width*im.height*4;budget=min(self.doc.limits.cache_bytes,self.doc.limits.memory_bytes//3)
        while self.images and self.image_bytes+cost>budget:
            _,old=self.images.popitem(last=False);self.image_bytes-=old.width*old.height*4
        if cost<=budget:self.images[k]=im;self.image_bytes+=cost
        return im
    def _tile_img(self,ss,k,gid):
        row=ss["tiles"].get(str(k),{})
        if row.get("image"):im=self._image(row["image"])
        elif ss.get("image"):
            atlas=self._image(ss["image"]);w,h=ss["tilewidth"],ss["tileheight"];col=k%ss["columns"];r=k//ss["columns"]
            x=ss["margin"]+col*(w+ss["spacing"]);y=ss["margin"]+r*(h+ss["spacing"]);im=atlas.crop((x,y,x+w,y+h))
        else:return None
        if gid&0x20000000:im=im.transpose(Image.Transpose.TRANSPOSE)
        if gid&0x80000000:im=im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if gid&0x40000000:im=im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        return im
    def _draw_planar(self,target,l,m,opts):
        kind=l["kind"];opacity=l["opacity"]
        if kind=="raster":
            w,h=l["source_size"];warp(target,self._image(l["image"],opts["contrast"]),[0,0,w,h],m,opacity)
        elif kind=="imagelayer":
            x,y=l["offset"];w,h=l["source_size"];warp(target,self._image(l["image"]),[x,y,x+w,y+h],m,opacity)
        elif kind=="mask":
            a=self.doc.array(l["mask"]);img=Image.fromarray(np.where(a,128,0).astype(np.uint8))
            c=Image.new("RGBA",img.size,(245,190,40,0));c.putalpha(img);w,h=l["source_size"];warp(target,c,[0,0,w,h],m,opacity,True)
        elif kind=="vector":
            for ix,f in enumerate(l["features"]):
                if ix%512==0:self.job.check()
                if not f.get("visible",True):continue
                st=f["style"];op=opacity*float(st.get("opacity",1));fill=rgba(st.get("fill"),op*float(st.get("fill-opacity",1)));stroke=rgba(st.get("stroke"),op*float(st.get("stroke-opacity",1)))
                paths=[(points2(p["points"],m),p["closed"]) for p in f["paths"] if len(p["points"])>=2]
                # Correct evenodd holes for multi-subpath geometry via XOR masks.
                if fill:
                    mask=np.zeros((target.height,target.width),bool)
                    for p,closed in paths:
                        if len(p)<3:continue
                        mi=Image.new("1",target.size);ImageDraw.Draw(mi).polygon([tuple(x) for x in p],fill=1)
                        if st.get("fill-rule")=="evenodd":mask^=np.asarray(mi,bool)
                        else:mask|=np.asarray(mi,bool)
                    overlay=Image.new("RGBA",target.size,fill);overlay.putalpha(Image.fromarray(mask.astype(np.uint8)*fill[3]));target.alpha_composite(overlay)
                if stroke:
                    overlay=Image.new("RGBA",target.size);draw=ImageDraw.Draw(overlay)
                    try:width=max(1,min(1024,round(float(str(st.get("stroke-width",1)).removesuffix("px"))*math.sqrt(abs(np.linalg.det(m[:2,:2]))))))
                    except ValueError:width=1
                    for p,closed in paths:draw.line([tuple(x) for x in p+([p[0]] if closed else [])],fill=stroke,width=width)
                    target.alpha_composite(overlay)
        elif kind=="tilelayer":
            tw,th=self.doc.data["tile_size"];ts=self.doc.data["tilesets"];inv=np.linalg.inv(m)
            corners=np.array(points2([[0,0],[target.width,0],[0,target.height],[target.width,target.height]],inv));lo=corners.min(0);hi=corners.max(0);ox,oy=l["offset"]
            # Expand query for overhanging tiles and offsets, not only cell centers.
            pad=max([max(ss["tilewidth"],ss["tileheight"])+abs(float(ss["tileoffset"].get("x",0)))+abs(float(ss["tileoffset"].get("y",0))) for ss in ts] or [0])
            counter=0
            for ch in l["chunks"]:
                a=self.doc.array(ch["payload"]);cx,cy=ch["x"],ch["y"]
                x0=max(0,math.floor((lo[0]-ox-pad)/tw)-cx);x1=min(ch["width"],math.ceil((hi[0]-ox+pad)/tw)-cx)
                y0=max(0,math.floor((lo[1]-oy-pad)/th)-cy);y1=min(ch["height"],math.ceil((hi[1]-oy+pad)/th)-cy)
                if x1<=x0 or y1<=y0:continue
                for yy,xx in np.argwhere(a[y0:y1,x0:x1]!=0):
                    counter+=1
                    if counter%512==0:self.job.check()
                    yy+=y0;xx+=x0;g=int(a[yy,xx]);n=g&0x0FFFFFFF
                    if not n:continue
                    ss=next(s for s in reversed(ts) if s["firstgid"]<=n);im=self._tile_img(ss,n-ss["firstgid"],g)
                    if im is None:continue
                    off=ss["tileoffset"];bx=ox+(cx+xx)*tw+float(off.get("x",0));by=oy+(cy+yy)*th+th-ss["tileheight"]+float(off.get("y",0))
                    warp(target,im,[bx,by,bx+ss["tilewidth"],by+ss["tileheight"]],m,opacity,True)
            if opts["collision"]:
                overlay=Image.new("RGBA",target.size);draw=ImageDraw.Draw(overlay)
                for f in l["collision_features"]:
                    p=points2(f["points"],m)
                    if len(p)>1:draw.line([tuple(x) for x in p+([p[0]] if f["closed"] else [])],fill=(235,93,76,220),width=2)
                target.alpha_composite(overlay)
        elif kind=="objectgroup":
            overlay=Image.new("RGBA",target.size);draw=ImageDraw.Draw(overlay)
            for o in l["objects"]:
                if o.get("collision") and not opts["collision"]:continue
                p=points2(o["shape"],m);color=(235,93,76,220) if o.get("collision") else (90,210,176,220)
                if len(p)==1:
                    x,y=p[0];draw.ellipse((x-2,y-2,x+2,y+2),fill=color)
                elif p:draw.line([tuple(x) for x in p+([p[0]] if o["closed"] else [])],fill=color,width=1)
            target.alpha_composite(overlay)
    def _mesh_tile(self,target,layers,world_to_screen,opts):
        w,h=target.size;zbuf=np.full((h,w),-np.inf,np.float64);pixels=np.zeros((h,w,4),np.uint8)
        inv=np.linalg.inv(world_to_screen);b=np.array(points2([[0,0],[w,0],[0,h],[w,h]],inv));box=[*b.min(0),*b.max(0)]
        lookup={s["id"]:s for s in self.doc.data["surfaces"]}
        rng=opts["height"];selected=set(opts["surface_ids"]);levels=set(opts["level_ids"])
        for la in layers:
            l,tree,si=self.index.meshes[la["id"]]
            ids=tree.rect(box,rng)
            if selected or levels:ids=np.array([i for i in ids if (not selected or l["surface_ids"][si[i]] in selected) and (not levels or lookup[l["surface_ids"][si[i]]]["level_id"] in levels)],np.int32)
            if not len(ids):continue
            # Only projected candidates for this viewport tile.
            p=tree.v[tree.f[ids]];xy=(p[:,:,[0,2]]@world_to_screen[:2,:2].T)+world_to_screen[:2,2]
            n=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]);n/=np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-18)
            mat=l.get("material") or {};base=np.clip(np.asarray(mat.get("color",[.62,.71,.77]),float),0,1)
            if l["role"]=="collision":base=np.array([.85,.29,.21])
            if l["role"]=="navigation":base=np.array([.2,.75,.45])
            if l["role"]=="manual":base=np.array([.95,.72,.20])
            shade=.62+.38*abs(n[:,1])
            for j,(q,v) in enumerate(zip(xy,p)):
                if j%512==0:self.job.check()
                low=np.maximum(np.floor(q.min(0)).astype(int),[0,0]);high=np.minimum(np.ceil(q.max(0)).astype(int),[w,h])
                if np.any(high<=low):continue
                a=q[0];u=q[1]-a;vv=q[2]-a;det=u[0]*vv[1]-u[1]*vv[0]
                if abs(det)<1e-14:continue
                xs=np.arange(low[0],high[0])+.5-a[0];ys=np.arange(low[1],high[1])+.5-a[1]
                s=(xs[None,:]*vv[1]-ys[:,None]*vv[0])/det;t=(u[0]*ys[:,None]-u[1]*xs[None,:])/det
                y=v[0,1]+s*(v[1,1]-v[0,1])+t*(v[2,1]-v[0,1])
                sub=zbuf[low[1]:high[1],low[0]:high[0]]
                valid=(s>=-1e-9)&(t>=-1e-9)&(s+t<=1+1e-9)&(y>=sub)
                if rng:valid&=(y>=rng[0])&(y<=rng[1])
                if valid.any():
                    sub[valid]=y[valid];subp=pixels[low[1]:high[1],low[0]:high[0]]
                    subp[valid]=[*np.round(base*shade[j]*255).astype(np.uint8),round(l["opacity"]*255)]
        target.alpha_composite(Image.fromarray(pixels,"RGBA"))
    def render(self,width=1024,height=768,*,bounds=None,height_range=None,surface_ids=(),level_ids=(),show_collision=False,show_navigation=False,contrast=1.,tile_size=256,padding=0,zoom_level=None):
        check(type(width)==type(height)==int and 1<=width<=4096 and 1<=height<=4096 and tile_size in (256,512),"VIEWPORT","Viewport máximo 4096/tiles 256 o 512")
        self.doc.limits.mem(width*height*8+tile_size*tile_size*80,"viewport y z-buffer")
        check(.1<=contrast<=4,"VIEWPORT","Contraste inválido")
        bb=np.asarray(self.doc.data["bounds"],float)
        if bounds is None:
            lo=bb[0,[0,2]];hi=bb[1,[0,2]];hi=np.maximum(hi,lo+1e-6);bounds=[*lo,*hi]
        if height_range is not None:
            r=finite_array(height_range,(2,));check(r[0]<=r[1],"VIEWPORT","Rango altura invertido");height_range=r.tolist()
        check(set(surface_ids)<={s["id"] for s in self.doc.data["surfaces"]} and set(level_ids)<={l["id"] for l in self.doc.data["levels"]},"VIEWPORT","Piso/superficie inexistente")
        view=screen_from_plane(bounds,width,height,padding)
        # Optional world-aligned dyadic pyramid: adjacent viewport positions
        # share the same tile grid and cache keys at a fixed level.
        origin=None
        if zoom_level is not None:
            check(type(zoom_level)==int and -20<=zoom_level<=20,"VIEWPORT","Nivel de zoom fuera de rango")
            scale=2.**zoom_level
            x0,z0,x1,z1=finite_array(bounds,(4,));center=np.array([(x0+x1)/2,(z0+z1)/2])
            op=np.rint(center*scale-np.array([width,height])/2)
            check(np.all(abs(op)<=2**52),"VIEWPORT","Origen de vista demasiado grande para precisión de píxel")
            origin=tuple(map(int,op))
            view=np.array([[scale,0,-origin[0]],[0,scale,-origin[1]],[0,0,1.]],np.float64)
            bounds=[origin[0]/scale,origin[1]/scale,(origin[0]+width)/scale,(origin[1]+height)/scale]
        opt={"height":height_range,"surface_ids":list(surface_ids),"level_ids":list(level_ids),"collision":show_collision,"navigation":show_navigation,"contrast":contrast}
        layers=sorted([l for l in self.doc.data["layers"] if l["visible"] and l["opacity"]>0],key=lambda l:l["order_key"])
        meshes=[l for l in layers if l["kind"]=="mesh" and (l["role"] not in ("collision","navigation") or (l["role"]=="collision" and show_collision) or (l["role"]=="navigation" and show_navigation))]
        # Only collision/nav data present: show actual role with distinctive color, no fake visual mesh.
        if not any(l["kind"]=="mesh" and l["role"]=="visual" for l in layers) and not meshes:meshes=[l for l in layers if l["kind"]=="mesh"]
        signature=hashlib.sha256(canonical({"source":self.doc.data["source_fingerprint"],"layers":layers,"surfaces":self.doc.data["surfaces"],
                    "opts":opt,"matrix":view.tolist() if origin is None else {"pyramid":zoom_level},"transform":self.doc.data["transform"],"version":"tile-preview-1"})).hexdigest()
        canvas=Image.new("RGBA",(width,height),(25,34,44,255))
        if origin is None:
            tiles=[(x,y,(min(tile_size,width-x),min(tile_size,height-y)),x,y) for y in range(0,height,tile_size) for x in range(0,width,tile_size)]
        else:
            ox,oy=origin
            tiles=[(gx,gy,(tile_size,tile_size),gx-ox,gy-oy)
                   for gy in range(oy//tile_size*tile_size,oy+height,tile_size)
                   for gx in range(ox//tile_size*tile_size,ox+width,tile_size)]
        for i,(x,y,size,dx,dy) in enumerate(tiles):
            self.job.step("preview_tiles",i,len(tiles))
            key=hashlib.sha256(canonical([signature,x,y,size])).hexdigest();img=self.cache.get(key,size)
            if img is None:
                img=Image.new("RGBA",size,(25,34,44,255))
                off=np.eye(3);off[:2,2]=[-dx,-dy];wv=off@view;sv=wv@plane_matrix(self.doc.transform)
                for l in layers:
                    if l["kind"]!="mesh":self._draw_planar(img,l,sv,opt)
                if meshes:self._mesh_tile(img,meshes,wv,opt)
                self.cache.put(key,img)
            # Tile may extend beyond viewport; clip before composing.
            sx=max(0,-dx);sy=max(0,-dy);ex=min(size[0],width-dx);ey=min(size[1],height-dy)
            if ex>sx and ey>sy:canvas.alpha_composite(img.crop((sx,sy,ex,ey)),(dx+sx,dy+sy))
        self.cache.prune_disk();return canvas,{"screen_from_plane":view.tolist(),"plane_from_screen":np.linalg.inv(view).tolist(),"bounds":list(bounds),"tile_size":tile_size,"zoom_level":zoom_level,
                    "cache_hits":self.cache.hits,"cache_misses":self.cache.misses,"cache_bytes":self.cache.bytes,"surface_ids":list(surface_ids),"level_ids":list(level_ids)}
