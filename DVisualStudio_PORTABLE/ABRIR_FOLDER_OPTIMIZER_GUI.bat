@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set "PYTHONPATH=%CD%"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -m folder_optimizer.ui
  exit /b
)
python -m folder_optimizer.ui
exit /b
