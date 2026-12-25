@echo off
cd /d "%~dp0.."
set "PYTHONPATH=%CD%"
set "PYTHONNOUSERSITE=1"
py -3.11 -m voice_core
if errorlevel 1 pause
