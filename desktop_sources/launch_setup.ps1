param([switch]$ValidateOnly,[switch]$ConsoleMode)
$ErrorActionPreference='Stop'
$startupLog=Join-Path ([IO.Path]::GetTempPath()) 'DVisualStudio_Setup_startup.log'
function Startup-Log([string]$message){
    try{Add-Content -LiteralPath $startupLog -Encoding UTF8 -Value ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f [DateTime]::Now,$message)}catch{}
}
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
$script:dvMessages["Bienvenido a D’Visual Studio"]="Welcome to D’Visual Studio"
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
$script:dvMessages["D’Visual Studio | Instalación"]="D’Visual Studio | Setup"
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
$script:dvMessages['Crear icono de DVisual Studio en el escritorio']='Create a DVisual Studio desktop shortcut'
$script:dvMessages['Abre DVisual desde este icono, sin usar comandos.']='Open DVisual from this icon, without commands.'
$script:dvMessages['Añadir al menú Inicio']='Add to Start menu'
$script:dvMessages['La primera instalación descarga ~460 MB de bibliotecas verificadas. Necesitas Internet y 3 GB libres. No necesitas Python ni comandos.']='First installation downloads ~460 MB of verified libraries. Internet and 3 GB free are required. No system Python or commands needed.'
$script:dvMessages['Python, Qt y bibliotecas incluidos. No se necesitan descargas de dependencias ni comandos.']='Python, Qt and libraries included. No dependency downloads or commands required.'
$script:dvMessages["Instalando D’Visual Studio"]="Installing D’Visual Studio"
$script:dvMessages['Espera mientras se verifican y preparan los archivos.']='Wait while files are verified and prepared.'
$script:dvMessages['Preparando la instalación...']='Preparing installation...'
$script:dvMessages['Verificando los requisitos del paquete.']='Checking package requirements.'
$script:dvMessages['No cierres el instalador hasta que finalice. Si existe una instalación previa, se conservará un respaldo.']='Do not close setup until it finishes. An existing installation will be backed up.'
$script:dvMessages['INSTALACIÓN COMPLETA']='INSTALLATION COMPLETE'
$script:dvMessages['Todo listo.']='All set.'
$script:dvMessages["D’Visual Studio está instalado. Al abrirlo encontrarás la bienvenida y las guías de cada estudio."]="D’Visual Studio is installed. When opened, you will find the welcome screen and studio guides."
$script:dvMessages['Carpeta instalada']='Installed folder'
$script:dvMessages["Abrir D’Visual Studio al finalizar"]="Open D’Visual Studio when finished"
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
$script:dvMessages['No se pudo obtener el bloqueo de Setup. Cierra otros instaladores de DVisual Studio y reintenta.']='Could not acquire setup lock. Close other DVisual Studio installers and retry.'
$script:dvMessages['Un archivo o carpeta está en uso o no es accesible. Cierra DVisual Studio y sus estudios. Luego reintenta.']='A file or folder is in use or inaccessible. Close DVisual Studio and its studios, then retry.'
$script:dvMessages['Registro:']='Log:'
$script:dvMessages['Falta desktop_sources/setup.ps1. Extrae el ZIP completo.']='desktop_sources/setup.ps1 is missing. Extract the complete ZIP.'
$script:dvMessages['El script de instalacion no coincide con esta version. Extrae nuevamente el ZIP completo.']='The setup script does not match this version. Extract the complete ZIP again.'
$script:dvMessages['No se encuentra el motor interno de instalacion.']='The internal installation engine was not found.'
$script:dvMessages['No se encuentra la huella del payload.']='The payload fingerprint was not found.'
$script:dvMessages['No se encuentra LOCALAPPDATA.']='LOCALAPPDATA was not found.'
$script:dvMessages['El motor termino sin confirmar la instalacion.']='The engine ended without confirming installation.'
$script:dvMessages['DVisual Studio Alpha 0.24 - instalacion compatible']='DVisual Studio Alpha 0.24 - compatible installation'
$script:dvMessages['Si la carpeta esta ocupada, se usara otra carpeta.']='If the folder is in use, another folder will be used.'
$script:dvMessages['Se conservan versiones, proyectos y entornos anteriores.']='Previous versions, projects and environments are retained.'
$script:dvMessages['Instalar o reparar? [S/N]']='Install or repair? [Y/N]'
$script:dvMessages['Abrir carpeta instalada? [S/N]']='Open installed folder? [Y/N]'
$script:dvMessages['Abre DVisualStudio.exe dentro de la carpeta instalada. No se descargaron modelos.']='Open DVisualStudio.exe in the installed folder. No models were downloaded.'
$script:dvMessages['Cierra la instancia anterior antes de abrir la nueva.']='Close the previous instance before opening the new one.'
$script:dvMessages['Destino previsto: ']='Expected destination: '
$script:dvMessages['Instalacion completada: ']='Installation completed: '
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

try {
    Startup-Log ("Start; PowerShell "+$PSVersionTable.PSVersion+"; console mode="+$ConsoleMode)
    $sourcePath=Join-Path (Get-Location).ProviderPath 'desktop_sources/setup.ps1'
    if(!(Test-Path -LiteralPath $sourcePath -PathType Leaf)){throw (DV-Text 'Falta desktop_sources/setup.ps1. Extrae el ZIP completo.')}
    $bytes=[IO.File]::ReadAllBytes($sourcePath)
    $sha=[Security.Cryptography.SHA256]::Create()
    try{$actual=[BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
    if($actual -ne 'c7ae53e00659891bd4ae07744702298493a4a1e94e871e342a5c965cb66b9038'){throw (DV-Text 'El script de instalacion no coincide con esta version. Extrae nuevamente el ZIP completo.')}
    $code=[Text.Encoding]::UTF8.GetString($bytes)
    $setupBlock=[ScriptBlock]::Create($code)
    $match=[regex]::Match($code,'(?ms)^\$workerCode=@''\r?\n(.*?)\r?\n''@\s*$')
    if(!$match.Success){throw (DV-Text 'No se encuentra el motor interno de instalacion.')}
    $workerBlock=[ScriptBlock]::Create($match.Groups[1].Value)
    Startup-Log 'Source verified; main and worker parsed successfully.'
    if($ValidateOnly){Write-Output 'Bootstrap validation OK';return}
    if($ConsoleMode){
        $selected=Read-Host 'Idioma / Language [es/en; Enter = current]'
        if($selected -in @('es','en')){Save-DVLanguage ($selected.ToLowerInvariant())}
        $root=(Get-Location).ProviderPath
        $payload=Join-Path $root 'DVisualStudio_payload.zip'
        $expected=[regex]::Match($code,'(?m)^\$expected=''([a-f0-9]{64})''').Groups[1].Value
        if($expected.Length -ne 64){throw (DV-Text 'No se encuentra la huella del payload.')}
        if(!$env:LOCALAPPDATA){throw (DV-Text 'No se encuentra LOCALAPPDATA.')}
        $parent=Join-Path $env:LOCALAPPDATA 'DVisualDesktop'
        $dest=Join-Path $parent 'Alpha_0.24'
        $log=Join-Path $parent 'logs/setup-0.24.log'
        Write-Host (DV-Text 'DVisual Studio Alpha 0.24 - instalacion compatible')
        Write-Host ((DV-Text "Destino previsto: ")+$dest)
        Write-Host (DV-Text 'Si la carpeta esta ocupada, se usara otra carpeta.')
        Write-Host (DV-Text 'Se conservan versiones, proyectos y entornos anteriores.')
        $answer=Read-Host (DV-Text 'Instalar o reparar? [S/N]')
        if($answer -notmatch '^(s|si|y|yes)$'){Write-Host 'Instalacion cancelada.';return}
        $events=[System.Collections.Concurrent.ConcurrentQueue[object]]::new()
        $ps=[PowerShell]::Create()
        $last=$null
        try{
            $null=$ps.AddScript($workerBlock.ToString()).AddArgument($payload).AddArgument($expected).AddArgument($parent).AddArgument($dest).AddArgument($log).AddArgument($false).AddArgument($false).AddArgument($events)
            $async=$ps.BeginInvoke()
            do{
                $item=$null
                while($events.TryDequeue([ref]$item)){
                    if($item.Kind -eq 'progress'){Write-Host ("{0}% - {1} - {2}" -f $item.Value,(DV-Text $item.Text),(DV-Text $item.Detail))}else{$last=$item}
                    $item=$null
                }
                if(!$async.IsCompleted){Start-Sleep -Milliseconds 100}
            }while(!$async.IsCompleted)
            $null=$ps.EndInvoke($async)
            $item=$null
            while($events.TryDequeue([ref]$item)){
                if($item.Kind -eq 'progress'){Write-Host ("{0}% - {1} - {2}" -f $item.Value,(DV-Text $item.Text),(DV-Text $item.Detail))}else{$last=$item}
                $item=$null
            }
            if(!$last -or $last.Kind -ne 'done'){
                if($last -and $last.Text){throw (DV-Text $last.Text)}
                throw (DV-Text 'El motor termino sin confirmar la instalacion.')
            }
            $dest=$last.Destination
            Write-Host ((DV-Text "Instalacion completada: ")+$dest)
            if($last.SideBySide){Write-Host (DV-Text 'Cierra la instancia anterior antes de abrir la nueva.')}
            if($last.Backup){Write-Host ("Respaldo: "+$last.Backup)}
            if($last.Warnings){Write-Host $last.Warnings}
            Write-Host (DV-Text 'Abre DVisualStudio.exe dentro de la carpeta instalada. No se descargaron modelos.')
            Startup-Log 'Compatible installation completed.'
            if($env:OS -eq 'Windows_NT'){
                if((Read-Host (DV-Text 'Abrir carpeta instalada? [S/N]')) -match '^(s|si|y|yes)$'){Invoke-Item -LiteralPath $dest}
            }
        }finally{$ps.Dispose()}
    }else{
        Startup-Log 'Launching graphical installer.'
        & $setupBlock
        Startup-Log 'Graphical installer exited.'
    }
}catch{
    $message=$_.Exception.Message
    $diagnostic=($_ | Out-String)
    Startup-Log ("ERROR: "+$diagnostic)
    [Console]::Error.WriteLine($diagnostic+[Environment]::NewLine+"Registro: "+$startupLog)
    throw
}
