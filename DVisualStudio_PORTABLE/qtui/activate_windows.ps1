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

try {
 $root=(Get-Location).Path
 $script=Join-Path $root 'qtui\setup_qt.py'
 if(!(Test-Path -LiteralPath $script)){throw 'Ejecuta Activar_Qt.exe desde la carpeta DVisualStudio_PORTABLE o instalada.'}
 $local=$env:LOCALAPPDATA
 $candidates=@("$local\Programs\Python\Python311\python.exe","$local\mocap-core\venv\Scripts\python.exe","$local\DVisualStudio\character-venv\Scripts\python.exe")
 $py=Get-Command py.exe -ErrorAction SilentlyContinue
 if($py){try{$answer=Invoke-HiddenProbe $py.Source '-3.11 -c "import sys;print(sys.executable)"';if($answer.Code -eq 0){$candidates+=$answer.Output}}catch{}}
 $python=Get-Command python.exe -ErrorAction SilentlyContinue
 if($python -and $python.Source -notlike '*WindowsApps*'){$candidates+=$python.Source}
 $exe=$null
 foreach($p in $candidates){try{if($p -and (Test-Path -LiteralPath $p)){$probe=Invoke-HiddenProbe $p '-c "import sys,struct,tkinter,venv;assert sys.version_info[:2]==(3,11) and sys.maxsize==2**63-1"';if($probe.Code -eq 0){$exe=$p;break}}}catch{}}
 if(!$exe){throw 'No se encontró Python 3.11 x64 con Tk y venv.'}
 $gui=Join-Path (Split-Path -Parent $exe) 'pythonw.exe'
 if(!(Test-Path -LiteralPath $gui)){$gui=$exe}
 if($gui -like '*\pythonw.exe'){Start-Process -FilePath $gui -ArgumentList ('"'+$script+'"') -WorkingDirectory $root}else{Start-Process -FilePath $gui -ArgumentList ('"'+$script+'"') -WorkingDirectory $root -WindowStyle Hidden}
}catch{[void][Windows.Forms.MessageBox]::Show($_.Exception.Message,'DVisual Studio Qt')}
