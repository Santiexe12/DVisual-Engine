@echo off
setlocal DisableDelayedExpansion
title DVisual Engine - Facial F2
cd /d "%~dp0"
set "VENV=%LOCALAPPDATA%\mocap-core\venv"
set "PY=%VENV%\Scripts\python.exe"
set "PYTHONPATH=%CD%\src"
set "PYTHONNOUSERSITE=1"
if exist "%PY%" goto check
echo Facial reutiliza el entorno Motion. No existe un entorno Python 3.11 x64.
choice /C SN /N /M "Crear entorno compartido e instalar lock ligero de Animation (red)? [S/N] "
if errorlevel 2 exit /b 1
py -3.11 -m venv "%VENV%"
if errorlevel 1 exit /b 1
:check
"%PY%" -c "import sys,struct; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8"
if errorlevel 1 exit /b 1
"%PY%" -c "import tkinter,numpy; import mocap_core.facial.editor.ui"
if not errorlevel 1 goto start
echo Faltan dependencias de edicion. MediaPipe y OpenCV no se descargan aqui.
choice /C SN /N /M "Instalar dependencias fijadas de Animation (red)? [S/N] "
if errorlevel 2 exit /b 1
"%PY%" -m pip install --require-hashes -r requirements-animation.lock
if errorlevel 1 exit /b 1
:start
if not "%~1"=="" goto cli
"%PY%" -m mocap_core.facial.editor.ui
exit /b %errorlevel%
:cli
if /I "%~1"=="--editor" goto editor
"%PY%" -m mocap_core.facial %*
exit /b %errorlevel%
:editor
"%PY%" -m mocap_core.facial.editor.ui
exit /b %errorlevel%
