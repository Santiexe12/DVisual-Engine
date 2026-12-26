$env:DV_UI_ENGINE='classic'
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
try {
 . (Join-Path (Get-Location).ProviderPath 'desktop/process_runner.ps1')
 Start-DVisualApplication
} catch {
  $message=$_.Exception.Message
 if(Get-Command Format-DVisualError -ErrorAction SilentlyContinue){$message=Format-DVisualError $message}
 [void][Windows.Forms.MessageBox]::Show($message,'DVisual Studio')
}
