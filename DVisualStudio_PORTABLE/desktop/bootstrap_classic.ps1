$env:DV_UI_ENGINE='classic'
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
try {
 . (Join-Path (Get-Location).ProviderPath 'desktop/process_runner.ps1')
 Start-DVisualApplication
} catch {
 [void][Windows.Forms.MessageBox]::Show($_.Exception.Message,'DVisual Studio')
}
