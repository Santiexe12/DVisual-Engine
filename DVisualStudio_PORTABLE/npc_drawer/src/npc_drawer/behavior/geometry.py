"""Finite XZ ring geometry, clearance and polygon/segment tests without GIS packages."""
from __future__ import annotations
import math
from ..core.errors import check
EPS=1e-9
def p2(v):
    check(isinstance(v,(tuple,list)) and len(v)==2 and all(type(q) in (float,int) and math.isfinite(q) for q in v),"GEOMETRY","Punto XZ inválido")
    return tuple(float(q) for q in v)
def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
def point_seg2(p,a,b):
    dx=b[0]-a[0];dz=b[1]-a[1];n=dx*dx+dz*dz
    t=max(0.,min(1.,((p[0]-a[0])*dx+(p[1]-a[1])*dz)/n)) if n else 0.
    return (p[0]-a[0]-t*dx)**2+(p[1]-a[1]-t*dz)**2
def touches(a,b,c,d):
    if max(a[0],b[0])+EPS<min(c[0],d[0]) or max(c[0],d[0])+EPS<min(a[0],b[0]) or max(a[1],b[1])+EPS<min(c[1],d[1]) or max(c[1],d[1])+EPS<min(a[1],b[1]):return False
    x,y=cross(a,b,c),cross(a,b,d);z,w=cross(c,d,a),cross(c,d,b)
    return ((x<=EPS and y>=-EPS) or (y<=EPS and x>=-EPS)) and ((z<=EPS and w>=-EPS) or (w<=EPS and z>=-EPS))
def segdist2(a,b,c,d):
    if touches(a,b,c,d):return 0.
    return min(point_seg2(a,c,d),point_seg2(b,c,d),point_seg2(c,a,b),point_seg2(d,a,b))
def edges(r):return zip(r,r[1:]+r[:1])
def area(r):return sum(a[0]*b[1]-b[0]*a[1] for a,b in edges(r))*.5
def within(p,r,boundary=True):
    x,z=p;inside=False
    for a,b in edges(r):
        if point_seg2(p,a,b)<=EPS**2:return boundary
        if (a[1]>z)!=(b[1]>z) and x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0]:inside=not inside
    return inside
def ring(data,positive=None):
    check(isinstance(data,list) and 3<=len(data)<=512,"ZONE_RING","Anillo de 3–512 puntos")
    r=[p2(v) for v in data];check(len(set(r))==len(r),"ZONE_RING","Vértices duplicados")
    a=area(r);check(abs(a)>1e-7,"ZONE_RING","Área degenerada")
    if positive is not None:check((a>0)==positive,"ZONE_WINDING","Contorno CCW; huecos CW (normalizar explícitamente)")
    es=list(edges(r))
    for i,(a,b) in enumerate(es):
        for j in range(i+2,len(es)):
            if i==0 and j==len(es)-1:continue
            check(not touches(a,b,*es[j]),"ZONE_SELF_INTERSECT","Anillo se cruza")
    return r
def polygon(data):
    outer=ring(data["outer"],True)
    hs=[ring(h,False) for h in data.get("holes",[])]
    check(len(hs)<=64,"ZONE_LIMIT","Demasiados huecos")
    for i,h in enumerate(hs):
        check(all(within(p,outer,False) for p in h) and not any(touches(a,b,c,d) for a,b in edges(outer) for c,d in edges(h)),"ZONE_HOLE","Hueco fuera o toca contorno")
        for q in hs[:i]:
            check(not within(h[0],q) and not within(q[0],h) and not any(touches(a,b,c,d) for a,b in edges(h) for c,d in edges(q)),"ZONE_HOLE","Huecos se solapan")
    return outer,hs
class Region:
    def __init__(self,g):
        self.kind=g["type"];self.polys=[];self.points=[];self.radius=0.;self.cells=set();self.cell=0.;self.origin=(0.,0.)
        if self.kind=="polygon":self.polys=[polygon(g)]
        elif self.kind=="multipolygon":
            check(1<=len(g["polygons"])<=64,"ZONE_LIMIT","Multipolígono inválido");self.polys=[polygon(p) for p in g["polygons"]]
            for i,(r,_) in enumerate(self.polys):
                for q,_ in self.polys[:i]:
                    check(not within(r[0],q) and not within(q[0],r) and not any(touches(a,b,c,d) for a,b in edges(r) for c,d in edges(q)),"ZONE_MULTIPOLYGON","Componentes solapados")
        elif self.kind in ("point","corridor"):
            self.points=[p2(g["point"])] if self.kind=="point" else [p2(p) for p in g["points"]]
            check(1<=len(self.points)<=2048 and (self.kind=="point" or len(self.points)>=2),"ZONE_GEOMETRY","Puntos inválidos")
            self.radius=float(g.get("radius",0) if self.kind=="point" else g["width"]/2)
            check(math.isfinite(self.radius) and self.radius>0,"ZONE_GEOMETRY","Radio/anchura positiva")
        elif self.kind=="mask":
            self.origin=p2(g["origin"]);self.cell=float(g["cell_size"])
            check(math.isfinite(self.cell) and .05<=self.cell<=1000,"ZONE_MASK","Resolución inválida")
            check(isinstance(g["tiles"],list) and 0<len(g["tiles"])<=4096,"ZONE_MASK","Tiles inválidos")
            seen=set()
            for tx,tz,runs in g["tiles"]:
                check(type(tx) is int and type(tz) is int and (tx,tz) not in seen and isinstance(runs,list) and len(runs)<=4096,"ZONE_MASK","Tile inválido")
                seen.add((tx,tz))
                for row,start,end in runs:
                    check(all(type(q) is int for q in (row,start,end)) and 0<=row<64 and 0<=start<end<=64,"ZONE_MASK","Run inválido")
                    for x in range(start,end):self.cells.add((tx*64+x,tz*64+row))
                    check(len(self.cells)<=1000000,"ZONE_MASK","Máscara excesiva")
            check(bool(self.cells),"ZONE_MASK","Máscara vacía")
            x0=min(x for x,z in self.cells);z0=min(z for x,z in self.cells);x1=max(x for x,z in self.cells)+1;z1=max(z for x,z in self.cells)+1
            ox,oz=self.origin;c=self.cell;self.bounds=(ox+x0*c,oz+z0*c,ox+x1*c,oz+z1*c);self.area=len(self.cells)*c*c;return
        else:check(False,"ZONE_GEOMETRY","Tipo no soportado")
        ps=[p for r,_ in self.polys for p in r] or self.points
        self.bounds=(min(p[0] for p in ps)-self.radius,min(p[1] for p in ps)-self.radius,max(p[0] for p in ps)+self.radius,max(p[1] for p in ps)+self.radius)
        self.area=sum(area(r)+sum(area(h) for h in hs) for r,hs in self.polys) if self.polys else math.pi*self.radius**2+sum(math.dist(a,b)*2*self.radius for a,b in zip(self.points,self.points[1:]))
    def contains(self,p):
        if self.kind=="mask":return (math.floor((p[0]-self.origin[0])/self.cell),math.floor((p[1]-self.origin[1])/self.cell)) in self.cells
        if self.polys:return any(within(p,r) and not any(within(p,h) for h in hs) for r,hs in self.polys)
        return any(point_seg2(p,a,b)<=self.radius**2 for a,b in zip(self.points,self.points[1:])) if len(self.points)>1 else math.dist(p,self.points[0])<=self.radius
    def conflicts(self,a,b,radius=0.):
        # Full line vs polygon/corridor, including holes and perimeter margin.
        rr=max(0.,radius);x0,z0,x1,z1=self.bounds
        if max(a[0],b[0])+rr<x0 or min(a[0],b[0])-rr>x1 or max(a[1],b[1])+rr<z0 or min(a[1],b[1])-rr>z1:return False
        if self.contains(a) or self.contains(b):return True
        if self.kind=="mask":
            c=self.cell;ox,oz=self.origin
            x0=math.floor((min(a[0],b[0])-rr-ox)/c);x1=math.floor((max(a[0],b[0])+rr-ox)/c)
            z0=math.floor((min(a[1],b[1])-rr-oz)/c);z1=math.floor((max(a[1],b[1])+rr-oz)/c)
            if (x1-x0+1)*(z1-z0+1)>100000:return True
            for z in range(z0,z1+1):
                for x in range(x0,x1+1):
                    if (x,z) not in self.cells:continue
                    xx=ox+x*c;zz=oz+z*c;r=[(xx,zz),(xx+c,zz),(xx+c,zz+c),(xx,zz+c)]
                    if any(segdist2(a,b,u,v)<=rr*rr+EPS**2 for u,v in edges(r)):return True
            return False
        if self.polys:
            return any(segdist2(a,b,c,d)<=rr*rr+EPS**2 for r,hs in self.polys for q in [r,*hs] for c,d in edges(q))
        if len(self.points)==1:return point_seg2(self.points[0],a,b)<=(self.radius+rr)**2
        return any(segdist2(a,b,c,d)<=(self.radius+rr)**2 for c,d in zip(self.points,self.points[1:]))
def resample(points,distance):
    check(distance>0 and math.isfinite(distance),"ROUTE_SAMPLE","Distancia positiva")
    if not points:return []
    result=[points[0]]
    for a,b in zip(points,points[1:]):
        dist=math.dist(a,b);n=max(1,math.ceil(dist/distance))
        check(len(result)+n<=100000,"ROUTE_LIMIT","Muestras excesivas")
        result.extend([[(1-i/n)*a[j]+(i/n)*b[j] for j in range(len(a))] for i in range(1,n+1)])
    return result

def paint_mask(stroke,cell_size=.5,radius=1.,origin=(0.,0.),erase=False,previous=None):
    """Sample brush swept discs into sparse 64x64 tiles with run-length rows."""
    check(.05<=cell_size<=1000 and 0<radius<=1000 and len(stroke)<=100000,"ZONE_BRUSH","Pincel inválido")
    ox,oz=p2(origin);cells=set()
    if previous:
        p=Region(previous);check(p.kind=="mask" and p.cell==cell_size and p.origin==(ox,oz),"ZONE_BRUSH","Resolución/origen distintos")
        cells=set(p.cells)
    points=[p2(p) for p in stroke];segments=list(zip(points,points[1:])) or [(points[0],points[0])] if points else []
    for a,b in segments:
        x0=math.floor((min(a[0],b[0])-radius-ox)/cell_size);x1=math.floor((max(a[0],b[0])+radius-ox)/cell_size)
        z0=math.floor((min(a[1],b[1])-radius-oz)/cell_size);z1=math.floor((max(a[1],b[1])+radius-oz)/cell_size)
        check((x1-x0+1)*(z1-z0+1)<=1000000,"ZONE_MASK","Trazo demasiado grande; reducir radio o aumentar resolución")
        for z in range(z0,z1+1):
            for x in range(x0,x1+1):
                p=(ox+(x+.5)*cell_size,oz+(z+.5)*cell_size)
                if point_seg2(p,a,b)<=radius*radius:
                    if erase:cells.discard((x,z))
                    else:cells.add((x,z))
        check(len(cells)<=1000000,"ZONE_MASK","Máscara excede presupuesto")
    from collections import defaultdict
    tiles=defaultdict(lambda:defaultdict(list))
    for x,z in cells:tiles[x//64,z//64][z%64].append(x%64)
    out=[]
    for (tx,tz),rows in sorted(tiles.items()):
        runs=[]
        for z,ls in sorted(rows.items()):
            ls.sort();a=b=ls[0]
            for x in ls[1:]:
                if x==b+1:b=x
                else:runs.append([z,a,b+1]);a=b=x
            runs.append([z,a,b+1])
        out.append([tx,tz,runs])
    return {"type":"mask","cell_size":cell_size,"origin":[ox,oz],"tiles":out}
