"""Build Beta 0.31.0 candidate installers, clean combined ZIP and corresponding source."""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "DVisual-Engine-Beta-0.31.0"
WIN = PREFIX + "-Windows-x64.zip"
DEB = PREFIX + "-Linux-amd64.deb"
ALL = PREFIX + "-Complete.zip"
SOURCE = PREFIX + ".zip"
TAG_URL = "https://github.com/Santiexe12/DVisual-Engine/tree/v0.31.0-beta"
READ_ME = """D’Visual Engine — Beta 0.31.0 / Face Map (FF1–FF5)
Edición experimental / Experimental edition
========================================================
Windows 10/11 x64: extrae TODO el ZIP y abre DVisualEngine_Setup.exe.
Deja Installer_Files junto al EXE. El EXE no tiene firma digital.
Linux amd64: abre el archivo .deb con tu gestor de paquetes (Ubuntu 24.04 / Mint 22).
Los instaladores necesitan Internet para preparar el entorno privado inicial.
Deja al menos 3 GB libres. No requieren instalar Python global.
Conserva tus proyectos y cierra los estudios antes de actualizar.
Esta es una versión experimental, con comprobaciones nativas de Windows; pendiente de instalación física y captura real.
Docs/ contiene las guías, especificaciones e informes.
Licenses/ contiene la licencia GPL-3.0-or-later y los avisos de terceros.
Los avisos de cada módulo se conservan también dentro del instalador.
Fuentes correspondientes: """ + TAG_URL + """

English: extract the full ZIP, run the root Setup EXE (Windows x64)
or open the DEB in your graphical package manager (Linux amd64).
First setup requires Internet; Windows EXE is unsigned. Pre-release candidate.
"""

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def write_tree(z, folder, prefix):
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            z.write(p, prefix + "/" + p.relative_to(folder).as_posix())

def docs_and_licenses(z):
    z.writestr("LEEME.txt", READ_ME)
    write_tree(z, ROOT / "docs", "Docs/Technical/docs")
    for name in ("README.md", "README.en.md", "FACE_MAP.md", "CHANGELOG.md",
                 "CONTRIBUTING.md", "SECURITY.md", "SUPPORT.md"):
        z.write(ROOT/name, "Docs/Technical/" + name)
    z.write(ROOT/"desktop_sources/README_SETUP.md", "Docs/Setup/README_SETUP.md")
    for name in ("LICENSE", "LICENSE_SCOPE.md", "ASSET_ATTRIBUTIONS.md", "THIRD_PARTY_NOTICES.md"):
        z.write(ROOT/name, "Licenses/" + name)
    write_tree(z, ROOT/"LICENSES", "Licenses/Original_notices")
    # Keep complete nested component notice files in the installed payload as well.
    app = ROOT/"DVisualStudio_PORTABLE"
    for p in sorted(app.rglob("*")):
        if p.is_file() and (any(x.lower() in {"licenses","licencias","third_party_licenses"} for x in p.relative_to(app).parts[:-1])
                            or re.match(r"(?i)^(LICENSE|LICENCIA|LICENCIAS|THIRD_PARTY|COPYING|NOTICE|CREDITS|POCKET_TTS_LICENSE)",p.name)):
            z.write(p, "Licenses/Components/" + p.relative_to(app).as_posix())

def zip_installers(raw_win, win, deb, complete):
    with zipfile.ZipFile(raw_win) as src:
        for dest, include_deb in ((win,False),(complete,True)):
            with zipfile.ZipFile(dest,"w",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
                for n in src.namelist(): z.writestr(n, src.read(n))
                if include_deb: z.write(deb, deb.name)
                docs_and_licenses(z)

def verify_embedded_icon(executable, ico):
    count = struct.unpack_from("<H", ico, 4)[0]
    assert count == 7
    for i in range(count):
        w,h,_,_,planes,bpp,size,offset = struct.unpack_from("<BBBBHHII", ico, 6 + 16*i)
        assert planes == 1 and bpp == 32
        img = ico[offset:offset+size]
        if w:
            assert struct.unpack_from("<IiiHH",img) == (40,w,h*2,1,32)
            assert len(img) == 40+w*h*4+((w+31)//32)*4*h
        else:
            assert img.startswith(b"\x89PNG\r\n\x1a\n")
        assert img in executable, "Missing icon image in PE resources"

def verify(out):
    branding = ROOT/"desktop_sources/branding"
    ico = (branding/"DVisual.ico").read_bytes()
    png = (branding/"DVisual_Logo_128.png").read_bytes()
    expected = ("face_map_studio.py","workspace/face_map.py",
                "multicam_mocap_core/src/mocap_core/face_mapping/hm08.json",
                "multicam_mocap_core/src/mocap_core/face_mapping/ui.py",
                "multicam_mocap_core/src/mocap_core/face_mapping/performance.py")
    with zipfile.ZipFile(out/WIN) as z:
        assert z.testzip() is None
        assert z.read("DVisualEngine_Setup.exe")[:2]==b"MZ"
        assert z.read("Installer_Files/branding/DVisual.ico")==ico
        verify_embedded_icon(z.read("DVisualEngine_Setup.exe"),ico)
        names=z.namelist()
        assert "Licenses/LICENSE" in names and "Docs/Technical/FACE_MAP.md" in names
        assert set(n.split("/")[0] for n in names)=={"DVisualEngine_Setup.exe","Installer_Files","Licenses","Docs","LEEME.txt"}
        for line in z.read("Installer_Files/SHA256SUMS.txt").decode().splitlines():
            h,n=line.split("  ",1)
            assert hashlib.sha256(z.read(n)).hexdigest()==h,n
        setup=z.read("Installer_Files/setup.ps1")
        launch=z.read("Installer_Files/launch_setup.ps1")
        payload=z.read("Installer_Files/DVisualStudio_payload.zip")
        assert hashlib.sha256(payload).hexdigest().encode() in setup
        assert hashlib.sha256(setup).hexdigest().encode() in launch
        assert b"Beta_0.31.0_Open" in setup and b"Installer_Files/DVisualStudio_payload.zip" in setup
        with zipfile.ZipFile(io.BytesIO(payload)) as p:
            m=json.loads(p.read("SUITE_MANIFEST.json"))
            assert all(n in m for n in expected)
            assert all(hashlib.sha256(p.read(n)).hexdigest()==h for n,h in m.items())
            assert b"Beta 0.31.0" in p.read("workspace/ui.py")
            assert p.read("desktop/DVisual.ico")==ico
            assert p.read("desktop/DVisual_Logo_128.png")==png
            for exe in ("DVisualStudio.exe","DVisualStudio_Clasico.exe","Activar_Qt.exe"):
                verify_embedded_icon(p.read(exe),ico)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["dpkg-deb","-x",str(out/DEB),tmp],check=True)
        assert subprocess.check_output(["dpkg-deb","-f",str(out/DEB),"Version"],text=True).strip()=="1:0.31.0~beta1"
        app=Path(tmp)/"opt/dvisual-studio"
        m=json.loads((app/"SUITE_MANIFEST.json").read_text())
        assert all(n in m for n in expected)
        assert all(sha(app/n)==h for n,h in m.items())
        assert (app/"DVisualStudio").read_bytes()[:4]==b"\x7fELF"
        assert (app/"desktop/DVisual.ico").read_bytes()==ico
        assert (Path(tmp)/"usr/share/icons/hicolor/128x128/apps/io.dvisual.Studio.png").read_bytes()==png
        assert b"0.31.0-$hash" in (Path(tmp)/"usr/bin/dvisual-studio").read_bytes()
    with zipfile.ZipFile(out/ALL) as z:
        assert z.testzip() is None
        assert hashlib.sha256(z.read(DEB)).hexdigest()==sha(out/DEB)
        assert "DVisualEngine_Setup.exe" in z.namelist()
    with zipfile.ZipFile(out/SOURCE) as z:
        assert z.testzip() is None
        assert any(n.endswith("/desktop_sources/package_beta_031.py") for n in z.namelist())
        assert any(n.endswith("/LICENSE") for n in z.namelist())
    print("Verified manifests, original logo in all PE resources and Linux desktop integration, root layout, licenses, FF1–FF5 and package version")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--allow-unvalidated",action="store_true",help="Only for local candidate with no PowerShell parser; never use in publication workflow")
    args=p.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        run=lambda name,*a:subprocess.run([sys.executable,str(ROOT/"desktop_sources"/name),*map(str,a)],check=True)
        raw=tmp/"win.zip"
        run("package_online_windows.py",raw,*(["--allow-unvalidated"] if args.allow_unvalidated else []))
        run("package_online_linux.py",tmp/"deb-stage",out/DEB)
        zip_installers(raw,out/WIN,out/DEB,out/ALL)
    subprocess.run(["git","archive","--format=zip","--prefix=DVisual-Engine-Beta-0.31.0/","-o",str(out/SOURCE),"HEAD"],cwd=ROOT,check=True)
    verify(out)
    (out/"SHA256SUMS.txt").write_text("".join(f"{sha(out/n)}  {n}\n" for n in (WIN,DEB,ALL,SOURCE)),encoding="ascii")
if __name__=="__main__":main()
