# SPDX-License-Identifier: GPL-3.0-or-later
import json,base64,math,shutil,tempfile
from pathlib import Path
from .storage import local,fingerprint
from .publication import _no_replace
from ..amateur import tr2 as t

def install(project):
    root=local(project)
    if not local(root/'project.godot').is_file():raise ValueError(t('Selecciona la carpeta de Godot.','Select the Godot project folder.'))
    dest=local(root/'addons'/'dvisual')
    if dest.exists():raise ValueError(t('Ya existe addons/dvisual. Se conservó intacto.','Existing addons/dvisual kept intact.'))
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        folder=Path(td)/'dvisual';folder.mkdir()
        for name in ('plugin.cfg','plugin.gd'):
            shutil.copyfile(Path(__file__).parents[2]/'addons/dvisual'/name,folder/name)
        _no_replace(folder,dest)
    return dest

def actor_data(world,i):
    routes={};stops={}
    for j,r in enumerate(world.get('routes',[])):
        if not r['nodes'] or r.get('archived'):continue
        key=f'Route_{i}_{j}';routes[r['id']]=key
        distance=0;last=r['nodes'][0]['position'];points=[]
        for n in r['nodes']:
            distance+=math.dist(last,n['position']);last=n['position']
            points.append([distance,max(0,float(n.get('wait',0)))])
        stops[key]=points
    schedules={r['id']:r for r in world.get('schedules',[])}
    profiles={r['id']:r for r in world.get('profiles',[])}
    def encode(row):
        speed=float(profiles.get(row.get('profile_id'),{}).get('max_speed',1.5))
        schedule=schedules.get(row.get('schedule_id'))
        path='' if schedule else next((routes[x] for x in row.get('route_ids',[]) if x in routes),'')
        slots=[]
        if schedule:
            for e in sorted(schedule['entries'],key=lambda a:-a.get('priority',0)):
                if e.get('condition'):continue
                target=routes.get(e.get('target_id'),'') if e.get('action') not in ('idle','wait') else ''
                slots.append(dict(start=e['start'],end=e['end'],days=e['days'],path=target))
        used={path}|{s['path'] for s in slots}
        data=dict(path=path,enabled=bool(row.get('enabled',True)),speed=max(0,min(speed,100)),slots=slots,stops={k:v for k,v in stops.items() if k in used})
        raw=json.dumps(data,allow_nan=False,separators=(',',':')).encode()
        if len(raw)>524288:raise ValueError('NPC configuration exceeds 512 KiB')
        return base64.b64encode(raw).decode()
    return encode

def add_runtime(stage,refs,files):
    if 'dv_actor.gd' in files:return
    p=stage/'dv_actor.gd'
    shutil.copyfile(Path(__file__).with_name('actor.gd'),p)
    files[p.name]=fingerprint(p)
    refs.append('[ext_resource type="Script" path="dv_actor.gd" id="dv_actor"]')

# Adapters for other editors consume neutral metadata, never executable callbacks from a project.
def exchange(reg,selection,target):
    from .publication import TARGETS,compatibility
    if target not in TARGETS:raise ValueError(target)
    return summary([reg.resolve_resource(rid,rev)[0] for rid,rev in selection],target)

def summary(records,target):
    from .publication import compatibility
    rows=[]
    for rec in records:
        rid,rev=rec['resource_id'],rec['revision']
        ok,note=compatibility(rec,target)
        rows.append(dict(id=rid,revision=rev,kind=rec['kind'],name=rec['name'],supported=ok,note=note,
                         files=[{key:m[key] for key in ('name','role','bytes','sha256')} for m in rec['file_set']]))
    return dict(schema='dv.engine/v1',target=target,resources=rows)
