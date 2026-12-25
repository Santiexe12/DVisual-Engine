param([switch]$ValidateOnly,[switch]$ConsoleMode)
$ErrorActionPreference='Stop'
$startupLog=Join-Path ([IO.Path]::GetTempPath()) 'DVisualStudio_Setup_startup.log'
function Startup-Log([string]$message){
    try{Add-Content -LiteralPath $startupLog -Encoding UTF8 -Value ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f [DateTime]::Now,$message)}catch{}
}
try {
    Startup-Log ("Start; PowerShell "+$PSVersionTable.PSVersion+"; console mode="+$ConsoleMode)
    $sourcePath=Join-Path (Get-Location).ProviderPath 'desktop_sources/setup.ps1'
    if(!(Test-Path -LiteralPath $sourcePath -PathType Leaf)){throw 'Falta desktop_sources/setup.ps1. Extrae el ZIP completo.'}
    $bytes=[IO.File]::ReadAllBytes($sourcePath)
    $sha=[Security.Cryptography.SHA256]::Create()
    try{$actual=[BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
    if($actual -ne 'd641e1eb45c19509d13c90fb5b2413eeed43cb6b10a1d1ccae8221699a1767b0'){throw 'El script de instalacion no coincide con esta version. Extrae nuevamente el ZIP completo.'}
    $code=[Text.Encoding]::UTF8.GetString($bytes)
    $setupBlock=[ScriptBlock]::Create($code)
    $match=[regex]::Match($code,'(?ms)^\$workerCode=@''\r?\n(.*?)\r?\n''@\s*$')
    if(!$match.Success){throw 'No se encuentra el motor interno de instalacion.'}
    $workerBlock=[ScriptBlock]::Create($match.Groups[1].Value)
    Startup-Log 'Source verified; main and worker parsed successfully.'
    if($ValidateOnly){Write-Output 'Bootstrap validation OK';return}
    if($ConsoleMode){
        $root=(Get-Location).ProviderPath
        $payload=Join-Path $root 'DVisualStudio_payload.zip'
        $expected=[regex]::Match($code,'(?m)^\$expected=''([a-f0-9]{64})''').Groups[1].Value
        if($expected.Length -ne 64){throw 'No se encuentra la huella del payload.'}
        if(!$env:LOCALAPPDATA){throw 'No se encuentra LOCALAPPDATA.'}
        $parent=Join-Path $env:LOCALAPPDATA 'DVisualDesktop'
        $dest=Join-Path $parent 'Alpha_0.22.3'
        $log=Join-Path $parent 'logs/setup-0.22.3.log'
        Write-Host "DVisual Studio Alpha 0.22.3 - instalacion compatible"
        Write-Host "Destino previsto: $dest"
        Write-Host "Si la carpeta esta ocupada, se usara otra carpeta."
        Write-Host 'Se conservan versiones, proyectos y entornos anteriores.'
        $answer=Read-Host 'Instalar o reparar? [S/N]'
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
                    if($item.Kind -eq 'progress'){Write-Host ("{0}% - {1} - {2}" -f $item.Value,$item.Text,$item.Detail)}else{$last=$item}
                    $item=$null
                }
                if(!$async.IsCompleted){Start-Sleep -Milliseconds 100}
            }while(!$async.IsCompleted)
            $null=$ps.EndInvoke($async)
            $item=$null
            while($events.TryDequeue([ref]$item)){
                if($item.Kind -eq 'progress'){Write-Host ("{0}% - {1} - {2}" -f $item.Value,$item.Text,$item.Detail)}else{$last=$item}
                $item=$null
            }
            if(!$last -or $last.Kind -ne 'done'){
                if($last -and $last.Text){throw $last.Text}
                throw 'El motor termino sin confirmar la instalacion.'
            }
            $dest=$last.Destination
            Write-Host "Instalacion completada: $dest"
            if($last.SideBySide){Write-Host "Cierra la instancia anterior antes de abrir la nueva."}
            if($last.Backup){Write-Host ("Respaldo: "+$last.Backup)}
            if($last.Warnings){Write-Host $last.Warnings}
            Write-Host 'Abre DVisualStudio.exe dentro de la carpeta instalada. No se descargaron modelos.'
            Startup-Log 'Compatible installation completed.'
            if($env:OS -eq 'Windows_NT'){
                if((Read-Host 'Abrir carpeta instalada? [S/N]') -match '^(s|si|y|yes)$'){Invoke-Item -LiteralPath $dest}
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
