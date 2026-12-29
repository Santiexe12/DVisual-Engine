# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded local recipes. A profile contains data only, never import paths or commands."""
from pathlib import Path
import sys, tempfile, ast
from .storage import local,read,atomic,home,relative
from .publication import TARGETS,plan,publish,_no_replace
from .connect import summary as describe
from .workflow import prefs,t

ROOT=Path(__file__).resolve().parents[2]
def profile(obj):
    if not isinstance(obj,dict) or set(obj)!={'name','target','formats','max_mib','report','export'}:
        raise ValueError('Invalid profile fields')
    if type(obj['name'])!=str or not 1<=len(obj['name'])<=50 or type(obj['target'])!=str or obj['target'] not in TARGETS:raise ValueError('Invalid name or target')
    fmt=obj['formats']
    if not isinstance(fmt,list) or len(fmt)>20 or any(type(x)!=str or x not in TARGETS[obj['target']] for x in fmt):raise ValueError('Invalid formats')
    if type(obj['max_mib'])!=int or not 1<=obj['max_mib']<=4096 or any(type(obj[k])!=bool for k in ('report','export')):raise ValueError('Invalid limits')
    return obj

def profiles():
    path=home()/'recipes.json'
    data=read(path) if path.exists() else []
    if not isinstance(data,list) or len(data)>32:raise ValueError('Invalid profile library')
    return [profile(x) for x in data]

def remember(obj):
    profile(obj)
    atomic(home()/'recipes.json',[obj]+[x for x in profiles() if x['name']!=obj['name']][:31])

def run(reg,rows,recipe,dest,cancel):
    from .publication import compatibility
    cfg=profile(recipe)
    if len(rows)>128:raise ValueError(t('Máximo 128 recursos por lote.','Up to 128 resources per batch.'))
    if not rows:raise ValueError(t('Selecciona recursos.','Select resources.'))
    results=[];selection=[];records=[];size=0
    for row in rows:
        if cancel():raise ValueError(t('Cancelado','Cancelled'))
        pair=(row['resource_id'],row['revision'])
        rec,_=reg.resolve_resource(*pair,cancel=cancel)
        ok,note=compatibility(rec,cfg['target'])
        if not ok or (cfg['formats'] and rec['media_format'] not in cfg['formats']) or rec['metadata'].get('restricted'):
            raise ValueError(rec['name']+' · '+t('Incompatible con el perfil','Incompatible with profile'))
        size+=sum(m['bytes'] for m in rec['file_set'])
        if size>cfg['max_mib']*1048576:raise ValueError(t('Lote demasiado grande','Batch too large'))
        records.append(rec);selection.append(pair);results.append(rec['name']+' · '+str(len(rec['file_set'])))
    if cfg['report'] or cfg['export']:
        dest=local(dest)
        from .publication import _dest
        _dest(reg,dest)
        if cfg['report']:
            report=dest.with_name(dest.name+'-QA.json') if cfg['export'] else dest
            _dest(reg,report)
            summary=describe(records,cfg['target'])
            if cancel():raise ValueError('Cancelled')
        if cfg['export']:
            p=plan(reg,selection,cfg['target'],dest,True,cancel)
            publish(reg,p['plan_id'],cancel)
        if cfg['report']:
            report=dest.with_name(dest.name+'-QA.json') if cfg['export'] else dest
            if report.exists():raise FileExistsError(report)
            with tempfile.TemporaryDirectory(dir=report.parent) as folder:
                path=Path(folder)/'qa.json'
                atomic(path,summary)
                _no_replace(path,report)
    return f'{len(rows)} · {size/1048576:.2f} MiB · '+', '.join(results[:4])

def recover(reg,row,dest,cancel):
    # Recover a verified revision to a new folder, including all dependencies.
    from .publication import _copy,_dest
    rec,paths=reg.resolve_resource(row['resource_id'],row['revision'],cancel=cancel)
    out=_dest(reg,local(dest),paths)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/'revision';stage.mkdir()
        for part,path in zip(rec['file_set'],paths):
            _copy(path,stage.joinpath(*relative(part['name']).parts),{k:part[k] for k in ('bytes','sha256')},cancel,lambda _:None)
        if cancel():raise ValueError('Cancelled')
        _no_replace(stage,out)
    return str(out)

def geometry(reg,row,cancel):
    import numpy as np
    folder=str(ROOT/'npc_drawer/src')
    if folder not in sys.path:sys.path.insert(0,folder)
    from npc_drawer.importers.registry import import_map
    from npc_drawer.core.errors import Limits
    rec,paths=reg.resolve_resource(row['resource_id'],row['revision'],cancel=cancel)
    if rec['media_format'] not in ('gltf','glb','obj'):raise ValueError('GLB · glTF · OBJ')
    cap=2500 if prefs().get('eco') else 7000
    doc=import_map(paths[0],cancel=cancel,limits=Limits(input_bytes=64<<20,expanded_bytes=100<<20,memory_bytes=128<<20,vertices=300000,triangles=300000))
    try:
        layers=[l for l in doc.data['layers'] if 'triangles' in l]
        count=sum(len(doc.array(l['triangles'])) for l in layers)
        if not count:raise ValueError('No triangles')
        step=(count+cap-1)//cap
        mesh=[]
        for l in layers:
            if cancel():raise ValueError('Cancelled')
            mesh.append(doc.array(l['vertices'])[doc.array(l['triangles'])[::step]].copy())
        return rec['name'],count,np.concatenate(mesh)[:cap],sum(m['bytes'] for m in rec['file_set'])
    finally:doc.close()

def audit():
    from edie.catalog import TOOLS
    from ..custom import STUDIOS
    from ..amateur import ACTIONS
    from .registry import STUDIOS as registered
    files=['character_core/dvisual_character.py','multicam_mocap_core/dvisual_motion.py','multicam_mocap_core/src/mocap_core/animation/editor/ui.py','multicam_mocap_core/src/mocap_core/facial/editor/ui.py','optimization_core/src/optimization_core/editor/app.py','asset_core/app.py','folder_optimizer/ui/app.py','npc_drawer/src/npc_drawer/ui/app.py','voice_core/ui.py']
    lines=[]
    for key,file in zip(STUDIOS,files):
        methods={x.name for x in ast.walk(ast.parse((ROOT/file).read_bytes())) if isinstance(x,ast.FunctionDef)}
        ok=key in registered and key in ACTIONS and all(cmd.startswith('@') or cmd in methods for _,_,cmd in ACTIONS[key])
        lines.append((key,ok))
    worker=(ROOT/'edie/worker.py').read_text('utf8')
    for key,(name,desc,icon) in TOOLS.items():
        ok=bool(name and desc and icon and (repr(key) in worker or (ROOT/'edie/tools'/(key+'.py')).is_file()))
        lines.append((name,ok))
    return lines
