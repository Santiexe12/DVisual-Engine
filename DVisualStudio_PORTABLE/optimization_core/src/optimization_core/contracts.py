"""Validador limitado a las palabras clave presentes en los esquemas O1.
No requiere jsonschema fuera del entorno de Motion. Validación semántica adicional
en profiles.py, util.py y core.py (hashes, rutas y referencias).
"""
from pathlib import Path
import json,re,math
from .errors import OptimizationError
ROOT=Path(__file__).resolve().parents[2]/"schemas"
TYPES={"object":dict,"array":list,"string":str,"integer":int,"boolean":bool,"null":type(None)}
def check(schema,data,path="$"):
    def fail(reason):raise OptimizationError("INVALID_CONTRACT",reason,{"path":path})
    if "type" in schema:
        ts=schema["type"] if isinstance(schema["type"],list) else [schema["type"]]
        ok=any((type(data) in (int,float) and math.isfinite(data)) if t=="number" else type(data)is TYPES[t] for t in ts)
        if not ok:fail("Tipo JSON incorrecto")
    if "const" in schema and data!=schema["const"]:fail("Constante incorrecta")
    if "enum" in schema and data not in schema["enum"]:fail("Valor no permitido")
    if isinstance(data,str):
        if "pattern" in schema and not re.search(schema["pattern"],data):fail("Formato de identificador incorrecto")
        if len(data)<schema.get("minLength",0):fail("Cadena vacía")
    if type(data) in (int,float):
        if not math.isfinite(data) or data<schema.get("minimum",-math.inf) or data>schema.get("maximum",math.inf):fail("Número fuera de rango")
    if isinstance(data,dict):
        if any(k not in data for k in schema.get("required",[])):fail("Campo requerido ausente")
        props=schema.get("properties",{})
        for k,v in data.items():
            if k in props:check(props[k],v,path+"."+k)
            elif schema.get("additionalProperties",True) is False:fail("Campo no permitido: "+k)
            elif isinstance(schema.get("additionalProperties"),dict):check(schema["additionalProperties"],v,path+"."+k)
    if isinstance(data,list):
        if len(data)<schema.get("minItems",0) or len(data)>schema.get("maxItems",math.inf):fail("Cantidad inválida")
        for i,x in enumerate(data):check(schema.get("items",{}),x,f"{path}[{i}]")
def validate_schema(name,data):
    with open(ROOT/(name+".schema.json"),encoding="utf-8") as f:check(json.load(f),data)
    return data
