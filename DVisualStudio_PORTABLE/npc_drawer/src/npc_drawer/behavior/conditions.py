"""Small typed, bounded, three-valued condition language. No evaluation of code."""
from __future__ import annotations
import math
from ..core.errors import check,NDError
UNKNOWN=None
DEFAULT_KEYS={"weather":{"type":"enum","values":["clear","rain","storm","snow"]},"alarm":{"type":"boolean"},
 "day_phase":{"type":"enum","values":["day","night","dawn","dusk"]},"occupancy":{"type":"number"},
 "quest_flag":{"type":"boolean"},"game_seconds":{"type":"number"}}
OPS=("eq","ne","lt","le","gt","ge")
def value_type(v,spec):
    t=spec.get("type")
    return (type(v) is bool if t=="boolean" else type(v) in (float,int) and math.isfinite(v) if t=="number" else type(v) is str and v in spec.get("values",[]) if t=="enum" else False)
def registry(custom=None):
    out=dict(DEFAULT_KEYS)
    for k,s in (custom or {}).items():
        check(isinstance(k,str) and 0<len(k)<=80 and isinstance(s,dict) and s.get("type") in ("number","boolean","enum"),"DSL_KEY","Clave/tipo inválido")
        if s["type"]=="enum":
            check(isinstance(s.get("values"),list) and 0<len(s["values"])<=128 and all(isinstance(v,str) for v in s["values"]),"DSL_KEY","Enum inválido")
        check(k not in DEFAULT_KEYS or s==DEFAULT_KEYS[k],"DSL_KEY","No redefinir clave incorporada")
        out[k]=s
    return out
def validate_condition(expr,keys=None,strict=True):
    keys=keys or DEFAULT_KEYS;count=0
    def walk(e,depth):
        nonlocal count
        count+=1;check(count<=256 and depth<=16,"DSL_LIMIT","Condición excede límite")
        if e is None or type(e) is bool:return
        check(isinstance(e,dict),"DSL","Condición debe ser objeto/bool/null")
        if set(e) in ({"all"},{"any"}):
            args=next(iter(e.values()));check(isinstance(args,list) and len(args)<=64,"DSL","Lista de condiciones inválida")
            for c in args:walk(c,depth+1)
        elif set(e)=={"not"}:walk(e["not"],depth+1)
        else:
            check(set(e)=={"key","op","value"} and type(e["key"]) is str and e["op"] in OPS,"DSL","Comparación inválida")
            spec=keys.get(e["key"])
            if spec is None:check(not strict,"DSL_KEY","Clave no registrada",key=e["key"]);return
            check(value_type(e["value"],spec) and (e["op"] in ("eq","ne") or spec["type"]=="number"),"DSL_TYPE","Comparación incompatible",key=e["key"])
    walk(expr,0)
def evaluate(expr,ctx,keys=None):
    keys=keys or DEFAULT_KEYS;validate_condition(expr,keys,False)
    def go(e):
        if e is None:return True
        if type(e) is bool:return e
        if "not" in e:
            v=go(e["not"]);return None if v is None else not v
        if "all" in e:
            v=[go(x) for x in e["all"]];return False if False in v else None if None in v else True
        if "any" in e:
            v=[go(x) for x in e["any"]];return True if True in v else None if None in v else False
        spec=keys.get(e["key"]);a=ctx.get(e["key"]);b=e["value"]
        if spec is None or not value_type(a,spec):return UNKNOWN
        op=e["op"]
        if op=="eq":return a==b
        if op=="ne":return a!=b
        if op=="lt":return a<b
        if op=="le":return a<=b
        if op=="gt":return a>b
        return a>=b
    return go(expr)
