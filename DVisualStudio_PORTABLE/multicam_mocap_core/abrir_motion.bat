@echo off
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\mocap-core\venv\Scripts\python.exe"
if not exist "%PY%" (echo Ejecute instalar_windows.bat primero. & pause & exit /b 1)
"%PY%" "%~dp0dvisual_motion.py"
if errorlevel 1 pause
