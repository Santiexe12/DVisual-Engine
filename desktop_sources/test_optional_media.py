"""Regression tests: source-only distribution works without historic audio or sfx."""
import tempfile,sys,unittest,wave,io
from pathlib import Path
APP=Path(__file__).resolve().parents[1]/'DVisualStudio_PORTABLE'
sys.path.insert(0,str(APP))
from edie.modules.media import media_core as core

class MediaWithoutAssets(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name);(self.root/'project.godot').write_text('[application]\n')
        (self.root/'scripts').mkdir()
        (self.root/'scripts/music.gd').write_text('extends Node\nfunc play(path: String) -> void:\n\tpath = _resolve(path)\n\t_player.volume_db = VOLUME_DB + MEZCLA.db("musica", path.get_file().get_basename())\n')
        (self.root/'scripts/loader.gd').write_text('extends Node\nfunc setup():\n\t_shots = _find_shots()\n\t_shots.shuffle()\n\t_slide_timer = SLIDE_TIME\nfunc _find_shots() -> Array[Texture2D]:\n\treturn []\nfunc _save_shot(file_name: String) -> void:\n\tpass\n')
    def tearDown(self):self.temp.cleanup()
    def test_original_without_tracks(self):
        state=core.load_state(self.root);self.assertEqual(state['active'],'original')
        backup=core.apply(self.root,state)
        self.assertIsNotNone(backup)
        self.assertIn('const TRACK: String = ""',(self.root/core.CONFIG).read_text())
        self.assertFalse((self.root/'audio').exists())
        core.restore_latest(self.root)
        self.assertFalse((self.root/core.CONFIG).exists())
    def test_selected_missing_fails_before_writing(self):
        s=dict(core.DEFAULT,active='main',images=[])
        before=(self.root/'scripts/music.gd').read_bytes()
        with self.assertRaisesRegex(ValueError,'Importa un archivo'):core.apply(self.root,s)
        self.assertEqual(before,(self.root/'scripts/music.gd').read_bytes())
        self.assertFalse((self.root/core.CONFIG).exists())
    def test_user_audio_without_bundled_assets(self):
        # PCM silence, test data only (no music).
        buf=io.BytesIO()
        with wave.open(buf,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b'\0'*1600)
        source=self.root/'local.wav';source.write_bytes(buf.getvalue())
        rel,data=core.import_track(source)
        backup=core.apply(self.root,dict(core.DEFAULT,main=rel,active='main',images=[]),{rel:data})
        self.assertTrue(backup and (self.root/rel).is_file())
        self.assertIn('res://'+rel,(self.root/core.CONFIG).read_text())
        self.assertFalse((self.root/core.VARIANT).exists())

if __name__=='__main__':unittest.main()
