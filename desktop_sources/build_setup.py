"""Build the silent Windows GUI launcher and independently runnable batch installers."""
import argparse
import base64
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from make_exe import build

root = Path(__file__).resolve().parent.parent
sources = root / 'desktop_sources'
source = sources / 'setup.ps1'
launcher = sources / 'launch_setup.ps1'
launcher_hash = hashlib.sha256(launcher.read_bytes()).hexdigest()


def wrapper(console=False, diagnostic=False, resource_dir="desktop_sources"):
    """Use the same integrity-checked launcher for EXE and each BAT."""
    mode = '$true' if console else '$false'
    diag = '$true' if diagnostic else '$false'
    return f"""$ErrorActionPreference='Stop'
$console={mode}
$diagnosticMode={diag}
$log=Join-Path ([IO.Path]::GetTempPath()) 'DVisualStudio_Setup_startup.log'
function Log([string]$s){{try{{Add-Content -LiteralPath $log -Encoding UTF8 -Value ("{{0:yyyy-MM-dd HH:mm:ss}} {{1}}" -f [DateTime]::Now,$s)}}catch{{}}}}
try{{
 Log 'Bootstrap started.'
 Write-Host 'DVisual Engine Setup - iniciando / starting...'
 $p=Join-Path (Get-Location).ProviderPath '{resource_dir}/launch_setup.ps1'
 $b=[IO.File]::ReadAllBytes($p)
 $s=[Security.Cryptography.SHA256]::Create()
 try{{$h=[BitConverter]::ToString($s.ComputeHash($b)).Replace('-','').ToLowerInvariant()}}finally{{$s.Dispose()}}
 if($h -ne '{launcher_hash}'){{throw 'El lanzador no corresponde al paquete. Extrae el ZIP completo. / Launcher mismatch. Extract the complete ZIP.'}}
 $run=[ScriptBlock]::Create([Text.Encoding]::UTF8.GetString($b))
 if($console){{& $run -ConsoleMode}}else{{
  try{{& $run}}catch{{
   Log ('GUI: '+($_ | Out-String))
   Write-Host ('No se pudo abrir el asistente / Could not open setup: '+$_.Exception.Message)
   Write-Host 'Abre el registro de error / Open the error log.'
   if($diagnosticMode){{& $run -ConsoleMode}}else{{throw}}
  }}
 }}
}}catch{{
 $diagnostic=($_ | Out-String)
 Log ('ERROR: '+$diagnostic)
 [Console]::Error.WriteLine($diagnostic)
 try{{Add-Type -AssemblyName System.Windows.Forms;[void][Windows.Forms.MessageBox]::Show($_.Exception.Message+"
Registro / Log: "+$log,'DVisual Engine Setup')}}catch{{}}
 Write-Host ('Registro / Log: '+$log)
 exit 1
}}"""


def encoded(s):
    return base64.b64encode(s.encode('utf-16le')).decode('ascii')


def bat(name, console):
    args = "-NoLogo -NoProfile -STA -EncodedCommand " + encoded(wrapper(console, diagnostic=not console))
    # cmd.exe has an 8191-character line limit.
    assert len(args) < 7500
    content = (
        '@echo off\r\nsetlocal\r\n'
        'pushd "%~dp0" || (echo No se puede acceder a la carpeta del ZIP / Cannot access ZIP folder.& pause & exit /b 1)\r\n'
        'echo DVisual Engine Setup\r\n'
        '"%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" ' + args + '\r\n'
        'set "DV_RESULT=%ERRORLEVEL%"\r\npopd\r\n'
        'if not "%DV_RESULT%"=="0" echo Error de instalacion / Setup error: %DV_RESULT%\r\n'
        'echo Registro / Log: %TEMP%\\DVisualStudio_Setup_startup.log\r\n'
        'pause\r\nexit /b %DV_RESULT%\r\n'
    )
    (root / name).write_bytes(content.encode('ascii'))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--online-layout", action="store_true")
    parser.add_argument("--allow-unvalidated", action="store_true", help="Local candidate only: build if PowerShell is unavailable")
    args = parser.parse_args()
    resource_dir = "Installer_Files" if args.online_layout else "desktop_sources"
    powershell = os.environ.get('DV_POWERSHELL') or shutil.which('pwsh') or shutil.which('powershell')
    if not powershell and not args.allow_unvalidated:
        raise RuntimeError('PowerShell required to validate before building.')

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / 'bootstrap.ps1'
        p.write_text(wrapper(resource_dir=resource_dir), encoding='utf8')
        q = Path(d) / 'console.ps1'
        q.write_text(wrapper(True, resource_dir=resource_dir), encoding='utf8')
        if powershell:
            subprocess.run([powershell, '-NoLogo', '-NoProfile', '-File', str(sources / 'validate_setup.ps1'),
                        '-SetupPath', str(source), '-WrapperPath', str(p)], check=True)
            for script in (launcher, q):
                subprocess.run([powershell, '-NoLogo', '-NoProfile', '-File', str(sources / 'validate_entry.ps1'),
                            '-Path', str(script)], check=True)
        else:
            print("WARNING: PowerShell parser unavailable; unvalidated local candidate")
        build(p, root / 'DVisualEngine_Setup.exe', root / 'DVisualStudio_PORTABLE/desktop/DVisual.ico')
        # The distribution uses only the graphical installer.

if __name__=='__main__':main()
