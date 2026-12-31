"""FO2 acceptance, real temp-file operations; optional native Tk smoke on an available display."""
from __future__ import annotations
import copy, hashlib, json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch
from folder_optimizer import FolderOptimizer
from folder_optimizer.models import FOError
from folder_optimizer.project import ProjectService
from folder_optimizer.ui.workflow import Index, Selection, Worker, rule_document
from folder_optimizer.ui.app import App
from workspace.custom import defaults, STUDIOS
from workspace.model import Store
from workspace.studio import StudioLook
import launcher

class Crash(BaseException):pass
def put(r,n,b):
    p=r/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);return p
def files(root):return {p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob("*") if p.is_file()}
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="FO2 aceptación ñ ");self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name)
        self.root=self.base/"proyecto";self.root.mkdir();self.dest=self.base/"lib";self.dest.mkdir();self.state=self.base/"estado";self.s=FolderOptimizer(self.state)
    def fixture(self):
        (self.root/"nuevo").mkdir()
        put(self.root,"project.godot",b'[application]\nrun/main_scene="res://main.tscn"\n')
        put(self.root,"main.tscn",b'\xef\xbb\xbf[gd_scene load_steps=2]\r\n[ext_resource type="Texture2D" uid="uid://tex" path="res://assets/roca.png" id="1"]\r\n')
        put(self.root,"loader.gd",b'extends Node\nvar tex = preload("res://assets/roca.png")\nvar remote = "https://example.org/roca.png"\nvar local = "user://roca.png"')
        put(self.root,"assets/roca.png",b"opaque-image-fixture")
        put(self.root,"assets/roca.png.import",b'[remap]\r\nuid="uid://tex"\r\npath="res://.godot/imported/roca.ctex"\r\n[deps]\r\nsource_file="res://assets/roca.png"\r\n')
        put(self.root,"assets/roca.png.uid",b"uid://tex\n")
        return files(self.root)
    def build(self):
        return self.s.project.build(self.s.scan(self.root),{"assets/roca.png":"nuevo/roca.png"})
    def runp(self,p,**kw):return self.s.project.execute(p["id"],p["digest"],affirmative=True,project_closed=True,**kw)
    def test_P11_project_rewrite_and_conditional_rollback(self):
        orig=self.fixture();p=self.build();self.assertEqual(files(self.root),orig)
        self.assertEqual(len(p["items"]),5);self.assertTrue(any("res://nuevo/roca.png" in i["diff"] for i in p["items"]))
        with self.assertRaises(FOError):self.s.project.execute(p["id"],p["digest"],affirmative=True,project_closed=False)
        with self.assertRaises(FOError):self.s.project.execute(p["id"],"fake",affirmative=True,project_closed=True)
        r=self.runp(p);self.assertEqual(r["state"],"COMMITTED",r)
        after=files(self.root)
        for name,before in orig.items():
            new=name.replace("assets/roca.png","nuevo/roca.png")
            expected=before.replace(b"res://assets/roca.png",b"res://nuevo/roca.png")
            self.assertEqual(after[new],expected)
        self.assertEqual(len(after),len(orig))
        self.assertNotIn("assets/roca.png",after);self.assertTrue(after["main.tscn"].startswith(b"\xef\xbb\xbf"));self.assertIn(b"\r\n",after["main.tscn"])
        q=self.s.project.rollback_plan(p["id"]);r=self.runp(q);self.assertEqual(r["state"],"COMMITTED",r);self.assertEqual(files(self.root),orig)
        self.assertEqual(self.s.project.report(p["id"])["state"],"REVERTED")
        # A later edit blocks rollback completely. File identity and content checked.
        p=self.build();self.assertEqual(self.runp(p)["state"],"COMMITTED")
        put(self.root,"loader.gd",b'extends Node\nvar tex = preload("res://nuevo/roca.png")\n# edicion posterior\n')
        current=files(self.root)
        with self.assertRaises(FOError):self.s.project.rollback_plan(p["id"])
        self.assertEqual(files(self.root),current)
    def test_P11_fault_crash_and_uncertainty(self):
        orig=self.fixture();p=self.build()
        def fail(phase,run,n):
            if phase=="after_publish" and n==1:raise OSError("fallo simulado")
        self.s.project.hook=fail;r=self.runp(p);self.assertEqual(r["state"],"ROLLED_BACK",r);self.assertEqual(files(self.root),orig)
        self.s.project.hook=lambda *x:None;p=self.build()
        def crash(phase,run,n):
            if phase=="after_source_unlink" and n==3:raise Crash()
        self.s.project.hook=crash
        with self.assertRaises(Crash):self.runp(p)
        self.s=FolderOptimizer(self.state);
        with self.assertRaises(FOError):self.s.project.recover()
        self.s.project.recover(project_closed=True);self.assertEqual(files(self.root),orig);self.assertEqual(self.s.project.report(p["id"])["state"],"ROLLED_BACK")
        p=self.build()
        def crash_after(phase,run,n):
            if phase=="after_publish" and n==0:raise Crash()
        self.s.project.hook=crash_after
        with self.assertRaises(Crash):self.runp(p)
        dest=self.root/p["items"][0]["destination"];dest.write_bytes(b"modified after crash")
        self.s=FolderOptimizer(self.state);self.s.project.recover(project_closed=True);self.assertEqual(dest.read_bytes(),b"modified after crash");self.assertEqual(self.s.project.report(p["id"])["state"],"RECOVERY_REQUIRED")
        self.assertTrue(any(x.name.startswith(".fo-project-") for x in self.root.rglob("*")))
    def test_P11_dynamic_stale_and_collision(self):
        orig=self.fixture();p=self.build();put(self.root,"dynamic.gd",b'extends Node\nfunc f(n):\n return load("res://assets/"+n)\n')
        current=files(self.root)
        with self.assertRaises(FOError):self.runp(p)
        with self.assertRaises(FOError):self.build()
        self.assertEqual(files(self.root),current);(self.root/"dynamic.gd").unlink()
        put(self.root,"nuevo/ROCA.png",b"existente");current=files(self.root)
        with self.assertRaises(FOError):self.build()
        self.assertEqual(files(self.root),current);(self.root/"nuevo/ROCA.png").unlink()
        put(self.root,"unknown.scn",b"binary")
        with self.assertRaises(FOError):self.build()
    def test_P13_worker_filter_preview_cancel_quarantine_restore(self):
        # Test the actual UI worker/index/selection + shared service, with real fixture files.
        # No Tk widgets are mocked or claimed as graphical verification.
        tmp=put(self.root,"Á.TMP",b"temporary");put(self.root,"keep.png",b"asset");put(self.root,"b.bak",b"backup")
        for n in range(101):put(self.root,f"page/{n}.log",b"x")
        worker=Worker()
        def job(fn,cancel=False):
            received=[];worker.start(fn)
            if cancel:worker.stop()
            until=time.monotonic()+5
            while time.monotonic()<until:
                worker.drain(lambda k,v:received.append((k,v)))
                end=[x for x in received if x[0] in ("result","error")]
                if end:return end[-1]
                time.sleep(.002)
            self.fail("worker no respondió")
        k,s=job(lambda c,e:self.s.scan(self.root,{},c,e));self.assertEqual(k,"result")
        view=Index(s).filter({"extensions":"tmp,bak"});self.assertEqual({r.relative_path for r in view.records},{"Á.TMP","b.bak"});sel=Selection();sel.view(view.records);sel.all(view.records[:1]);self.assertEqual(len(sel.selected()),1)
        sel.view(Index(s).filter({"extensions":"log"}).records);self.assertEqual(len(sel.ids),0);sel.all(sel.rows[:100]);self.assertEqual(len(sel.ids),100);sel.all();self.assertEqual(len(sel.ids),101)
        sel.view(Index(s).filter({"extensions":"tmp"}).records);sel.all();ids=[r.record_id for r in sel.selected()]
        k,p=job(lambda c,e:self.s.build_plan(s,ids,"quarantine",{}));self.assertTrue(tmp.exists());self.assertEqual(k,"result")
        self.assertTrue(self.s.validate_plan(p).valid)
        with self.assertRaises(FOError):self.s.confirm(p.id,p.digest,affirmative=False)
        token=self.s.confirm(p.id,p.digest,affirmative=True)
        # Event raised from callback before execution to deterministically verify cancellation.
        def cancel_action(c,e):c.set();return self.s.execute(p.id,token,c,e)
        k,r=job(cancel_action);self.assertEqual(r.applied,0);self.assertTrue(tmp.exists())
        p=self.s.build_plan(s,ids,"quarantine",{});token=self.s.confirm(p.id,p.digest,affirmative=True)
        k,r=job(lambda c,e:self.s.execute(p.id,token,c,e));self.assertEqual(r.applied,1);self.assertFalse(tmp.exists())
        q=self.s.restore_plan(r.run_id,[p.items[0].id]);self.assertFalse(tmp.exists());t=self.s.confirm(q.id,q.digest,affirmative=True)
        k,r=job(lambda c,e:self.s.execute(q.id,t,c,e));self.assertEqual(r.applied,1);self.assertEqual(tmp.read_bytes(),b"temporary")
        doc=rule_document([{"id":"r","priority":2,"enabled":True,"predicates":{"extensions":["tmp"]},"destination":"Temp","exclusions":[]}]);self.assertEqual(doc["schema_version"],1)
    def test_P14_additive_launcher_preferences(self):
        old=("character","motion","animation","facial","optimization","asset");layout=defaults();layout["studio_order"]=["asset","facial","character","optimization","motion","animation"];del layout["tiles"]["folder_optimizer"];del layout["tiles"]["npc"];del layout["tiles"]["voice"];layout["font"]="Arial";layout["font_scale"]=115;layout["columns"]=3;layout["tiles"]["motion"]["visible"]=False;layout["tiles"]["asset"]["accent"]="#95aae0";layout["music"]["volume"]=17
        prefs=self.base/"home"/"workspace.json";prefs.parent.mkdir();raw={"schema":2,"theme":"nebula","layout":layout,"recent_launches":[{"studio":"asset","time":"2026-12-23"}],"projects":[{"path":str(self.root),"name":self.root.name}]};prefs.write_text(json.dumps(raw));before=prefs.read_bytes()
        s=Store(prefs);self.assertEqual(prefs.read_bytes(),before);self.assertEqual(s.state["layout"]["studio_order"],layout["studio_order"]+["folder_optimizer","npc","voice"])
        for k,v in layout.items():
            if k=="studio_order":continue
            if k=="tiles":self.assertEqual({x:s.state["layout"]["tiles"][x] for x in old},v)
            else:self.assertEqual(s.state["layout"][k],v)
        self.assertEqual(s.state["theme"],"nebula");self.assertEqual(s.state["projects"],raw["projects"])
        s.state["layout"]["tiles"]["folder_optimizer"]["visible"]=False;s.save();self.assertFalse(Store(prefs).state["layout"]["tiles"]["folder_optimizer"]["visible"]);self.assertEqual(StudioLook("folder_optimizer",prefs.parent).theme,"nebula")
        self.assertEqual(set(launcher.MODULES),set(old)|{"folder_optimizer","npc","voice"})
        for k in STUDIOS:
            for plat in ("posix","nt"):
                argv,cwd,env=launcher.launch_spec(k,plat);self.assertTrue(cwd.is_dir());self.assertTrue(all(Path(part).is_dir() for part in env["PYTHONPATH"].split(os.pathsep)))
                if plat=="nt":self.assertTrue((cwd/argv[-1]).is_file())
        # Real Desktop registration, mock subprocess only (no modules/third-party apps launched).
        import importlib
        with patch.dict(os.environ,{"LOCALAPPDATA":str(self.base/"desktop")}):
            dm=importlib.import_module("desktop_manager")
            self.assertEqual(set(dm.SPECS),set(STUDIOS));self.assertEqual(dm.SPECS["folder_optimizer"][3],"stdlib")
    @unittest.skipUnless(os.environ.get("FO2_NATIVE_TK")=="1","Display unavailable here; set FO2_NATIVE_TK=1 for one real Tk session")
    def test_P13_native_tk(self):
        import tkinter as tk
        root=tk.Tk();app=App(root,self.state,self.base/"appearance")
        def wait():
            until=time.monotonic()+10
            while time.monotonic()<until:
                root.update()
                if app.job is None and app.filter_job is None:return
                time.sleep(.01)
            self.fail("UI congelada")
        try:
            wait();root.geometry("1024x600");root.update()
            self.assertEqual(app.root_var.get(),"");self.assertIsNone(app.snapshot)
            f=put(self.root,"ui.tmp",b"ui");put(self.root,"keep.png",b"keep")
            app.root_var.set(str(self.root));app.scan();wait()
            app.ext_var.set("tmp");wait();self.assertEqual(len(app.selection.rows),1)
            app.choose_all(False);root.update();app.preview();wait();self.assertTrue(f.exists())
            p,v,gen,_,_=app.current_plan;dialog=app.plan_dialog
            self.assertTrue(dialog.win.winfo_exists());self.assertTrue("disabled" in dialog.apply.state())
            dialog.apply.invoke();root.update();self.assertTrue(f.exists())
            dialog.confirm.set(True);root.update();self.assertFalse("disabled" in dialog.apply.state());dialog.apply.invoke();wait();self.assertFalse(f.exists())
            rid=self.s.history()[0]["run_id"];app.refresh_history();wait();app.hist_tree.selection_set(rid);root.update();wait()
            rowid=app.op_tree.get_children()[0];app.op_tree.selection_set(rowid);root.update()
            app.history_plan(False);wait();dialog=app.plan_dialog;self.assertTrue("disabled" in dialog.apply.state());dialog.confirm.set(True);dialog.apply.invoke();wait();self.assertEqual(f.read_bytes(),b"ui")
            app.tabs.select(app.explorer);app.scan();self.assertNotIn("disabled",app.cancel_btn.state());app.cancel();wait()
        finally:root.destroy()
