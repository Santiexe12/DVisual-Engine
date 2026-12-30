# D'Visual Engine — graphical installer, Windows PowerShell 5.1 / WinForms.
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$root=(Get-Location).Path
$payload=Join-Path $root 'Installer_Files/DVisualStudio_payload.zip'
$expected='fd8d8c45f9c3637d8a308db168af84172c3171137e80dbc9a301a03a8f9e57ee'
$parent=Join-Path $env:LOCALAPPDATA 'DVisualDesktop'
$dest=Join-Path $parent 'Beta_0.31.0_Open'
$logDir=Join-Path $parent 'logs'
$log=Join-Path $logDir 'setup-0.31.0-online.log'

# All filesystem work runs in a separate runspace. UI receives only progress events.
$workerCode=@'
param($payload,$expected,$parent,$dest,$log,$desktop,$menu,$events)
$ErrorActionPreference='Stop'
function Report([int]$n,[string]$s,[string]$detail=''){
 $events.Enqueue([pscustomobject]@{Kind='progress';Value=$n;Text=$s;Detail=$detail})
}
function Record([string]$s){
 try{Add-Content -LiteralPath $log -Encoding UTF8 -Value ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f [DateTime]::Now,$s)}catch{}
}
function Error-Code($exception){
 while($exception.InnerException){$exception=$exception.InnerException}
 return ([int]$exception.HResult -band 65535)
}
function Move-InstallDirectory([string]$from,[string]$to){
 for($attempt=1;$attempt -le 4;$attempt++){
  try{[IO.Directory]::Move($from,$to);return}
  catch{
   $code=Error-Code $_.Exception
   if($attempt -eq 4 -or $code -notin @(5,11,13,32,33)){throw}
   Record ("Directorio ocupado; reintento {0}/3; codigo {1}: {2}" -f $attempt,$code,$from)
   Start-Sleep -Milliseconds (500*$attempt)
  }
 }
}
function Test-Runtime([string]$folder,[bool]$showProgress){
 $rootPath=[IO.Path]::GetFullPath($folder).TrimEnd([IO.Path]::DirectorySeparatorChar)+[IO.Path]::DirectorySeparatorChar
 $list=Join-Path $folder 'RUNTIME_SHA256.txt'
 $sha=[Security.Cryptography.SHA256]::Create()
 $i=0
 try{
  foreach($line in [IO.File]::ReadLines($list)){
   if($line -notmatch '^([a-f0-9]{64})  (runtime/.+)$'){throw 'Inventario de runtime inválido.'}
   $fileHash=$Matches[1];$name=$Matches[2]
   if($name.Contains(':') -or $name.Contains('\') -or ($name.Split('/') -contains '..')){throw 'Ruta inválida en el entorno privado.'}
   $filePath=[IO.Path]::GetFullPath((Join-Path $folder $name))
   if(!$filePath.StartsWith($rootPath,[StringComparison]::OrdinalIgnoreCase)){throw 'Ruta fuera del entorno privado.'}
   $stream=[IO.File]::OpenRead($filePath)
   try{$actual=[BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()}finally{$stream.Dispose()}
   if($actual -ne $fileHash){throw ('Componente dañado: '+$name)}
   $i++
   if($showProgress -and ($i%500 -eq 0)){Report 75 'Comprobando entorno privado' ("{0} componentes comprobados" -f $i)}
  }
  if($i -lt 100 -or !(Test-Path -LiteralPath (Join-Path $folder 'runtime/pythonw.exe')) -or !(Test-Path -LiteralPath (Join-Path $folder 'runtime/BUNDLE.json'))){throw 'Entorno privado incompleto.'}
  return $i
 }finally{$sha.Dispose()}
}
function Test-InstalledCopy([string]$folder,$entries,[string]$manifestHash){
 try{
  $item=Get-Item -LiteralPath $folder -ErrorAction Stop
  if(!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){return $false}
  if(!(Test-Path -LiteralPath (Join-Path $folder '.dvisual-desktop') -PathType Leaf)){return $false}
  if((Get-FileHash -LiteralPath (Join-Path $folder 'SUITE_MANIFEST.json') -Algorithm SHA256).Hash -ne $manifestHash){return $false}
  foreach($entry in $entries){
   $file=Join-Path $folder $entry.Name
   if((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value){return $false}
  }
  $null=Test-Runtime $folder $false
  return $true
 }catch{return $false}
}
$stage=$null;$backup=$null;$lock=$null;$phase='inicio';$rollbackError=$null
$originalDest=$dest;$sideBySide=$false;$reuse=$false
$warningList=New-Object 'System.Collections.Generic.List[string]'
try{
 New-Item -ItemType Directory -Force -Path (Split-Path -Parent $log) | Out-Null
 Record 'Inicio del instalador gráfico.'
 $phase='bloqueo del instalador'
 Record ('Fase: '+$phase)
 $lock=[IO.File]::Open((Join-Path $parent 'setup.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
 $phase='verificación del paquete';Record ('Fase: '+$phase)
 Report 4 'Verificando el paquete' 'Comprobando SHA-256 del ZIP.'
 if(!(Test-Path -LiteralPath $payload -PathType Leaf)){throw 'Falta DVisualStudio_payload.zip. Extrae todos los archivos del ZIP.'}
 if((Get-FileHash -LiteralPath $payload -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected){throw 'El paquete está dañado o no corresponde a esta versión.'}
 if(Test-Path -LiteralPath $dest){
  $item=Get-Item -LiteralPath $dest
  if(!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'La ruta de instalación existente no es una carpeta normal. No se modificará.'}
  if(!(Test-Path -LiteralPath (Join-Path $dest '.dvisual-desktop') -PathType Leaf)){throw 'La carpeta existente no pertenece al instalador. No se sobrescribirá.'}
 }
 $stage=Join-Path $parent ('stage-'+[guid]::NewGuid().ToString())
 $phase='extracción temporal';Record ('Fase: '+$phase)
 Report 14 'Extrayendo archivos' 'Preparando una carpeta temporal independiente.'
 Add-Type -AssemblyName System.IO.Compression.FileSystem
 [IO.Compression.ZipFile]::ExtractToDirectory($payload,$stage)
 $phase='validación de archivos';Record ('Fase: '+$phase)
 Report 15 'Validando archivos' 'Comprobando el manifiesto de la aplicación.'
 $manifest=Get-Content -LiteralPath (Join-Path $stage 'SUITE_MANIFEST.json') -Raw -Encoding UTF8 | ConvertFrom-Json
 $entries=@($manifest.PSObject.Properties)
 if($entries.Count -lt 100){throw 'Manifiesto incompleto.'}
 $separator=[IO.Path]::DirectorySeparatorChar
 $prefix=[IO.Path]::GetFullPath($stage).TrimEnd($separator)+$separator
 $i=0
 foreach($entry in $entries){
  $path=[IO.Path]::GetFullPath((Join-Path $stage $entry.Name))
  if(!$path.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)){throw 'Ruta inválida en el manifiesto.'}
  if((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value){throw ('Archivo dañado: '+$entry.Name)}
  $i++
  if(($i % 24) -eq 0 -or $i -eq $entries.Count){Report (15+[int](10*$i/$entries.Count)) 'Validando archivos' ("{0} de {1} archivos comprobados" -f $i,$entries.Count)}
 }
 $phase='preparación de bibliotecas';Record ('Fase: '+$phase)
 Report 26 'Descargando Python privado' 'Descarga desde el proveedor, con SHA-256. No se instala Python global.'
 $online=Get-Content -LiteralPath (Join-Path $stage 'desktop/online-windows.json') -Raw -Encoding UTF8 | ConvertFrom-Json
 $native=$online.native[0]
 $archive=Join-Path $stage 'python.tar.gz'
 [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
 $ProgressPreference="SilentlyContinue"
 Invoke-WebRequest -UseBasicParsing -Uri $native.url -OutFile $archive -TimeoutSec 900
 if((Get-Item -LiteralPath $archive).Length -ne $native.size -or (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $native.sha256){throw 'Descarga del intérprete dañada o diferente de la versión fijada.'}
 # Windows 10/11 system tar; launch hidden, do not invoke CMD.
 $psi=New-Object Diagnostics.ProcessStartInfo
 $psi.FileName=Join-Path $env:SystemRoot 'System32/tar.exe'
 $psi.Arguments='-xzf "'+$archive+'" -C "'+$stage+'"'
 $psi.UseShellExecute=$false;$psi.CreateNoWindow=$true
 $proc=[Diagnostics.Process]::Start($psi)
 try{if(!$proc.WaitForExit(180000)){try{$proc.Kill()}catch{};throw 'Tiempo límite al extraer Python.'};if($proc.ExitCode -ne 0){throw 'No se pudo extraer Python privado.'}}finally{$proc.Dispose()}
 Remove-Item -LiteralPath $archive -Force
 Move-InstallDirectory (Join-Path $stage 'python') (Join-Path $stage 'runtime')
 $statusPath=Join-Path $stage '.prepare-status'
 $psi=New-Object Diagnostics.ProcessStartInfo
 $psi.FileName=Join-Path $stage 'runtime/python.exe'
 $psi.Arguments='-I -X utf8 -B "'+(Join-Path $stage 'desktop/runtime_prepare.py')+'" --status "'+$statusPath+'"'
 $psi.WorkingDirectory=$stage;$psi.UseShellExecute=$false;$psi.CreateNoWindow=$true
 $psi.RedirectStandardOutput=$true;$psi.RedirectStandardError=$true
 $psi.StandardOutputEncoding=[Text.Encoding]::UTF8;$psi.StandardErrorEncoding=[Text.Encoding]::UTF8
 foreach($key in @('PYTHONPATH','PYTHONHOME','PYTHONSTARTUP','PYTHONUSERBASE','TCL_LIBRARY','TK_LIBRARY','QT_PLUGIN_PATH')){$psi.EnvironmentVariables.Remove($key)}
 $proc=[Diagnostics.Process]::Start($psi)
 try{
  $output=$proc.StandardOutput.ReadToEndAsync();$errors=$proc.StandardError.ReadToEndAsync()
  $watch=[Diagnostics.Stopwatch]::StartNew()
  $last=''
  while(!$proc.WaitForExit(1000)){
   if($watch.Elapsed.TotalMinutes -gt 120){try{$proc.Kill();$proc.WaitForExit()}catch{};throw 'Tiempo límite al preparar bibliotecas.'}
   if(Test-Path -LiteralPath $statusPath){
    try{
     # Allow atomic replacement of the status file while GUI reads it.
     $share=[IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete
     $reader=[IO.StreamReader]::new([IO.File]::Open($statusPath,[IO.FileMode]::Open,[IO.FileAccess]::Read,$share),[Text.Encoding]::UTF8)
     try{$msg=$reader.ReadToEnd()}finally{$reader.Dispose()}
     if($msg -ne $last){Report 40 'Preparando bibliotecas' $msg;$last=$msg}
    }catch{}
   }
  }
  Record ($output.Result);Record ($errors.Result)
  if($proc.ExitCode -ne 0){throw 'No se pudieron preparar las bibliotecas. Comprueba la conexión y consulta el registro.'}
 }finally{$proc.Dispose()}
 Remove-Item -LiteralPath $statusPath -Force -ErrorAction SilentlyContinue
 $phase='validación del entorno privado';Record ('Fase: '+$phase)
 Report 70 'Verificando entorno privado' 'Comprobando las bibliotecas descargadas.'
 $componentCount=Test-Runtime $stage $true
 Record ("Runtime verificado: "+$componentCount+" archivos.")
 Report 78 'Entorno privado verificado' ("{0} archivos comprobados" -f $componentCount)
 $phase='prueba de arranque local';Record ('Fase: '+$phase)
 if($env:OS -eq 'Windows_NT'){
  Report 79 'Probando el arranque' 'Probando Python privado, Qt, Tk, multimedia e identidad de Windows. Puede tardar unos minutos.'
  $probeReport=Join-Path (Split-Path -Parent $log) ('preflight-'+[guid]::NewGuid().ToString('N')+'.json')
  $psi=New-Object Diagnostics.ProcessStartInfo
  $psi.FileName=Join-Path $stage 'runtime/python.exe'
  $psi.Arguments='-I -X utf8 -B "'+(Join-Path $stage 'release_check.py')+'" --mode startup --report "'+$probeReport+'"'
  $psi.WorkingDirectory=$stage
  $psi.UseShellExecute=$false
  $psi.CreateNoWindow=$true
  $psi.RedirectStandardOutput=$true
  $psi.RedirectStandardError=$true
  $psi.StandardOutputEncoding=[Text.Encoding]::UTF8
  $psi.StandardErrorEncoding=[Text.Encoding]::UTF8
  $proc=[Diagnostics.Process]::Start($psi)
  try{
   $output=$proc.StandardOutput.ReadToEndAsync()
   $errors=$proc.StandardError.ReadToEndAsync()
   if(!$proc.WaitForExit(300000)){
    try{$proc.Kill();$proc.WaitForExit()}catch{}
    throw ('La prueba de arranque superó el tiempo límite. Se conserva la instalación anterior. Registro: '+$probeReport)
   }
   if($proc.ExitCode -ne 0 -or !(Test-Path -LiteralPath $probeReport)){
    Record ('Prueba de arranque fallida: '+$output.Result+' '+$errors.Result)
    throw ('No se pudo iniciar un componente del entorno privado. Se conserva la instalación anterior. Registro: '+$probeReport)
   }
   $report=Get-Content -LiteralPath $probeReport -Raw -Encoding UTF8 | ConvertFrom-Json
   if(!$report.success -or !$report.native_windows -or @($report.checks).Count -ne 6){throw ('Prueba de arranque incompleta: '+$probeReport)}
   Record ('Prueba de arranque nativa correcta: '+$probeReport)
  }finally{$proc.Dispose()}
 }else{Record 'Prueba de arranque nativa no ejecutada: entorno de prueba no Windows.'}
 $phase='preparación del reemplazo';Record ('Fase: '+$phase)
 Report 80 "Instalando D’Visual Engine" 'Conservando los proyectos y la configuración del usuario.'
 Set-Content -LiteralPath (Join-Path $stage '.dvisual-desktop') -Value 'DVisual Desktop 0.31.0'
 # A deterministic version directory allows a previously completed alternate
 # installation to be reused even while the older directory is still locked.
 $alternate=Join-Path $parent ((Split-Path -Leaf $originalDest)+'_'+$expected.Substring(0,12))
 if((Test-Path -LiteralPath $alternate) -and (Test-InstalledCopy $alternate $entries (Get-FileHash -LiteralPath (Join-Path $stage 'SUITE_MANIFEST.json') -Algorithm SHA256).Hash)){
  $dest=$alternate;$sideBySide=$true;$reuse=$true
  Record ('Instalación alternativa ya verificada: '+$dest)
 }
 if(!$reuse -and (Test-Path -LiteralPath $dest)){
  $phase='respaldo de instalación existente';Record ('Fase: '+$phase)
  $candidate=Join-Path $parent ('respaldo-0.31.0-'+[guid]::NewGuid().ToString())
  try{
   Move-InstallDirectory $dest $candidate
   $backup=$candidate
   Record ("Respaldo: "+$backup)
  }catch{
   $code=Error-Code $_.Exception
   if($code -notin @(5,11,13,32,33) -or !(Test-Path -LiteralPath $originalDest) -or (Test-Path -LiteralPath $candidate)){throw}
   Record ("Instalación anterior ocupada; código {0}; {1}" -f $code,$_.Exception.Message)
   $dest=$alternate
   if(Test-Path -LiteralPath $dest){$dest=$alternate+'_'+[guid]::NewGuid().ToString('N').Substring(0,8)}
   $sideBySide=$true
   Report 83 'Instalando en otra carpeta' 'Se conserva la instalación que está en uso.'
   Record ('Destino alternativo: '+$dest)
  }
 }
 $phase='publicación de la instalación';Record ('Fase: '+$phase)
 try{if(!$reuse){Move-InstallDirectory $stage $dest}}
 catch{
  $publishError=$_
  if($backup){
   if(Test-Path -LiteralPath $dest){$rollbackError='La ruta de destino está ocupada.';Record ('Restauración pendiente: '+$backup+'; '+$rollbackError)}
   else{
    try{Move-InstallDirectory $backup $dest;Record 'Instalación anterior restaurada.';$backup=$null}
    catch{$rollbackError=$_.Exception.Message;Record ("Restauración pendiente: "+$backup+"; "+$rollbackError)}
   }
  }
  throw $publishError
 }
 # Keep a pointer to the original installer for graphical repair, not another copy of the payload.
 try{
  $origin=Join-Path (Split-Path -Parent $payload) 'DVisualEngine_Setup.exe'
  if(Test-Path -LiteralPath $origin){Set-Content -LiteralPath (Join-Path $dest '.install-source') -Value $origin -Encoding UTF8}
 }catch{Record ('No se pudo guardar origen: '+$_.Exception.Message)}
 $phase='accesos directos';Record ('Fase: '+$phase)
 Report 92 'Creando accesos directos' 'Aplicando las opciones elegidas.'
 try{
  $folders=@()
  if($desktop){$desktopPath=[Environment]::GetFolderPath('Desktop');if($desktopPath){$folders+=$desktopPath}else{$warningList.Add('No se encontró la carpeta Escritorio. Abre la aplicación desde la carpeta instalada.')}}
  if($menu){$folders+=([Environment]::GetFolderPath('Programs'))}
  foreach($folder in $folders){
   if($folder){
    $linkPath=Join-Path $folder "D’Visual Engine.lnk"
    $identity=New-Object Diagnostics.ProcessStartInfo
    $identity.FileName=Join-Path $dest 'runtime/python.exe'
    $identity.Arguments='-I -X utf8 -B "'+(Join-Path $dest 'desktop/win_identity.py')+'" --shortcut "'+$linkPath+'" --root "'+$dest+'"'
    $identity.WorkingDirectory=$dest
    $identity.UseShellExecute=$false
    $identity.CreateNoWindow=$true
    $identity.RedirectStandardOutput=$true
    $identity.RedirectStandardError=$true
    $identity.StandardOutputEncoding=[Text.Encoding]::UTF8
    $identity.StandardErrorEncoding=[Text.Encoding]::UTF8
    $linkProc=[Diagnostics.Process]::Start($identity)
    try{
     $linkOut=$linkProc.StandardOutput.ReadToEndAsync()
     $linkErr=$linkProc.StandardError.ReadToEndAsync()
     if(!$linkProc.WaitForExit(30000)){try{$linkProc.Kill();$linkProc.WaitForExit()}catch{};throw 'Tiempo límite al crear acceso directo de DVisual.'}
     if($linkProc.ExitCode -ne 0){throw ('Acceso directo: '+$linkErr.Result+' '+$linkOut.Result)}
     Record ($linkOut.Result.Trim())
    }finally{$linkProc.Dispose()}
   }
  }
 }catch{$warningList.Add('No se pudieron crear todos los accesos directos. Puedes abrir DVisualStudio.exe desde la carpeta instalada.');Record $_.Exception.Message}
 if($env:OS -eq 'Windows_NT'){
  $phase='registro de desinstalación';Record ('Fase: '+$phase)
  try{& (Join-Path $dest 'uninstall.ps1') -Register}
  catch{
   $warningList.Add('No se pudo registrar DVisual Engine en Aplicaciones instaladas.')
   Record ('Registro de desinstalación: '+$_.Exception.Message)
  }
 }
 Report 100 'Instalación completada' 'Los archivos de la aplicación están listos.'
 Record ('Instalación completada. Destino: '+$dest)
 $events.Enqueue([pscustomobject]@{Kind='done';Destination=$dest;SideBySide=$sideBySide;Reused=$reuse;Backup=$backup;Warnings=($warningList -join ' ')})
}catch{
 $code=Error-Code $_.Exception
 $original=$_.Exception.Message
 Record ("ERROR fase={0}; codigo={1}; {2}" -f $phase,$code,$original)
 $retryable=$false
 $message=$original
 if($phase -eq 'bloqueo del instalador' -and $code -in @(5,11,13,32,33)){
  $message='No se pudo obtener el bloqueo de Setup. Cierra otros instaladores de DVisual Engine y reintenta.'
  $retryable=$true
 }elseif($phase -eq 'preparación de bibliotecas'){
  $retryable=$true
 }elseif($code -in @(5,11,13,32,33)){
  $message='Un archivo o carpeta está en uso o no es accesible. Cierra DVisual Engine y sus estudios. Luego reintenta.'
  $retryable=$true
 }
 if($rollbackError){
  $message="Se conserva la instalación anterior en el respaldo. No se pudo devolver a su carpeta. Consulta el registro. Respaldo: $backup"
  $retryable=$false
 }
 $events.Enqueue([pscustomobject]@{Kind='error';Text=$message;Backup=$backup;Phase=$phase;Code=$code;Retryable=$retryable})
}finally{
 if($stage -and (Test-Path -LiteralPath $stage)){try{Remove-Item -LiteralPath $stage -Recurse -Force}catch{Record ("Limpieza pendiente: "+$stage)}}
 if($lock){$lock.Dispose()}
}
'@

# Localized presentation; canonical worker operations and hashes remain unchanged.
$script:dvLang='es'
$script:dvPreference=$null
if($env:LOCALAPPDATA){
 $script:dvPreference=Join-Path $env:LOCALAPPDATA 'DVisualDesktop/language.txt'
 if(Test-Path -LiteralPath $script:dvPreference -PathType Leaf){
  try{if((Get-Item -LiteralPath $script:dvPreference).Length -le 16){$saved=[IO.File]::ReadAllText($script:dvPreference).Trim();if($saved -in @('es','en')){$script:dvLang=$saved}}}catch{}
 }
}
if($env:DV_LANGUAGE -in @('es','en')){$script:dvLang=$env:DV_LANGUAGE}
$script:dvMessages=[System.Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
$script:dvMessages['Inicio']='Home'
$script:dvMessages['Abrir']='Open'
$script:dvMessages['Abrir carpeta']='Open folder'
$script:dvMessages['Crear']='Create'
$script:dvMessages['Cancelar']='Cancel'
$script:dvMessages['Finalizar']='Finish'
$script:dvMessages['Volver']='Back'
$script:dvMessages['Continuar']='Continue'
$script:dvMessages['Reintentar']='Retry'
$script:dvMessages['Reparar']='Repair'
$script:dvMessages['Añadir']='Add'
$script:dvMessages['No']='No'
$script:dvMessages['Error']='Error'
$script:dvMessages["Bienvenido a D’Visual Engine"]="Welcome to D’Visual Engine"
$script:dvMessages['Configuración']='Configuration'
$script:dvMessages['Color']='Color'
$script:dvMessages['Carpeta']='Folder'
$script:dvMessages['Archivo']='File'
$script:dvMessages['Ruta']='Path'
$script:dvMessages['Ruta inválida']='Invalid path'
$script:dvMessages['Registro']='Log'
$script:dvMessages['Descarga']='Download'
$script:dvMessages['No se pudo guardar']='Could not save'
$script:dvMessages['No se pudo']='Could not complete'
$script:dvMessages['Zoom']='Zoom'
$script:dvMessages['Destino']='Destination'
$script:dvMessages['Inventario']='Inventory'
$script:dvMessages['publicación']='publication'
$script:dvMessages["D’Visual Engine | Instalación"]="D’Visual Engine | Setup"
$script:dvMessages['INSTALACIÓN']='INSTALLATION'
$script:dvMessages['Nueve estudios para crear personajes, movimiento, voz y recursos para videojuegos.']='Nine studios for creating game characters, motion, voices and assets.'
$script:dvMessages['Tu espacio de creación']='Your creative workspace'
$script:dvMessages['Tus proyectos y preferencias se conservan.']='Your projects and preferences are preserved.'
$script:dvMessages['No requiere permisos de administrador. La primera apertura incluye una guía; puedes aprender a tu ritmo.']='No administrator permissions required. First launch includes a guide; learn at your own pace.'
$script:dvMessages['Configuración de instalación']='Installation settings'
$script:dvMessages['Elige los accesos y cómo quieres iniciar la aplicación.']='Choose shortcuts and how you want to launch the application.'
$script:dvMessages['Carpeta de instalación']='Installation folder'
$script:dvMessages['Si la instalación está ocupada, se instalará en una carpeta nueva.']='If the installation is in use, a new folder will be used.'
$script:dvMessages['Instalación nueva: se mantienen las versiones anteriores.']='New installation: previous versions are retained.'
$script:dvMessages['Crear icono de DVisual Engine en el escritorio']='Create a DVisual Engine desktop shortcut'
$script:dvMessages['Abre DVisual desde este icono, sin usar comandos.']='Open DVisual from this icon, without commands.'
$script:dvMessages['Añadir al menú Inicio']='Add to Start menu'
$script:dvMessages['La primera instalación descarga ~460 MB de bibliotecas verificadas. Necesitas Internet y 3 GB libres. No necesitas Python ni comandos.']='First installation downloads ~460 MB of verified libraries. Internet and 3 GB free are required. No system Python or commands needed.'
$script:dvMessages['Python, Qt y bibliotecas incluidos. No se necesitan descargas de dependencias ni comandos.']='Python, Qt and libraries included. No dependency downloads or commands required.'
$script:dvMessages["Instalando D’Visual Engine"]="Installing D’Visual Engine"
$script:dvMessages['Espera mientras se verifican y preparan los archivos.']='Wait while files are verified and prepared.'
$script:dvMessages['Preparando la instalación...']='Preparing installation...'
$script:dvMessages['Verificando los requisitos del paquete.']='Checking package requirements.'
$script:dvMessages['No cierres el instalador hasta que finalice. Si existe una instalación previa, se conservará un respaldo.']='Do not close setup until it finishes. An existing installation will be backed up.'
$script:dvMessages['INSTALACIÓN COMPLETA']='INSTALLATION COMPLETE'
$script:dvMessages['Todo listo.']='All set.'
$script:dvMessages["D’Visual Engine está instalado. Al abrirlo encontrarás la bienvenida y las guías de cada estudio."]="D’Visual Engine is installed. When opened, you will find the welcome screen and studio guides."
$script:dvMessages['Carpeta instalada']='Installed folder'
$script:dvMessages["Abrir D’Visual Engine al finalizar"]="Open D’Visual Engine when finished"
$script:dvMessages['Ver carpeta']='View folder'
$script:dvMessages['Ver registro']='View log'
$script:dvMessages['Instalar']='Install'
$script:dvMessages['Instalando...']='Installing...'
$script:dvMessages['Verificando el paquete.']='Verifying the package.'
$script:dvMessages['NO SE COMPLETÓ']='NOT COMPLETED'
$script:dvMessages['No se pudo instalar']='Installation failed'
$script:dvMessages['Consulta el registro. Si fue necesario reparar, se conservó el respaldo.']='Check the log. If repair was needed, the backup was retained.'
$script:dvMessages['La suite se instaló correctamente. Tus proyectos y entornos existentes siguen disponibles.']='The suite was installed successfully. Your existing projects and environments remain available.'
$script:dvMessages['No hay registro todavía.']='No log yet.'
$script:dvMessages['Bienvenida']='Welcome'
$script:dvMessages['Instalación']='Installation'
$script:dvMessages['Finalización']='Completion'
$script:dvMessages['Comprobando entorno privado']='Checking private environment'
$script:dvMessages['Verificando el paquete']='Verifying package'
$script:dvMessages['Comprobando SHA-256 del ZIP.']='Checking ZIP SHA-256.'
$script:dvMessages['Extrayendo archivos']='Extracting files'
$script:dvMessages['Preparando una carpeta temporal independiente.']='Preparing a separate temporary folder.'
$script:dvMessages['Extrayendo entorno privado']='Extracting private environment'
$script:dvMessages['Python, Qt y motores de cálculo incluidos.']='Python, Qt and compute engines included.'
$script:dvMessages['Validando archivos']='Validating files'
$script:dvMessages['Comprobando el manifiesto de la aplicación.']='Checking the application manifest.'
$script:dvMessages['Descargando Python privado']='Downloading private Python'
$script:dvMessages['Descarga desde el proveedor, con SHA-256. No se instala Python global.']='Downloading from the provider with SHA-256 verification. No system Python installed.'
$script:dvMessages['Preparando bibliotecas']='Preparing libraries'
$script:dvMessages['Verificando entorno privado']='Verifying private environment'
$script:dvMessages['Comprobando las bibliotecas descargadas.']='Checking downloaded libraries.'
$script:dvMessages['Entorno privado verificado']='Private environment verified'
$script:dvMessages['Probando el arranque']='Testing startup'
$script:dvMessages['Probando Python privado, Qt, Tk, multimedia e identidad de Windows. Puede tardar unos minutos.']='Testing private Python, Qt, Tk, multimedia and Windows identity. This may take a few minutes.'
$script:dvMessages['Conservando los proyectos y la configuración del usuario.']='Preserving projects and user settings.'
$script:dvMessages['Instalando en otra carpeta']='Installing in another folder'
$script:dvMessages['Se conserva la instalación que está en uso.']='The installation in use is retained.'
$script:dvMessages['Creando accesos directos']='Creating shortcuts'
$script:dvMessages['Aplicando las opciones elegidas.']='Applying selected options.'
$script:dvMessages['Instalación completada']='Installation completed'
$script:dvMessages['No se pudo registrar DVisual Engine en Aplicaciones instaladas.']='Could not register DVisual Engine in Installed apps.'
$script:dvMessages['Los archivos de la aplicación están listos.']='Application files are ready.'
$script:dvMessages['Inventario de runtime inválido.']='Invalid runtime inventory.'
$script:dvMessages['Ruta inválida en el entorno privado.']='Invalid path in the private environment.'
$script:dvMessages['Ruta fuera del entorno privado.']='Path outside the private environment.'
$script:dvMessages['Entorno privado incompleto.']='Incomplete private environment.'
$script:dvMessages['Falta DVisualStudio_payload.zip. Extrae todos los archivos del ZIP.']='DVisualStudio_payload.zip is missing. Extract every file from the ZIP.'
$script:dvMessages['El paquete está dañado o no corresponde a esta versión.']='The package is damaged or does not match this version.'
$script:dvMessages['La ruta de instalación existente no es una carpeta normal. No se modificará.']='The existing installation path is not a regular folder. It will not be modified.'
$script:dvMessages['La carpeta existente no pertenece al instalador. No se sobrescribirá.']='The existing folder does not belong to setup. It will not be overwritten.'
$script:dvMessages['Falta el entorno incluido.']='The included environment is missing.'
$script:dvMessages['Manifiesto incompleto.']='Incomplete manifest.'
$script:dvMessages['Ruta inválida en el manifiesto.']='Invalid path in the manifest.'
$script:dvMessages['Tiempo límite al extraer Python.']='Python extraction timed out.'
$script:dvMessages['No se pudo extraer Python privado.']='Could not extract private Python.'
$script:dvMessages['Tiempo límite al preparar bibliotecas.']='Library preparation timed out.'
$script:dvMessages['No se pudieron preparar las bibliotecas. Comprueba la conexión y consulta el registro.']='Could not prepare libraries. Check your connection and log.'
$script:dvMessages['Tiempo límite al crear acceso directo de DVisual.']='DVisual shortcut creation timed out.'
$script:dvMessages['No se pudo obtener el bloqueo de Setup. Cierra otros instaladores de DVisual Engine y reintenta.']='Could not acquire setup lock. Close other DVisual Engine installers and retry.'
$script:dvMessages['Un archivo o carpeta está en uso o no es accesible. Cierra DVisual Engine y sus estudios. Luego reintenta.']='A file or folder is in use or inaccessible. Close DVisual Engine and its studios, then retry.'
$script:dvMessages['Registro:']='Log:'
$script:dvMessages['Descarga del intérprete dañada o diferente de la versión fijada.']='Interpreter download damaged or different from the pinned version.'
$script:dvMessages['La reparación terminó correctamente. Se conservó la instalación anterior como respaldo.']='Repair completed successfully. The previous installation was retained as a backup.'
$script:dvMessages['Actualización lista en una carpeta independiente. Cierra la instancia anterior antes de abrir la nueva. ']='Update ready in a separate folder. Close the previous instance before opening the new one. '
$script:dvMessages['No se recibió confirmación de la instalación. ']='No installation confirmation was received. '
$script:dvMessages['Cierra la instancia anterior antes de abrir la nueva.']='Close the previous instance before opening the new one.'
function DV-Text([string]$text){
 if($script:dvLang -ne 'en'){return $text}
 if($script:dvMessages.ContainsKey($text)){return $script:dvMessages[$text]}
 if($text -match '^(\d+) componentes comprobados$'){return "$($Matches[1]) components checked"}
 if($text -match '^(\d+) de (\d+) archivos comprobados$'){return "$($Matches[1]) of $($Matches[2]) files checked"}
 if($text -match '^(\d+) archivos comprobados$'){return "$($Matches[1]) files checked"}
 if($text.StartsWith('Registro: ',[StringComparison]::Ordinal)){return 'Log: '+$text.Substring(10)}
 if($text.StartsWith('Componente dañado: ',[StringComparison]::Ordinal)){return 'Damaged component: '+$text.Substring(19)}
 if($text.StartsWith('Archivo dañado: ',[StringComparison]::Ordinal)){return 'Damaged file: '+$text.Substring(16)}
 if($text.StartsWith('La prueba de arranque superó el tiempo límite. Se conserva la instalación anterior. Registro: ',[StringComparison]::Ordinal)){return 'Startup test timed out. The previous installation is retained. Log: '+$text.Substring(94)}
 if($text.StartsWith('No se pudo iniciar un componente del entorno privado. Se conserva la instalación anterior. Registro: ',[StringComparison]::Ordinal)){return 'Could not start a private environment component. The previous installation is retained. Log: '+$text.Substring(101)}
 if($text.StartsWith('Prueba de arranque incompleta: ',[StringComparison]::Ordinal)){return 'Incomplete startup test: '+$text.Substring(31)}
 if($text.StartsWith('Acceso directo: ',[StringComparison]::Ordinal)){return 'Shortcut: '+$text.Substring(16)}
 if($text.StartsWith('Se conserva la instalación anterior en el respaldo. No se pudo devolver a su carpeta. Consulta el registro. Respaldo: ',[StringComparison]::Ordinal)){return 'The previous installation is retained in the backup. Could not restore its folder. Check the log. Backup: '+$text.Substring(118)}
 if($text.StartsWith('Actualización lista en una carpeta independiente. Cierra la instancia anterior antes de abrir la nueva. ',[StringComparison]::Ordinal)){return 'Update ready in a separate folder. Close the previous instance before opening the new one. '+$text.Substring(104)}
 if($text.StartsWith('No se recibió confirmación de la instalación. ',[StringComparison]::Ordinal)){return 'No installation confirmation was received. '+$text.Substring(46)}
 return $text
}
function Save-DVLanguage([string]$value){
 $script:dvLang=$value;$env:DV_LANGUAGE=$value
 if(!$script:dvPreference){return}
 $temp=$null
 try{
  $dir=Split-Path -Parent $script:dvPreference
  [void][IO.Directory]::CreateDirectory($dir)
  $temp=Join-Path $dir ('.language-'+[guid]::NewGuid().ToString('N'))
  [IO.File]::WriteAllText($temp,$value+[Environment]::NewLine,[Text.Encoding]::ASCII)
  if([IO.File]::Exists($script:dvPreference)){[IO.File]::Replace($temp,$script:dvPreference,$null)}
  else{[IO.File]::Move($temp,$script:dvPreference)}
 }catch{Write-Warning 'Language preference could not be saved / No se pudo guardar el idioma.'}
 finally{if($temp -and [IO.File]::Exists($temp)){[IO.File]::Delete($temp)}}
}

# Choose language before creating the four-page wizard. Cancel does not prepare files.
$languageForm=[Windows.Forms.Form]::new()
$languageForm.Text='DVisual Engine — Idioma / Language'
$languageForm.ClientSize=[Drawing.Size]::new(340,150)
$languageForm.StartPosition=[Windows.Forms.FormStartPosition]::CenterScreen
$languageForm.FormBorderStyle=[Windows.Forms.FormBorderStyle]::FixedDialog
$languageForm.MaximizeBox=$false;$languageForm.MinimizeBox=$false
$languageLabel=[Windows.Forms.Label]::new()
$languageLabel.Text='Selecciona el idioma / Select language'
$languageLabel.Location=[Drawing.Point]::new(18,18);$languageLabel.AutoSize=$true
$languageChoice=[Windows.Forms.ComboBox]::new()
$languageChoice.DropDownStyle=[Windows.Forms.ComboBoxStyle]::DropDownList
$languageChoice.Location=[Drawing.Point]::new(18,50);$languageChoice.Width=300
[void]$languageChoice.Items.Add('Español');[void]$languageChoice.Items.Add('English')
$languageChoice.SelectedIndex=if($script:dvLang -eq 'en'){1}else{0}
$languageOK=[Windows.Forms.Button]::new();$languageOK.Text='OK';$languageOK.Location=[Drawing.Point]::new(235,100);$languageOK.DialogResult=[Windows.Forms.DialogResult]::OK
$languageForm.Controls.Add($languageLabel);$languageForm.Controls.Add($languageChoice);$languageForm.Controls.Add($languageOK)
$languageForm.AcceptButton=$languageOK
if($languageForm.ShowDialog() -ne [Windows.Forms.DialogResult]::OK){$languageForm.Dispose();return}
Save-DVLanguage $(if($languageChoice.SelectedIndex -eq 1){'en'}else{'es'})
$languageForm.Dispose()

# Visual hierarchy: dark navy sidebar, light workspace, blue primary action.
function Color([string]$hex){[Drawing.ColorTranslator]::FromHtml($hex)}
$navy=Color '#101827';$navMuted=Color '#9EADC8';$blue=Color '#3269D6';$ink=Color '#152238';$muted=Color '#56667D';$light=Color '#F6F8FC';$line=Color '#DFE5EF';$white=[Drawing.Color]::White
function Font-Ui([float]$size,[bool]$bold=$false){
 $style=if($bold){[Drawing.FontStyle]::Bold}else{[Drawing.FontStyle]::Regular}
 [Drawing.Font]::new('Segoe UI',$size,$style)
}
function Panel-Ui($parentUi,[int]$x,[int]$y,[int]$w,[int]$h,$bg){
 $p=[Windows.Forms.Panel]::new();$p.Location=[Drawing.Point]::new($x,$y);$p.Size=[Drawing.Size]::new($w,$h);$p.BackColor=$bg;$parentUi.Controls.Add($p);$p
}
function Label-Ui($parentUi,[string]$text,[int]$x,[int]$y,[int]$w,[int]$h,[float]$size,$fg,[bool]$bold=$false){
 $l=[Windows.Forms.Label]::new();$l.Text=(DV-Text $text);$l.Location=[Drawing.Point]::new($x,$y);$l.Size=[Drawing.Size]::new($w,$h);$l.Font=Font-Ui $size $bold;$l.ForeColor=$fg;$l.BackColor=[Drawing.Color]::Transparent;$l.UseMnemonic=$false;$parentUi.Controls.Add($l);$l
}
function Button-Ui($parentUi,[string]$text,[int]$x,[int]$y,[int]$w,[bool]$primary=$false){
 $b=[Windows.Forms.Button]::new();$b.Text=(DV-Text $text);$b.Location=[Drawing.Point]::new($x,$y);$b.Size=[Drawing.Size]::new($w,42);$b.Font=Font-Ui 10 $true;$b.FlatStyle=[Windows.Forms.FlatStyle]::Flat;$b.UseVisualStyleBackColor=$false
 if($primary){$b.BackColor=$blue;$b.ForeColor=$white;$b.FlatAppearance.BorderSize=0;$b.FlatAppearance.MouseOverBackColor=Color '#2859B9'}else{$b.BackColor=$white;$b.ForeColor=$ink;$b.FlatAppearance.BorderColor=$line;$b.FlatAppearance.MouseOverBackColor=$light}
 $parentUi.Controls.Add($b);$b
}
function Check-Ui($parentUi,[string]$text,[int]$x,[int]$y,[bool]$checked){
 $c=[Windows.Forms.CheckBox]::new();$c.Text=(DV-Text $text);$c.Location=[Drawing.Point]::new($x,$y);$c.Size=[Drawing.Size]::new(480,32);$c.Font=Font-Ui 10;$c.ForeColor=$ink;$c.Checked=$checked;$parentUi.Controls.Add($c);$c
}
$form=[Windows.Forms.Form]::new()
$form.Text=(DV-Text "D’Visual Engine | Instalación");$form.ClientSize=[Drawing.Size]::new(850,542);$form.StartPosition=[Windows.Forms.FormStartPosition]::CenterScreen
$form.FormBorderStyle=[Windows.Forms.FormBorderStyle]::FixedDialog;$form.MaximizeBox=$false;$form.MinimizeBox=$true;$form.BackColor=$white
$form.Font=Font-Ui 10;$form.AutoScaleMode=[Windows.Forms.AutoScaleMode]::Dpi;$form.AutoScaleDimensions=[Drawing.SizeF]::new(96,96)
$brandDir=Join-Path $root 'Installer_Files\branding'
$icon=Join-Path $brandDir 'DVisual.ico'
if(Test-Path -LiteralPath $icon){try{$form.Icon=[Drawing.Icon]::new($icon)}catch{}}
$sidebar=Panel-Ui $form 0 0 236 542 $navy
$logo=Join-Path $brandDir 'DVisual_Logo_128.png'
if(Test-Path -LiteralPath $logo){
 try{$pic=[Windows.Forms.PictureBox]::new();$pic.Location=[Drawing.Point]::new(26,28);$pic.Size=[Drawing.Size]::new(52,52);$pic.SizeMode=[Windows.Forms.PictureBoxSizeMode]::Zoom;$pic.Image=[Drawing.Image]::FromFile($logo);$sidebar.Controls.Add($pic)}catch{}
}
$null=Label-Ui $sidebar "D’VISUAL" 88 30 140 26 16 $white $true
$null=Label-Ui $sidebar 'ENGINE' 90 57 140 22 10 $navMuted
$null=Panel-Ui $sidebar 26 110 184 1 (Color '#29364B')
$stepNames=@('Bienvenida','Configuración','Instalación','Finalización')
$stepRows=@();$stepNums=@();$stepLabels=@()
for($i=0;$i -lt 4;$i++){
 $row=Panel-Ui $sidebar 18 (138+$i*57) 200 48 $navy
 $num=Label-Ui $row ('0'+($i+1)) 11 12 33 27 10 $navMuted $true
 $lab=Label-Ui $row $stepNames[$i] 46 10 150 30 11 $navMuted $true
 $stepRows+=,$row;$stepNums+=,$num;$stepLabels+=,$lab
}
$null=Label-Ui $sidebar 'Beta 0.31.0' 27 474 190 23 12 $white $true
$null=Label-Ui $sidebar 'HUD · Windows x64' 27 500 196 24 9 $navMuted

$content=Panel-Ui $form 236 0 614 468 $white
$footer=Panel-Ui $form 236 468 614 74 $light
$null=Panel-Ui $footer 0 0 614 1 $line
$btnCancel=Button-Ui $footer 'Cancelar' 28 15 106
$btnBack=Button-Ui $footer 'Volver' 338 15 106
$btnNext=Button-Ui $footer 'Continuar' 456 15 130 $true
$form.AcceptButton=$btnNext
$pages=@()
for($i=0;$i -lt 4;$i++){$p=Panel-Ui $content 0 0 614 468 $white;$p.Visible=$false;$pages+=,$p}
# Welcome
$p=$pages[0]
$null=Label-Ui $p 'INSTALACIÓN' 30 26 550 22 9 $blue $true
$null=Label-Ui $p "Bienvenido a D’Visual Engine" 28 54 566 49 23 $ink $true
$null=Label-Ui $p 'Nueve estudios para crear personajes, movimiento, voz y recursos para videojuegos.' 30 109 550 50 11 $muted
$card=Panel-Ui $p 30 174 554 164 $light
$null=Label-Ui $card 'Tu espacio de creación' 18 13 514 30 13 $ink $true
$null=Label-Ui $card 'Character · Motion · Animation · Facial' 18 49 514 26 10 $muted
$null=Label-Ui $card 'Voice · NPC Drawer · Optimization · Asset · Folder Optimizer' 18 77 514 26 10 $muted
$null=Label-Ui $card 'Tus proyectos y preferencias se conservan.' 18 116 514 30 10 (Color '#177653') $true
$null=Label-Ui $p 'No requiere permisos de administrador. La primera apertura incluye una guía; puedes aprender a tu ritmo.' 30 372 550 58 10 $muted
# Options
$p=$pages[1]
$null=Label-Ui $p 'Configuración de instalación' 29 32 560 45 22 $ink $true
$null=Label-Ui $p 'Elige los accesos y cómo quieres iniciar la aplicación.' 30 85 550 32 10 $muted
$null=Label-Ui $p 'Carpeta de instalación' 30 130 550 25 10 $ink $true
$pathBox=[Windows.Forms.TextBox]::new();$pathBox.Location=[Drawing.Point]::new(30,160);$pathBox.Size=[Drawing.Size]::new(554,28);$pathBox.Font=Font-Ui 9;$pathBox.ReadOnly=$true;$pathBox.Text=$dest;$pathBox.BackColor=$light;$p.Controls.Add($pathBox)
$existing=Test-Path -LiteralPath $dest
$mode=if($existing){'Si la instalación está ocupada, se instalará en una carpeta nueva.'}else{'Instalación nueva: se mantienen las versiones anteriores.'}
$null=Label-Ui $p $mode 30 196 554 30 10 $muted
$optDesktop=Check-Ui $p 'Crear icono de DVisual Engine en el escritorio' 90 232 $true
if(Test-Path -LiteralPath $logo){
 try{$shortcutPreview=[Windows.Forms.PictureBox]::new();$shortcutPreview.Location=[Drawing.Point]::new(35,236);$shortcutPreview.Size=[Drawing.Size]::new(42,42);$shortcutPreview.SizeMode=[Windows.Forms.PictureBoxSizeMode]::Zoom;$shortcutPreview.Image=[Drawing.Image]::FromFile($logo);$p.Controls.Add($shortcutPreview)}catch{}
}
$null=Label-Ui $p 'Abre DVisual desde este icono, sin usar comandos.' 110 264 464 24 9 $muted
$optMenu=Check-Ui $p 'Añadir al menú Inicio' 30 299 $true
$null=Label-Ui $p 'La primera instalación descarga ~460 MB de bibliotecas verificadas. Necesitas Internet y 3 GB libres. No necesitas Python ni comandos.' 30 345 554 60 10 $muted
# Progress
$p=$pages[2]
$null=Label-Ui $p "Instalando D’Visual Engine" 29 32 560 45 22 $ink $true
$null=Label-Ui $p 'Espera mientras se verifican y preparan los archivos.' 30 85 550 40 10 $muted
$progressCard=Panel-Ui $p 30 148 554 159 $light
$status=Label-Ui $progressCard 'Preparando la instalación...' 18 17 470 31 14 $ink $true
$percent=Label-Ui $progressCard '0 %' 466 19 70 32 13 $blue $true
$percent.TextAlign=[Drawing.ContentAlignment]::MiddleRight
$track=Panel-Ui $progressCard 18 65 518 10 $line
$fillBar=Panel-Ui $track 0 0 0 10 $blue
$detail=Label-Ui $progressCard 'Verificando los requisitos del paquete.' 18 92 518 48 10 $muted
$null=Label-Ui $p 'No cierres el instalador hasta que finalice. Si existe una instalación previa, se conservará un respaldo.' 30 337 550 64 10 $muted
# Finish/error
$p=$pages[3]
$finishTag=Label-Ui $p 'INSTALACIÓN COMPLETA' 30 27 550 24 9 (Color '#177653') $true
$finishTitle=Label-Ui $p 'Todo listo.' 29 56 560 55 25 $ink $true
$finishText=Label-Ui $p "D’Visual Engine está instalado. Al abrirlo encontrarás la bienvenida y las guías de cada estudio." 30 118 550 82 11 $muted
$finishCard=Panel-Ui $p 30 218 554 96 $light
$null=Label-Ui $finishCard 'Carpeta instalada' 15 10 520 26 11 $ink $true
$loc=Label-Ui $finishCard $dest 15 41 522 47 9 $muted
$optLaunch=Check-Ui $p "Abrir D’Visual Engine al finalizar" 30 328 $true
$btnFolder=Button-Ui $p 'Ver carpeta' 30 382 145
$btnLog=Button-Ui $p 'Ver registro' 186 382 145

$script:installedDest=$dest;$script:pageIndex=0;$script:busy=$false;$script:failed=$false;$script:retryable=$false;$script:worker=$null;$script:async=$null
$events=[System.Collections.Concurrent.ConcurrentQueue[object]]::new()
$timer=[Windows.Forms.Timer]::new();$timer.Interval=100
function Show-Page([int]$idx){
 $script:pageIndex=$idx
 for($j=0;$j -lt 4;$j++){
  $pages[$j].Visible=($j -eq $idx)
  $stepRows[$j].BackColor=if($j -eq $idx){Color '#263956'}else{$navy}
  $stepNums[$j].ForeColor=if($j -eq $idx){Color '#91B7FF'}else{$navMuted}
  $stepLabels[$j].ForeColor=if($j -le $idx){$white}else{$navMuted}
 }
 $btnCancel.Enabled=(!$script:busy);$btnBack.Enabled=($idx -eq 1)
 $btnNext.Enabled=(!$script:busy)
 $btnNext.Text=if($idx -eq 3 -and $script:failed -and $script:retryable){'Reintentar'}elseif($idx -eq 0){'Continuar'}elseif($idx -eq 1){if($existing){'Reparar'}else{'Instalar'}}elseif($idx -eq 3){'Finalizar'}else{'Instalando...'}
 $btnNext.Text=DV-Text $btnNext.Text
 $btnCancel.Visible=($idx -ne 3 -or ($script:failed -and $script:retryable))
}
function Start-Install {
 $script:installedDest=$dest;$script:finalEvent=$null;$script:async=$null;$script:retryable=$false
 $status.Text=(DV-Text 'Preparando la instalación...');$percent.Text='0 %';$fillBar.Width=0;$detail.Text=(DV-Text 'Verificando el paquete.')
 $script:busy=$true;Show-Page 2
 try{
  $script:worker=[PowerShell]::Create()
  $null=$script:worker.AddScript($workerCode).AddArgument($payload).AddArgument($expected).AddArgument($parent).AddArgument($dest).AddArgument($log).AddArgument($optDesktop.Checked).AddArgument($optMenu.Checked).AddArgument($events)
  $script:async=$script:worker.BeginInvoke()
  $timer.Start()
 }catch{if($script:worker){$script:worker.Dispose();$script:worker=$null};Finish-Install $true $_.Exception.Message}
}
function Finish-Install([bool]$failure,[string]$message,[bool]$retryable=$false){
 $script:busy=$false;$script:failed=$failure;$script:retryable=$retryable
 if($failure){
  $finishTag.Text=(DV-Text 'NO SE COMPLETÓ');$finishTag.ForeColor=Color '#B54748';$finishTitle.Text=(DV-Text 'No se pudo instalar');$finishText.Text=(DV-Text $message)
  $optLaunch.Visible=$false;$btnFolder.Enabled=(Test-Path -LiteralPath $dest);$loc.Text=(DV-Text 'Consulta el registro. Si fue necesario reparar, se conservó el respaldo.')
 }else{
  $finishTag.Text=(DV-Text 'INSTALACIÓN COMPLETA');$finishTag.ForeColor=Color '#177653';$finishTitle.Text=(DV-Text 'Todo listo.')
  $optLaunch.Visible=$true;$btnFolder.Enabled=$true;$loc.Text=$script:installedDest
  $finishText.Text=if($message){$message}else{'La suite se instaló correctamente. Tus proyectos y entornos existentes siguen disponibles.'}
  $finishText.Text=DV-Text $finishText.Text
 }
 Show-Page 3
}
$script:finalEvent=$null
function Drain-Events {
 $e=$null
 while($events.TryDequeue([ref]$e)){
  if($e.Kind -eq 'progress'){$status.Text=(DV-Text $e.Text);$percent.Text=("{0} %" -f $e.Value);$fillBar.Width=[int]($track.ClientSize.Width*$e.Value/100);$detail.Text=(DV-Text $e.Detail)}
  else{$script:finalEvent=$e}
  $e=$null
 }
}
$timer.Add_Tick({
 Drain-Events
 if($script:async -and $script:async.IsCompleted){
  Drain-Events
  $timer.Stop();$endError=$null
  try{$null=$script:worker.EndInvoke($script:async)}catch{$endError=$_.Exception.Message}finally{$script:worker.Dispose();$script:worker=$null;$script:async=$null}
  if($script:finalEvent -and $script:finalEvent.Kind -eq 'done'){
   $script:installedDest=$script:finalEvent.Destination
   $summary=$script:finalEvent.Warnings
   if($script:finalEvent.SideBySide){
    $summary='Actualización lista en una carpeta independiente. Cierra la instancia anterior antes de abrir la nueva. '+$summary
    $optLaunch.Checked=$false
   }
   if(!$summary -and $script:finalEvent.Backup){$summary='La reparación terminó correctamente. Se conservó la instalación anterior como respaldo.'}
   Finish-Install $false $summary
  }
  elseif($script:finalEvent -and $script:finalEvent.Kind -eq 'error'){Finish-Install $true $script:finalEvent.Text $script:finalEvent.Retryable}
  else{Finish-Install $true ("No se recibió confirmación de la instalación. "+$endError)}
 }
})
$btnBack.Add_Click({if(!$script:busy){Show-Page 0}})
$btnCancel.Add_Click({if(!$script:busy){$form.Close()}})
$btnFolder.Add_Click({if(Test-Path -LiteralPath $script:installedDest){Invoke-Item -LiteralPath $script:installedDest}})
$btnLog.Add_Click({if(Test-Path -LiteralPath $log){Start-Process notepad.exe -ArgumentList ('"'+$log+'"')}else{[void][Windows.Forms.MessageBox]::Show($form,(DV-Text 'No hay registro todavía.'),'DVisual Engine')}})
$btnNext.Add_Click({
 switch($script:pageIndex){
  0{Show-Page 1}
  1{Start-Install}
  3{
   if($script:failed -and $script:retryable){Start-Install;return}
   if(!$script:failed -and $optLaunch.Checked){
    $target='DVisualStudio.exe'
    try{Start-Process -FilePath (Join-Path $script:installedDest $target) -WorkingDirectory $script:installedDest}catch{[void][Windows.Forms.MessageBox]::Show($form,(DV-Text $_.Exception.Message),'DVisual Engine')}
   }
   $form.Close()
  }
 }
})
$form.Add_FormClosing({param($sender,$e) if($script:busy){$e.Cancel=$true}})
Show-Page 0
[void]$form.ShowDialog()
$timer.Dispose();$form.Dispose()
