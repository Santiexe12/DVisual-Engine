# SPDX-License-Identifier: GPL-3.0-or-later
param([switch]$Register,[switch]$Quiet)
$ErrorActionPreference='Stop'
$root=[IO.Path]::GetFullPath($PSScriptRoot)
$parent=Join-Path $env:LOCALAPPDATA 'DVisualDesktop'
$version='0.31.0'
$sha=[Security.Cryptography.SHA256]::Create()
try{
 $hash=[BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($root.ToUpperInvariant()))).Replace('-','')
}finally{$sha.Dispose()}
$key='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\DVisualEngine-'+$hash.Substring(0,24)

function Assert-RegularPath([string]$path){
 $item=Get-Item -LiteralPath $path -Force
 if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Enlace o ruta redirigida / Linked or redirected path: $path"}
 return $item
}

function Assert-Installation {
 if((Split-Path -Parent $root) -ine [IO.Path]::GetFullPath($parent) -or
    (Split-Path -Leaf $root) -notmatch '^Beta_0\.31\.0_Open(?:_[0-9a-f]{12}(?:_[0-9a-f]{8})?)?$'){
  throw 'Carpeta de instalacion inesperada / Unexpected install folder.'
 }
 $null=Assert-RegularPath $parent
 $null=Assert-RegularPath $root
 $marker=Assert-RegularPath (Join-Path $root '.dvisual-desktop')
 if($marker.PSIsContainer -or (Get-Content -LiteralPath $marker.FullName -Raw).Trim() -ne "DVisual Desktop $version"){
  throw 'Instalacion no reconocida / Unrecognized installation.'
 }
}

function Add-UninstallEntry {
 $powershell=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
 $command='"'+$powershell+'" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "'+$PSCommandPath+'"'
 $name="DVisual Engine Beta $version"
 if((Split-Path -Leaf $root) -ne 'Beta_0.31.0_Open'){
  $name+=' ('+(Split-Path -Leaf $root).Substring('Beta_0.31.0_Open_'.Length)+')'
 }
 $null=New-Item -Path $key -Force
 foreach($pair in @{
  DisplayName=$name;DisplayVersion=$version;Publisher='DVisual Engine'
  InstallLocation=$root;DisplayIcon=(Join-Path $root 'DVisualStudio.exe')
  UninstallString=$command;QuietUninstallString=($command+' -Quiet')
 }.GetEnumerator()){
  $null=New-ItemProperty -LiteralPath $key -Name $pair.Key -Value $pair.Value -PropertyType String -Force
 }
 foreach($property in @('NoModify','NoRepair')){
  $null=New-ItemProperty -LiteralPath $key -Name $property -Value 1 -PropertyType DWord -Force
 }
}

function Get-Inventory {
 $manifest=Assert-RegularPath (Join-Path $root 'SUITE_MANIFEST.json')
 $runtime=Assert-RegularPath (Join-Path $root 'RUNTIME_SHA256.txt')
 $app=Get-Content -LiteralPath $manifest.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
 $names=@($app.PSObject.Properties.Name)
 if($names -notcontains 'DVisualStudio.exe' -or $names -notcontains 'uninstall.ps1'){
  throw 'Manifiesto de aplicacion incompleto / Incomplete application manifest.'
 }
 $paths=[Collections.Generic.List[string]]::new()
 $paths.AddRange([string[]]$names)
 foreach($line in [IO.File]::ReadLines($runtime.FullName)){
  if($line -notmatch '^[0-9a-f]{64}  (runtime/.+)$'){throw 'Inventario de runtime invalido / Invalid runtime inventory.'}
  $paths.Add($Matches[1])
 }
 if($paths -notcontains 'runtime/pythonw.exe'){throw 'Inventario de runtime incompleto / Incomplete runtime inventory.'}
 $paths.Add('.install-source')
 $paths.Add('.prepare-status')
 return $paths
}

function Remove-InstalledFiles {
 $files=[Collections.Generic.List[string]]::new()
 $directories=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
 $checked=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
 $end=@('uninstall.ps1','.dvisual-desktop','SUITE_MANIFEST.json','RUNTIME_SHA256.txt')
 # Resolve and check every entry before deleting the first file.
 foreach($name in Get-Inventory){
  if($name -match '[\\:*?"<>|\x00-\x1f]' -or ($name.Split('/') | Where-Object {$_ -in @('','.','..') -or $_ -match '[ .]$'})){
   throw 'Ruta de inventario invalida / Invalid inventory path.'
  }
  if($name -in $end){continue}
  $path=Join-Path $root $name
  $cursor=$path
  while($cursor -ine $root){
   if($checked.Add($cursor) -and (Test-Path -LiteralPath $cursor)){
    $item=Assert-RegularPath $cursor
    if($item.PSIsContainer -ne ($cursor -ine $path)){throw "Tipo de archivo inesperado / Unexpected file type: $cursor"}
   }
   $cursor=Split-Path -Parent $cursor
  }
  $files.Add($path)
  $dir=Split-Path -Parent $path
  while($dir -ine $root){
   $null=$directories.Add($dir)
   $dir=Split-Path -Parent $dir
  }
 }
 foreach($path in $files){if(Test-Path -LiteralPath $path){Remove-Item -LiteralPath $path -Force}}
 foreach($dir in $directories | Sort-Object Length -Descending){
  if(Test-Path -LiteralPath $dir){Remove-EmptyDirectory $dir}
 }
}

function Remove-EmptyDirectory([string]$path){
 if(![IO.Directory]::Exists($path)){return}
 $null=Assert-RegularPath $path
 if(!(Get-ChildItem -LiteralPath $path -Force | Select-Object -First 1)){
  [IO.Directory]::Delete($path,$false)
 }
}

function Remove-OwnedShortcuts {
 $shell=New-Object -ComObject WScript.Shell
 try{
  $launcher=Join-Path $root 'DVisualStudio.exe'
  $filename='D'+[char]0x2019+'Visual Engine.lnk'
  foreach($folder in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){
   if(!$folder){continue}
   $path=Join-Path $folder $filename
   if(!(Test-Path -LiteralPath $path -PathType Leaf)){continue}
   $shortcut=$shell.CreateShortcut($path)
   try{
    if($shortcut.TargetPath -ieq $launcher){Remove-Item -LiteralPath $path -Force}
   }finally{$null=[Runtime.InteropServices.Marshal]::ReleaseComObject($shortcut)}
  }
 }finally{$null=[Runtime.InteropServices.Marshal]::ReleaseComObject($shell)}
}

if($Register){
 Assert-Installation
 Add-UninstallEntry
 return
}

$english=$false
$pref=Join-Path $parent 'language.txt'
if(Test-Path -LiteralPath $pref -PathType Leaf){$english=((Get-Content -LiteralPath $pref -Raw).Trim() -eq 'en')}
function Localized($es,$en){if($english){return $en};return $es}
if(!$Quiet){
 Add-Type -AssemblyName System.Windows.Forms
 $prompt=Localized 'Se quitara esta copia de DVisual Engine. Se conservaran tus proyectos y preferencias. Continuar?' 'Remove this copy of DVisual Engine? Your projects and preferences will be kept.'
 if([Windows.Forms.MessageBox]::Show($prompt,'DVisual Engine','YesNo','Question') -ne 'Yes'){exit 1602}
}
$lock=$null
try{
 Assert-Installation
 $lock=[IO.File]::Open((Join-Path $parent 'setup.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
 Assert-Installation
 $entry=Get-ItemProperty -LiteralPath $key -Name InstallLocation
 if($entry.InstallLocation -ine $root){throw 'Registro de instalacion invalido / Invalid installation registration.'}
 Set-Location -LiteralPath $parent
 [Environment]::CurrentDirectory=$parent
 $prefix=$root+[IO.Path]::DirectorySeparatorChar
 if(Get-Process | Where-Object {$_.Path -and $_.Path.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)} | Select-Object -First 1){
  throw (Localized 'Cierra DVisual y sus estudios antes de volver a intentar.' 'Close DVisual and its studios before retrying.')
 }
 Remove-InstalledFiles
 Remove-OwnedShortcuts
 # Retain the inventories and script if removing the registry entry fails.
 Remove-Item -LiteralPath $key -Force
 foreach($name in @('.dvisual-desktop','RUNTIME_SHA256.txt','SUITE_MANIFEST.json','uninstall.ps1')){
  Remove-Item -LiteralPath (Join-Path $root $name) -Force
 }
 Remove-EmptyDirectory $root
 if(!$Quiet){
  $message=Localized 'DVisual Engine se desinstalo. Se conservaron los proyectos y las preferencias.' 'DVisual Engine was uninstalled. Projects and preferences were kept.'
  $null=[Windows.Forms.MessageBox]::Show($message,'DVisual Engine','OK','Information')
 }
}catch{
 if($Quiet){[Console]::Error.WriteLine($_.Exception.Message)}
 else{$null=[Windows.Forms.MessageBox]::Show($_.Exception.Message,'DVisual Engine','OK','Error')}
 exit 1
}finally{if($lock){$lock.Dispose()}}
