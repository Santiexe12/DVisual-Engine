"""ND1 acceptance against synthetic on-disk source fixtures. No unrelated suites."""
import copy,json,os,subprocess,sys,tempfile,time,unittest,zipfile,struct,threading
from pathlib import Path
import numpy as np
from PIL import Image,features
from npc_drawer.core.coordinates import MapTransform
from npc_drawer.core.errors import NDError,Limits,Job
from npc_drawer.core.models import uid
from npc_drawer.core.storage import Project,reconcile
from npc_drawer.core.worker import Worker
from npc_drawer.core.safeio import digest_file
from npc_drawer.importers.registry import import_map,probe
from npc_drawer.spatial.index import SpatialIndex
from npc_drawer.spatial.preview import PreviewRenderer,TileCache
from npc_drawer.spatial.masks import color_mask,manual_polygon
from npc_drawer.exporters.neutral import export_neutral_map,read_neutral_map

ROOT=Path(__file__).resolve().parents[1];FIX=ROOT/"fixtures"
HEIGHT=dict(format="heightmap",cell_size=1,height_range=[0,25],sample_range=[0,25000],no_data=65535,width=5,height=5,dtype="uint16",endian="big")
BG=(25,34,44,255)
class ND1(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name);self.docs=[]
    def tearDown(self):
        for d in self.docs:d.close()
        self.tmp.cleanup()
    def read(self,name,opts=None,**kw):
        d=import_map(name if isinstance(name,Path) else FIX/name,opts,**kw);self.docs.append(d);return d
    def reject(self,name,code,opts=None,**kw):
        with self.assertRaises(NDError) as cm:self.read(name,opts,**kw)
        self.assertIn(cm.exception.code,(code,) if isinstance(code,str) else code,cm.exception.as_dict())
    def write(self,name,data):
        p=self.path/name;p.write_bytes(data if isinstance(data,bytes) else data.encode());return p
    def raster_point(self,im,meta,x,z):
        m=np.asarray(meta["screen_from_plane"]);x,y=(m@np.array([x,z,1]))[:2];return im.getpixel((int(x),int(y)))
    def test_T01_calibration_raster_roundtrip_and_preview(self):
        t=MapTransform.planar(.25,37,[610,9,-120],True,"meter")
        p=np.array([[0,0,0],[128,0,0],[0,0,96],[20.5,0,30.5]])
        q=t.point(p);c=MapTransform.calibrate(p[:3][:,[0,2]],q[:3][:,[0,2]],flip_vertical=True,height=9)
        np.testing.assert_allclose(c.matrix,t.matrix,atol=1e-9)
        np.testing.assert_allclose(c.source(c.point(p)),p,atol=1e-5)
        self.assertLess(max(c.residuals),1e-8)
        d=self.read("map.png",{"transform":c.to_json()});self.assertEqual(d.data["units"],"meter")
        im,m=PreviewRenderer(d).render(512,512)
        x,_,z=c.point([20,0,20]);self.assertEqual(self.raster_point(im,m,x,z)[:3],(90,180,130))
        self.assertEqual(d.data["capabilities"]["navigation"],"UNAVAILABLE")
        l=color_mask(d,d.data["layers"][0]["id"],[90,180,130],0,seed=(20,20))
        self.assertEqual(l["selected_pixels"],56*33);self.assertEqual(l["semantic"],"unconfirmed")
        a=manual_polygon(d,[[610,-120],[611,-120],[611,-119],[610,-119]],"obstacle",height=9)
        self.assertEqual(next(s for s in d.data["surfaces"] if s["layer_id"]==a["id"])["walkability"],"blocked")
        d.validate()
        with self.assertRaises(NDError):MapTransform.calibrate([[0,0],[0,0]],[[0,0],[1,1]])
        af=MapTransform.calibrate([[0,0],[1,0],[0,1]],[[0,0],[2,1],[1,3]],affine_requested=True)
        np.testing.assert_allclose(af.point([1,0,1]),[3,0,4],atol=1e-10)
    def test_T01_raster_decoders(self):
        for name in ("map.png","map.jpg"):
            d=self.read(name);self.assertEqual(d.data["units"],"map_unit");self.assertEqual(d.data["bounds"][1],[128.,0.,96.])
        with Image.open(FIX/"map.png") as orig:
            for ext in ("bmp","webp","tiff"):
                with self.subTest(extension=ext):
                    p=self.path/("map."+ext);orig.save(p);d=self.read(p)
                    im,m=PreviewRenderer(d).render(128,96);self.assertEqual(im.size,(128,96));self.assertNotEqual(im.getpixel((10,10)),BG)
    def test_T02_obj_concave_and_normals(self):
        p=self.write("concave.obj","v 0 0 0\nv 0 0 2\nv 1 0 2\nv 1 0 1\nv 2 0 1\nv 2 0 0\ng concave\nf -6 -5 -4 -3 -2 -1\n")
        d=self.read(p,{"scale":2,"units":"meter"});l=d.data["layers"][0];v=d.array(l["vertices"]);f=d.array(l["triangles"])
        self.assertAlmostEqual(float(np.linalg.norm(np.cross(v[f[:,1]]-v[f[:,0]],v[f[:,2]]-v[f[:,0]]),axis=1).sum()/2),12)
        self.assertEqual(len(f),4);self.assertEqual(SpatialIndex(d).query_height(3,3),[])
        m=np.eye(4);m[:3,:3]=[[2,1,0],[0,3,0],[0,0,-4]];t=MapTransform(m,"meter")
        n=t.normal([0,1,0]);self.assertAlmostEqual(float(n@t.vector([1,0,0])),0);self.assertAlmostEqual(float(n@t.vector([0,0,1])),0)
    def test_T02_gltf_instances_and_hierarchy(self):
        for name in ("hierarchy.glb","hierarchy.gltf"):
            with self.subTest(source=name):
                d=self.read(name);self.assertEqual(d.data["bounds"],[[10.,2.,5.],[13.,7.,9.]])
                ix=SpatialIndex(d);hits=ix.query_height(12,5.5);self.assertEqual([r["position"][1] for r in hits],[7.,2.])
                self.assertNotEqual(hits[0]["level_id"],hits[1]["level_id"])
                self.assertEqual(len(d.data["layers"]),2)
                im,m=PreviewRenderer(d).render(256,256,height_range=[6.9,7.1])
                self.assertNotEqual(self.raster_point(im,m,12,5.5),BG)
                self.assertEqual(self.raster_point(im,m,12,8),BG)
    def test_T03_svg_safe_vector(self):
        d=self.read("map.svg");self.assertEqual(d.data["layers"][0]["kind"],"vector")
        im,m=PreviewRenderer(d).render(128,96);self.assertEqual(self.raster_point(im,m,20,20)[:3],(90,180,130))
        for content in ('<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg>&x;</svg>','<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>','<svg xmlns="http://www.w3.org/2000/svg"><image href="https://example.invalid/a"/></svg>'):
            self.reject(self.write("bad.svg",content),("XML_UNSAFE","SVG_UNSAFE"))
    def test_T03_tiled_flags_chunks_objects_collision(self):
        d=self.read("map.tmj");l=d.data["layers"][0];self.assertEqual(l["chunks"][0]["x"],-2)
        a=d.array(l["chunks"][0]["payload"]);self.assertEqual(int(a[1,1]),0x80000001)
        self.assertTrue(l["collision_features"]);self.assertEqual(d.data["capabilities"]["collision"],"REAL")
        self.assertEqual(d.data["layers"][1]["kind"],"objectgroup")
        im,m=PreviewRenderer(d).render(320,256)
        self.assertEqual(self.raster_point(im,m,-30,18)[:3],(255,255,255))
        self.assertEqual(self.raster_point(im,m,-2,34)[:3],(255,255,255))
        self.assertNotEqual(self.raster_point(im,m,-14,34)[:3],(255,255,255))
        d2=self.read("map.tmx");self.assertTrue(d2.data["layers"][0]["collision_features"]);self.assertEqual(len(d2.data["layers"]),2)
        raw=json.loads((FIX/"map.tmj").read_text());raw["orientation"]="isometric"
        self.reject(self.write("iso.tmj",json.dumps(raw)),"TILED_ORIENTATION")
    def test_T03_height16_raw_no_data(self):
        for file in ("height.png","height.raw"):
            d=self.read(file,HEIGHT);idx=SpatialIndex(d)
            self.assertEqual(idx.query_height(.25,.25),[])
            self.assertAlmostEqual(idx.query_height(2,2)[0]["position"][1],12.)
            self.assertAlmostEqual(idx.query_height(2.5,2.5)[0]["position"][1],15.)
            self.assertEqual(d.data["heightmap"]["valid_cells"],15)
        self.reject("height.raw","HEIGHT_CALIBRATION")
    def test_T04_bridge_two_levels_and_cache(self):
        d=self.read("floors.obj",{"units":"meter"});idx=SpatialIndex(d)
        for x,z,heights in [(0.,0.,[3.,0.]),(9.,1.,[4.,0.]),(21.,1.,[0.])]:
            hits=idx.query_height(x,z);self.assertEqual([q["position"][1] for q in hits],heights)
            self.assertEqual(len({q["level_id"] for q in hits}),len(hits));self.assertTrue(all(q["walkability"]=="unknown" for q in hits))
        self.assertEqual(idx.query_height(5,0),[])
        cache=TileCache(512*1024,self.path/"cache");r=PreviewRenderer(d,cache)
        im,m=r.render(512,256,height_range=[2.9,3.1]);self.assertNotEqual(self.raster_point(im,m,0,0),BG);self.assertEqual(self.raster_point(im,m,2,0),BG)
        im2,m2=r.render(512,256,height_range=[2.9,3.1]);self.assertEqual(im.tobytes(),im2.tobytes());self.assertEqual(m2["cache_hits"],2);self.assertLessEqual(cache.bytes,cache.budget)
        self.assertEqual(len(idx.query_height(0,0,level_id=idx.query_height(0,0)[0]["level_id"])),1)
    def test_T04_pyramid_pan_reuses_tiles(self):
        d=self.read("map.png");r=PreviewRenderer(d,TileCache())
        im,m=r.render(128,96,bounds=[0,0,128,96],zoom_level=1)
        self.assertEqual(self.raster_point(im,m,40.5,25.5)[:3],(90,180,130))
        im2,m2=r.render(128,96,bounds=[4,0,132,96],zoom_level=1)
        self.assertGreater(m2["cache_hits"],m["cache_hits"])
        self.assertEqual(self.raster_point(im2,m2,40.5,25.5)[:3],(90,180,130))
    def test_T04_neutral_roundtrip(self):
        d=self.read("map.dvmap");self.assertEqual(d.transform.handedness,"mirrored");self.assertEqual(d.data["units"],"meter")
        self.assertEqual(SpatialIndex(d).query_height(.5,.5)[0]["walkability"],"confirmed")
        dest=self.path/"neutral";export_neutral_map(d,dest);m,arr=read_neutral_map(dest)
        self.assertEqual(m["surfaces"],d.data["surfaces"]);self.assertEqual(m["portals"],d.data["portals"])
        for l in m["layers"]:
            for k in ("vertices","triangles","triangle_surface"):np.testing.assert_array_equal(np.load(arr[l[k]]),d.array(l[k]))
        self.assertEqual(m["certification"],"geometry_only_not_pathfinding")
        for file,expected in [("map3.dvmap",([2,1.5,3],[4,2.5,5])),("map2.dvmap",([10,0,20],[12,0,22]))]:
            doc=self.read(FIX/"godot"/file);self.assertEqual(doc.data["bounds"],list(expected));self.assertEqual(doc.data["capabilities"]["navigation"],"REAL")
            self.assertEqual(len(doc.data["portals"]),1)
    def test_T05_bad_inputs_paths_and_limits(self):
        self.reject(self.write("bad.obj","v 0 0 0\nv 1 0 0\nv 0 0 1\nf 1 2 9"),"OBJ_INDEX")
        self.reject(self.write("bad.glb",(FIX/"hierarchy.glb").read_bytes()[:-8]),"GLB_HEADER")
        baseline=json.loads((FIX/"hierarchy.gltf").read_text())
        for uri in ("../geometry.bin","https://example.invalid/geometry.bin","C:/evil.bin"):
            raw=copy.deepcopy(baseline);raw["buffers"][0]["uri"]=uri
            self.reject(self.write("bad.gltf",json.dumps(raw)),("UNSAFE_PATH","REMOTE_URI"))
        self.write("geometry.bin",(FIX/"geometry.bin").read_bytes())
        bad=copy.deepcopy(baseline);bad["accessors"][0]["count"]=2000
        self.reject(self.write("bad.gltf",json.dumps(bad)),"GLTF_OFFSET")
        bad=copy.deepcopy(baseline);bad["nodes"][1]["children"]=[0]
        self.reject(self.write("bad.gltf",json.dumps(bad)),("GLTF_CYCLE","GLTF_HIERARCHY"))
        self.reject("map.png","IMAGE_LIMIT",limits=Limits(image_pixels=100))
        self.reject(self.write("bad.dvmap",'{"schema":"dvmap","schema_version":99}'),"SCHEMA_VERSION")
        self.reject(self.write("bad.dvmap",'{"schema":"dvmap","schema_version":1,"units":NaN}'),"BAD_NUMBER")
        for entries,code in [([("../escape","x")],"UNSAFE_PATH"),([("x.png","x"),("X.png","x")],"ARCHIVE_PATH"),([("a/foo","x"),("A/bar","x")],"ARCHIVE_PATH"),([("zero",b"0"*100000)],"ARCHIVE_LIMIT")]:
            with zipfile.ZipFile(self.path/"evil.zip","w",zipfile.ZIP_DEFLATED) as z:
                for name,data in entries:z.writestr(name,data)
            self.reject(self.path/"evil.zip",code,member="x.png")
        # Symlink/junction fixtures: symlinks supported by this host. Windows can
        # disallow symlink creation without Developer Mode; still test ZIP special entries.
        import stat
        info=zipfile.ZipInfo("link.png");info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16
        with zipfile.ZipFile(self.path/"symlink.zip","w") as z:z.writestr(info,"../map.png")
        self.reject(self.path/"symlink.zip","ARCHIVE_PATH",member="link.png")
        link=self.path/"link.png"
        try:link.symlink_to(FIX/"map.png")
        except OSError:pass
        else:self.reject(link,"MISSING_SOURCE")
        with zipfile.ZipFile(self.path/"ok.zip","w") as z:z.write(FIX/"map.png","map.png")
        self.assertEqual(self.read(self.path/"ok.zip",member="map.png").data["bounds"][1],[128,0,96])
    def test_T06_save_restore_reimport_orphans_and_cancel(self):
        src=self.write("floors.obj",(FIX/"floors.obj").read_bytes());original=digest_file(src)
        d=self.read(src,{"units":"meter"});idx=SpatialIndex(d);bridge=idx.query_height(0,0)[0];building=idx.query_height(9,1)[0]
        d.data["routes"]=[{"id":uid(),"name":"existing data","nodes":[{"id":uid(),"surface_id":bridge["surface_id"],"position":[0,3,0],"route_node_index":0},{"id":uid(),"surface_id":building["surface_id"],"position":[9,4,1],"route_node_index":1}]}]
        p=Project(self.path/"world.dvworld");self.assertEqual(p.save(d),1);token=p.token();old=p.load()
        again=self.read(src,{"units":"meter"});diff=reconcile(old,again);self.assertEqual(len(diff["orphan_surfaces"]),0);self.assertEqual(old.data["routes"],again.data["routes"]);self.assertEqual(p.save(again,token),2)
        with self.assertRaises(NDError) as e:p.save(again,token)
        self.assertEqual(e.exception.code,"EXTERNAL_CHANGE");self.assertEqual(digest_file(src),original)
        # Remove bridge face from middle of component order, preserve other exact geometry.
        lines=src.read_text().splitlines();face=[i for i,l in enumerate(lines) if l.startswith("f ")][1];lines.pop(face);src.write_text("\n".join(lines)+"\n")
        new=self.read(src,{"units":"meter"});old=p.load()
        with self.assertRaises(NDError) as e:reconcile(old,new)
        self.assertEqual(e.exception.code,"REIMPORT_CONFIRM")
        new=self.read(src,{"units":"meter"});diff=reconcile(old,new,True)
        self.assertIn(bridge["surface_id"],diff["orphan_surfaces"]);nodes=new.data["routes"][0]["nodes"]
        self.assertTrue(nodes[0]["orphaned"]);self.assertEqual(nodes[0]["position"],[0,3,0]);self.assertEqual(nodes[1]["surface_id"],building["surface_id"])
        self.assertNotIn("orphaned",nodes[1]);before=p.token();job=Job()
        job.progress=lambda phase,n,t:job.cancel() if phase=="save_blobs" else None
        with self.assertRaises(NDError) as e:p.save(new,before,job)
        self.assertEqual(e.exception.code,"CANCELLED");self.assertEqual(p.token(),before);self.assertEqual(p.load().data["revision"],2)
        self.assertEqual(p.save(new,before),3);self.assertEqual(p.restore(1,p.token()),4)
        z=self.path/"portable.zip";p.portable(z);q=Project.unpack(z,self.path/"copy.dvworld");self.assertEqual(q.load().data["routes"],d.data["routes"])
        q.root.joinpath("manifest.json").write_text("corrupt");self.assertGreaterEqual(len(q.recover()),4);q.recover_revision(1,q.token());self.assertEqual(q.load().data["revision"],1)
    def test_T06_worker_and_import_cancel(self):
        job=Job();job.progress=lambda phase,n,t:job.cancel() if phase=="import" else None
        self.reject("floors.obj","CANCELLED",job=job)
        w=Worker();started=threading.Event()
        def operation(job):
            started.set()
            while True:job.check();time.sleep(.005)
        w.start(operation);self.assertTrue(started.wait(1));w.cancel()
        end=time.monotonic()+2
        while time.monotonic()<end:
            _,r=w.poll()
            if r:break
            time.sleep(.01)
        self.assertFalse(r[0]);self.assertEqual(r[1].code,"CANCELLED");self.assertTrue(w.close())
    def test_CLI_end_to_end(self):
        def cli(*args):
            p=subprocess.run([sys.executable,"-m","npc_drawer",*map(str,args)],capture_output=True,text=True,timeout=30)
            self.assertEqual(p.returncode,0,p.stderr);return json.loads(p.stdout)
        p=self.path/"cli.dvworld";out=self.path/"preview.png";dest=self.path/"native"
        self.assertEqual(cli("inspect",FIX/"map.png")["probe"]["importer"],"raster")
        self.assertEqual(cli("import",FIX/"map.png",p)["revision"],1)
        self.assertTrue(cli("validate",p)["ok"]);self.assertEqual(cli("inspect",p)["layers"],1)
        cli("preview",p,out,"--width",128,"--height",96)
        with Image.open(out) as im:self.assertEqual(im.getpixel((20,20))[:3],(90,180,130))
        self.assertFalse(cli("export-neutral-map",p,dest)["navigation_certified"]);read_neutral_map(dest)
if __name__=="__main__":unittest.main(verbosity=2)
