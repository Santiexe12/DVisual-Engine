# SPDX-License-Identifier: GPL-3.0-or-later
import os,sys,tempfile,subprocess,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from workspace.project_hub.workflow import template,intake,save,limits
from workspace.project_hub.publication import plan,publish,verify_package
from workspace.project_hub.handoffs import Handoffs,execute
from workspace.project_hub.registry import set_active_project
from workspace.project_hub.storage import HubError
with tempfile.TemporaryDirectory() as td:
    root=Path(td);os.environ['LOCALAPPDATA']=td
    reg=template(root,True)
    set_active_project(reg)
    save(eco=True);assert limits({})['OMP_NUM_THREADS']=='1'
    data=reg.open_project();rows=data['resources']
    assert len(rows)==5 and len(data['native_projects'])==4
    paths=[reg.root/'Motion/Pulso.npz',root/'missing.tscn']
    existing,issues=intake(reg,paths)
    assert existing==rows[:1] and len(issues)==1
    assert not intake(reg,paths,lambda:True)[0]
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'multicam_mocap_core/src'))
    dest=next(x['id'] for x in data['native_projects'] if x['studio_id']=='animation')
    job=Handoffs(reg).create(rows[0]['resource_id'],1,'animation',dest)
    receipt=execute(reg,job['request_id'],'animation')
    assert receipt['state']=='completed',receipt['error']
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'npc_drawer/src'))
    from npc_drawer.core.storage import Project
    from npc_drawer.exporters.neutral import export_neutral_map
    doc=Project(reg.root/'Pulso.dvworld').load()
    export_neutral_map(doc,reg.root/'NPC')
    extra,errors=intake(reg,[reg.root/'NPC/manifest.json'])
    assert not errors,errors
    rows+=extra
    project=root/'Godot';project.mkdir()
    out=root/'Export'
    p=plan(reg,[(x['resource_id'],x['revision']) for x in rows],'Godot',out,True)
    publish(reg,p['plan_id']);verify_package(out)
    assert (out/'DVisual.tscn').exists()
    if shutil.which('godot'):
        shutil.copytree(out,project/'Demo')
        (project/'project.godot').write_text('config_version=5\n[application]\nconfig/name="DV"\n')
        from workspace.project_hub.connect import install
        install(project)
        with (project/'project.godot').open('a') as cfg:cfg.write('\n[editor_plugins]\nenabled=PackedStringArray("res://addons/dvisual/plugin.cfg")\n')
        (project/'test.gd').write_text('extends SceneTree\nfunc _init(): call_deferred("exercise")\nfunc exercise():\n var scene = load("res://Demo/DVisual.tscn").instantiate()\n root.add_child(scene)\n var actor = scene.get_node("NPC_6_0")\n var before = actor.position\n actor._process(0.4)\n if actor.position == before: quit(2); return\n actor.seconds = 86399.1\n var checkpoint = actor.position\n actor._process(0.1)\n if actor.position != checkpoint: quit(4); return\n actor.spec.slots[0].start = 82800.0\n actor.spec.slots[0].end = 3600.0\n actor.spec.slots[0].days = [6.0]\n actor.seconds = 60.0\n actor.day = 0\n actor._process(0.2)\n if actor.position == checkpoint: quit(5); return\n actor.dialogue = "Hola"\n actor.interact()\n if actor.label.text != "Hola": quit(3); return\n var count = scene.get_child_count()\n if scene.get_node("Route_6_0").curve.point_count < 2: count = -1\n await create_timer(3.1).timeout\n scene.free()\n quit(0 if count==10 else 1)\n')
        for args in [['--import'],['--script','test.gd']]:
            result=subprocess.run(['godot','--headless',*args],cwd=project,timeout=45,capture_output=True,text=True)
            assert result.returncode==0 and 'ERROR:' not in result.stderr,(result.returncode,result.stdout[-1400:],result.stderr[:1200])
        print('Godot PASS')
    (out/'DVisual.tscn').write_text('changed')
    try:verify_package(out)
    except HubError:pass
    else:raise AssertionError('verification')
    print('Workflow PASS')
