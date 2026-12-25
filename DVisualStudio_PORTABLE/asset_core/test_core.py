import json,struct,tempfile,unittest,zipfile,threading
from pathlib import Path
from . import core
from workspace.custom import clean,STUDIOS
class AssetTest(unittest.TestCase):
    def test_scan_rank_and_copy(self):
        with tempfile.TemporaryDirectory() as t:
            r=Path(t);lib=r/'lib';lib.mkdir();dest=r/'out';dest.mkdir()
            obj=b'o oak\nv 0 0 0\nv 2 0 0\nv 0 3 0\nf 1 2 3\n';(lib/'Oak_tree.obj').write_bytes(obj)
            png=b'\x89PNG\r\n\x1a\n'+b'\0'*8+struct.pack('>II',512,512)
            with zipfile.ZipFile(lib/'Wood.zip','w') as z:
                for n in ['Color','NormalGL','Roughness','Metallic']:z.writestr('wood/Wood_2K_'+n+'.png',png)
                z.writestr('../bad.png',png)
            items,w=core.scan(lib);self.assertEqual(len(items),5);self.assertTrue(w)
            ranked=core.rank(items,'roble','modelo');self.assertEqual(ranked[0][1].info['tris'],1)
            self.assertEqual(core.rank(items,'roble','modelo',rig=True),[])
            i=next(x for x in items if x.map=='color' and x.kind=='imagen')
            self.assertEqual(len(i.maps),4)
            a=core.export(i,dest);b=core.export(i,dest);self.assertNotEqual(a,b);self.assertEqual(len(list(a.iterdir())),4)
            self.assertEqual((lib/'Oak_tree.obj').read_bytes(),obj)
            core.report(items,r/'index.json');self.assertEqual(len(json.loads((r/'index.json').read_text())),5)
    def test_dependencies(self):
        with tempfile.TemporaryDirectory() as t:
            r=Path(t);lib=r/'lib';lib.mkdir();out=r/'out';out.mkdir()
            doc={'asset':{'version':'2.0'},'buffers':[{'uri':'data/mesh.bin','byteLength':3}]}
            with zipfile.ZipFile(lib/'asset.zip','w') as z:
                z.writestr('m/a.gltf',json.dumps(doc));z.writestr('m/data/mesh.bin',b'123')
                z.writestr('m/b.gltf',json.dumps({'buffers':[{'uri':'../bad.bin'}]}))
            items,_=core.scan(lib)
            a=core.export(next(x for x in items if x.name=='a.gltf'),out);self.assertEqual((a/'data/mesh.bin').read_bytes(),b'123')
            with self.assertRaises(ValueError):core.export(next(x for x in items if x.name=='b.gltf'),out)
            self.assertEqual(len(list(out.iterdir())),1)
    def test_reference_migration_cancel(self):
        with tempfile.TemporaryDirectory() as t:
            r=Path(t);(r/'project.godot').touch();(r/'test.gd').write_text('var example = preload("res://models/tree.glb")')
            slots=core.godot_catalog(r);self.assertIn('models/tree.glb',slots);self.assertIsNone(slots['models/tree.glb']['have'])
            old=list(reversed(STUDIOS[:5]));self.assertEqual(clean({'studio_order':old})['studio_order'],old+['asset','folder_optimizer','npc','voice'])
            stop=threading.Event();stop.set();self.assertEqual(core.scan(r,cancel=stop)[0],[])
if __name__=='__main__': unittest.main()
