"""Native OBJ and glTF 2.0/GLB restricted static geometry, no engine execution."""
from __future__ import annotations
import base64,struct,math
from collections import defaultdict
from pathlib import Path
import numpy as np
from ..core.errors import check,NDError
from ..core.coordinates import MapTransform,affine,finite_array
from ..core.safeio import load_json_bytes
from ..spatial.surfaces import triangulate,add_mesh

def root_transform(options,meters=False):
    if "transform" in options:return MapTransform.from_json(options["transform"])
    s=float(options.get("scale",1.));check(math.isfinite(s) and s>0,"UNITS","Escala 3D inválida")
    m=np.eye(4);m[:3,:3]*=s
    if options.get("source_up","Y")=="Z":m[:3,:3]=s*np.array([[1,0,0],[0,0,1],[0,-1,0]])
    else:check(options.get("source_up","Y")=="Y","COORDINATES","Solo eje Y/Z de origen admitido")
    if options.get("source_handedness","right")=="left":m[:3,:3]=np.diag([1,1,-1])@m[:3,:3]
    else:check(options.get("source_handedness","right")=="right","COORDINATES","Handedness inválido")
    m[:3,3]=finite_array(options.get("origin",[0,0,0]),(3,))
    return MapTransform(m,options.get("units","meter" if meters else "map_unit"),"XYZ declarado","mesh_basis")

def obj(sources,doc,options,job):
    t=root_transform(options);doc.set_transform(t);v=[];groups=defaultdict(list);name="default";material="";materials={};normals=uv=0;count=0;ignored=set()
    p=sources.get(sources.main);lim=doc.limits;lim.mem(p.stat().st_size*5,"OBJ textual")
    def index(s,n):
        k=int(s);idx=k-1 if k>0 else n+k;check(k!=0 and 0<=idx<n,"OBJ_INDEX","Índice OBJ fuera de rango");return idx
    def mtl(uri):
        path=sources.ref(sources.main,uri);name=None
        with open(path,encoding="utf-8-sig",errors="strict") as f:
            for line in f:
                token=line.split("#",1)[0].split()
                if not token:continue
                k,*a=token
                if k=="newmtl":name=" ".join(a);materials[name]={}
                elif k=="Kd" and name:
                    c=finite_array([float(x) for x in a],(3,));check(np.all((c>=0)&(c<=1)),"OBJ_MTL","Kd inválido");materials[name]["color"]=c.tolist()
                elif k.startswith("map_") or k in ("bump","disp","refl"):
                    # No texture decoding, but reject external/unsafe refs; options unsupported explicitly.
                    check(a and not a[0].startswith("-"),"OBJ_MTL","Opciones de textura MTL no admitidas; exporte GLB")
                    rel=sources.resolve(sources.resolve(sources.main,uri)," ".join(a));sources.get(rel)
    try:
        with open(p,encoding="utf-8-sig",errors="strict") as f:
            for line_no,line in enumerate(f):
                if line_no%4096==0:job.step("obj_parse",line_no,max(line_no+1,1))
                check(len(line)<=1024*1024,"OBJ_LIMIT","Línea OBJ excesiva")
                tok=line.split("#",1)[0].split()
                if not tok:continue
                cmd,*a=tok
                if cmd=="v":
                    check(len(a) in (3,4,6,7),"OBJ_VERTEX","Vértice OBJ inválido")
                    q=finite_array([float(x) for x in a])
                    if len(a)==4:check(abs(q[3])>1e-15,"OBJ_VERTEX","Homogéneo w=0");q=q[:3]/q[3]
                    v.append(q[:3].tolist());check(len(v)<=lim.vertices,"MESH_LIMIT","Demasiados vértices")
                elif cmd=="vt":uv+=1;finite_array([float(x) for x in a])
                elif cmd=="vn":normals+=1;finite_array([float(x) for x in a],(3,))
                elif cmd in ("o","g"):name=" ".join(a) or "default"
                elif cmd=="usemtl":material=" ".join(a)
                elif cmd=="mtllib":mtl(" ".join(a))
                elif cmd=="f":
                    check(len(a)>=3,"OBJ_FACE","Cara insuficiente");idx=[]
                    for ref in a:
                        r=ref.split("/");check(1<=len(r)<=3 and r[0],"OBJ_FACE","Token de cara inválido")
                        idx.append(index(r[0],len(v)))
                        if len(r)>=2 and r[1]:index(r[1],uv)
                        if len(r)==3 and r[2]:index(r[2],normals)
                    check(len(set(idx))==len(idx),"OBJ_FACE","Cara repite vértice")
                    faces=triangulate([v[i] for i in idx]);count+=len(faces);check(count<=lim.triangles,"MESH_LIMIT","Demasiados triángulos")
                    groups[(name,material)].extend([[idx[i] for i in f] for f in faces])
                else:ignored.add(cmd)
    except (ValueError,UnicodeError) as exc:
        if isinstance(exc,NDError):raise
        raise NDError("OBJ_INVALID","OBJ malformado",line=line_no+1) from exc
    check(v and groups,"OBJ_EMPTY","OBJ sin caras triangulables")
    allv=t.point(np.asarray(v,np.float64))
    for i,((name,mat),faces) in enumerate(groups.items()):
        f=np.asarray(faces,np.int32);used,inv=np.unique(f,return_inverse=True);f=inv.reshape(-1,3)
        if t.handedness=="mirrored":f=f[:,[0,2,1]]
        add_mesh(doc,name,f"obj/group/{i}",allv[used],f,job,material=materials.get(mat),tags=[mat] if mat else [])
    if materials:doc.data["capabilities"]["materials"]="REAL"
    if ignored:doc.warn("OBJ_IGNORED","Otros comandos OBJ no ejecutados/omitidos",commands=sorted(ignored)[:30])
    doc.warn("MESH_NAV_UNKNOWN","Malla visual no implica colisión/navegación")

COMP={5120:"i1",5121:"u1",5122:"<i2",5123:"<u2",5125:"<u4",5126:"<f4"}
NCOMP={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT2":4,"MAT3":9,"MAT4":16}
def intfield(v,name,lo=0,hi=2**31-1):
    check(type(v)==int and lo<=v<=hi,"GLTF_RANGE","Entero glTF inválido",field=name);return v
def elem(a,i,name):
    intfield(i,name,0,len(a)-1);return a[i]
def data_uri(uri,lim):
    check(uri.startswith("data:") and ";base64," in uri,"GLTF_URI","Solo data URI base64 acotada")
    header,b=uri.split(",",1);check(len(b)<=lim.expanded_bytes*4//3+4,"GLTF_LIMIT","Data URI grande")
    try:return base64.b64decode(b,validate=True)
    except ValueError as exc:raise NDError("GLTF_URI","Base64 inválido") from exc
def gltf(sources,doc,options,job):
    p=sources.get(sources.main);lim=doc.limits;raw=None;binpart=None
    if p.suffix.lower()==".glb":
        with open(p,"rb") as f:
            hdr=f.read(12);check(len(hdr)==12,"GLB_TRUNCATED","Cabecera GLB truncada")
            magic,ver,total=struct.unpack("<4sII",hdr);check(magic==b"glTF" and ver==2 and total==p.stat().st_size,"GLB_HEADER","GLB v2/longitud inválida")
            seen=set();i=0
            while f.tell()<total:
                h=f.read(8);check(len(h)==8,"GLB_TRUNCATED","Chunk truncado");n,kind=struct.unpack("<I4s",h)
                check(n%4==0 and n<=total-f.tell() and kind not in seen,"GLB_CHUNK","Chunk GLB inválido");seen.add(kind)
                check(i>0 or kind==b"JSON","GLB_CHUNK","JSON debe ser primer chunk");lim.mem(n*2,"GLB chunk")
                if kind==b"JSON":raw=f.read(n)
                elif kind==b"BIN\x00":binpart=f.read(n)
                else:f.seek(n,1);doc.warn("GLB_CHUNK_IGNORED","Chunk desconocido omitido")
                i+=1
        check(raw is not None,"GLB_HEADER","Falta JSON GLB")
        d=load_json_bytes(raw,lim)
    else:d=sources.json(sources.main)
    check(isinstance(d,dict) and str(d.get("asset",{}).get("version"))=="2.0","GLTF_VERSION","glTF 2.0 requerido")
    used=d.get("extensionsUsed",[]);required=d.get("extensionsRequired",[])
    check(not any(x in used or x in required for x in ("KHR_draco_mesh_compression","EXT_meshopt_compression","KHR_mesh_quantization","EXT_mesh_gpu_instancing")),"GLTF_EXTENSION","Extensión de geometría no implementada; exporte GLB sin compresión")
    check(not required,"GLTF_EXTENSION","Extensión requerida no implementada",extensions=required)
    if used:doc.warn("GLTF_OPTIONAL_EXTENSIONS","Extensiones opcionales de material/metadatos no evaluadas",extensions=used)
    buffers=[];bsum=0
    for i,b in enumerate(d.get("buffers",[])):
        n=intfield(b.get("byteLength"),"buffer.byteLength",1,lim.expanded_bytes)
        uri=b.get("uri")
        if uri is None:check(i==0 and binpart is not None,"GLTF_BUFFER","Buffer sin URI/BIN");a=binpart;check(n<=len(a)<=n+3,"GLTF_BUFFER","Longitud BIN inválida")
        elif isinstance(uri,str) and uri.startswith("data:"):a=data_uri(uri,lim);check(len(a)==n,"GLTF_BUFFER","Longitud data URI inválida")
        else:
            path=sources.ref(sources.main,uri);check(path.stat().st_size==n,"GLTF_BUFFER","Longitud buffer externo inválida");a=np.memmap(path,dtype="u1",mode="r")
        bsum+=n;lim.mem(bsum*2+1024**2,"buffers glTF");buffers.append(a)
    views=d.get("bufferViews",[]);access=d.get("accessors",[])
    check(len(views)<=lim.nodes and len(access)<=lim.nodes,"GLTF_LIMIT","Demasiados views/accessors")
    # Every referenced URI is checked, even when only material colors are consumed.
    for im in d.get("images",[]):
        if "uri" in im:
            u=im["uri"]
            if isinstance(u,str) and u.startswith("data:"):data_uri(u,lim)
            else:sources.ref(sources.main,u)
        elif "bufferView" in im:elem(views,im["bufferView"],"image.bufferView")
    def view(i):
        vv=elem(views,i,"bufferView");bb=elem(buffers,vv.get("buffer"),"bufferView.buffer")
        start=intfield(vv.get("byteOffset",0),"view.offset");n=intfield(vv.get("byteLength"),"view.length",1,lim.expanded_bytes)
        check(start+n<=len(bb) and not vv.get("extensions"),"GLTF_OFFSET","Vista fuera de buffer o extensión no soportada")
        stride=vv.get("byteStride")
        if stride is not None:intfield(stride,"stride",4,252);check(stride%4==0,"GLTF_STRIDE","Stride no múltiplo de 4")
        return bb,start,n,stride
    # Validate ALL declared view ranges, not just rendered ones.
    for i in range(len(views)):view(i)
    def read_view(i,offset,count,dt,k,allow_stride=True):
        bb,st,n,stride=view(i);off=intfield(offset,"accessor.offset");item=dt.itemsize*k
        stride=stride or item
        check((allow_stride or stride==item) and stride>=item and stride%dt.itemsize==0 and off%dt.itemsize==0 and (st+off)%dt.itemsize==0,
              "GLTF_STRIDE","Stride/alineación inválida")
        check(off+(count-1)*stride+item<=n,"GLTF_OFFSET","Accessor fuera de bufferView")
        return np.ndarray((count,k),dtype=dt,buffer=bb,offset=st+off,strides=(stride,dt.itemsize)).copy()
    def acc(i):
        a=elem(access,i,"accessor");cc=a.get("componentType");typ=a.get("type")
        check(cc in COMP and typ in NCOMP,"GLTF_ACCESSOR","Tipo de accessor desconocido")
        dt=np.dtype(COMP[cc]);k=NCOMP[typ];count=intfield(a.get("count"),"accessor.count",1,max(lim.vertices,lim.triangles*3))
        # Matrix accessors with packed small components require special padding; static mesh doesn't read them.
        check(not typ.startswith("MAT") or dt.itemsize>=4,"GLTF_ACCESSOR","Accessor matricial empaquetado no soportado")
        lim.mem(count*k*dt.itemsize*3,"accessor")
        if "bufferView" in a:result=read_view(a["bufferView"],a.get("byteOffset",0),count,dt,k)
        else:check("sparse" in a and not a.get("byteOffset"),"GLTF_ACCESSOR","Accessor sin bufferView/sparse");result=np.zeros((count,k),dt)
        if "sparse" in a:
            s=a["sparse"];n=intfield(s.get("count"),"sparse.count",1,count);it=s["indices"];ct=it.get("componentType");check(ct in (5121,5123,5125),"GLTF_SPARSE","Índices sparse inválidos")
            ix=read_view(it["bufferView"],it.get("byteOffset",0),n,np.dtype(COMP[ct]),1,False).ravel()
            check(ix[-1]<count and np.all(np.diff(ix.astype(np.int64))>0),"GLTF_SPARSE","Índices sparse no crecientes/fuera de rango")
            vv=s["values"];result[ix]=read_view(vv["bufferView"],vv.get("byteOffset",0),n,dt,k,False)
        check(np.isfinite(result).all(),"BAD_NUMBER","Accessor con valores no finitos")
        return result
    # Validate size/offset for unused accessors without retaining them; matrices with padding handled explicitly as unsupported.
    for i in range(len(access)):
        if i%64==0:job.check()
        acc(i)
    nodes=d.get("nodes",[]);meshes=d.get("meshes",[]);check(len(nodes)<=lim.nodes,"GLTF_LIMIT","Demasiados nodos")
    parents={};children=[]
    for i,n in enumerate(nodes):
        ch=n.get("children",[]);check(isinstance(ch,list) and len(set(ch))==len(ch),"GLTF_HIERARCHY","Hijos duplicados")
        for c in ch:
            intfield(c,"child",0,len(nodes)-1);check(c not in parents,"GLTF_HIERARCHY","Nodo con múltiples padres");parents[c]=i
        children.append(ch)
    marks={}
    def cycle(i,depth):
        check(depth<=lim.hierarchy and marks.get(i)!=1,"GLTF_HIERARCHY","Ciclo/profundidad excedida")
        if marks.get(i)==2:return
        marks[i]=1
        for c in children[i]:cycle(c,depth+1)
        marks[i]=2
    for i in range(len(nodes)):cycle(i,0)
    scenes=d.get("scenes",[])
    roots=elem(scenes,d.get("scene",0),"scene").get("nodes",[]) if scenes else [i for i in range(len(nodes)) if i not in parents]
    check(len(set(roots))==len(roots) and all(x not in parents for x in roots),"GLTF_HIERARCHY","Raíces inválidas")
    t=root_transform(options,True);doc.set_transform(t)
    def local(n):
        if "matrix" in n:
            check(not any(k in n for k in ("translation","rotation","scale")),"GLTF_MATRIX","Matrix y TRS simultáneos")
            return affine(finite_array(n["matrix"],(16,)).reshape(4,4).T)
        tr=finite_array(n.get("translation",[0,0,0]),(3,));sc=finite_array(n.get("scale",[1,1,1]),(3,))
        q=finite_array(n.get("rotation",[0,0,0,1]),(4,));l=np.linalg.norm(q);check(abs(l-1)<1e-4,"GLTF_QUAT","Cuaternión no unitario");x,y,z,w=q/l
        r=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
        a=np.eye(4);a[:3,:3]=r@np.diag(sc);a[:3,3]=tr;return affine(a)
    def visit(i,parent):
        n=elem(nodes,i,"node");job.check();world=parent@local(n)
        if "mesh" in n:
            check("skin" not in n,"GLTF_SKIN","Malla skinned no representa mapa estático; exporte geometría horneada")
            m=elem(meshes,n["mesh"],"node.mesh")
            for j,pr in enumerate(m.get("primitives",[])):
                check(not pr.get("extensions"),"GLTF_EXTENSION","Extensión en primitiva no soportada")
                if pr.get("mode",4)!=4:doc.warn("GLTF_PRIMITIVE","Primitiva no triangular ignorada",node=i,primitive=j);continue
                pos=pr.get("attributes",{}).get("POSITION");a=elem(access,pos,"POSITION")
                check(a.get("type")=="VEC3" and a.get("componentType")==5126,"GLTF_POSITION","POSITION float VEC3 requerido")
                v=acc(pos).astype(np.float64);weights=n.get("weights",m.get("weights",[0]*len(pr.get("targets",[]))))
                check(len(weights)==len(pr.get("targets",[])),"GLTF_MORPH","Pesos morph inconsistentes")
                for target,w in zip(pr.get("targets",[]),weights):
                    if w and "POSITION" in target:
                        delta=acc(target["POSITION"]);check(delta.shape==v.shape,"GLTF_MORPH","Deltas incompatibles");v+=float(w)*delta
                if "indices" in pr:
                    ia=elem(access,pr["indices"],"indices");check(ia.get("type")=="SCALAR" and ia.get("componentType") in (5121,5123,5125),"GLTF_INDEX","Índices no unsigned SCALAR")
                    f=acc(pr["indices"]).ravel()
                else:f=np.arange(len(v),dtype=np.uint32)
                check(len(f)%3==0 and len(f)>0,"GLTF_INDEX","Cantidad de índices no triangular")
                f=f.reshape(-1,3);mt=t.matrix@world;v=v@mt[:3,:3].T+mt[:3,3]
                if np.linalg.det(mt[:3,:3])<0:f=f[:,[0,2,1]]
                mat=None
                if "material" in pr:
                    mm=elem(d.get("materials",[]),pr["material"],"material");mat={"name":mm.get("name",""),"color":mm.get("pbrMetallicRoughness",{}).get("baseColorFactor",[.75,.75,.75,1])[:3]}
                    finite_array(mat["color"],(3,));doc.data["capabilities"]["materials"]="REAL"
                l=add_mesh(doc,n.get("name",m.get("name",f"Nodo {i}")),f"gltf/node/{i}/primitive/{j}",v,f,job,material=mat)
                l["node_matrix"]=world.tolist();l["mesh_index"]=n["mesh"];l["node_index"]=i
        for c in children[i]:visit(c,world)
    for i in roots:visit(i,np.eye(4))
    check(any(l["kind"]=="mesh" for l in doc.data["layers"]),"GLTF_EMPTY","Escena sin malla estática triangular")
    doc.data["gltf"]={"scene":d.get("scene",0),"nodes":len(nodes),"meshes":len(meshes)}
    doc.data["capabilities"]["units"]="REAL" if t.units=="meter" and "units" not in options and "scale" not in options else doc.data["capabilities"]["units"]
    if d.get("animations"):doc.warn("GLTF_STATIC","Animaciones no evaluadas; geometría estática de escena")
    doc.warn("MESH_NAV_UNKNOWN","Malla visual no implica colisión/navegación")
