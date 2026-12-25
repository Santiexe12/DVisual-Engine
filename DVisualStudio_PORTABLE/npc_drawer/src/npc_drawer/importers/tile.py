"""Tiled orthogonal JSON/TMX, genuine GIDs/atlas, explicit object and collision data."""
import base64,zlib,math
from pathlib import PurePosixPath
import numpy as np
from ..core.errors import check,NDError
from ..core.coordinates import bounds_transform
from .raster import transform,image_open

def num(x,default=0):return float(x if x is not None else default)
def attr(e):
    d=dict(e.attrib)
    for k in ("id","gid","firstgid","width","height","tilewidth","tileheight","tilecount","columns","margin","spacing","x","y","offsetx","offsety","imagewidth","imageheight","rotation","opacity","startx","starty"):
        if k in d:
            q=float(d[k]);check(math.isfinite(q),"TILED_NUMBER","Número no finito");d[k]=int(q) if q.is_integer() else q
    for k in ("visible","infinite"): 
        if k in d:d[k]=d[k] not in ("0","false")
    return d
def xml_props(e):
    p=e.find("properties");out={}
    if p is not None:
        for a in p.findall("property"):
            name=a.get("name");val=a.get("value",a.text or "")
            # File properties remain inert strings; never follow them.
            typ=a.get("type","string")
            if typ in ("int","float"):val=float(val) if typ=="float" else int(val)
            elif typ=="bool":val=val=="true"
            out[name]={"type":typ,"value":val}
    return out
def xml_objects(e):
    d=attr(e);d["objects"]=[]
    for o in e.findall("object"):
        a=attr(o);a["properties"]=xml_props(o)
        for k in ("polygon","polyline"):
            c=o.find(k)
            if c is not None:a[k]=[dict(zip(("x","y"),map(float,v.split(",")))) for v in c.get("points","").split()]
        if o.find("ellipse") is not None:a["ellipse"]=True
        if o.find("point") is not None:a["point"]=True
        if o.find("text") is not None:a["text"]={"text":o.find("text").text or ""}
        if "template" in a:raise NDError("TILED_TEMPLATE","Plantillas externas no admitidas; exporte objetos expandidos")
        d["objects"].append(a)
    return d
def xml_tileset(e):
    d=attr(e)
    if "source" in d:return d
    im=e.find("image")
    if im is not None:d.update(image=im.get("source"),imagewidth=int(im.get("width","0")),imageheight=int(im.get("height","0")))
    off=e.find("tileoffset")
    if off is not None:d["tileoffset"]=attr(off)
    tiles=[]
    for t in e.findall("tile"):
        a=attr(t);im=t.find("image")
        if im is not None:a.update(image=im.get("source"))
        og=t.find("objectgroup")
        if og is not None:a["objectgroup"]=xml_objects(og)
        if t.find("animation") is not None:a["animation"]=[attr(x) for x in t.find("animation").findall("frame")]
        tiles.append(a)
    d["tiles"]=tiles;return d
def xml_data(data):
    enc=data.get("encoding");comp=data.get("compression")
    if enc is None:return [int(t.get("gid","0")) for t in data.findall("tile")],None,None
    return data.text or "",enc,comp
def xml_layer(e):
    d=attr(e);d["type"]={"layer":"tilelayer","objectgroup":"objectgroup","imagelayer":"imagelayer","group":"group"}[e.tag];d["properties"]=xml_props(e)
    if e.tag=="group":d["layers"]=[xml_layer(c) for c in e if c.tag in ("layer","objectgroup","imagelayer","group")]
    elif e.tag=="objectgroup":d.update(xml_objects(e))
    elif e.tag=="imagelayer":
        im=e.find("image")
        if im is not None:d["image"]=im.get("source")
    else:
        data=e.find("data");check(data is not None,"TILED_DATA","Capa sin datos")
        d["encoding"]=data.get("encoding");d["compression"]=data.get("compression")
        if data.findall("chunk"):
            d["chunks"]=[]
            for ch in data.findall("chunk"):
                a=attr(ch);a["data"]=(ch.text or "") if d["encoding"] else [int(t.get("gid","0")) for t in ch.findall("tile")];d["chunks"].append(a)
        else:d["data"],_,_=xml_data(data)
    return d
def xml_map(e):
    check(e.tag=="map","TILED_FORMAT","TMX raíz no es map")
    d=attr(e);d["tilesets"]=[xml_tileset(x) for x in e.findall("tileset")];d["layers"]=[xml_layer(x) for x in e if x.tag in ("layer","objectgroup","imagelayer","group")]
    return d
def gids(data,w,h,enc,comp,lim):
    check(type(w)==int and type(h)==int and w>0 and h>0 and w*h<=lim.cells,"TILED_LIMIT","Dimensiones de capa/chunk inválidas")
    n=w*h;lim.mem(n*20,"GIDs")
    if isinstance(data,list):
        check(len(data)==n and all(type(x)==int and 0<=x<2**32 for x in data),"TILED_DATA","GID/count inválido");a=np.array(data,np.uint32)
    elif enc=="csv":
        try:l=[int(x) for x in data.replace("\n","").split(",") if x.strip()]
        except ValueError as exc:raise NDError("TILED_DATA","CSV inválido") from exc
        return gids(l,w,h,None,None,lim)
    elif enc=="base64":
        try:raw=base64.b64decode("".join(data.split()),validate=True)
        except ValueError as exc:raise NDError("TILED_DATA","Base64 inválido") from exc
        if comp in ("zlib","gzip"):
            check(n*4/max(1,len(raw))<=lim.compression_ratio,"ARCHIVE_LIMIT","Ratio datos Tiled excedido")
            try:
                c=zlib.decompressobj(31 if comp=="gzip" else 15);raw=c.decompress(raw,n*4+1)
                check(c.eof and not c.unused_data and not c.unconsumed_tail,"TILED_DATA","Flujo comprimido incompleto/excesivo")
            except zlib.error as exc:raise NDError("TILED_DATA","Compresión Tiled inválida") from exc
        else:check(comp in (None,""),"TILED_COMPRESSION","Compresión Tiled no admitida; exporte CSV/zlib/gzip")
        check(len(raw)==n*4,"TILED_DATA","Longitud GID inválida");a=np.frombuffer(raw,"<u4").copy()
    else:raise NDError("TILED_DATA","Codificación Tiled no soportada")
    return a.reshape(h,w)
GID_MASK=0x0FFFFFFF
def tile_point(x,y,w,h,gid):
    # normalized swap first, then horizontal/vertical. Preserves Tiled flip flags.
    a,b=x/w,y/h
    if gid&0x20000000:a,b=b,a
    if gid&0x80000000:a=1-a
    if gid&0x40000000:b=1-b
    return a*w,b*h
def object_points(o):
    x,y=float(o.get("x",0)),float(o.get("y",0));w,h=float(o.get("width",0)),float(o.get("height",0))
    if "polygon" in o:pts=[[p["x"],p["y"]] for p in o["polygon"]];closed=True
    elif "polyline" in o:pts=[[p["x"],p["y"]] for p in o["polyline"]];closed=False
    elif o.get("point"):pts=[[0,0]];closed=False
    elif o.get("ellipse"):pts=[[w/2+w/2*math.cos(q),h/2+h/2*math.sin(q)] for q in np.linspace(0,2*math.pi,48,endpoint=False)];closed=True
    else:pts=[[0,0],[w,0],[w,h],[0,h]];closed=True
    theta=math.radians(float(o.get("rotation",0)));c,s=math.cos(theta),math.sin(theta)
    a=np.asarray(pts,np.float64);check(a.ndim==2 and a.shape[1]==2 and np.isfinite(a).all(),"TILED_OBJECT","Puntos de objeto inválidos")
    return (a@np.array([[c,s],[-s,c]])+np.array([x,y])).tolist(),closed
def tiled(sources,doc,options,job):
    main=sources.main;m=xml_map(sources.xml(main)) if main.lower().endswith(".tmx") else sources.json(main)
    check(m.get("orientation")=="orthogonal","TILED_ORIENTATION","Solo Tiled ortogonal nativo; exporte raster calibrado para isométrico/hexagonal",orientation=m.get("orientation"))
    tw,th=m.get("tilewidth"),m.get("tileheight");check(type(tw)==int and type(th)==int and 0<tw<=4096 and 0<th<=4096,"TILED_TILE","Tamaño tile inválido")
    t=transform(options);doc.set_transform(t);ts=[];sets=m.get("tilesets",[])
    def image(owner,uri,key):
        p=sources.ref(owner,uri)
        with image_open(p,doc.limits) as im:
            size=list(im.size)
            try:im.verify()
            except (OSError,SyntaxError) as exc:raise NDError("IMAGE_INVALID","Tileset truncado") from exc
        doc.payloads[key]=p;return key,size
    for i,r in enumerate(sets):
        first=r.get("firstgid");check(type(first)==int and 0<first<=GID_MASK,"TILED_GID","firstgid inválido")
        owner=main
        if "source" in r:
            owner=sources.resolve(main,r["source"]);d=xml_tileset(sources.xml(owner)) if owner.lower().endswith(".tsx") else sources.json(owner)
        else:d=r
        a={k:d.get(k,default) for k,default in (("name",f"Tileset {i}"),("tilewidth",tw),("tileheight",th),("margin",0),("spacing",0),("columns",0),("tilecount",0),("tileoffset",{"x":0,"y":0}))};a["firstgid"]=first;a["tiles"]={}
        check(all(type(a[k])==int and a[k]>=0 for k in ("tilewidth","tileheight","margin","spacing","columns","tilecount")) and a["tilewidth"]>0 and a["tileheight"]>0,"TILED_TILE","Tileset inválido")
        if d.get("image"):
            a["image"],a["image_size"]=image(owner,d["image"],f"tileset/{i}/atlas")
            check(a["columns"]>0 and a["tilecount"]>0,"TILED_TILE","Atlas sin columnas/tilecount")
            cols=a["columns"];rows=(a["tilecount"]+cols-1)//cols
            check(a["margin"]+cols*a["tilewidth"]+(cols-1)*a["spacing"]<=a["image_size"][0] and a["margin"]+rows*a["tileheight"]+(rows-1)*a["spacing"]<=a["image_size"][1],"TILED_TILE","Atlas fuera de imagen")
        for tile in d.get("tiles",[]):
            tid=tile.get("id");check(type(tid)==int and tid>=0,"TILED_TILE","ID tile inválido")
            x={"properties":tile.get("properties",[])}
            if tile.get("image"):x["image"],x["image_size"]=image(owner,tile["image"],f"tileset/{i}/tile/{tid}")
            if "objectgroup" in tile:x["collision"]=tile["objectgroup"].get("objects",[])
            if "animation" in tile:x["animation"]=tile["animation"];doc.warn("TILED_ANIMATION","Tile animado representado por imagen base",tile=tid)
            a["tiles"][str(tid)]=x
        ts.append(a)
    ts.sort(key=lambda a:a["firstgid"]);check(len({x["firstgid"] for x in ts})==len(ts),"TILED_GID","firstgid duplicado")
    doc.data["tilesets"]=ts;doc.data["tile_size"]=[tw,th]
    extent=[];cells=0;collision_count=0
    def lookup(gid):
        n=int(gid)&GID_MASK
        if not n:return None,None
        a=next((a for a in reversed(ts) if a["firstgid"]<=n),None)
        check(a is not None,"TILED_GID","GID sin tileset",gid=n);k=n-a["firstgid"]
        check((a.get("image") and k<a["tilecount"]) or str(k) in a["tiles"],"TILED_GID","GID fuera del tileset",gid=n)
        return a,k
    def walk(l,ox,oy,opacity,vis,key,groups):
        nonlocal cells,collision_count
        typ=l.get("type");name=l.get("name",typ);x=ox+num(l.get("offsetx"))+num(l.get("x"))*tw;y=oy+num(l.get("offsety"))+num(l.get("y"))*th
        op=opacity*num(l.get("opacity"),1);visible=vis and l.get("visible",True)
        if typ=="group":
            for j,c in enumerate(l.get("layers",[])):walk(c,x,y,op,visible,f"{key}/{j}",groups+[name])
            return
        la=doc.add_layer(name,typ,key,len(doc.data["layers"]),group_path=groups,offset=[x,y],properties=l.get("properties",[]),
                         visible=bool(visible),opacity=op)
        if typ=="tilelayer":
            la["chunks"]=[];la["collision_features"]=[]
            chunks=l.get("chunks") or [{"x":0,"y":0,"width":l.get("width",m.get("width")),"height":l.get("height",m.get("height")),"data":l.get("data")}]
            seen=[]
            for j,ch in enumerate(chunks):
                w,h=ch.get("width"),ch.get("height");a=gids(ch["data"],w,h,l.get("encoding"),l.get("compression"),doc.limits)
                cx,cy=ch.get("x",0),ch.get("y",0);check(type(cx)==int and type(cy)==int,"TILED_CHUNK","Origen chunk inválido")
                box=(cx,cy,cx+w,cy+h)
                check(not any(max(cx,b[0])<min(cx+w,b[2]) and max(cy,b[1])<min(cy+h,b[3]) for b in seen),"TILED_CHUNK","Chunks superpuestos")
                seen.append(box);cells+=w*h;check(cells<=doc.limits.cells,"TILED_LIMIT","Tiles acumulados exceden presupuesto")
                payload=f"{la['id']}/chunk/{j}";doc.payloads[payload]=a;la["chunks"].append({"x":cx,"y":cy,"width":w,"height":h,"payload":payload})
                extent.append([x+cx*tw,y+cy*th,x+(cx+w)*tw,y+(cy+h)*th])
                unique=np.unique(a)
                coll={}
                for g in unique:
                    tset,k=lookup(g)
                    if tset and int(g)&0x10000000:doc.warn("TILED_HEX_FLAG","Bit rotación hexagonal se preserva; no afecta ortogonal",gid=int(g))
                    if tset and tset["tiles"].get(str(k),{}).get("collision"):coll[int(g)]=(tset,k)
                for g,(ss,k) in coll.items():
                    for yy,xx in np.argwhere(a==g):
                        for o in ss["tiles"][str(k)]["collision"]:
                            p,closed=object_points(o);collision_count+=1;check(collision_count<=doc.limits.nodes,"TILED_LIMIT","Demasiadas colisiones")
                            p=[tile_point(px,py,ss["tilewidth"],ss["tileheight"],g) for px,py in p]
                            off=ss["tileoffset"];bx=x+(cx+int(xx))*tw+num(off.get("x"));by=y+(cy+int(yy))*th+th-ss["tileheight"]+num(off.get("y"))
                            la["collision_features"].append({"points":[[px+bx,py+by] for px,py in p],"closed":closed,"source":"tile_objectgroup","confidence":"REAL"})
                job.check()
        elif typ=="objectgroup":
            la["objects"]=[]
            for o in l.get("objects",[]):
                check("template" not in o,"TILED_TEMPLATE","Tile template externo no admitido")
                p,closed=object_points(o);p=[[a+x,b+y] for a,b in p]
                collision=str(l.get("class",l.get("type",""))).lower() in ("collision","collisions") or str(o.get("class",o.get("type",""))).lower()=="collision"
                row={"id":o.get("id"),"name":o.get("name",""),"shape":p,"closed":closed,"raw":o,"collision":collision}
                if "gid" in o:lookup(o["gid"]);doc.warn("TILED_TILE_OBJECT","Objeto tile preservado con GID y bounds; vista contorno")
                la["objects"].append(row);collision_count+=int(collision)
                if p:ar=np.array(p);extent.append([*ar.min(0),*ar.max(0)])
        elif typ=="imagelayer" and l.get("image"):
            la["image"],la["source_size"]=image(main,l["image"],f"{la['id']}/image")
            extent.append([x,y,x+la["source_size"][0],y+la["source_size"][1]])
        else:doc.warn("TILED_LAYER","Tipo de capa no dibujado",kind=typ)
    for i,l in enumerate(m.get("layers",[])):walk(l,0.,0.,1.,True,f"tiled/{i}",[])
    check(extent,"TILED_EMPTY","Mapa sin extensión renderizable")
    b=np.array(extent,np.float64);low=b[:,:2].min(0);high=b[:,2:].max(0)
    if not m.get("infinite") and m.get("width",0)>0 and m.get("height",0)>0:low=np.minimum(low,[0,0]);high=np.maximum(high,[m["width"]*tw,m["height"]*th])
    doc.data["bounds"]=bounds_transform([[low[0],0,low[1]],[high[0],0,high[1]]],t)
    doc.data["capabilities"].update(image="REAL",layers="REAL",objects="REAL",metadata="REAL",collision="REAL" if collision_count else "UNAVAILABLE")
    doc.data["tiled"]={"infinite":bool(m.get("infinite")),"orientation":m["orientation"],"cells":cells,"collision_shapes":collision_count}
    doc.warn("TILED_NAV_UNKNOWN","Colisiones explícitas preservadas; no se deduce navegación por color o tile")
