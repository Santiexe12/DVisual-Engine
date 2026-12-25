$env:DV_UI_ENGINE="classic"
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms

# Run console executables without attaching a console. Preserve probe stdout and exit code.
function Invoke-HiddenProbe([string]$exe,[string]$arguments){
 $info=[Diagnostics.ProcessStartInfo]::new()
 $info.FileName=$exe;$info.Arguments=$arguments;$info.UseShellExecute=$false;$info.CreateNoWindow=$true
 $info.RedirectStandardOutput=$true
 $proc=[Diagnostics.Process]::Start($info)
 try{$output=$proc.StandardOutput.ReadToEnd();$proc.WaitForExit();return [pscustomobject]@{Code=$proc.ExitCode;Output=$output.Trim()}}finally{$proc.Dispose()}
}

function Notice($s){[void][Windows.Forms.MessageBox]::Show($s,'DVisual Studio')}
try {
 $root=(Get-Location).Path
 $script=Join-Path $root 'desktop_manager.py'
 if(!(Test-Path -LiteralPath $script)){throw 'Faltan archivos. Ejecuta el instalador del ZIP completo.'}
 $candidates=@()
 $local=$env:LOCALAPPDATA
 $candidates+=@("$local\Programs\Python\Python311\python.exe","$local\mocap-core\venv\Scripts\python.exe","$local\DVisualStudio\character-venv\Scripts\python.exe")
 $py=Get-Command py.exe -ErrorAction SilentlyContinue
 if($py){try{$result=Invoke-HiddenProbe $py.Source '-3.11 -c "import sys;print(sys.executable)"'; if($result.Code -eq 0){$candidates+=$result.Output}}catch{}}
 $python=Get-Command python.exe -ErrorAction SilentlyContinue
 if($python -and $python.Source -notlike '*WindowsApps*'){$candidates+=$python.Source}
 $selected=$null
 foreach($p in $candidates){try{if($p -and (Test-Path -LiteralPath $p)){$probe=Invoke-HiddenProbe $p '-c "import sys,struct,tkinter;assert sys.version_info[:2]==(3,11) and sys.maxsize==2**63-1"';if($probe.Code -eq 0){$selected=$p;break}}}catch{}}
 if(!$selected){
  $answer=[Windows.Forms.MessageBox]::Show('Se necesita Python 3.11 x64 con Tk. ¿Abrir la descarga oficial? Después de instalarlo vuelve a abrir DVisual.','DVisual Studio','YesNo')
  if($answer -eq 'Yes'){Start-Process 'https://www.python.org/downloads/windows/'}
  exit
 }
 $logs=Join-Path $local 'DVisualDesktop\logs';New-Item -Force -ItemType Directory -Path $logs | Out-Null
 $gui=Join-Path (Split-Path -Parent $selected) 'pythonw.exe'
 if(!(Test-Path -LiteralPath $gui)){$gui=$selected}
 if($gui -like '*\pythonw.exe'){Start-Process -FilePath $gui -ArgumentList ('"'+$script+'"') -WorkingDirectory $root -RedirectStandardOutput (Join-Path $logs 'launcher-out.log') -RedirectStandardError (Join-Path $logs 'launcher-error.log')}else{Start-Process -FilePath $gui -ArgumentList ('"'+$script+'"') -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'launcher-out.log') -RedirectStandardError (Join-Path $logs 'launcher-error.log')}
} catch {Notice $_.Exception.Message}
