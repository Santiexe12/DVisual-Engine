"""Build a native Ubuntu 24.04/Mint 22 .deb from verified local upstream archives.
Developer-only build; end users install graphically and do not run Python or pip.
"""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
SRC=ROOT/"desktop_sources/linux"
APP=ROOT/"DVisualStudio_PORTABLE"
LOCK=json.loads((SRC/"runtime-lock.json").read_text())

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def md5(p):
    with p.open("rb") as f:return hashlib.file_digest(f,lambda:hashlib.md5(usedforsecurity=False)).hexdigest()
def verify(p,item):
    if not p.is_file() or p.stat().st_size!=item["size"] or sha(p)!=item["sha256"]:
        raise ValueError("Invalid or missing build input: "+str(p))
def extract(archive,output):
    output.mkdir(parents=True,exist_ok=True)
    with tarfile.open(archive) as t:t.extractall(output,filter="data")
def copy_app(dest):
    # Platform-specific binaries, runtime and generated manifests are not shared source.
    def ignored(path,names):
        return [n for n in names if n in {"runtime","wheelhouse","SUITE_MANIFEST.json","RUNTIME_SHA256.txt","__pycache__",".pytest_cache",".venv","logs"} or Path(n).suffix.lower() in {".exe",".bat",".ps1",".pyc",".log",".tmp",".bak"}]
    shutil.copytree(APP,dest,ignore=ignored)
    shutil.copytree(ROOT/"LICENSES",dest/"LICENSES")
    for n in ("ASSET_ATTRIBUTIONS.md","THIRD_PARTY_NOTICES.md"):shutil.copy2(ROOT/n,dest/n)
    # Preserve the suite grant if the owner later authorizes it. Do not generate one.
    for n in ("LICENSE","LICENSE_SCOPE.md"):
        if (ROOT/n).is_file():shutil.copy2(ROOT/n,dest/n)
def inventory(path,base):
    result={}
    for p in sorted(path.rglob("*")):
        if not p.is_file():continue
        if not p.resolve().is_relative_to(path.resolve()):raise ValueError("External symlink: "+str(p))
        result[p.relative_to(base).as_posix()]=sha(p)
    return result
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("inputs",type=Path,help="Directory containing python.tar.gz, ffmpeg.tar.xz, wheels/ and torch/")
    ap.add_argument("stage",type=Path,help="New empty staging directory")
    ap.add_argument("output",type=Path,help="New .deb path")
    ap.add_argument("--prepared-runtime",type=Path,help="Optional already installed runtime built from the exact locked inputs (verify metadata)")
    a=ap.parse_args()
    inputs,stage,out=a.inputs.resolve(),a.stage.resolve(),a.output.resolve()
    if stage.exists() or out.exists():ap.error("Stage and output must be new")
    native=LOCK["native"]
    verify(inputs/"python.tar.gz",native[0]);verify(inputs/"ffmpeg.tar.xz",native[1])
    for wheel in LOCK["wheels"]:
        folder="torch" if wheel["name"].lower()=="torch" else "wheels"
        verify(inputs/folder/wheel["filename"],wheel)
    dist=stage/"opt/dvisual-studio";dist.parent.mkdir(parents=True)
    copy_app(dist)
    runtime=dist/"runtime"
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        if a.prepared_runtime:
            # The offline installer has already run; link regular files where possible to avoid another GiB of I/O.
            def link(src,dst):
                try:os.link(src,dst)
                except OSError:shutil.copy2(src,dst)
                return dst
            shutil.copytree(a.prepared_runtime.resolve(),runtime,symlinks=True,copy_function=link)
        else:
            extract(inputs/"python.tar.gz",tmp/"python")
            shutil.move(tmp/"python/python",runtime)
            subprocess.run([str(runtime/"bin/python3.11"),"-m","pip","--disable-pip-version-check","install","--no-index",
                            "--find-links",str(inputs/"wheels"),"--find-links",str(inputs/"torch"),
                            "--require-hashes","--no-deps","--no-compile","-r",str(SRC/"requirements-linux.lock")],check=True)
        # Ensure all exact distributions are present without relying on the global Python.
        py=runtime/"bin/python3.11"
        code="import importlib.metadata as m,json;print(json.dumps({x['name']:m.version(x['name']) for x in json.loads("+repr(json.dumps(LOCK["wheels"]))+ ")}))"
        versions=json.loads(subprocess.check_output([str(py),"-I","-B","-c",code],text=True))
        assert versions=={x["name"]:x["version"] for x in LOCK["wheels"]}
        subprocess.run([str(py),"-I","-B","-m","pip","check"],check=True)
        extract(inputs/"ffmpeg.tar.xz",tmp/"ffmpeg")
        ff=next((tmp/"ffmpeg").iterdir())
        media=runtime/"media";media.mkdir()
        for n in ("bin","lib"):shutil.copytree(ff/n,media/n,symlinks=True)
        shutil.copy2(ff/"LICENSE.txt",media/"LICENSE.txt")
        (media/"BUILD_CONFIGURATION.txt").write_bytes(subprocess.check_output([str(media/"bin/ffmpeg"),"-version"]))
    # Pip scripts have absolute shebangs from development installation. The application calls
    # its interpreter directly; make the optional user-facing scripts relocate with the package.
    # Do NOT edit hardlinked inputs in place: create a fresh file on replacement.
    for p in (runtime/"bin").iterdir():
        if p.is_file() and not p.is_symlink():
            with p.open("rb") as f:line=f.readline(4096)
            if line.startswith(b"#!") and b"python" in line and (b"/workspace/" in line or b"/tmp/" in line):
                # These generated convenience scripts are not used by the runtime.
                p.unlink()
    (runtime/"BUNDLE.json").write_text(json.dumps(LOCK,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    # Keep licenses and package metadata; exclude only automatically generated bytecode.
    for p in list(runtime.rglob("__pycache__")):
        if p.is_dir() and not p.is_symlink():shutil.rmtree(p)
    subprocess.run(["gcc","-std=c11","-Wall","-Wextra","-Werror","-O2","-fPIE","-pie","-Wl,-z,relro,-z,now",str(SRC/"launcher.c"),"-o",str(dist/"DVisualStudio")],check=True)
    inv=inventory(runtime,dist)
    (dist/"RUNTIME_SHA256.txt").write_text("".join(f"{h}  {n}\n" for n,h in inv.items()),encoding="utf8")
    appfiles={}
    for p in sorted(dist.rglob("*")):
        if p.is_file() and not p.is_relative_to(runtime) and p.name!="SUITE_MANIFEST.json":appfiles[p.relative_to(dist).as_posix()]=sha(p)
    (dist/"SUITE_MANIFEST.json").write_text(json.dumps(appfiles,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    # Integration installed by dpkg, not scripts modifying an arbitrary user's home.
    share=stage/"usr/share";apps=share/"applications";apps.mkdir(parents=True)
    shutil.copy2(dist/"desktop/io.dvisual.Studio.desktop",apps/"io.dvisual.Studio.desktop")
    icons=share/"icons/hicolor/128x128/apps";icons.mkdir(parents=True)
    shutil.copy2(dist/"desktop/DVisual_Logo_128.png",icons/"io.dvisual.Studio.png")
    binroot=stage/"usr/bin";binroot.mkdir(parents=True)
    (binroot/"dvisual-studio").symlink_to("/opt/dvisual-studio/DVisualStudio")
    doc=share/"doc/dvisual-studio";doc.mkdir(parents=True)
    shutil.copy2(ROOT/"THIRD_PARTY_NOTICES.md",doc/"copyright")
    deb=stage/"DEBIAN";deb.mkdir()
    kib=sum(p.stat().st_size for p in stage.rglob("*") if p.is_file() and not p.is_symlink())//1024
    (deb/"control").write_text("Package: dvisual-studio\nVersion: 0.24~alpha1\nArchitecture: amd64\nSection: graphics\nPriority: optional\nMaintainer: DVisual Studio\nInstalled-Size: "+str(kib)+"\nDepends: "+(SRC/"depends.txt").read_text().strip()+"\nDescription: Modular game-development toolkit (Alpha)\n Local creative tools with a private CPython and Qt runtime.\n",encoding="utf8")
    # md5sums is Debian package format metadata; SHA256 manifests above are authoritative.
    (deb/"md5sums").write_text("".join(f"{md5(p)}  {p.relative_to(stage).as_posix()}\n" for p in sorted(stage.rglob("*")) if p.is_file() and not p.is_symlink() and not p.is_relative_to(deb)),encoding="utf8")
    out.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run(["dpkg-deb","--build","--root-owner-group","-Zxz","-z3","--threads-max=2",str(stage),str(out)],check=True)
    print("Built",out,"app",len(appfiles),"runtime",len(inv),"SHA256",sha(out))

if __name__=="__main__":main()
