"""Pillow local raster and explicit 16-bit/RAW terrain."
"""
from pathlib import Path
import warnings,struct,math
import numpy as np
from ..core.errors import NDError,check
from ..core.coordinates import MapTransform,bounds_transform
from ..spatial.surfaces import add_mesh

FORMATS={"PNG","JPEG","BMP","WEBP","TIFF"}

def image_open(path,limits,*,allowed=FORMATS):
    try:
        from PIL import Image
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            im=Image.open(path)
            try:
                check(im.format in allowed,"IMAGE_FORMAT","Formato imagen no admitido",format=im.format)
                limits.image(int(im.width),int(im.height),8)
                check(getattr(im,"n_frames",1)==1,"IMAGE_FORMAT","Imagen multipágina/animada requiere exportar un solo plano")
                return im
            except BaseException:im.close();raise
    except ImportError as exc:raise NDError("DEPENDENCY","Instale Pillow localmente para raster") from exc
    except (OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning) as exc:
        if isinstance(exc,NDError):raise
        raise NDError("IMAGE_INVALID","Imagen truncada, inválida o bomba de descompresión") from exc

def transform(options,default_units="map_unit"):
    if "calibration" in options:
        c=options["calibration"];return MapTransform.calibrate(c["source"],c["world"],flip_vertical=c.get("flip_vertical",False),affine_requested=c.get("affine",False),units=c.get("units","meter"),height=c.get("height",0.))
    if "transform" in options:
        t=MapTransform.from_json(options["transform"])
        check(np.allclose(t.matrix[1,[0,2]],0,atol=1e-12) and abs(np.linalg.det(t.matrix[np.ix_([0,2],[0,2])]))>1e-15,"CALIBRATION","Raster exige plano XZ horizontal no degenerado")
        return t
    return MapTransform.planar(options.get("scale",1.),options.get("rotation",0.),options.get("origin",[0,0,0]),options.get("flip_vertical",False),options.get("units",default_units))

def raster(sources,doc,options,job):
    p=sources.get(sources.main);t=transform(options);doc.set_transform(t)
    with image_open(p,doc.limits) as im:
        size=(im.width,im.height);fmt=im.format
        try:im.verify()
        except (OSError,SyntaxError) as exc:raise NDError("IMAGE_INVALID","Imagen truncada/dañada") from exc
    with image_open(p,doc.limits) as im:
        try:im.load()
        except OSError as exc:raise NDError("IMAGE_INVALID","Imagen truncada") from exc
        down=options.get("downsample",1)
        check(type(down)==int and 1<=down<=64,"IMAGE_OPTION","Downsample debe ser entero 1–64")
        # Pillow may require full decode; budgets checked before loading. No silent resize.
        if down>1:
            from PIL import Image
            target=Path(sources.tmp.name)/"display.png";im.thumbnail((max(1,size[0]//down),max(1,size[1]//down)),Image.Resampling.LANCZOS);im.convert("RGBA").save(target)
            size_display=(im.width,im.height);doc.warn("DOWNSAMPLED","Vista reducida explícitamente, coordenadas conservan tamaño fuente",original=size,display=size_display)
        else:target=p;size_display=size
    la=doc.add_layer(p.name,"raster","raster/0",0,image="raster/image",source_size=list(size),display_size=list(size_display),format=fmt)
    doc.payloads["raster/image"]=target
    doc.data["bounds"]=bounds_transform([[0,0,0],[size[0],0,size[1]]],t)
    doc.data["capabilities"].update(image="REAL",layers="REAL",metadata="REAL")
    doc.warn("VISUAL_ONLY","Imagen no acredita escala, alturas, obstáculos ni transitabilidad")
    job.step("raster",1,1)

def heightmap(sources,doc,options,job):
    p=sources.get(sources.main);lim=doc.limits
    cell=options.get("cell_size");heights=options.get("height_range");samples=options.get("sample_range")
    check(type(cell) in (int,float) and math.isfinite(cell) and cell>0 and isinstance(heights,list) and len(heights)==2 and isinstance(samples,list) and len(samples)==2,"HEIGHT_CALIBRATION","Requiere cell_size, height_range y sample_range explícitos")
    lo,hi=map(float,heights);slo,shi=map(float,samples);check(all(map(math.isfinite,(lo,hi,slo,shi))) and lo<hi and slo<shi,"HEIGHT_CALIBRATION","Rangos inválidos")
    if p.suffix.lower()==".raw":
        w,h=options.get("width"),options.get("height");dtype=options.get("dtype");endian=options.get("endian")
        check(dtype in ("uint16","int16","float32") and endian in ("little","big"),"RAW_OPTIONS","RAW requiere dtype y endianness")
        lim.image(w,h,8)
        dt=np.dtype({"uint16":"u2","int16":"i2","float32":"f4"}[dtype]).newbyteorder("<" if endian=="little" else ">")
        check(p.stat().st_size==w*h*dt.itemsize,"RAW_SIZE","RAW tamaño no coincide")
        a=np.fromfile(p,dtype=dt).reshape(h,w).astype(np.float64)
    else:
        with open(p,"rb") as f:hdr=f.read(29)
        check(len(hdr)==29 and hdr[:8]==b"\x89PNG\r\n\x1a\n" and hdr[24:26]==b"\x10\x00","HEIGHT_FORMAT","Heightmap PNG exige gris 16-bit")
        with image_open(p,lim,allowed={"PNG"}) as im:
            w,h=im.size
            try:a=np.asarray(im,dtype=np.float64)
            except OSError as exc:raise NDError("IMAGE_INVALID","PNG de altura truncado") from exc
        check(a.shape==(h,w),"HEIGHT_FORMAT","PNG no es gris 16-bit")
    check(w>=2 and h>=2 and w*h<=lim.vertices and 2*(w-1)*(h-1)<=lim.triangles,"HEIGHT_LIMIT","Grid excede presupuesto; use LOD explícito")
    lim.mem(w*h*140+(w-1)*(h-1)*640,"altura triangulada")
    no=options.get("no_data");valid=np.isfinite(a)
    if no is not None:valid&=a!=float(no)
    check(valid.any() and np.all((a[valid]>=slo)&(a[valid]<=shi)),"HEIGHT_RANGE","Muestra fuera de rango declarado")
    y=np.zeros_like(a);y[valid]=lo+(a[valid]-slo)/(shi-slo)*(hi-lo)
    xx,zz=np.meshgrid(np.arange(w,dtype=np.float64)*cell,np.arange(h,dtype=np.float64)*cell)
    v=np.stack((xx.ravel(),y.ravel(),zz.ravel()),axis=1)
    idx=np.arange(h*w,dtype=np.int32).reshape(h,w);q=idx[:-1,:-1].ravel()
    good=(valid[:-1,:-1]&valid[1:,:-1]&valid[:-1,1:]&valid[1:,1:]).ravel();q=q[good]
    f=np.concatenate((np.stack((q,q+w,q+1),1),np.stack((q+1,q+w,q+w+1),1)))
    check(len(f)>0,"HEIGHT_EMPTY","Sin celdas completas válidas")
    t=MapTransform.planar(1.,options.get("rotation",0.),options.get("origin",[0,0,0]),options.get("flip_vertical",False),"meter")
    v=t.point(v)
    if t.handedness=="mirrored":f=f[:,[0,2,1]]
    used,inv=np.unique(f,return_inverse=True);v=v[used];f=inv.reshape(-1,3)
    doc.set_transform(t);add_mesh(doc,"Terreno 16-bit/RAW","heightmap/0",v,f,job)
    doc.data["heightmap"]={"width":w,"height":h,"cell_size_m":cell,"height_range":heights,"sample_range":samples,"no_data":no,"valid_cells":int(good.sum())}
    doc.data["capabilities"]["heights"]="REAL";doc.warn("HEIGHT_VISUAL","Alturas calibradas no equivalen a colisión o navegación")
