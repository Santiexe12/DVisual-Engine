function Get-DVisualEnglish {
 if($env:DV_LANGUAGE -in @('es','en')){return ($env:DV_LANGUAGE -eq 'en')}
 if(!$env:LOCALAPPDATA){return $false}
 try {
  $file=Join-Path $env:LOCALAPPDATA 'DVisualDesktop/language.txt'
  return ((Test-Path -LiteralPath $file -PathType Leaf) -and (Get-Item -LiteralPath $file).Length -le 16 -and [IO.File]::ReadAllText($file).Trim() -eq 'en')
 }catch{return $false}
}
function Format-DVisualError([string]$text) {
 if(!(Get-DVisualEnglish)){return $text}
 switch -CaseSensitive ($text) {
  'No se pudo crear el proceso de DVisual Studio.' {return 'Could not create the DVisual Studio process.'}
  'Faltan componentes de DVisual Studio. Abre el instalador original y repara esta versión.' {return 'DVisual Studio components are missing. Open the original installer and repair this version.'}
 }
 if($text -match '^DVisual Studio terminó con error\. Código (-?\d+)\. Registro: (.+)$'){return "DVisual Studio exited with an error. Code $($Matches[1]). Log: $($Matches[2])"}
 return $text
}

# The Process object returned by Start-Process can lose its exit status if
# its native handle was not retained. Use the .NET-created process directly.
function Invoke-DVisualLoggedProcess {
 param(
  [Parameter(Mandatory=$true)][string]$FilePath,
  [Parameter(Mandatory=$true)][string]$Arguments,
  [Parameter(Mandatory=$true)][string]$WorkingDirectory,
  [Parameter(Mandatory=$true)][string]$OutputLog,
  [Parameter(Mandatory=$true)][string]$ErrorLog
 )
 $psi=New-Object Diagnostics.ProcessStartInfo
 $psi.FileName=$FilePath
 $psi.Arguments=$Arguments
 $psi.WorkingDirectory=$WorkingDirectory
 $psi.UseShellExecute=$false
 $psi.CreateNoWindow=$true
 $psi.RedirectStandardOutput=$true
 $psi.RedirectStandardError=$true
 $proc=$null; $outFile=$null; $errFile=$null
 $known=$false; $code=$null; $notes=@()
 try {
  $outFile=[IO.File]::Open($OutputLog,[IO.FileMode]::Create,[IO.FileAccess]::Write,[IO.FileShare]::Read)
  $errFile=[IO.File]::Open($ErrorLog,[IO.FileMode]::Create,[IO.FileAccess]::Write,[IO.FileShare]::Read)
  $proc=[Diagnostics.Process]::Start($psi)
  if($null -eq $proc){throw 'No se pudo crear el proceso de DVisual Studio.'}
  # Retain the original native handle for the entire process lifetime.
  $handle=$proc.Handle
  $outputTask=$proc.StandardOutput.BaseStream.CopyToAsync($outFile)
  $errorTask=$proc.StandardError.BaseStream.CopyToAsync($errFile)
  $proc.WaitForExit()
  try {
   $actual=$proc.ExitCode
   if($null -ne $actual){$known=$true; $code=[int]$actual}
   else{$notes+='El proceso terminó, pero Windows no devolvió su código de salida.'}
  }catch{$notes+=('Código de salida no disponible: '+$_.Exception.Message)}
  # A descendant could inherit the pipe: never block indefinitely after
  # the actual UI process has exited. Preserve its actual exit status.
  try {
   $drained=[Threading.Tasks.Task]::WaitAll([Threading.Tasks.Task[]]@($outputTask,$errorTask),5000)
   if(!$drained){$notes+='La captura de registros superó el plazo de cierre.'}
  }catch{$notes+=('Cierre de registros: '+$_.Exception.Message)}
 }finally{
  if($null -ne $proc){$proc.Dispose()}
  if($null -ne $outFile){$outFile.Dispose()}
  if($null -ne $errFile){$errFile.Dispose()}
 }
 if($notes.Count -gt 0){try{Add-Content -LiteralPath $ErrorLog -Encoding UTF8 -Value ($notes -join [Environment]::NewLine)}catch{}}
 return [pscustomobject]@{StatusKnown=$known;ExitCode=$code}
}

function Start-DVisualApplication {
 $root=(Get-Location).ProviderPath
 $runtime=Join-Path $root 'runtime'
 $gui=Join-Path $runtime 'pythonw.exe'
 $script=Join-Path $root 'desktop_manager.py'
 if(!(Test-Path -LiteralPath $gui -PathType Leaf) -or !(Test-Path -LiteralPath (Join-Path $runtime 'BUNDLE.json') -PathType Leaf) -or !(Test-Path -LiteralPath $script -PathType Leaf)){throw 'Faltan componentes de DVisual Studio. Abre el instalador original y repara esta versión.'}
 foreach($key in @('PYTHONHOME','PYTHONPATH','PYTHONSTARTUP','PYTHONUSERBASE','PYTHONIOENCODING','TCL_LIBRARY','TK_LIBRARY','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','QT_QPA_PLATFORM','QML2_IMPORT_PATH','QML_IMPORT_PATH','QT_STYLE_OVERRIDE')){Remove-Item -Path ('Env:'+ $key) -ErrorAction SilentlyContinue}
 $env:PYTHONNOUSERSITE='1';$env:PYTHONDONTWRITEBYTECODE='1';$env:PYTHONUTF8='1'
 $env:PATH=(Join-Path $runtime 'media\bin')+';'+$runtime+';'+$env:PATH
 $logs=Join-Path $env:LOCALAPPDATA 'DVisualDesktop\logs'
 New-Item -Force -ItemType Directory -Path $logs | Out-Null
 $outputLog=Join-Path $logs ('launcher-out-'+$PID+'.log')
 $errorLog=Join-Path $logs ('launcher-error-'+$PID+'.log')
 $result=Invoke-DVisualLoggedProcess -FilePath $gui -Arguments ('-X utf8 -B "'+$script+'"') -WorkingDirectory $root -OutputLog $outputLog -ErrorLog $errorLog
 # Unknown is not a failure. In particular, never throw on $null -ne 0.
 # A confirmed nonzero exit still reports the error and links its log.
 if($result.StatusKnown -and $result.ExitCode -ne 0){
  throw ('DVisual Studio terminó con error. Código '+$result.ExitCode+'. Registro: '+$errorLog)
 }
}
