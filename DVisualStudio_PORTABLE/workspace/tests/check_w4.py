"""Targeted wallpaper tests. Native Tk smoke optionally executed with a display."""
import sys,tempfile,json,unittest,struct,zlib,os,time,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from workspace.custom import defaults,clean,Assets
from workspace.wallpaper import fit_geometry,alpha_png,resize_rgb,parse_ppm
from workspace.board import grid_geometry,title_for
from workspace.ui import INFO
GUI='--gui' in sys.argv

class Tests(unittest.TestCase):
    def test_fit(self):
        self.assertEqual(fit_geometry(1920,1080,1000,1000,'cover'),((420,0,1500,1080),(1000,1000),(0,0)))
        self.assertEqual(fit_geometry(1920,1080,1000,1000,'contain'),((0,0,1920,1080),(1000,562),(0,219)))
        self.assertEqual(fit_geometry(400,800,1200,600,'cover'),((0,300,400,500),(1200,600),(0,0)))
        self.assertEqual(fit_geometry(100,50,300,300,'stretch'),((0,0,100,50),(300,300),(0,0)))
    def test_alpha_and_native_resize(self):
        raw=alpha_png(5,3,'#244668',.76);pos=8;data=b''
        while pos<len(raw):
            size,kind=struct.unpack_from('>I4s',raw,pos)
            chunk=raw[pos+8:pos+8+size]
            self.assertEqual(zlib.crc32(kind+chunk)&0xffffffff,struct.unpack_from('>I',raw,pos+8+size)[0])
            if kind==b'IHDR':self.assertEqual(struct.unpack('>IIBBBBB',chunk),(5,3,8,6,0,0,0))
            if kind==b'IDAT':data+=chunk
            pos+=size+12
        self.assertEqual(zlib.decompress(data),(b'\0'+bytes([36,70,104,194])*5)*3)
        src=b'\xff\0\0'+b'\0\xff\0'+b'\0\0\xff'+b'\xff\xff\xff'
        self.assertEqual(parse_ppm(b'P6\n2 2\n255\n'+src),(2,2,src))
        self.assertEqual(resize_rgb(src,2,2,(0,0,2,2),2,2),src)
        self.assertEqual(resize_rgb(src,2,2,(1,0,2,2),1,2),b'\0\xff\0\xff\xff\xff')
        self.assertEqual(len(resize_rgb(src,2,2,(0,0,2,2),8,8)),192)
    def test_preferences_and_layout(self):
        old=defaults()
        for key in ('wallpaper_mode','wallpaper_dim','panel_opacity'):del old[key]
        old['wallpaper']='a'*64+'.gif';old['animate_background']=True;old['tiles']['asset']['accent']='#113355';old['studio_order'].reverse()
        migrated=clean(old)
        self.assertEqual(migrated['wallpaper'],old['wallpaper']);self.assertTrue(migrated['animate_background']);self.assertEqual(migrated['studio_order'],old['studio_order'])
        self.assertEqual(migrated['tiles'],old['tiles']);self.assertEqual(migrated['wallpaper_mode'],'cover')
        self.assertEqual(clean({'wallpaper_mode':'bad','panel_opacity':0,'wallpaper_dim':99})['panel_opacity'],76)
        self.assertEqual(grid_geometry(600,3,True)[2],1)
        self.assertEqual(grid_geometry(1400,3,False)[2],3)
        self.assertLess(grid_geometry(1600,2,True)[1],1600-48)
        self.assertEqual(title_for('folder_optimizer',INFO),'Folder Optimizer')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);a=Assets(p/'assets');b=Assets(p/'imported')
            l=defaults();l['wallpaper']=a.put(alpha_png(4,3,'#112233',1),'png');l['wallpaper_mode']='contain';l['wallpaper_dim']=12;l['panel_opacity']=64
            a.export(p/'theme.dvtheme','nebula',l)
            t,restored=b.import_theme(p/'theme.dvtheme')
            self.assertEqual(t,'nebula');self.assertEqual(restored,l)
    @unittest.skipUnless(GUI,'Needs actual Tk display')
    def test_native_gui(self):
        import tkinter as tk
        from workspace.model import Store
        from workspace.ui import Workspace
        from workspace.wallpaper import wallpaper_photo
        class Controller:
            current=None
            def active(self):return self.current
            def open(self,k):self.current=k;return True
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);root=tk.Tk()
            def settle():
                end=time.monotonic()+.20
                while time.monotonic()<end:root.update();time.sleep(.01)
            try:
                errors=[];root.report_callback_exception=lambda *args:errors.append(args)
                store=Store(p/'workspace.json');layout=store.state['layout'];layout['wallpaper']=store.assets.put(alpha_png(120,80,'#b8c0dd',1),'png');store.set_appearance('nebula',layout)
                app=Workspace(root,Controller(),store);root.geometry('1280x740');settle()
                cv=app.viewport;self.assertTrue(cv.find_withtag('wallpaper_image'));self.assertTrue(cv.find_withtag('wallpaper_dim'));self.assertFalse(errors)
                photo,_,_=wallpaper_photo(cv,store.assets.path(layout['wallpaper']),230,160,force_native=True);self.assertEqual((photo.width(),photo.height()),(230,160))
                cv.yview_moveto(.9);root.update();self.assertAlmostEqual(cv.coords(app.board.bg_item)[1],cv.canvasy(0),delta=1)
                app.navigate('studios');settle();app.query.set('folder optimizer');settle();self.assertEqual(len(app.buttons),1)
                app.navigate('home');root.geometry('840x600');settle();self.assertEqual(app.columns,1)
                app.open_editor();settle();app.editor.draft['panel_opacity']=62;app.editor.apply();settle()
                self.assertEqual(store.state['layout']['panel_opacity'],62);self.assertTrue(app.viewport.find_withtag('wallpaper_image'))
                self.assertFalse(errors)
            finally:
                if root.winfo_exists(): root.destroy()
if __name__=='__main__':
    sys.argv=[x for x in sys.argv if x!='--gui'];unittest.main()
