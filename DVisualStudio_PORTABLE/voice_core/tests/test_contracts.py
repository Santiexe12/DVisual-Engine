"""Stdlib contracts. Synthetic PCM fixture tests file handling ONLY, not TTS."""
import csv,json,tempfile,threading,unittest,wave,struct
from pathlib import Path
from voice_core.project import Project,csv_preview,safe
from voice_core.export import export
from voice_core.audio import inspect,waveform
from voice_core.backend.protocol import segments,VoiceError
from voice_core.backend.models import CATALOG,available,fingerprint
from voice_core.backend.service import VoiceService
from voice_core.backend.prepare import WHEELS,transfer

class Contracts(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(set(CATALOG),{'spanish','english','spanish_24l'})
        self.assertEqual(len(WHEELS),len({x['name'] for x in WHEELS}))
        self.assertTrue(any(a['name']=='torch' and '+cpu' in a['version'] for a in WHEELS))
        for mid,m in CATALOG.items():
            for v in m['voices']:self.assertEqual(len(fingerprint(mid,v)),64)
    def test_segment(self):
        self.assertEqual(list(segments('¿Cómo estás? Muy bien.')),['¿Cómo estás?','Muy bien.'])
        with self.assertRaises(VoiceError):list(segments('x'*2001))
        with self.assertRaises(VoiceError):list(segments('  '))
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);p=Project()
            v=p.add_voice('Narrador','spanish','lola');a=p.add_line(v['id'],'Línea uno.',{'normalize':True,'speed':1.0});b=p.add_line(v['id'],'Línea dos.')
            fixture=base/'fixture.wav'
            with wave.open(str(fixture),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(struct.pack('<h',500)*1600)
            for l in (a,b):p.commit(l['id'],p.revision(l),{'file':fixture})
            once=a['takes'][0];out=p.save_as(base/'voz ñ {llave}.dvvoice');p=Project.open(out)
            p.edit(a['id'],v['id'],'Cambio de texto.',True);self.assertEqual(p.line(a['id'])['status'],'obsolete');self.assertEqual(p.line(b['id'])['status'],'ready')
            self.assertEqual(p.line(a['id'])['takes'][0]['id'],once['id']);self.assertTrue(safe(p.root,once['original']).is_file())
            dest=base/'Exportación {1}';m=export(p,dest,[b['id']],True,100)
            self.assertEqual(m['lines'][0]['line_id'],b['id']);self.assertEqual(inspect(dest/m['lines'][0]['path'])['rate'],16000)
            self.assertEqual(inspect(dest/'dialogue.wav')['frames'],1600)
            self.assertTrue(waveform(dest/'dialogue.wav')[1])
            with self.assertRaises(VoiceError):export(p,dest,[b['id']])
            with self.assertRaises(VoiceError):safe(p.root,'../escape.wav')
            with self.assertRaises(VoiceError):safe(p.root,'CON.wav')
            csvfile=base/'import.csv';csvfile.write_text('speaker,text,language\nNarrador,"Hola, mundo",spanish\n',encoding='utf8');self.assertEqual(csv_preview(csvfile)[0]['text'],'Hola, mundo')
            p.save();Project.open(out)
    def test_local_transfer(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);src=p/'src';src.mkdir();(src/'tiny.bin').write_bytes(b'abc')
            a=dict(path='tiny.bin',size=3,hash=hashlib.sha256(b'abc').hexdigest(),algorithm='sha256')
            transfer(a,p/'cache',src,threading.Event(),lambda *x:None)
            self.assertEqual((p/'cache/tiny.bin').read_bytes(),b'abc')
            (src/'tiny.bin').write_bytes(b'bad');(p/'cache/tiny.bin').unlink()
            with self.assertRaises(VoiceError):transfer(a,p/'cache',src,threading.Event(),lambda *x:None)
            self.assertFalse((p/'cache/tiny.bin').exists())
    def test_missing_model_no_network(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            s=VoiceService(sys.executable,d)
            try:
                # Missing model error is returned even without Torch, before model load.
                with self.assertRaises(VoiceError) as cm:s.request('generate',model='spanish',voice='lola',text='Hola',timeout=5)
                self.assertEqual(cm.exception.code,'MODEL_MISSING')
            finally:s.close()
if __name__=='__main__':unittest.main()
