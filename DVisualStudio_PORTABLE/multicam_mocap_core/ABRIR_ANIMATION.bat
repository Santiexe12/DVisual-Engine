@echo off
setlocal DisableDelayedExpansion
title DVisual Engine - Animation
cd /d "%~dp0"
set "VENV=%LOCALAPPDATA%\mocap-core\venv"
set "PY=%VENV%\Scripts\python.exe"
set "PYTHONPATH=%CD%\src"
set "PYTHONNOUSERSITE=1"
if not exist "%PY%" (
    py -3.11 -c "import struct; assert struct.calcsize('P') == 8"
    if errorlevel 1 goto :fail
    py -3.11 -m venv "%VENV%"
    if errorlevel 1 goto :fail
)
"%PY%" -c "import sys,struct,tkinter; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8"
if errorlevel 1 goto :fail
"%PY%" -c "import tkinter,numpy,jsonschema; from mocap_core.animation.editor.ui import Editor"
if errorlevel 1 (
    echo Instalando solo las dependencias de Animation...
    "%PY%" -m pip install --require-hashes -r "%CD%\requirements-animation.lock"
    if errorlevel 1 goto :fail
)
"%PY%" -c "import tkinter,numpy,jsonschema; from mocap_core.animation.editor.ui import Editor"
if errorlevel 1 goto :fail
"%PY%" -m mocap_core.animation.editor.ui %*
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo No se pudo abrir Animation. Comprueba Python 3.11 x64 y envia una captura del error.
pause
exit /b 1
