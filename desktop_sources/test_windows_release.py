"""Native Windows validation of the installer icon, shortcuts and progress handling."""
import ctypes as c
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

def test_progress(runtime_prepare, folder):
    status = folder/".prepare-status"
    assert runtime_prepare.publish_status(status, "before")
    original = os.replace
    attempts = []
    def transient(src,dst):
        attempts.append(1)
        if len(attempts) < 3:
            raise PermissionError("simulated temporary sharing violation")
        original(src,dst)
    with patch.object(runtime_prepare.os, "replace", side_effect=transient):
        assert runtime_prepare.publish_status(status, "after transient lock")
    assert len(attempts) == 3
    assert status.read_text() == "after transient lock"

    # Hold an actual Windows handle without FILE_SHARE_DELETE.
    create = c.WinDLL("kernel32",use_last_error=True).CreateFileW
    create.argtypes = [c.c_wchar_p,c.c_uint32,c.c_uint32,c.c_void_p,c.c_uint32,c.c_uint32,c.c_void_p]
    create.restype = c.c_void_p
    close = c.WinDLL("kernel32",use_last_error=True).CloseHandle
    close.argtypes = [c.c_void_p]; close.restype = c.c_int
    handle = create(str(status),0x80000000,3,None,3,0x80,None)
    assert handle not in (None,c.c_void_p(-1).value),c.get_last_error()
    try:
        assert runtime_prepare.publish_status(status, "blocked") is False
        assert status.read_text() == "after transient lock"
    finally:
        assert close(handle)
    assert runtime_prepare.publish_status(status, "recovered")
    assert status.read_text()=="recovered"
    assert not status.with_suffix(".tmp").exists()
    print("PASS: progress recovers from a real Windows sharing violation")

def main():
    assert sys.platform=="win32", "This regression must run on native Windows"
    with tempfile.TemporaryDirectory(prefix="DVisual prueba ") as temp:
        folder=Path(temp)
        with zipfile.ZipFile(sys.argv[1]) as installer:
            setup=folder/"DVisualEngine_Setup.exe"
            setup.write_bytes(installer.read(setup.name))
            app=folder/"app";app.mkdir()
            with zipfile.ZipFile(io.BytesIO(installer.read("Installer_Files/DVisualStudio_payload.zip"))) as payload:
                payload.extractall(app)
        sys.path.insert(0,str(app))
        from desktop import win_identity, runtime_prepare
        win_identity.verify_executable_icon(setup)
        for name in ("DVisualStudio.exe","DVisualStudio_Clasico.exe","Activar_Qt.exe"):
            win_identity.verify_executable_icon(app/name)
        win_identity.verify_display_resource(app)
        shortcut=folder/"DVisual Engine prueba á.lnk"
        win_identity.create_shortcut(shortcut,app)
        win_identity.verify_shortcut(shortcut,app)
        print("PASS: native ExtractIconExW, SHLoadIndirectString and shortcut verification")
        test_progress(runtime_prepare, folder)

if __name__=="__main__":
    main()
