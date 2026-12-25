"""Controlador puro: entradas simuladas; no acredita geometría MPFB."""
import pytest
from character_core.live.session import Draft
from character_core.generation.controls import defaults
from character_core.errors import CoreError

def test_100_events_coalescence_and_final_value():
    state=Draft(1,defaults(),None)
    assert state.take()[0]==0
    for i in range(100):
        state.edit({"muscle":i/100})
        assert state.take() is None
    assert state.pending and state.inflight==0
    assert not state.receive(0)
    seq,rev,(changes,kw)=state.take()
    assert changes=={"muscle":.99} and rev==1
    assert not state.receive(seq-1)
    assert state.receive(seq) and state.take() is None
    assert state.begin_save()[1][0]=={"muscle":.99}
    assert state.begin_save() is None

def test_changes_during_commit_and_height_resolution():
    s=Draft(2,defaults(),None)
    s.edit({"muscle":.9},height_changed=True,height=1.8)
    s.begin_save()
    s.edit({"nose_size":.4})
    committed={**defaults(),"muscle":.9,"height":.7}
    s.accept_save(3,committed,1.8)
    assert s.patch()[0]=={"nose_size":.4}
    assert s.values["height"]==.7 and s.target_height==1.8
    assert s.begin_save()[0]==3
    s.accept_save(4,{**committed,"nose_size":.4},1.8)
    assert not s.dirty
    s.edit({"height":.6})
    assert s.target_height is None

def test_conflicts_and_revert():
    s=Draft(1,defaults(),None)
    s.edit({"muscle":.8})
    changed={**defaults(),"build":.7}
    assert not s.rebase(2,changed,None)
    assert s.values["build"]==.7 and s.values["muscle"]==.8
    assert s.rebase(3,{**changed,"muscle":.2},None)==["muscle"]
    assert s.revision==2 and s.dirty
    s.rebase(3,{**changed,"muscle":.2},None,force=True)
    assert s.revision==3 and s.values["muscle"]==.8
    s.revert()
    assert not s.dirty and s.values["muscle"]==.2

def test_validation_is_atomic():
    s=Draft(1,defaults(),None)
    with pytest.raises(CoreError):s.edit({"muscle":2})
    with pytest.raises(CoreError):s.edit({"shape_african":0,"shape_asian":0,"shape_caucasian":0})
    with pytest.raises(ValueError):s.edit({},height_changed=True,height=3)
    assert not s.dirty and s.seq==0

def test_export_revision_guard(core,tmp_path):
    path=tmp_path/"p"
    core.create_project(path)
    with pytest.raises(CoreError,match="REVISION_CONFLICT"):
        core.export_character(path,expected_revision=1)
