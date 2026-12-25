param([string]$Path)
$ErrorActionPreference='Stop'
$null=[ScriptBlock]::Create([IO.File]::ReadAllText($Path,[Text.Encoding]::UTF8))
Write-Output 'Launcher parser OK'
