@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PY=py -3.11"
if exist "%LOCALAPPDATA%\DVisualDesktop\envs\npc\Scripts\python.exe" set "PY=%LOCALAPPDATA%\DVisualDesktop\envs\npc\Scripts\python.exe"
if defined DV_NPC_PYTHON set "PY=%DV_NPC_PYTHON%"
if "%PY%"=="py -3.11" goto sys
"%PY%" -m npc_drawer %*
exit /b %errorlevel%
:sys
py -3.11 -m npc_drawer %*
exit /b %errorlevel%
