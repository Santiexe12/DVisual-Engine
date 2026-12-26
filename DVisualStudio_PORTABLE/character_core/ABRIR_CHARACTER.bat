@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
title DVisual Character
set "PYTHONPATH=%CD%\src"
set "PYTHONNOUSERSITE=1"
set "VENV=%LOCALAPPDATA%\DVisualStudio\character-venv"
set "PY=%VENV%\Scripts\python.exe"
if not exist "%PY%" (
    py -3.11 -m venv "%VENV%"
    if errorlevel 1 goto :fail
)
"%PY%" -c "import tkinter,numpy,jsonschema; from character_core.api import CharacterCore; from character_core.live.client import LiveClient; from character_core.live.viewport import Viewport"
if errorlevel 1 (
    echo Instalando dependencias de Character...
    "%PY%" -m pip install --require-hashes -r "%CD%\requirements.lock"
    if errorlevel 1 goto :fail
)
"%PY%" -c "import tkinter,numpy,jsonschema; from character_core.api import CharacterCore; from character_core.live.client import LiveClient; from character_core.live.viewport import Viewport"
if errorlevel 1 goto :fail
"%PY%" "%CD%\dvisual_character.py"
if errorlevel 1 goto :fail
exit /b 0
:fail
echo Envia una captura del error anterior.
pause
exit /b 1
