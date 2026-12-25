"""W2 tests: real Tk UI under Xvfb, persistence/assets and optional real audio process."""
import sys,tempfile,json,unittest,zipfile,os,wave,struct,time,shutil,builtins
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from workspace.model import Store
from workspace.custom import defaults,clean,placement,move,Assets,STUDIOS
GUI='--gui' in sys.argv;AUDIO='--audio' in sys.argv
def settle(root):
    import time
    end=time.monotonic()+.18
    root.update()
    while time.monotonic()<end:
        root.update();time.sleep(.01)

class W2(unittest.TestCase):
    def test_migration_and_layout(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'state.json';old=['optimization','facial','animation','motion','character','asset'];p.write_text(json.dumps({'schema':1,'theme':'graphite','layout':{'studio_order':old},'projects':[]}));s=Store(p);self.assertEqual(s.state['theme'],'graphite');self.assertEqual(s.state['layout']['studio_order'],old+['folder_optimizer','npc','voice'])
            l=s.state['layout'];l['columns']=3;l['tiles']['facial']['span']=3;l['tiles']['facial']['height']='large';l['tiles']['motion']['visible']=False;l['studio_order']=move(l['studio_order'],'facial','optimization');s.set_appearance('nebula',l)
            loaded=Store(p);self.assertEqual(loaded.state['layout'],l);self.assertEqual(loaded.state['theme'],'nebula');self.assertEqual(placement(l['studio_order'],l['tiles'],3)[0],('facial',0,0,3));self.assertEqual(placement(l['studio_order'],l['tiles'],1)[0],('facial',0,0,1))
    def test_package(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);a=Assets(p/'a');b=Assets(p/'b');l=defaults();key=a.put(b'fixture','png');l['tiles']['motion']['icon']=key;l['music']['autoplay']=True;l['music']['tracks']=[{'asset':a.put(b'fixture wav','wav'),'name':'Track'}];f=p/'theme.dvtheme';a.export(f,'light_studio',l);theme,new=b.import_theme(f);self.assertEqual(theme,'light_studio');self.assertFalse(new['music']['autoplay']);self.assertEqual(b.path(key).read_bytes(),b'fixture');self.assertEqual(new['tiles']['motion']['icon'],key)
            with zipfile.ZipFile(f,'a') as z:z.writestr('../evil.exe','not executable')
            with self.assertRaises(ValueError):b.import_theme(f)
            self.assertFalse((p/'evil.exe').exists());self.assertIsNone(clean({'wallpaper':'../../test.png'})['wallpaper'])
    @unittest.skipUnless(GUI,'Requires Tk display')
    def test_gui(self):
        import tkinter as tk
        from workspace.ui import Workspace
        from workspace.media import image_data
        class Controller:
            def active(self):return None
            def open(self,k):return True
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);root=tk.Tk()
            try:
                app=Workspace(root,Controller(),Store(p/'state.json'));root.geometry('1250x800');settle(root);app.open_editor();settle(root);ed=app.editor
                # Real drag events, not only model call.
                def center(key):
                    a,b,c,d=ed.rects[key];return int((a+c)/2),int((b+d)/2)
                x,y=center('character');xx,yy=center('facial');ed.canvas.event_generate('<ButtonPress-1>',x=x,y=y);ed.canvas.event_generate('<B1-Motion>',x=xx,y=yy);ed.canvas.event_generate('<ButtonRelease-1>',x=xx,y=yy);settle(root);self.assertEqual(ed.draft['studio_order'].index('character'),3)
                ed.select('character');ed.span.set('2');ed.height.set('Grande');ed.group.set('Producción');ed.tile_change();ed.select('motion');ed.vis.set(False);ed.tile_change();ed.draft['accent']='#ea6f22';ed.draft['tiles']['character']['accent']='#96d3ff'
                img=tk.PhotoImage(master=root,width=96,height=48);img.put('#37bbee',to=(0,0,96,48));src=p/'image.png';img.write(str(src),format='png')
                # Force native Tk route: ordinary PNG import needs no extra package.
                imp=builtins.__import__
                def no_pil(name,*a,**kw):
                    if name=='PIL' or name.startswith('PIL.'):raise ImportError('test without Pillow')
                    return imp(name,*a,**kw)
                with patch('builtins.__import__',side_effect=no_pil):data,ext=image_data(src,'icon',root)
                self.assertEqual(ext,'png');self.assertTrue(data.startswith(b'\x89PNG'))
                key=app.store.assets.put(data,ext);ed.draft['tiles']['character']['icon']=key;ed.draft['wallpaper']=key;ed.theme='light_studio';ed.apply();settle(root);self.assertEqual(app.store.state['theme'],'light_studio');self.assertEqual(len(app.buttons),len(STUDIOS));self.assertEqual(len(app.side_launch),len(STUDIOS));self.assertTrue(app.wall_canvas.find_all());self.assertEqual(Store(p/'state.json').state['layout']['tiles']['character']['span'],2)
                app.open_editor();settle(root);app.editor.draft['columns']=1;app.editor.cancel();self.assertEqual(app.store.state['layout']['columns'],2)
                app.navigate('studios');settle(root);self.assertEqual(len(app.buttons),len(STUDIOS)-1);app.query.set('motion');settle(root);self.assertEqual(len(app.buttons),1);app.close()
            finally:
                try:root.destroy()
                except tk.TclError:pass
    @unittest.skipUnless(AUDIO and shutil.which('ffplay'),'Requires local FFplay')
    def test_audio(self):
        from workspace.media import Music
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);src=p/'tone.wav'
            with wave.open(str(src),'wb') as w:w.setparams((1,2,8000,0,'NONE','not compressed'));w.writeframes(b'\0\0'*1600)
            a=Assets(p/'assets');key=a.put(src.read_bytes(),'wav');m=Music(a);settings=defaults()['music'];settings.update(tracks=[{'asset':key,'name':'tone'}],loop=False,volume=20);m.configure(settings)
            try:
                with patch.dict(os.environ,{'SDL_AUDIODRIVER':'dummy'}):self.assertTrue(m.play());deadline=time.monotonic()+5
                while m.active and time.monotonic()<deadline:time.sleep(.1);m.poll()
                self.assertFalse(m.active);self.assertFalse(m.error,m.error)
            finally:m.stop()
if __name__=='__main__':
    sys.argv=[a for a in sys.argv if a not in ('--gui','--audio')];unittest.main()
