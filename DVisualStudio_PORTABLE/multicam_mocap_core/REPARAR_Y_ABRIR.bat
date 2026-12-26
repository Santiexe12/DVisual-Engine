@echo off
setlocal DisableDelayedExpansion
title DVisual Motion - Reparar y abrir
cd /d "%~dp0"
if not exist "dvisual_motion.py" if exist "multicam_mocap_core\dvisual_motion.py" cd /d "%~dp0multicam_mocap_core"
if not exist "dvisual_motion.py" (
    echo ERROR: Copia este BAT dentro de la carpeta multicam_mocap_core.
    echo Debe estar al lado de dvisual_motion.py.
    goto :fail
)
if not exist "src\mocap_core\api.py" (
    echo ERROR: Faltan archivos del nucleo. Extrae el ZIP original completo.
    goto :fail
)
set "VENV=%LOCALAPPDATA%\mocap-core\venv"
set "PY=%VENV%\Scripts\python.exe"
set "PYTHONPATH=%CD%\src"
set "PYTHONNOUSERSITE=1"
echo [1/3] Comprobando Python...
if not exist "%PY%" (
    py -3.11 -c "import struct; assert struct.calcsize('P') == 8"
    if errorlevel 1 (
        echo ERROR: Instala Python 3.11 de 64 bits con py install 3.11.
        goto :fail
    )
    py -3.11 -m venv "%VENV%"
    if errorlevel 1 goto :fail
)
"%PY%" -c "import sys,struct; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8; import tkinter"
if errorlevel 1 goto :fail
echo [2/3] Comprobando dependencias...
"%PY%" -c "import cv2,numpy,jsonschema,cv2_enumerate_cameras,mediapipe; from mocap_core.api import MocapCore"
if errorlevel 1 (
    echo Instalando dependencias faltantes desde el archivo original...
    if not exist "requirements-tracking.lock" goto :fail
    "%PY%" -m pip install --require-hashes -r "requirements-tracking.lock"
    if errorlevel 1 goto :fail
)
"%PY%" -c "import cv2,numpy,jsonschema,cv2_enumerate_cameras,mediapipe; from mocap_core.api import MocapCore; print('Nucleo disponible desde src')"
if errorlevel 1 goto :fail
echo [3/3] Abriendo DVisual Motion sin compilar el paquete local...
echo Si faltan modelos de reconocimiento, usa Instalar modelos en la interfaz.
"%PY%" "%CD%\dvisual_motion.py"
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo No se pudo completar la operacion.
echo Envia una captura del error que aparece arriba.
pause
exit /b 1
