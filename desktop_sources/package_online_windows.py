"""Build the GUI Windows x64 online installer from source without third-party binaries."""
import argparse,hashlib,json,os,re,shutil,subprocess,sys,tempfile,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent;APP=ROOT/'DVisualStudio_PORTABLE';SRC=ROOT/'desktop_sources'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path);a=p.parse_args();out=a.output.resolve()
    if out.exists():p.error('Output must be new')
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp);app=stage/APP.name
        skip=shutil.ignore_patterns('runtime','runtime.zip','wheelhouse','__pycache__','.pytest_cache','.venv','logs','RUNTIME_SHA256.txt','SUITE_MANIFEST.json','*.exe','*.dll','*.pyd','*.pyc','*.log','*.tmp','*.bak')
        shutil.copytree(APP,app,ignore=skip);shutil.copytree(SRC,stage/'desktop_sources',ignore=skip)
        scripts=stage/'desktop_sources'
        subprocess.run([sys.executable,str(scripts/'build_app_launchers.py')],check=True,cwd=stage)
        files={p.relative_to(app).as_posix():p for p in sorted(app.rglob('*')) if p.is_file()}
        for p in (ROOT/'LICENSES').rglob('*'):
            if p.is_file():files[p.relative_to(ROOT).as_posix()]=p
        for n in ('LICENSE','LICENSE_SCOPE.md','ASSET_ATTRIBUTIONS.md','THIRD_PARTY_NOTICES.md'):files[n]=ROOT/n
        payload=stage/'DVisualStudio_payload.zip'
        with zipfile.ZipFile(payload,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for n,p in sorted(files.items()):z.write(p,n)
            z.writestr('SUITE_MANIFEST.json',json.dumps({n:sha(p) for n,p in sorted(files.items())},ensure_ascii=False,indent=2)+'\n')
        setup=scripts/'setup.ps1'
        setup.write_text(re.sub(r"(?m)^\$expected='[a-f0-9]{64}'",f"$expected='{sha(payload)}'",(scripts/'setup_online.ps1').read_text()),encoding='utf8')
        launch=scripts/'launch_setup.ps1'
        launch.write_text(re.sub(r"(?<=\$actual -ne ')[a-f0-9]{64}",sha(setup),launch.read_text()).replace("'Alpha_0.27'","'Alpha_0.27_Open'").replace('logs/setup-0.27.log','logs/setup-0.27-online.log'),encoding='utf8')
        subprocess.run([sys.executable,str(scripts/'build_setup.py')],check=True,cwd=stage)
        # Includes only installer resources required at runtime, plus notices; full corresponding app/build sources in repo tag.
        names=[stage/'DVisualEngine_Setup.exe',payload,setup,launch,*[p for p in (scripts/'branding').iterdir() if p.is_file()]]
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for p in names:z.write(p,p.relative_to(stage).as_posix())
            z.writestr('SHA256SUMS.txt',''.join(f'{sha(p)}  {p.relative_to(stage).as_posix()}\n' for p in names))
        print('Built candidate',out,len(files),'app files',sha(out))
if __name__=='__main__':main()
