"""Restricted local SVG, concrete vector paths; no browser/external rendering."""
import re,math
import numpy as np
from ..core.errors import check,NDError
from ..core.coordinates import bounds_transform
from .raster import transform
NUM=r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
TOKEN=re.compile(r"[A-Za-z]|"+NUM)
def nums(s):
    v=[float(x) for x in re.findall(NUM,s or "")]
    check(np.isfinite(v).all(),"SVG_NUMBER","Número SVG inválido")
    return v
def number(s,default=0):
    if s is None:return float(default)
    check(re.fullmatch(NUM+r"(?:px)?",str(s).strip()) is not None,"SVG_UNIT","Solo longitudes SVG unitless/px")
    x=float(str(s).strip().removesuffix("px"));check(math.isfinite(x),"SVG_NUMBER","Número SVG no finito");return x
def matrix(s):
    m=np.eye(3);rest=s or ""
    for match in re.finditer(r"([a-zA-Z]+)\s*\(([^)]*)\)",rest):
        k=match.group(1);v=nums(match.group(2));a=np.eye(3)
        if k=="matrix" and len(v)==6:a=np.array([[v[0],v[2],v[4]],[v[1],v[3],v[5]],[0,0,1.]])
        elif k=="translate" and len(v) in (1,2):a[:2,2]=[v[0],v[1] if len(v)==2 else 0]
        elif k=="scale" and len(v) in (1,2):a[0,0]=v[0];a[1,1]=v[-1]
        elif k=="rotate" and len(v) in (1,3):
            q=math.radians(v[0]);a[:2,:2]=[[math.cos(q),-math.sin(q)],[math.sin(q),math.cos(q)]]
            if len(v)==3:a[:2,2]=np.array(v[1:])-a[:2,:2]@v[1:]
        elif k in ("skewX","skewY") and len(v)==1:a[0 if k=="skewX" else 1,1 if k=="skewX" else 0]=math.tan(math.radians(v[0]))
        else:raise NDError("SVG_TRANSFORM","Transformación no admitida",transform=k)
        m=m@a
    check(not re.sub(r"([a-zA-Z]+)\s*\(([^)]*)\)","",rest).strip(" ,\t\n") and np.isfinite(m).all(),"SVG_TRANSFORM","Transformación SVG inválida")
    return m

def path_data(s):
    tokens=TOKEN.findall(s);check(not TOKEN.sub("",s).strip(" ,\t\r\n"),"SVG_PATH","Path malformado")
    out=[];pts=[];cur=np.zeros(2);start=cur.copy();i=0;cmd=None;last_ctrl=None;prev=""
    lengths={"M":2,"L":2,"H":1,"V":1,"C":6,"S":4,"Q":4,"T":2,"Z":0}
    while i<len(tokens):
        if tokens[i].isalpha():cmd=tokens[i];i+=1
        check(cmd is not None and cmd.upper() in lengths,"SVG_PATH_UNSUPPORTED","Comando SVG no soportado (arcos A: convierta a curvas Bézier)")
        k=cmd.upper();rel=cmd.islower();n=lengths[k]
        if k=="Z":
            if pts:out.append({"points":pts,"closed":True});pts=[]
            cur=start.copy();cmd=None;last_ctrl=None;prev=k;continue
        check(i+n<=len(tokens) and all(not t.isalpha() for t in tokens[i:i+n]),"SVG_PATH","Argumentos incompletos")
        a=np.array([float(t) for t in tokens[i:i+n]]);i+=n;check(np.isfinite(a).all(),"SVG_NUMBER","Path no finito")
        def point(v):return v+cur if rel else v
        if k=="M":
            if pts:out.append({"points":pts,"closed":False})
            cur=point(a);start=cur.copy();pts=[cur.tolist()];cmd="l" if rel else "L"
        elif k in ("L","H","V"):
            check(pts,"SVG_PATH","Path debe iniciar M")
            if k=="L":cur=point(a)
            else:
                cur=cur.copy();axis=0 if k=="H" else 1;cur[axis]=cur[axis]+a[0] if rel else a[0]
            pts.append(cur.tolist())
        else:
            check(pts,"SVG_PATH","Path debe iniciar M")
            if k in ("C","S"):
                if k=="C":p1,p2,p3=[point(x) for x in a.reshape(3,2)]
                else:p1=2*cur-last_ctrl if prev in ("C","S") else cur.copy();p2,p3=[point(x) for x in a.reshape(2,2)]
                for t in np.linspace(0,1,25)[1:]:pts.append(((1-t)**3*cur+3*(1-t)**2*t*p1+3*(1-t)*t*t*p2+t**3*p3).tolist())
                cur=p3;last_ctrl=p2
            else:
                if k=="Q":p1,p2=[point(x) for x in a.reshape(2,2)]
                else:p1=2*cur-last_ctrl if prev in ("Q","T") else cur.copy();p2=point(a)
                for t in np.linspace(0,1,17)[1:]:pts.append(((1-t)**2*cur+2*(1-t)*t*p1+t*t*p2).tolist())
                cur=p2;last_ctrl=p1
        prev=k
        check(len(pts)<=200000,"SVG_LIMIT","Path demasiado complejo")
    if pts:out.append({"points":pts,"closed":False})
    return out

def svg(sources,doc,options,job):
    root=sources.xml(sources.main);tag=lambda e:e.tag.split("}")[-1]
    check(tag(root)=="svg","SVG_FORMAT","Raíz XML no es SVG")
    for e in root.iter():
        check(tag(e).lower() not in ("script","foreignobject","iframe","object","image","use","style","animate","set","filter","mask","pattern"),"SVG_UNSAFE","Elemento SVG activo/externo/no seguro",element=tag(e))
        for k,v in e.attrib.items():
            check(not k.split("}")[-1].lower().startswith("on") and k.split("}")[-1].lower()!="href" and not re.search(r"url\s*\(|https?:|file:|javascript:|@import",v,re.I),"SVG_UNSAFE","Referencia externa o evento SVG")
    vb=nums(root.get("viewBox",""))
    if vb:check(len(vb)==4 and min(vb[2:])>0,"SVG_VIEWBOX","viewBox inválido")
    else:vb=[0,0,number(root.get("width")),number(root.get("height"))]
    check(vb[2]>0 and vb[3]>0,"SVG_VIEWBOX","SVG sin extensión válida")
    doc.limits.mem(len(sources.bytes(sources.main))*15,"SVG a vectores")
    t=transform(options);doc.set_transform(t);doc.data["bounds"]=bounds_transform([[vb[0],0,vb[1]],[vb[0]+vb[2],0,vb[1]+vb[3]]],t)
    total=0;groups={}
    def walk(e,parent,style,group,key,hidden=False):
        nonlocal total
        kind=tag(e);a=parent@matrix(e.get("transform"));st=dict(style)
        for k in ("fill","stroke","stroke-width","opacity","fill-opacity","stroke-opacity","fill-rule","display","visibility"):
            if k in e.attrib:st[k]=e.attrib[k]
        for part in e.get("style","").split(";"):
            if ":" in part:k,v=part.split(":",1);st[k.strip()]=v.strip()
        hidden=hidden or st.get("display")=="none" or st.get("visibility")=="hidden"
        if kind in ("svg","g"):
            if kind=="g":group=key
            for i,c in enumerate(e):walk(c,a,st,group,f"{key}/{i}",hidden)
            return
        if kind in ("title","desc","metadata","defs"):return
        paths=[];get=lambda k,d=0:number(e.get(k),d)
        if kind=="path":
            try:paths=path_data(e.get("d",""))
            except NDError as ex:
                if ex.code=="SVG_PATH_UNSUPPORTED":doc.warn(ex.code,str(ex),element=key);return
                raise
        elif kind=="rect":
            x,y,w,h=get("x"),get("y"),get("width"),get("height");check(w>=0 and h>=0,"SVG_RECT","Rectángulo inválido")
            if e.get("rx") or e.get("ry"):doc.warn("SVG_ROUNDED_RECT","Esquinas redondeadas aproximadas por rectángulo",element=key)
            paths=[{"points":[[x,y],[x+w,y],[x+w,y+h],[x,y+h]],"closed":True}]
        elif kind in ("circle","ellipse"):
            x,y=get("cx"),get("cy");rx=get("r") if kind=="circle" else get("rx");ry=rx if kind=="circle" else get("ry")
            check(min(rx,ry)>=0,"SVG_CIRCLE","Radio negativo")
            paths=[{"points":[[x+rx*math.cos(q),y+ry*math.sin(q)] for q in np.linspace(0,2*math.pi,96,endpoint=False)],"closed":True}]
        elif kind in ("polygon","polyline"):
            v=nums(e.get("points",""));check(len(v)%2==0 and len(v)>=4,"SVG_POINTS","Puntos inválidos");paths=[{"points":np.array(v).reshape(-1,2).tolist(),"closed":kind=="polygon"}]
        elif kind=="line":paths=[{"points":[[get("x1"),get("y1")],[get("x2"),get("y2")]],"closed":False}]
        else:doc.warn("SVG_IGNORED","Elemento SVG omitido",element=kind);return
        for p in paths:
            q=np.asarray(p["points"],np.float64);p["points"]=(np.c_[q,np.ones(len(q))]@a.T)[:,:2].tolist();total+=len(q)
        check(total<=min(doc.limits.cells,500000),"SVG_LIMIT","Demasiados puntos SVG")
        groups.setdefault(group,[]).append({"source_key":key,"paths":paths,"style":st,"visible":not hidden,"label":e.get("id","")})
        job.check()
    walk(root,np.eye(3),{"fill":"black","stroke":"none","stroke-width":"1","opacity":"1"},"root","svg")
    check(groups,"SVG_EMPTY","SVG sin geometría admitida")
    for i,(k,features) in enumerate(groups.items()):doc.add_layer(f"SVG {i+1}","vector",k,i,features=features,view_box=vb)
    doc.data["capabilities"].update(image="REAL",layers="REAL",objects="REAL",metadata="REAL")
    doc.warn("SVG_APPROX_CURVES","Curvas/círculos discretizados para vista; sin semántica de colisión. Gradientes, texto y arcos no soportados.")
