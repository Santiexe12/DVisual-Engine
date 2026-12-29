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
        (project/'test.gd').write_text('extends SceneTree\nfunc _init():\n var scene = load("res://Demo/DVisual.tscn").instantiate()\n var count = scene.get_child_count()\n if scene.get_node("Route_6_0").curve.point_count < 2: count = -1\n scene.free()\n quit(0 if count==10 else 1)\n')
        for args in [['--import'],['--script','test.gd']]:
            result=subprocess.run(['godot','--headless',*args],cwd=project,timeout=45,capture_output=True,text=True)
            assert result.returncode==0 and 'ERROR:' not in result.stderr,result.stderr[:900]
        print('Godot PASS')
    (out/'DVisual.tscn').write_text('changed')
    try:verify_package(out)
    except HubError:pass
    else:raise AssertionError('verification')
    print('Workflow PASS')
