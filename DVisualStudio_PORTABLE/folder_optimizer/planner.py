"""Deterministic dry-run plans. Never creates destination directories."""
from __future__ import annotations
from pathlib import Path,PurePosixPath
import os
from .models import *
from .safety import *
from .classifier import parse_rules,rule_for,pbr_groups
from .references import ancestor_projects
MUTATING={"move","organize_extension","organize_category","quarantine","delete","restore","purge"}
SUPPORTED={"analyze","copy","move","organize_extension","organize_category","quarantine","delete","trash"}
def collision(root,rel,used):
    parts=safe_rel(rel);cur=Path(root)
    for i,part in enumerate(parts):
        try:names=os.listdir(cur)
        except FileNotFoundError:return rel.casefold() in used
        except NotADirectoryError:return True
        equal=[n for n in names if n.casefold()==part.casefold()]
        if i==len(parts)-1:return bool(equal) or rel.casefold() in used
        if equal and (part not in equal or len(equal)>1):raise FOError("COLLISION","Colisión de mayúsculas en ancestro de destino")
        cur=cur/part
        if equal:
            require(kind(cur.lstat())=="directory","PATH","Ancestro destino no es directorio real")
    return rel.casefold() in used
def remember_path(rel,spellings,used):
    parts=safe_rel(rel)
    for i in range(1,len(parts)):
        p="/".join(parts[:i]);key=p.casefold()
        require(key not in used and (key not in spellings or spellings[key]==p),"COLLISION","Ancestro planificado colisiona con archivo o casefold")
    require(rel.casefold() not in spellings,"COLLISION","Destino es ancestro de otro archivo planificado")
    for i in range(1,len(parts)):
        p="/".join(parts[:i]);spellings[p.casefold()]=p

def choose_destination(root,rel,policy,used):
    inspect_chain(root,rel)
    if not collision(root,rel,used):return rel
    if policy=="skip":raise FOError("COLLISION","Destino ocupado; política omitir")
    p=PurePosixPath(rel);stem=p.stem;suffix=p.suffix
    for i in range(1,10000):
        v=(p.parent/f"{stem} ({i}){suffix}").as_posix()
        if not collision(root,v,used):return v
    raise FOError("COLLISION","Sin nombre alternativo")
def project_at(snapshot,r,ref):
    for p in ref.get("projects",[]):
        if p.startswith("ancestor:") or p=="." or r.relative_path.startswith(p+"/"):return True
    return bool(ancestor_projects(snapshot.root))
def build(snapshot,selection,action,policy,journal,analysis=None):
    action=Action(action).value;require(action in SUPPORTED,"ACTION","Acción no soportada")
    opts=dict(policy or {});require(set(opts)<={"destination","collision","keep_structure","rules","duplicate_only","analysis_id","project_closed","clean_empty","purge_confirm"},"OPTIONS","Política desconocida")
    col=opts.get("collision","skip");require(col in ("skip","rename","keep_both"),"OPTIONS","Política de colisión desconocida")
    keep=opts.get("keep_structure",True);require(type(keep)is bool and type(opts.get("duplicate_only",False))is bool and type(opts.get("clean_empty",False))is bool and type(opts.get("project_closed",False))is bool,"OPTIONS","Booleano inválido")
    require(isinstance(selection,(list,tuple,set)) and selection,"SELECTION","Selecciona explícitamente archivos")
    records={r.record_id:r for r in snapshot.records};ids=set(selection)
    require(ids<=records.keys(),"SELECTION","ID de archivo no pertenece a snapshot")
    require(snapshot.schema_version==SCHEMA and dir_identity(checked_dir(snapshot.root).lstat())==snapshot.root_identity,"ROOT_CHANGED","Raíz de snapshot cambió")
    if action!="analyze":writable_root(snapshot.root,journal.root)
    if action=="trash":raise FOError("UNSUPPORTED","Papelera no habilitada: usa cuarentena reversible")
    planid=uid();dest=None;dest_id=None
    if action=="quarantine":dest=journal.quarantine
    elif action in ("copy","move","organize_extension","organize_category"):
        raw=opts.get("destination")
        if action in ("organize_extension","organize_category") and not raw:raw=snapshot.root
        require(raw,"DESTINATION","Selecciona raíz de destino existente")
        dest=writable_root(raw,journal.root)
        require(not ancestor_projects(dest),"GODOT","FO1 no escribe dentro de proyectos Godot")
    if dest:dest_id=stat_root(dest)
    rules=parse_rules(opts["rules"]) if "rules" in opts else []
    ref=analysis.godot if analysis else {};pbr=analysis.pbr_candidates if analysis else pbr_groups(snapshot.records)
    dup={}
    if opts.get("duplicate_only"):
        require(analysis is not None and analysis.complete,"DUPLICATE","Requiere análisis de duplicados completo")
        for group in analysis.duplicates:
            for id in group["members"][1:]:dup[id]=group
    selected=sorted((records[id] for id in ids),key=lambda r:(r.relative_path.casefold(),r.relative_path))
    warnings=list(snapshot.warnings);blocks=[];rows=[];used=set();spellings={}
    if not snapshot.complete:warnings.append("Snapshot incompleto: no se permite borrado irreversible.")
    if opts.get("clean_empty"):require(action in ("move","organize_extension","organize_category","quarantine"),"OPTIONS","Limpiar vacías solo tras movimiento")
    if dest and dest_id["device"]==snapshot.volume and action in MUTATING:warnings.append("Mismo volumen: mover/cuarentena no libera espacio físico.")
    if dest and dest_id["device"]!=snapshot.volume:warnings.append("Volúmenes distintos: consumo de destino; liberación física desconocida.")
    for r in selected:
        itemid=uid();block=None;target=None;pre={};reason="Selección explícita";refs=[]
        if action!="analyze":
            try:
                safe_rel(r.relative_path)
                require(r.kind=="file" and not set(r.flags)&{"nonregular","mount","identity_unavailable","hardlink"},"PROTECTED","Tipo, punto de montaje, identidad o hardlink no mutables")
                require(not protected(r.relative_path),"PROTECTED","Archivo protegido por nombre o patrón")
                with Parent(snapshot.root,r.relative_path,snapshot.root_identity) as parent:
                    check_identity(parent.lstat(),r.identity);require(not is_mount(parent.full()),"PATH","Archivo montado")
                if action in MUTATING:
                    require(not project_at(snapshot,r,ref),"GODOT","Recurso de proyecto Godot: FO1 bloquea movimientos/borrados; copia fuera")
                    for g in pbr:
                        members={x["record_id"] for x in g["members"]}
                        if r.record_id in members:require(members<=ids,"PBR","Conjunto PBR candidato incompleto; selecciona todos o copia")
                if action=="delete":require(snapshot.complete and (analysis is None or analysis.complete),"INCOMPLETE","Borrado bloqueado por análisis incompleto")
                if opts.get("duplicate_only"):
                    group=dup.get(r.record_id);require(group and group["keeper"] not in ids,"DUPLICATE","No borrar ejemplar conservado ni grupo sin identidad verificada")
                    k=records[group["keeper"]];pre.update(keeper=dict(path=k.relative_path,identity=k.identity),expected_sha=group["sha256"])
                    reason="Duplicado exacto de "+k.relative_path
                refs=[x["source"] for x in ref.get("edges",[]) if x.get("target")==r.relative_path]
                if dest:
                    name=PurePosixPath(r.relative_path).name
                    if action=="quarantine":target=f"{planid}/{itemid}/{name}"
                    else:
                        tail=r.relative_path if keep else name
                        rr=rule_for(r,rules)
                        if rr:target=rr.destination+"/"+tail;reason+=" · regla "+rr.id
                        elif action=="organize_extension":target=(r.extension[1:] or "sin_extension")+"/"+tail
                        elif action=="organize_category":target=r.category.replace("/","_")+"/"+tail
                        else:target=tail
                    safe_rel(target)
                    require(not protected(target) or action=="quarantine","PROTECTED","Destino protegido")
                    require(Path(dest).joinpath(*safe_rel(target))!=Path(snapshot.root).joinpath(*safe_rel(r.relative_path)),"CYCLE","Origen y destino idénticos")
                    original=target;target=choose_destination(dest,target,col,used)
                    if target!=original:reason+=" · nombre alternativo"
                    remember_path(target,spellings,used);used.add(target.casefold())
            except (FOError,OSError,ValueError) as e:block=str(e)
        risk="blocked" if block else "irreversible" if action=="delete" else "review" if refs or action in MUTATING else "low"
        if block:blocks.append(f"{r.relative_path}: {block}")
        rows.append(PlanItem(itemid,r.record_id,r.relative_path,target,action,reason,r.identity,r.size_bytes,refs,risk,pre,col,block))
    p=Plan(SCHEMA,planid,snapshot.id,snapshot.root,snapshot.root_identity,str(dest) if dest else None,dest_id,rows,opts,
      dict(requested=len(rows),eligible=sum(not i.blocked for i in rows),logical_bytes=sum(i.bytes for i in rows if not i.blocked),physical_bytes_freed=None,simultaneous=False),warnings,blocks).seal()
    journal.save_plan(p);return p

def validate(p,journal):
    p.check();blocked=[];warnings=list(p.warnings)
    if all(i.action=="analyze" for i in p.items):return ValidationReport(SCHEMA,p.id,p.digest,True,len(p.items),[],warnings)
    root=Path(p.root);dest=Path(p.destination) if p.destination else None
    if any(i.action in ("restore","purge") for i in p.items):writable_root(root,journal.root,allow_state=root==journal.quarantine)
    else:writable_root(root,journal.root)
    require(stat_root(root)==p.root_identity,"ROOT_CHANGED","Raíz cambió")
    if dest:
        writable_root(dest,journal.root,allow_state=dest==journal.quarantine)
        require(stat_root(dest)==p.destination_identity,"ROOT_CHANGED","Raíz destino cambió")
    used=set();spellings={}
    for i in p.items:
        err=i.blocked
        if not err:
            try:
                safe_rel(i.source)
                require(not protected(i.source) or (i.action in ("restore","purge") and root==journal.quarantine),"PROTECTED","Origen protegido")
                require(i.action in SUPPORTED|{"restore","purge"} and i.action!="trash","ACTION","Acción no válida")
                if i.action=="quarantine":require(dest==journal.quarantine and i.destination==f"{p.id}/{i.id}/{PurePosixPath(i.source).name}","QUARANTINE","Ruta gestionada inválida")
                elif dest==journal.quarantine:raise FOError("QUARANTINE","Destino gestionado reservado")
                if i.action in ("restore","purge"):
                    state,old=journal.operation(i.preconditions["parent_run"],i.preconditions["parent_item"])
                    require(state=="COMMITTED" and old["dest_root"]==p.root and old["item"]["destination"]==i.source and old["dest_identity"]==i.identity and old["sha256"]==i.preconditions["expected_sha"],"RESTORE","Historial no corresponde")
                    if i.action=="purge":require(root==journal.quarantine,"PURGE","Solo cuarentena propia")
                elif i.action!="analyze":require(i.identity["kind"]=="file" and i.identity["nlink"]==1,"PROTECTED","Archivo no regular/múltiples enlaces")
                with Parent(root,i.source,p.root_identity) as par:
                    check_identity(par.lstat(),i.identity);require(not is_mount(par.full()),"PATH","Archivo montado")
                if i.action in MUTATING and i.action not in ("restore","purge"):require(not ancestor_projects(par.path),"GODOT","Proyecto Godot detectado tras plan")
                if dest:
                    require(i.destination and (not protected(i.destination) or dest==journal.quarantine),"PATH","Destino inválido/protegido")
                    inspect_chain(dest,i.destination,root_id=p.destination_identity)
                    require(not collision(dest,i.destination,used),"COLLISION","Destino ocupado desde el plan")
                    if dest!=journal.quarantine:require(not ancestor_projects(dest.joinpath(*safe_rel(i.destination)).parent),"GODOT","Destino en proyecto")
                    remember_path(i.destination,spellings,used);used.add(i.destination.casefold())
            except (FOError,OSError,ValueError) as e:err=str(e)
        if err:blocked.append(dict(item_id=i.id,path=i.source,error=err))
    return ValidationReport(SCHEMA,p.id,p.digest,len(blocked)<len(p.items),len(p.items)-len(blocked),blocked,warnings)

def restoration(journal,run_id,item_ids,conflict_policy="skip",purge=False):
    require(conflict_policy in ("skip","rename","keep_both"),"OPTIONS","Conflicto inválido")
    original_plan_id,_,_=journal.run_info(run_id);original=journal.plan(original_plan_id)
    require(item_ids and isinstance(item_ids,(list,tuple,set)),"SELECTION","Selecciona items de historial explícitamente")
    history={i:(state,d) for _,i,state,d in journal.operations(run_id)}
    require(set(item_ids)<=history.keys(),"SELECTION","Item no pertenece al run")
    root=Path(original.destination or "");require(original.destination,"RESTORE","No hay destino restaurable")
    if purge:require(root==journal.quarantine,"PURGE","Solo purga cuarentena gestionada")
    writable_root(root,journal.root,allow_state=root==journal.quarantine)
    require(stat_root(root)==original.destination_identity,"ROOT_CHANGED","Raíz destino histórica cambió")
    target_root=None if purge else writable_root(original.root,journal.root)
    if target_root:require(stat_root(target_root)==original.root_identity,"ROOT_CHANGED","Raíz original cambió")
    items=[];blocks=[];used=set();spellings={}
    for item_id in sorted(set(item_ids)):
        state,d=history[item_id];i=d["item"];block=None;dest=None
        try:
            require(state=="COMMITTED" and i["action"] in ("move","quarantine","organize_category","organize_extension") and d["sha256"] and d["dest_identity"],"RESTORE","No es movimiento confirmado/restaurable")
            require(not purge or i["action"]=="quarantine","PURGE","Solo cuarentena")
            with Parent(root,i["destination"],original.destination_identity) as p:check_identity(p.lstat(),d["dest_identity"])
            if not purge:
                require(not ancestor_projects(target_root.joinpath(*safe_rel(i["source"])).parent),"GODOT","Restauración hacia proyecto protegido")
                dest=choose_destination(target_root,i["source"],conflict_policy,used);remember_path(dest,spellings,used);used.add(dest.casefold())
        except (FOError,OSError) as e:block=str(e)
        if block:blocks.append(block)
        items.append(PlanItem(uid(),i["record_id"],i["destination"] or i["source"],dest,"purge" if purge else "restore","Purgar cuarentena" if purge else "Restaurar movimiento",d.get("dest_identity") or i["identity"],i["bytes"],[],"irreversible" if purge else "review",dict(expected_sha=d.get("sha256"),parent_run=run_id,parent_item=item_id),conflict_policy,block))
    p=Plan(SCHEMA,uid(),original.snapshot_id,str(root),original.destination_identity,str(target_root) if target_root else None,original.root_identity if target_root else None,items,dict(restore_of=run_id),dict(requested=len(items),eligible=sum(not i.blocked for i in items),logical_bytes=sum(i.bytes for i in items if not i.blocked),physical_bytes_freed=None),[],blocks).seal();journal.save_plan(p);return p
