"""Bridge tests for the combined W4 + FO + ND3 package; no GUI required."""
import json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
import launcher,desktop_manager as dm
from workspace.custom import STUDIOS,defaults
from workspace.model import Store
from workspace.ui import INFO
from workspace.studio import NAMES,DESCRIPTIONS,StudioLook
from workspace.board import title_for
from workspace.wallpaper import alpha_png
class Integration(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(len(STUDIOS),9)
        for catalog in (launcher.MODULES,dm.SPECS,INFO,NAMES,DESCRIPTIONS):
            self.assertEqual(set(catalog),set(STUDIOS))
        for k in ('npc','folder_optimizer'):
            argv,cwd,env=launcher.launch_spec(k,'nt')
            self.assertTrue((cwd/argv[-1]).is_file())
            self.assertEqual(title_for(k,INFO),NAMES[k])
        self.assertEqual(dm.env_for('npc_drawer')['PYTHONPATH'],os.pathsep.join((str(ROOT),str(ROOT/'npc_drawer/src'))))
        self.assertEqual(dm.env_for('.')['PYTHONPATH'],str(ROOT))
    def test_existing_workspace(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);store=Store(p/'workspace.json')
            l=defaults();l['studio_order'].remove('npc');del l['tiles']['npc'];l['studio_order'].reverse()
            l['wallpaper']=store.assets.put(alpha_png(4,3,'#aa2233',1),'png')
            l.update(wallpaper_mode='contain',wallpaper_dim=15,panel_opacity=62)
            l['tiles']['folder_optimizer']['icon']=l['wallpaper'];l['tiles']['folder_optimizer']['accent']='#8bdbaa'
            l['music']['tracks']=[{'asset':store.assets.put(b'fixture','wav'),'name':'song'}]
            old={'schema':2,'theme':'nebula','layout':l,'recent_launches':[{'studio':'folder_optimizer','time':'2026-12-23'}],'projects':[]}
            (p/'workspace.json').write_text(json.dumps(old))
            store=Store(p/'workspace.json');m=store.state['layout']
            self.assertEqual(m['studio_order'],l['studio_order']+['npc'])
            self.assertEqual(m['tiles']['folder_optimizer'],l['tiles']['folder_optimizer'])
            self.assertEqual(store.state['recent_launches'][0]['studio'],'folder_optimizer')
            for k in ('wallpaper','wallpaper_mode','wallpaper_dim','panel_opacity','music'):
                self.assertEqual(m[k],l[k])
            self.assertTrue(m['tiles']['npc']['visible'])
            self.assertEqual(StudioLook('npc',p).theme,'nebula')
            store.record_launch('npc');self.assertEqual(Store(p/'workspace.json').state['recent_launches'][0]['studio'],'npc')
    def test_dependency_policy(self):
        with patch.dict(os.environ,{'DV_NPC_PYTHON':str(Path(sys.executable))}):
            self.assertEqual(dm.candidates('npc')[0],Path(sys.executable))
        with patch.object(dm,'ready',return_value=Path(sys.executable)),patch.object(dm.subprocess,'run') as run:
            self.assertEqual(dm.prepare('npc',repair=True),Path(sys.executable));run.assert_not_called()
        with patch.object(dm,'ready',return_value=None),patch.object(dm.subprocess,'run') as run:
            with self.assertRaises(RuntimeError):dm.prepare('npc')
            run.assert_not_called()
        self.assertTrue(dm.check('npc',Path(sys.executable)), 'Requires local NumPy 2.x + Pillow and Tk for integration run')
if __name__=='__main__':unittest.main()
