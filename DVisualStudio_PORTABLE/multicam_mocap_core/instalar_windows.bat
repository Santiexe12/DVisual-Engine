@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\setup_windows.ps1" -Tracking -Models
if errorlevel 1 echo Instalacion incompleta. Revise los errores anteriores.
pause
