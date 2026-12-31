"""Focused regressions: no hardware, live network, or user project required."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile
import io

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from workspace import guide_assets as g
from desktop.internal_update import lock
from desktop import internal_update as update
import desktop_manager as dm

def fixture():
    manifest=b'{"fixture":true}'
    video=b"fixture video payload"
    def spec(data):
        return {"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("manifest.json",manifest)
        z.writestr("es/test.mp4",video)
    pack=buf.getvalue()
    meta={"version":"31.3",**spec(pack),
          "manifest_sha256":spec(manifest)["sha256"],
          "parts":[{"name":"part-000.bin",**spec(pack)}],
          "extra_files":{"manifest.json":spec(manifest)},
          "clips":[{"id":"test","files":{"es":{"path":"es/test.mp4",**spec(video)}}}]}
    return meta,pack

class Beta(unittest.TestCase):
    def test_missing_manifest_and_payload_repaired(self):
        meta,pack=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/"31.3";target.mkdir()
            cancel=threading.Event()
            fetch=lambda name,size:pack
            self.assertEqual(g.install(meta,cancel,fetch=fetch,root=root),target)
            (target/"manifest.json").unlink()
            (target/"manifest.json").mkdir()
            g.install(meta,cancel,fetch=fetch,root=root)
            self.assertTrue((target/"manifest.json").is_file())
            (target/"es/test.mp4").unlink()
            g.install(meta,cancel,fetch=fetch,root=root)
            self.assertTrue((target/"es/test.mp4").is_file())
            g.install(meta,cancel,fetch=lambda *_:self.fail("unnecessary download"),root=root)
    def test_lock_wait_and_cancel(self):
        meta,pack=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cancel=threading.Event();result=[]
            def worker():
                try:result.append(g.install(meta,cancel,fetch=lambda *_:pack,root=root))
                except Exception as exc:result.append(exc)
            with lock(root):
                t=threading.Thread(target=worker);t.start()
                time.sleep(.3);self.assertTrue(t.is_alive());cancel.set()
                t.join(2);self.assertFalse(t.is_alive());self.assertIsInstance(result[0],InterruptedError)
            result.clear();cancel.clear()
            with lock(root):
                t=threading.Thread(target=worker);t.start();time.sleep(.3)
                self.assertTrue(t.is_alive())
            t.join(3);self.assertFalse(t.is_alive());self.assertEqual(result,[root/"31.3"])
    def test_corruption_does_not_replace_cache(self):
        meta,pack=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/"31.3";target.mkdir()
            marker=target/"old";marker.write_bytes(b"previous")
            with self.assertRaises(ValueError):
                g.install(meta,threading.Event(),fetch=lambda *_:b"bad",root=root)
            self.assertEqual(marker.read_bytes(),b"previous")
    def test_update_cancel_preserves_previous_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"workspace/ui.py";path.parent.mkdir();path.write_bytes(b"old")
            body=b"new";version=b'{"version":"31.3.2"}\n'
            entries=tuple(update.Entry(name,hashlib.sha256(data).hexdigest(),len(data))
                          for name,data in (("workspace/ui.py",body),(update.VERSION,version)))
            plan=update.Plan("31.3.2",entries,(update.digest(path),None),entries)
            cancel=threading.Event()
            def download(name,limit):
                cancel.set()
                return body
            with self.assertRaises(InterruptedError):
                update.apply(root,plan,download,cancel=cancel)
            self.assertEqual(path.read_bytes(),b"old")
            self.assertFalse((root/update.VERSION).exists())
            self.assertFalse((root/".dvisual-update/pending").exists())
    def test_camera_stop_does_not_wait_for_driver(self):
        try:
            from mocap_core.face_mapping.perception import Camera
        except ImportError as exc:
            self.skipTest(str(exc))
        stop=threading.Event();release=threading.Event()
        cam=Camera.__new__(Camera);cam.stop=stop
        cam.thread=threading.Thread(target=lambda:release.wait(5),daemon=True)
        cam.thread.start()
        try:
            start=time.monotonic()
            self.assertFalse(cam.close(wait=False))
            self.assertTrue(stop.is_set())
            self.assertLess(time.monotonic()-start,.3)
        finally:
            release.set();cam.thread.join(1)
    def test_audio_rapid_restart_never_opens_two_devices(self):
        from workspace import guide_player as player
        audio=player.Audio()
        entered=threading.Event();release=threading.Event();calls=[]
        def native(pcm,event):
            calls.append(event)
            entered.set();release.wait(4)
        data=player.Decoded(b"",b"x"*player.RATE*4)
        with patch.object(player,"native_audio",native):
            try:
                audio.play(data,0);self.assertTrue(entered.wait(1))
                audio.play(data,0);audio.thread.join(2)
                audio.play(data,0);audio.thread.join(2)
                self.assertEqual(len(calls),1)
            finally:
                audio.stop();release.set()
        # First blocked worker is released; a new play can own the device.
    def test_probe_cancellation(self):
        cancel=threading.Event();timer=threading.Timer(.25,cancel.set)
        timer.start();start=time.monotonic()
        try:
            with self.assertRaises(InterruptedError):
                dm.probe_process([sys.executable,"-c","import time;time.sleep(30)"],cancel,timeout=10)
        finally:timer.cancel()
        self.assertLess(time.monotonic()-start,3)
    def test_probe_timeout_and_success(self):
        event=threading.Event()
        with self.assertRaises(subprocess.TimeoutExpired):
            dm.probe_process([sys.executable,"-c","import time;time.sleep(20)"],event,timeout=.3)
        result=dm.probe_process([sys.executable,"-c","print('ok')"],event,timeout=3,stdout=subprocess.PIPE)
        self.assertEqual(result.returncode,0);self.assertEqual(result.stdout.strip(),b"ok")

if __name__=="__main__":unittest.main()
