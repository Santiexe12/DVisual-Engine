# SPDX-License-Identifier: GPL-3.0-or-later
"""Local batch intake. Each verified revision commits independently."""
import os, shutil, tempfile, re, math
from pathlib import Path
from .storage import local, read, resolve, atomic, home, fingerprint, relative
from .registry import Registry, KINDS, _native_read
from .handoffs import targets
from ..amateur import tr2 as t

def detect(p):
    ext=p.suffix.lower()[1:]
    if ext=='npz':return 'motion_take'
    if ext in ('glb','fbx') and (p.parent/'rig.json').is_file():return 'character_rig'
    if ext=='wav' and (p.parent/'manifest.json').is_file():
        if 'lines' in read(local(p.parent/'manifest.json')):return 'voice_audio'
    if ext in KINDS['asset'][1]:return 'asset'
    if p.name=="map.json" and read(local(p.parent/"manifest.json")).get("schema")=="dvnav-map-manifest":return "npc_bundle"
    if p.name=='manifest.json':
        kind={'dvworld-pointer':'npc_world','dvnav-map-manifest':'npc_bundle'}.get(read(p).get('schema'))
        if kind:return kind
    if ext=='tscn':raise ValueError(t('En Godot exporta la escena como GLB.','Export the scene as GLB in Godot.'))
    raise ValueError(t('Formato desconocido. Usa Registrar para elegir el tipo.','Unknown format. Use Register to choose a type.'))

def intake(reg,paths,cancel=lambda:False):
    if len(paths)>128:raise ValueError(t('Máximo 128 archivos por lote.','Up to 128 files per batch.'))
    doc=reg.open_project()
    index={resolve(reg.root,m['location']):r for r in doc['resources'] for m in r['file_set'] if m['role']=='primary'}
    added=[];issues=[];revision=doc['revision']
    for src in dict.fromkeys(paths):
        if cancel():break
        try:
            p=local(src)
            if p.is_relative_to(reg.root/'.dvisual'):raise ValueError('Reserved · .dvisual')
            if p in index:
                rec=index[p]
                reg.resolve_resource(rec['resource_id'],rec['revision'],cancel=cancel)
            else:
                rec=reg.register_resource(revision,detect(p),p,external=not p.is_relative_to(reg.root),cancel=cancel)
                revision+=1
                index[p]=rec
            added.append(rec)
        except Exception as exc:
            issues.append(f'{Path(src).name} · {exc}')
    return added,issues

def template(parent,demo,cancel=lambda:False):
    parent=local(parent)
    root=Path(tempfile.mkdtemp(prefix='Pulso-' if demo else 'DVisual-',dir=parent))
    try:
        reg=Registry.create_project(root,root.name)
        for name in ('Assets','Audio','Motion','Exports'):(root/name).mkdir()
        if demo:
            src=Path(__file__).parents[1]/'pulso'
            shutil.copytree(src/'Proyecto/assets',root/'Assets'/'Pulso')
            take=shutil.copyfile(src/'Ejemplos/Pulso.npz',root/'Motion/Pulso.npz')
            rows,errors=intake(reg,[take,*sorted((root/'Assets/Pulso').glob('*.gltf'))],cancel)
            if errors:raise ValueError(str(errors))
            for studio,name in [('animation','Animacion'),('npc','Pulso.dvworld'),('facial','Rostro'),('voice','Voces')]:
                if cancel():raise ValueError(t("Cancelado","Cancelled"))
                path=shutil.copytree(src/'Ejemplos'/name,root/name)
                reg.register_native_project(reg.open_project()['revision'],studio,path,managed=True)
        if cancel():raise ValueError(t('Cancelado','Cancelled'))
        return reg
    except Exception:
        shutil.rmtree(root)
        raise

def prefs():
    try:
        data=read(home()/'workflow.json')
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError,RuntimeError):return {}

def save(**changes):
    atomic(home()/'workflow.json',{**prefs(),**changes})

def limits(env):
    if prefs().get('eco'):
        for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','OPENCV_FOR_THREADS_NUM'):
            env[key]='1'
    return env

def godot_scene(stage,items,files):
    # Relative references keep the whole folder relocatable. No user scripts.
    refs=[];curves=[];total=0;nodes=['[node name="DVisual" type="Node3D"]']
    for i,item in enumerate(items,1):
        path=next(m['path'] for m in item['files'] if m['role']=='primary')
        fmt=item['format']
        if fmt in ('glb','gltf','wav','png','jpg','jpeg'):
            if not re.fullmatch(r'[\w ./()-]+',path):raise ValueError(t('Renombra el recurso para Godot.','Rename the asset for Godot.'))
            kind='PackedScene' if fmt in ('glb','gltf') else 'AudioStream' if fmt=='wav' else 'Texture2D'
            refs.append(f'[ext_resource type="{kind}" path="{path}" id="{i}"]')
            if kind=='PackedScene':nodes.append(f'[node name="Model_{i}" parent="." instance=ExtResource("{i}")]')
            else:
                cls,prop=('AudioStreamPlayer','stream') if fmt=='wav' else ('Sprite3D','texture')
                nodes.append(f'[node name="Asset_{i}" type="{cls}" parent="."]\n{prop} = ExtResource("{i}")')
        elif item['kind']=='npc_bundle':
            mf=(stage/path).with_name("manifest.json")
            if mf.relative_to(stage).as_posix() not in files:raise ValueError("Missing manifest")
            src=mf.parent.joinpath(*relative(read(mf)['map']).parts)
            if src.relative_to(stage).as_posix() not in files:raise ValueError('Missing map')
            world=_native_read(src)
            if world.get('routes') or world.get('agents'):
                axes=world.get('coordinate_system',{})
                if world.get('units')!='meter' or axes.get('up')!='Y' or axes.get('handedness')!='right':
                    raise ValueError(t('Se requiere Y vertical y metros.','Requires Y up and meters.'))
            def coord(pt):
                xyz=pt.get('position')
                if not isinstance(xyz,list) or len(xyz)!=3 or not all(type(v) in (int,float) and math.isfinite(v) and abs(v)<1e12 for v in xyz):raise ValueError('Invalid XYZ')
                return ', '.join(map(str,xyz))
            for j,row in enumerate(world.get('routes',[])):
                points=row['nodes']
                total+=len(points)+1
                if total>10000:raise ValueError('Godot · 10000')
                if not points:continue
                key=f"Curve_{i}_{j}"
                values=', '.join('0, 0, 0, 0, 0, 0, '+coord(pt) for pt in points)
                tilts=', '.join('0' for pt in points)
                curves.append(f'[sub_resource type="Curve3D" id="{key}"]\n_data = {{\n"points": PackedVector3Array({values}),\n"tilts": PackedFloat32Array({tilts})\n}}\npoint_count = {len(points)}')
                nodes.append(f'[node name="Route_{i}_{j}" type="Path3D" parent="."]\ncurve = SubResource("{key}")')
            from .connect import actor_data,add_runtime
            encode_actor=actor_data(world,i)
            for j,row in enumerate(world.get('agents',[])):
                add_runtime(stage,refs,files)
                payload=encode_actor(row)
                total+=len(payload)/2048
                total+=1
                if total>10000:raise ValueError('Godot · 10000')
                nodes.append(f'[node name="NPC_{i}_{j}" type="Marker3D" parent="."]\nposition = Vector3({coord(row)})\nscript = ExtResource("dv_actor")\nconfig = "{payload}"')
    scene=stage/'DVisual.tscn'
    scene.write_text('\n\n'.join(['[gd_scene format=3]',*refs,*curves,*nodes])+'\n',encoding='utf8')
    files[scene.name]=fingerprint(scene)
