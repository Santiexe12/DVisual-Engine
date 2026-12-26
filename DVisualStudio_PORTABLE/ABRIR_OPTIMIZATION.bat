@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0optimization_core"
set "PYTHONPATH=%CD%\src"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PY=%LOCALAPPDATA%\mocap-core\venv\Scripts\python.exe"
if exist "%PY%" goto run
set "PY=%LOCALAPPDATA%\DVisualStudio\character-venv\Scripts\python.exe"
if exist "%PY%" goto run
where py >nul 2>&1
if errorlevel 1 goto fallback
if not "%~1"=="" (
  py -3.11 -m optimization_core %*
  exit /b
)
py -3.11 -m optimization_core.editor.app
if errorlevel 1 pause
exit /b
:fallback
where python >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 y Blender 4.2+ existentes son necesarios. No se descargara nada.
  pause
  exit /b 1
)
if not "%~1"=="" (
  python -m optimization_core %*
  exit /b
)
python -m optimization_core.editor.app
if errorlevel 1 pause
exit /b
:run
if not "%~1"=="" (
  "%PY%" -m optimization_core %*
  exit /b
)
"%PY%" -m optimization_core.editor.app
if errorlevel 1 pause
exit /b
