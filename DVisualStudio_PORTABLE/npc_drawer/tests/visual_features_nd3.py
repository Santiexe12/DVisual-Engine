"""Targeted followup of the final ND3 map overview, library and import controls."""
import tempfile,time,json,sys
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
from npc_drawer.ui.app import Editor
from npc_drawer.ui.session import Session
from npc_drawer.core.storage import Project
ROOT=Path(__file__).resolve().parents[1]
def run():
 with tempfile.TemporaryDirectory() as t:
    p=Path(t);r=tk.Tk();app=Editor(r,p/"home");r.geometry("1366x768");r.update()
    err=[];r.report_callback_exception=lambda *x:err.append(x)
    s=Session(Project.unpack(ROOT/"fixtures/nd2/warehouse.dvworld.zip",p/"map.dvworld"));ids=json.loads((ROOT/"fixtures/nd2/ids.json").read_text())
    app.set_session(s);app.sid=ids["lower"];app.refresh();app.schedule_render()
    end=time.monotonic()+15
    while time.monotonic()<end:
        r.update();time.sleep(.01)
        if not app.preview_worker.busy and app.render_job is None and app.mini_photo is not None:break
    assert app.mini_photo is not None and app.photo is not None and not err
    app.snap_mode.set("Grid");assert app.snapped_xz(1.11,2.14)==(1.,2.25)
    app.tab.set("NPC");f=p/"npc.csv";f.write_text("name,x,y,z\nCSV Agent,2.5,0,5.5\n")
    before=len(s.doc.data["agents"])
    with patch("tkinter.simpledialog.askstring",return_value="name,x,y,z"),patch.object(app,"choose",return_value=ids["small"]),patch("tkinter.messagebox.askyesno",return_value=True):
        app.import_agents_csv(f)
    assert len(s.doc.data["agents"])==before+1
    app.tab.set("Rutas");app.filters={"min_length":"1000"};app.fill_library();assert len(app.library.get_children())==0;app.filters={}
    lid=s.doc.data["surfaces"][0]["layer_id"];n=len(s.doc.data["layers"]);app.update_layer(lid,"clone");assert len(s.doc.data["layers"])==n+1;s.doc.validate();app.undo();assert len(s.doc.data["layers"])==n
    print("Actual Tk mini-map, grid snap, NPC CSV mapping, combined filter, clone/undo: OK")
    app.s.dirty=False;app.close()
    assert not err,err
if __name__=="__main__":run()
