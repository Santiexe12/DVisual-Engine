import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import desktop_manager as dm
from folder_optimizer.models import FileRecord
from folder_optimizer.ui.app import App
from folder_optimizer.ui.workflow import Selection
class Hotfix(unittest.TestCase):
    def test_file_selection(self):
        record=FileRecord('r','root','asset.png',512,0,5,123,'file','.png','image',{'nlink':1},[],None,'ok')
        app=SimpleNamespace(selection=Selection(),table=Mock(),current_rows=lambda:[record],analysis=None,details=Mock(),analysis_summary=lambda:'Summary',invalidate=Mock(),update_selection=Mock())
        app.table.selection.return_value=('r',)
        App.table_selected(app,None)
        self.assertIn('5:123',app.details.insert.call_args.args[1])
        self.assertEqual(app.selection.ids,{'r'})
    def test_failed_probe_logged(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(dm,'LOG',Path(tmp)):
            with patch.object(dm.subprocess,'run',return_value=SimpleNamespace(returncode=1,stdout=b"ModuleNotFoundError: No module named 'PIL'")):
                self.assertFalse(dm.check('npc',Path(sys.executable)))
            self.assertFalse(dm.check('npc',Path(tmp)/'missing.exe'))
            log=(Path(tmp)/'npc-startup.log').read_text()
            self.assertIn('ModuleNotFoundError',log);self.assertIn('No encontrado',log)
    def test_real_probe(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(dm,'LOG',Path(tmp)):
            self.assertTrue(dm.check('npc',Path(sys.executable)))
            self.assertIn('Resultado 0',(Path(tmp)/'npc-startup.log').read_text())
if __name__=='__main__':unittest.main()
