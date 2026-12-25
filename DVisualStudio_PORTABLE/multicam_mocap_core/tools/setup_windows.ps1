<#
Instala multicam_mocap_core en un entorno virtual del usuario. No pide administrador ni cambia permisos.
  .\tools\setup_windows.ps1                      # base: captura, importación, sincronización
  .\tools\setup_windows.ps1 -Tracking            # + detección de cuerpo y manos (MediaPipe)
  .\tools\setup_windows.ps1 -Tracking -Models    # + modelos desde el wheel oficial de PyPI
  .\tools\setup_windows.ps1 -Wheelhouse D:\ruedas   # sin red: instala desde una carpeta de wheels
#>
param([string]$Venv = "$env:LOCALAPPDATA\mocap-core\venv", [switch]$Tracking, [switch]$Models,
      [string]$Wheelhouse = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Falló ($LASTEXITCODE): $Program $($Arguments -join ' ')" }
}

Invoke-Checked "py" @("-3.11", "-c", "import struct; assert struct.calcsize('P') == 8")
if (-not (Test-Path "$Venv\Scripts\python.exe")) { Invoke-Checked "py" @("-3.11", "-m", "venv", $Venv) }
$python = "$Venv\Scripts\python.exe"
$lock = if ($Tracking) { "requirements-tracking.lock" } else { "requirements.lock" }
$source = if ($Wheelhouse) { @("--no-index", "--find-links", $Wheelhouse) } else { @() }
Invoke-Checked $python (@("-m", "pip", "install", "--require-hashes", "-r", "$root\$lock") + $source)
# compilar el paquete usa setuptools (de PyPI o de la carpeta de wheels)
Invoke-Checked $python (@("-m", "pip", "install", "--no-deps", $root) + $source)

if ($Models) {
    if (-not $Tracking) { throw "-Models requiere -Tracking" }
    $wheels = if ($Wheelhouse) { $Wheelhouse } else { "$env:TEMP\mocap-wheel-$PID" }
    if (-not $Wheelhouse) {
        Invoke-Checked $python @("-m", "pip", "download", "mediapipe==0.10.21", "--no-deps",
                                 "--only-binary=:all:", "-d", $wheels)
    }
    $wheel = Get-ChildItem "$wheels\mediapipe-0.10.21-*.whl" | Select-Object -First 1
    if (-not $wheel) { throw "No está mediapipe-0.10.21 en $wheels" }
    Invoke-Checked $python @("-m", "mocap_core.cli", "models", "from-wheel", $wheel.FullName)
    if (-not $Wheelhouse) { Remove-Item -Recurse -Force $wheels }   # solo la carpeta creada aquí
}
Invoke-Checked $python @("-m", "mocap_core.cli", "doctor")
Invoke-Checked $python @("$root\tools\verify_install.py")
Write-Host "`nListo. Use: $Venv\Scripts\mocap-core.exe"
