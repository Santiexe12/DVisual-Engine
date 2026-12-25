@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set "PYTHONPATH=%CD%"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
if "%~1"=="" goto help
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -m folder_optimizer %*
  exit /b
)
where python >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 o posterior debe estar instalado. No se descargara nada.
  exit /b 1
)
python -m folder_optimizer %*
exit /b
:help
echo Folder Optimizer FO1: motor y CLI. La interfaz pertenece a FO2.
echo En CMD: ABRIR_FOLDER_OPTIMIZER.bat --help
echo Documentacion: folder_optimizer\README.md
pause
