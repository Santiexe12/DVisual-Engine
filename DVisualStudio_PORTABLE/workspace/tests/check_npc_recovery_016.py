import sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/"npc_drawer/src")]
from npc_drawer.core.storage import Project
from workspace.project_hub.recovery import npc_candidates,npc_restore
from workspace.project_hub.storage import fingerprint
with tempfile.TemporaryDirectory() as tmp:
    p=Project.unpack(ROOT/"npc_drawer/fixtures/nd2/warehouse.dvworld.zip",Path(tmp)/"map.dvworld")
    row={"studio":"npc","native":str(p.root)}
    before=p.load().data["revision"];token=p.token()
    candidates=npc_candidates(row)
    assert candidates["token"]==token and candidates["candidates"]
    # corrupt pointer in disposable fixture only, snapshots remain intact
    pointer=p.root/"manifest.json";pointer.write_bytes(b'{"bad":1}')
    badtoken=p.token();rows=npc_candidates(row)
    assert rows["candidates"] and rows["token"]==badtoken
    d=npc_restore(row,before,badtoken)
    assert p.load().data["revision"]==before and d["token"]==p.token()
    assert list(p.root.glob("manifest-recovery-*.json"))
    print("PASS native NPC recovery of disposable corrupt pointer, backup preserved")
