"""Common importer contract and cancellable local source ingest."""
from dataclasses import dataclass,asdict
from pathlib import Path
import hashlib
from ..core.models import MapDocument,capa
from ..core.safeio import Sources,canonical
from ..core.errors import check,NDError,Limits,Job
from . import raster,vector,tile,mesh,neutral,convert

VERSION="nd1-import-1"
@dataclass(frozen=True)
class ImportCapabilities:
    importer:str
    status:str
    capabilities:dict
    limitations:list
    def to_json(self):return asdict(self)

class Importer:
    def __init__(self,name,fn,capabilities,status="native",limitations=()):
        self.name=name;self.fn=fn;self.capabilities=capabilities;self.status=status;self.limitations=list(limitations)
    def probe(self,source):return ImportCapabilities(self.name,self.status,self.capabilities,self.limitations)
    def import_map(self,source,options=None,progress=None,cancel=None,limits=None,job=None,member=None):
        return import_map(source,options,progress,cancel,limits,job,member,self)

RASTER=Importer("raster",raster.raster,capa(image="REAL",layers="REAL"),limitations=["sin navegación/altura"])
SVG=Importer("svg",vector.svg,capa(image="REAL",layers="REAL",objects="REAL"),limitations=["subconjunto seguro, arcos/texto/gradientes limitados"])
TILED=Importer("tiled",tile.tiled,capa(image="REAL",layers="REAL",objects="REAL",collision="REAL"),limitations=["ortogonal; colisión si aportada"])
OBJ=Importer("obj",mesh.obj,capa(geometry="REAL",heights="REAL",layers="REAL"),limitations=["unidad declarada; no colisión implícita"])
GLTF=Importer("gltf2",mesh.gltf,capa(geometry="REAL",heights="REAL",layers="REAL",units="REAL"),limitations=["triángulos estáticos; sin Draco/meshopt"])
HEIGHT=Importer("heightmap",raster.heightmap,capa(geometry="REAL",heights="REAL",units="MANUAL"),limitations=["calibración explícita"])
NEUTRAL=Importer("dvmap",neutral.neutral,capa(geometry="REAL",heights="REAL",collision="REAL",navigation="REAL"),limitations=["roles explícitos solamente"])
CONVERT=Importer("blender-convert",convert.convert,capa(geometry="REAL"),"optional_conversion",["Blender local, consentimiento, no sandbox OS"])
MAP={**{x:RASTER for x in (".png",".jpg",".jpeg",".bmp",".webp",".tif",".tiff")}, ".svg":SVG,".tmj":TILED,".tmx":TILED,
     ".obj":OBJ,".gltf":GLTF,".glb":GLTF,".raw":HEIGHT,".dvmap":NEUTRAL,**{x:CONVERT for x in (".fbx",".dae",".blend",".stl",".ply")}}
def choose(source,options):
    ext=Path(source).suffix.lower();fmt=options.get("format")
    if fmt=="heightmap":return HEIGHT
    if fmt=="dvmap":return NEUTRAL
    if fmt=="tiled":return TILED
    if ext==".json":raise NDError("FORMAT_AMBIGUOUS","JSON: declare format tiled o dvmap; no se presume esquema")
    if ext==".3ds":raise NDError("FORMAT_UNSUPPORTED","3DS: convierta localmente a GLB/OBJ con herramienta de confianza")
    if ext not in MAP:raise NDError("FORMAT_UNSUPPORTED","Formato no nativo. Exporte GLB/OBJ o dvmap; mapa 2D como PNG/JPEG calibrado",extension=ext)
    return MAP[ext]
def probe(source,options=None,member=None):
    options=options or {};p=member if Path(source).suffix.lower()==".zip" and member else source
    if Path(source).suffix.lower()==".zip" and not member:raise NDError("ARCHIVE_MEMBER","Indique miembro principal")
    return choose(p,options).probe(p)
def import_map(source,options=None,progress=None,cancel=None,limits=None,job=None,member=None,implementation=None):
    options=dict(options or {});limits=limits or Limits();job=job or Job(progress,cancel)
    sources=Sources(source,limits,job,member);doc=MapDocument(limits=limits,sources=sources)
    try:
        if implementation is None and sources.main.lower().endswith(".json") and not options.get("format"):
            data=sources.json(sources.main)
            if data.get("schema")=="dvmap":options["format"]="dvmap"
            elif "orientation" in data and "layers" in data:options["format"]="tiled"
        impl=implementation or choose(sources.main,options);doc.data["importer"]=impl.name;doc.data["importer_version"]=VERSION;doc.data["import_options"]=options
        job.step("import",0,1);impl.fn(sources,doc,options,job)
        for i,(name,r) in enumerate(sorted(sources.records.items())):
            key=f"source/{i}";doc.payloads[key]=sources.stage/name
            doc.data["source_files"].append({**r,"payload":key})
        doc.data["source_fingerprint"]=sources.fingerprint(options,VERSION);doc.data["diagnostics"].extend(sources.warnings)
        doc.validate();job.step("import",1,1);return doc
    except NDError:doc.close();raise
    except (KeyError,TypeError,ValueError,IndexError,OverflowError,OSError,AttributeError,RecursionError) as ex:
        doc.close();raise NDError("IMPORT_INVALID","Entrada malformada o no legible",error=str(ex)[:500]) from ex
    except BaseException:doc.close();raise
