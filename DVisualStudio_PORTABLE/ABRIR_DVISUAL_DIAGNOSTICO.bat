@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
py -3.11 -c "import tkinter; import struct; assert struct.calcsize('P')==8"
if errorlevel 1 (
    echo Instala Python 3.11 de 64 bits. En CMD: py install 3.11
    pause
    exit /b 1
)
py -3.11 "%~dp0desktop_manager.py"
if errorlevel 1 pause
