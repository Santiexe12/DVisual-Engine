"""Rebuild the private Windows package with the exact existing runtime; no downloads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / 'DVisualStudio_PORTABLE'
SRC = ROOT / 'desktop_sources'

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runtime', type=Path, help='Existing runtime.zip, or DVisualStudio_payload.zip containing it')
    parser.add_argument('destination', type=Path, help='New, nonexistent output directory')
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination.exists():
        parser.error('Destination must not exist')
    runtime_input = args.runtime.resolve()
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        runtime = stage / 'runtime.zip'
        with zipfile.ZipFile(runtime_input) as z:
            if 'runtime.zip' in z.namelist():
                with z.open('runtime.zip') as a, runtime.open('wb') as b:
                    shutil.copyfileobj(a, b)
            else:
                shutil.copyfile(runtime_input, runtime)
        inventory = {line[66:]: line[:64] for line in (APP/'RUNTIME_SHA256.txt').read_text().splitlines()}
        with zipfile.ZipFile(runtime) as z:
            if set(z.namelist()) != set(inventory) or len(z.namelist()) != len(inventory):
                raise ValueError('Runtime inventory differs')
            for name, expected in inventory.items():
                with z.open(name) as f:
                    if hashlib.file_digest(f,'sha256').hexdigest() != expected:
                        raise ValueError('Runtime hash differs: '+name)
        files = {}
        for p in sorted(APP.rglob('*')):
            rel = p.relative_to(APP)
            if (not p.is_file() or p.name == 'SUITE_MANIFEST.json' or
                any(x in {'runtime','wheelhouse','__pycache__','.pytest_cache','.venv','logs'} for x in rel.parts) or
                p.suffix in {'.pyc','.log','.tmp','.bak'} or 'BOOKMARK' in p.name.upper()):
                continue
            files[rel.as_posix()] = p
        for name in ('DVisualStudio.exe','DVisualStudio_Clasico.exe','Activar_Qt.exe'):
            if name not in files: raise ValueError('Missing local launcher: '+name)
        for p in sorted((ROOT/'LICENSES').rglob('*')):
            if p.is_file(): files[p.relative_to(ROOT).as_posix()] = p
        for name in ('ASSET_ATTRIBUTIONS.md','THIRD_PARTY_NOTICES.md'): files[name] = ROOT/name
        # Preserve an explicitly authorized suite license when provided; no automatic grant.
        for name in ('LICENSE','LICENSE_SCOPE.md'):
            if (ROOT/name).is_file(): files[name] = ROOT/name
        staging = stage/'distribution'
        staging.mkdir()
        shutil.copytree(SRC, staging/'desktop_sources',ignore=shutil.ignore_patterns('__pycache__'))
        (staging/'DVisualStudio_PORTABLE/desktop').mkdir(parents=True)
        shutil.copy2(APP/'desktop/DVisual.ico',staging/'DVisualStudio_PORTABLE/desktop/DVisual.ico')
        payload = staging/'DVisualStudio_payload.zip'
        with zipfile.ZipFile(payload,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for k,p in sorted(files.items()):z.write(p,k)
            z.writestr('SUITE_MANIFEST.json',json.dumps({k:sha(p) for k,p in sorted(files.items())},ensure_ascii=False,indent=2)+'\n')
            z.write(runtime,'runtime.zip',compress_type=zipfile.ZIP_STORED)
        scripts = staging/'desktop_sources'
        setup=scripts/'setup.ps1'
        setup.write_text(re.sub(r"(?m)^\$expected='[a-f0-9]{64}'",f"$expected='{sha(payload)}'",setup.read_text(encoding='utf8')),encoding='utf8')
        launcher=scripts/'launch_setup.ps1'
        launcher.write_text(re.sub(r"(?<=\$actual -ne ')[a-f0-9]{64}",sha(setup),launcher.read_text(encoding='utf8')),encoding='utf8')
        subprocess.run([sys.executable,str(scripts/'build_setup.py')],cwd=staging,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'),check=True)
        destination.mkdir(parents=True)
        (destination/'desktop_sources').mkdir()
        for n in ('setup.ps1','launch_setup.ps1'):shutil.copy2(scripts/n,destination/'desktop_sources'/n)
        for n in ('DVisualStudio_payload.zip','DVisualEngine_Setup.exe'):shutil.copy2(staging/n,destination/n)
        (destination/'SHA256SUMS.txt').write_text(''.join(f'{sha(p)}  {p.relative_to(destination).as_posix()}\n' for p in sorted(destination.rglob('*')) if p.is_file()),encoding='utf8')
    print('Private package built. Test on Windows before distribution:',destination)

if __name__=='__main__': main()
