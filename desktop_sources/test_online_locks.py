"""Offline checks for both platform locks and fail-closed artifact validation."""
import importlib.util,json,re,tempfile,unittest
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).resolve().parents[1]/'DVisualStudio_PORTABLE/desktop'
spec=importlib.util.spec_from_file_location('runtime_prepare',ROOT/'runtime_prepare.py');worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
class Locks(unittest.TestCase):
    def test_complete_platform_locks(self):
        for platform in ('linux','windows'):
            lock=json.loads((ROOT/f'online-{platform}.json').read_text())
            self.assertEqual(len(lock['wheels']),73)
            self.assertEqual(len(lock['native']),2)
            self.assertEqual(len({w['name'].lower() for w in lock['wheels']}),73)
            for x in lock['native']+lock['wheels']:
                u=urlparse(x['url'])
                self.assertEqual(u.scheme,'https')
                self.assertIn(u.hostname,worker.HOSTS)
                self.assertGreater(x['size'],0)
                self.assertRegex(x['sha256'],r'^[a-f0-9]{64}$')
                self.assertTrue(worker.file_name(x))
                self.assertNotIn('/latest/',x['url'])
    def test_corrupt_cache(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'artifact.whl').write_bytes(b'tampered')
            item=dict(filename='artifact.whl',size=8,sha256='0'*64,url='https://files.pythonhosted.org/artifact.whl')
            with self.assertRaises(ValueError):worker.fetch(item,p,p)
    def test_unsafe_filename(self):
        for n in ('../evil.whl','/evil.whl',r'..\evil.whl','C:evil.whl'):
            with self.assertRaises(ValueError):worker.file_name({'filename':n})
if __name__=='__main__':unittest.main()
