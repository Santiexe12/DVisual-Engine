"""Build a small Linux GUI bootstrap .deb (only project source and native launcher)."""
import argparse,json,shutil,subprocess
from pathlib import Path
from package_linux import ROOT,SRC,copy_app,sha,md5
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('stage',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    stage,out=a.stage.resolve(),a.output.resolve()
    if stage.exists() or out.exists():p.error('Output and stage must be new')
    dist=stage/'opt/dvisual-studio';dist.parent.mkdir(parents=True);copy_app(dist)
    subprocess.run(['gcc','-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIE','-pie','-Wl,-z,relro,-z,now',str(SRC/'launcher.c'),'-o',str(dist/'DVisualStudio')],check=True)
    files={p.relative_to(dist).as_posix():sha(p) for p in sorted(dist.rglob('*')) if p.is_file()}
    (dist/'SUITE_MANIFEST.json').write_text(json.dumps(files,indent=2)+'\n')
    (dist/'APP_SHA256.txt').write_text(''.join(f'{h}  {n}\n' for n,h in files.items())+f"{sha(dist/'SUITE_MANIFEST.json')}  SUITE_MANIFEST.json\n")
    share=stage/'usr/share';apps=share/'applications';apps.mkdir(parents=True)
    shutil.copy2(dist/'desktop/io.dvisual.Studio.desktop',apps/'io.dvisual.Studio.desktop')
    icons=share/'icons/hicolor/128x128/apps';icons.mkdir(parents=True);shutil.copy2(dist/'desktop/DVisual_Logo_128.png',icons/'io.dvisual.Studio.png')
    binroot=stage/'usr/bin';binroot.mkdir(parents=True)
    lock=json.loads((dist/'desktop/online-linux.json').read_text());native=lock['native'][0]
    s=(SRC/'online_start.sh').read_text()
    for k,v in native.items():s=s.replace('@PYTHON_'+k.upper()+'@',str(v))
    if "@PYTHON_" in s:raise ValueError("Unresolved native artifact field")
    (binroot/'dvisual-studio').write_text(s);(binroot/'dvisual-studio').chmod(0o755)
    doc=share/'doc/dvisual-studio';doc.mkdir(parents=True)
    shutil.copy2(ROOT/'LICENSE',doc/'copyright')
    deb=stage/'DEBIAN';deb.mkdir()
    kib=sum(p.stat().st_size for p in stage.rglob('*') if p.is_file())//1024
    (deb/'control').write_text('Package: dvisual-studio\nVersion: 1:0.31.0~beta1\nArchitecture: amd64\nSection: graphics\nPriority: optional\nMaintainer: DVisual Engine\nInstalled-Size: '+str(kib)+'\nDepends: '+(SRC/'depends.txt').read_text().strip()+', curl, ca-certificates, util-linux\nDescription: Modular game-development toolkit (Beta, online preparation)\n Local creative tools; downloads verified upstream dependencies on first launch.\n')
    (deb/'md5sums').write_text(''.join(f'{md5(p)}  {p.relative_to(stage).as_posix()}\n' for p in sorted(stage.rglob('*')) if p.is_file() and not p.is_relative_to(deb)))
    out.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run(['dpkg-deb','--build','--root-owner-group','-Zxz','-z3','--threads-max=2',str(stage),str(out)],check=True)
    print('Built',out,len(files),'app files',sha(out))
if __name__=='__main__':main()
