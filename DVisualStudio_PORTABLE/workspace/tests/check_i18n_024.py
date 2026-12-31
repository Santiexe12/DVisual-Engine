# SPDX-License-Identifier: GPL-3.0-or-later
"""Alpha 0.25 focused checks. Run once with --qt on a host with packaged Qt."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
REPO=ROOT.parent
sys.path.insert(0,str(ROOT))
import dvisual_i18n as loc
QT="--qt" in sys.argv
if QT:sys.argv.remove("--qt")

@unittest.skipIf(QT,"Run core checks separately without --qt")
class Internationalization(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"LOCALAPPDATA":self.temp.name},clear=False)
        self.env.start()
        os.environ.pop("DV_LANGUAGE",None)
        loc._language=None
    def tearDown(self):
        loc._language=None
        self.env.stop()
        self.temp.cleanup()
    def test_preference_and_inheritance(self):
        self.assertEqual(loc.language(),"es")
        loc.set_language("en")
        self.assertEqual(loc.preference_path().read_text().strip(),"en")
        env=dict(os.environ,PYTHONPATH=str(ROOT),PYTHONDONTWRITEBYTECODE="1")
        env.pop("DV_LANGUAGE")
        out=subprocess.check_output([sys.executable,"-c","import dvisual_i18n as m;print(m.language(),m.tr('Ajustes'))"],cwd=ROOT,env=env,text=True)
        self.assertEqual(out.strip(),"en Settings")
        with self.assertRaises(ValueError):loc.set_language("xx")
        with patch("dvisual_i18n.os.replace",side_effect=PermissionError("test")):
            with self.assertRaises(PermissionError):loc.set_language("es")
        self.assertEqual(loc.language(),"en")
        self.assertEqual(loc.preference_path().read_text().strip(),"en")
        self.assertEqual(list(loc.preference_path().parent.iterdir()),[loc.preference_path()])
        loc.preference_path().write_text("corrupt")
        os.environ.pop("DV_LANGUAGE")
        loc._language=None
        self.assertEqual(loc.language(),"es")
    def test_all_catalogued_studios_and_guides(self):
        from workspace.guide import GUIDES
        from workspace.ui import INFO
        from edie.catalog import GROUPS,TOOLS
        self.assertEqual((len(INFO),len(GUIDES),len(TOOLS)),(9,10,20))
        for _,sub,desc,_ in INFO.values():
            for text in (sub,desc):self.assertNotEqual(loc.tr(text,"en"),text,text)
        for title,cards in GUIDES.values():
            for text in (title,*[t for card in cards for t in card]):
                self.assertNotEqual(loc.tr(text,"en"),text,text)
        for group in GROUPS:self.assertNotEqual(loc.tr(group,"en"),group)
        for name,desc,_ in TOOLS.values():
            self.assertNotEqual(loc.tr(desc,"en"),desc,name)
        self.assertEqual(loc.tr("Settings","es"),"Ajustes")
    def test_technical_identifiers_and_search(self):
        from workspace.board import matching_keys
        from workspace.model import Store
        from workspace.ui import INFO
        path=r"C:\Users\José\Proyecto español\test.glb"
        h=hashlib.sha256(b"content").hexdigest()
        for x in (path,h,"character","ENV_MISSING_OR_INCOMPATIBLE","project.godot","res://audio/sfx/"):
            # identifiers may have equivalent display labels, but raw payload stays unchanged
            if x!="character":self.assertEqual(loc.message(x,"en"),x)
        self.assertEqual(loc.message("Registro: "+path,"en"),"Log: "+path)
        self.assertEqual(loc.message("Comprobados 3 de 9","en"),"Checked 3 of 9")
        self.assertEqual(loc.message("Checked 3 of 9","es"),"Comprobados 3 de 9")
        self.assertEqual(loc.message("Diagnóstico finalizado · 2 correctas · 1 errores","en"),"Diagnostics complete · 2 passed · 1 errors")
        s=Store(Path(self.temp.name)/"workspace.json")
        before=json.dumps(s.state,sort_keys=True)
        self.assertIn("motion",matching_keys(s.state["layout"],INFO,"all","motion capture"))
        self.assertIn("motion",matching_keys(s.state["layout"],INFO,"all","captura movimiento"))
        loc.set_language("en")
        self.assertEqual(json.dumps(s.state,sort_keys=True),before)
    def test_catalogue_resource_budget_and_integrity(self):
        # No model/Qt initialization in this check; measure Python objects only.
        loc._catalogs=loc._patterns=None
        loc._translate.cache_clear()
        tracemalloc.start()
        try:
            self.assertEqual(loc.tr("Ajustes","en"),"Settings")
            for n in range(1800):loc.message("Registro: /tmp/"+str(n),"en")
            _,peak=tracemalloc.get_traced_memory()
        finally:tracemalloc.stop()
        self.assertLess(peak,8*1024*1024)
        self.assertLessEqual(loc._translate.cache_info().currsize,1024)
        self.assertLess(loc.CATALOG.stat().st_size,768*1024)
        data=json.loads(loc.CATALOG.read_text())
        self.assertGreaterEqual(len(data["en"]),1500)
        self.assertGreaterEqual(len(data["es"]),1500)
        print("locale peak (tracemalloc):",peak,"bytes; catalogue:",loc.CATALOG.stat().st_size,"bytes")
    def test_setup_hash_and_locks(self):
        import re
        if not (REPO/"desktop_sources").is_dir():self.skipTest("installed application, not source checkout")
        source=REPO/"desktop_sources"
        setup=(source/"setup.ps1").read_bytes()
        launch=(source/"launch_setup.ps1").read_text()
        self.assertIn(hashlib.sha256(setup).hexdigest(),launch)
        for filename in ("setup.ps1","setup_online.ps1"):
            text=(source/filename).read_text()
            self.assertIn("Save-DVLanguage",text)
            self.assertIn("DV-Text $e.Text",text)
            self.assertIn("Get-FileHash",text)
        linux=(source/"linux/online_start.sh").read_text()
        self.assertIn("DV_LANGUAGE",linux);self.assertIn("sha256sum --quiet -c APP_SHA256.txt",linux)
        self.assertIn("0.31.0-$hash",linux)

@unittest.skipUnless(QT,"Requires Qt (--qt); test uses offscreen Qt")
class QtLanguage(unittest.TestCase):
    def test_settings_ui_and_canonical_choices(self):
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{"LOCALAPPDATA":directory,"QT_QPA_PLATFORM":"offscreen","DV_GUIDED_UI":"0"},clear=False):
            loc.set_language("en")
            from qtui import activate,bridge
            self.assertTrue(activate())
            import tkinter as tk
            from tkinter import ttk
            from workspace.ui import Workspace
            from workspace.model import Store
            class Controller:
                def active(self):return None
                def open(self,*args,**kwargs):return False
            root=tk.Tk()
            try:
                var=tk.StringVar(value="Todos")
                combo=ttk.Combobox(root,textvariable=var,values=["Todos","publicación"],state="readonly")
                self.assertEqual(combo.q.currentText(),"All")
                self.assertEqual(combo.get(),"Todos")
                combo.current(1)
                self.assertEqual((var.get(),combo.get(),combo.q.currentText()),("publicación","publicación","publication"))
                var.set("Todos")
                self.assertEqual(combo.q.currentText(),"All")
                combo.destroy()
                app=Workspace(root,Controller(),Store(Path(directory)/"workspace.json"))
                self.assertIn("D’Visual Engine",root.q.windowTitle())
                self.assertIn("0.25",root.q.windowTitle())
                # Existing user: finish/close tutorial before changing locale.
                for child in root.winfo_children():
                    if isinstance(child,tk.Toplevel):child.destroy()
                app.open_settings()
                self.assertEqual(app.settings_win.q.windowTitle(),"DVisual Settings")
                app.change_language("es",app.settings_win)
                self.assertEqual(app.settings_win.q.windowTitle(),"Ajustes de DVisual")
                self.assertEqual(loc.preference_path().read_text().strip(),"es")
                self.assertIn("D’Visual Engine",root.q.windowTitle())
                self.assertIn("0.25",root.q.windowTitle())
                self.assertEqual(bridge.app().applicationDisplayName(),"D’Visual Engine")
                if sys.platform.startswith("linux"):
                    self.assertEqual(bridge.app().applicationName(),"io.dvisual.Studio")
            finally:
                root.destroy()
                bridge.app().processEvents()
                loc._language=None

if __name__=="__main__":unittest.main(verbosity=2)
