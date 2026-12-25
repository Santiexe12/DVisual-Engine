# Instala D'Visual Character Core en .venv y MPFB2 fijado en un perfil aislado.
# Uso:  powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1 [-Blender "C:\...\blender.exe"] [-MpfbZip ruta.zip]
param([string]$Blender = "", [string]$MpfbZip = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
function Invoke-Checked([string]$exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "$exe terminó con código $LASTEXITCODE" }
}
Invoke-Checked "py" @("-3.11", "-m", "venv", "$root\.venv")
$python = "$root\.venv\Scripts\python.exe"
Invoke-Checked $python @("-m", "pip", "install", "--require-hashes", "-r", "$root\requirements.lock")
Invoke-Checked $python @("-m", "pip", "install", "--no-deps", "$root")
if ($Blender) { $env:CHARACTER_CORE_BLENDER = $Blender }
$setup = @("-m", "character_core", "setup")
if ($MpfbZip) { $setup += @("--from", $MpfbZip) }
else { Write-Host "Se descargará MPFB2 2.0.18 desde GitHub (unos 46 MB; ocupa unos 76 MB instalado)." }
Invoke-Checked $python $setup
Invoke-Checked $python @("-m", "character_core", "doctor")
