"""Presets de O1; mantienen los IDs de destino de Character, sin alterar su contrato."""
from .errors import require
from .util import finite_number,digest
from .contracts import validate_schema
PROFILES={
 "mobile_light":dict(triangles=15000,max_texture=512,materials=5,max_influences=4,lods=[.5,.25,.125],label="Móvil ligero"),
 "mobile_balanced":dict(triangles=30000,max_texture=1024,materials=8,max_influences=4,lods=[.6,.3,.15],label="Móvil equilibrado"),
 "pc_balanced":dict(triangles=60000,max_texture=2048,materials=12,max_influences=4,lods=[.6,.3,.15],label="PC equilibrado"),
 "pc_high":dict(triangles=120000,max_texture=4096,materials=None,max_influences=4,lods=[.7,.4,.2],label="PC alta calidad"),
 "preserve":dict(triangles=None,max_texture=None,materials=None,max_influences=None,lods=[],label="Preservar original")}
DEFAULTS=dict(category="auto",ratio=None,protected=[],importance={},object_targets={},geometry=True,textures=True,
              protect_edges=True,protect_face_hands=True,clean_degenerate=False,drop_morphs_lod=[],dedupe=True,
              p95_relative=.006,p99_relative=.012,max_relative=.025,bounds_relative=.015,uv_tolerance=.04,
              normal_degrees=35.,weight_loss=.03,samples=1200,seed=17,formats=["glb"],
              allow_fbx_material_loss=False,pack_orm=True,atlas=False)
def resolve(profile,overrides=None):
    require(profile in PROFILES,"INVALID_PROFILE","Perfil desconocido",profile=profile)
    if overrides is None:overrides={}
    require(isinstance(overrides,dict),"INVALID_PLAN","Overrides debe ser objeto JSON")
    settings={**DEFAULTS,**{k:v for k,v in PROFILES[profile].items() if k!="label"}}
    require(set(overrides)<=set(settings),"INVALID_PLAN","Opciones desconocidas",unknown=sorted(set(overrides)-set(settings)))
    settings.update(overrides)
    for k,lo,hi in (("triangles",4,20_000_000),("max_texture",16,8192),("materials",1,10000),("max_influences",1,8)):
        v=settings[k];require(v is None or type(v)is int and lo<=v<=hi,"INVALID_PLAN","Valor fuera de rango",field=k)
    require(settings["ratio"] is None or finite_number(settings["ratio"],.001,1),"INVALID_PLAN","Ratio debe estar entre 0,001 y 1")
    require(settings["category"] in ("auto","character","prop","vehicle","building","vegetation","scene"),"INVALID_PLAN","Categoría desconocida")
    l=settings["lods"]
    require(isinstance(l,list) and len(l)<=3 and all(finite_number(x,.01,.99) for x in l) and l==sorted(set(l),reverse=True),"INVALID_PLAN","LOD debe ser 0–3 fracciones decrecientes")
    for k in ("geometry","textures","protect_edges","protect_face_hands","clean_degenerate","dedupe","allow_fbx_material_loss","pack_orm","atlas"):
        require(type(settings[k]) is bool,"INVALID_PLAN","Se necesita booleano",field=k)
    for k,lo,hi in (("p95_relative",.00001,.2),("p99_relative",.00001,.3),("max_relative",.00001,.5),("bounds_relative",.00001,.2),("uv_tolerance",.0001,.5),("normal_degrees",1,90),("weight_loss",0,.5)):
        require(finite_number(settings[k],lo,hi),"INVALID_PLAN","Tolerancia inválida",field=k)
    require(settings["p95_relative"]<=settings["p99_relative"]<=settings["max_relative"],"INVALID_PLAN","Tolerancias deben ser crecientes")
    for k,lo,hi in (("samples",100,5000),("seed",0,2**31-1)):
        require(type(settings[k])is int and lo<=settings[k]<=hi,"INVALID_PLAN","Valor inválido",field=k)
    require(isinstance(settings["formats"],list) and settings["formats"] and all(f in ("glb","fbx","obj","blend") for f in settings["formats"]) and len(set(settings["formats"]))==len(settings["formats"]),"INVALID_PLAN","Formatos inválidos")
    require(isinstance(settings["protected"],list) and all(isinstance(x,str) for x in settings["protected"]),"INVALID_PLAN","IDs protegidos inválidos")
    require(isinstance(settings["drop_morphs_lod"],list) and all(type(i)is int and 1<=i<=len(l) for i in settings["drop_morphs_lod"]),"INVALID_PLAN","Opt-in de morph solo permitido en LOD lejanos existentes")
    for k,lo,hi in (("importance",.1,10),("object_targets",4,20_000_000)):
        require(isinstance(settings[k],dict) and all(isinstance(key,str) and finite_number(v,lo,hi) and (k!="object_targets" or type(v)is int) for key,v in settings[k].items()),"INVALID_PLAN","Override por objeto inválido",field=k)
    if profile=="preserve":
        # Overrides are explicit; default preserve never dedupes or resamples.
        if "dedupe" not in overrides:settings["dedupe"]=False
        if "pack_orm" not in overrides:settings["pack_orm"]=False
    return settings

def build(report,profile,overrides=None):
    settings=resolve(profile,overrides); meshes=report["meshes"]
    ids={m["id"] for m in meshes}; selected=set(settings["protected"])|set(settings["importance"])|set(settings["object_targets"])
    require(selected<=ids,"INVALID_PLAN","ID de malla desconocido",ids=sorted(selected-ids))
    total=sum(m["triangles"] for m in meshes)
    # actual instances count as displayed geometry; plan also tracks unique data.
    target=min(total,settings["triangles"] or total)
    category=settings["category"] if settings["category"]!="auto" else report["classification"]["suggested"]
    if settings["triangles"]==PROFILES[profile]["triangles"] and (not overrides or "triangles" not in overrides):
        if category=="prop" and profile=="mobile_light":target=min(target,5000)
        elif category in ("scene","building","vehicle","vegetation"):target=total # never apply a humanoid budget to a scene
    if settings["ratio"] is not None:target=min(target,round(total*settings["ratio"]))
    rows=[]
    for m in meshes:
        reasons=[]
        if m["id"] in settings["protected"]:reasons.append("bloqueo explícito")
        if m["shared_mesh_users"]>1:reasons.append("datos de malla compartidos")
        if m["vertex_colors"]:reasons.append("atributos de color protegidos")
        if m["morphs"]:reasons.append("morphs protegidos; no reproyección insegura")
        if m["unsupported_modifiers"]:reasons.append("modificadores no compatibles con reducción protegida")
        if m["non_manifold_edges"] or m["degenerate_faces"] and not settings["clean_degenerate"]:reasons.append("topología irregular sin reparación automática")
        if m["components"]>1 and m["skin"]:reasons.append("skin con componentes desconectados: sin transferencia entre capas")
        if m["triangles"]<32:reasons.append("pieza pequeña")
        if not settings["geometry"]:reasons.append("geometría desactivada")
        weight=settings["importance"].get(m["id"],1.)*(max(m["area_world"],1e-9)**.5)*(max(m["triangles"],1)**.25)
        floor=m["triangles"] if reasons else min(m["triangles"],max(12,round(m["triangles"]*(.2 if category=="vegetation" else .12))))
        rows.append(dict(id=m["id"],name=m["name"],before=m["triangles"],minimum=floor,importance=weight,reasons=reasons))
    allocation={r["id"]:r["minimum"] for r in rows};remaining=max(0,target-sum(allocation.values()))
    for r in rows:
        key=r["id"]
        if key in settings["object_targets"] and not r["reasons"]:
            allocation[key]=min(r["before"],max(r["minimum"],settings["object_targets"][key]))
    remaining=max(0,target-sum(allocation.values()))
    # Distribute by area/density/importance, respecting caps and explicit targets.
    while remaining:
        eligible=[r for r in rows if allocation[r["id"]]<r["before"] and r["id"] not in settings["object_targets"]]
        if not eligible:break
        weight=sum(r["importance"] for r in eligible);spent=0
        for r in eligible:
            n=min(remaining-spent,r["before"]-allocation[r["id"]],max(1,round(remaining*r["importance"]/weight)))
            allocation[r["id"]]+=n;spent+=n
            if spent>=remaining:break
        if not spent:break
        remaining-=spent
    for r in rows:
        key=r["id"];r["targets"]=[allocation[key]]+[max(r["minimum"],round(allocation[key]*x)) for x in settings["lods"]]
        if settings["geometry"] and set(settings["drop_morphs_lod"]):
            r["drop_morphs_lod"]=settings["drop_morphs_lod"] if any("morphs protegidos" in x for x in r["reasons"]) else []
    warnings=[]
    if sum(allocation.values())>target:warnings.append("Presupuesto menor que piezas protegidas o mínimos.")
    if settings["atlas"]:warnings.append("Atlas no aplicado: no se garantiza compatibilidad de UV, tangentes y shaders genéricos; se conservan materiales.")
    if category not in ("character","prop") and settings["ratio"] is None and (not overrides or "triangles" not in overrides):warnings.append("Sin presupuesto global automático para esta categoría: define triángulos o porcentaje.")
    p=dict(schema_version="1.0",kind="Plan",source_hash=report["source"]["content_hash"],report_hash=report["report_hash"],profile=profile,
           category=category,settings=settings,overrides=dict(overrides or {}),requested_triangles=target,objects=rows,warnings=warnings,
           estimated_peak_bytes=report["memory"]["estimated_processing_bytes"],levels=len(settings["lods"])+1)
    p["plan_hash"]=digest(p);return validate_schema("plan",p)
