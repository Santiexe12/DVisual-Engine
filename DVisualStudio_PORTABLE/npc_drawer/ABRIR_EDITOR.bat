@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if not "%~1"=="" goto direct
py -3.11 "%~dp0..\desktop_manager.py" --module npc
if errorlevel 1 pause
exit /b %errorlevel%
:direct
call "%~dp0ABRIR_NPC_DRAWER.bat" editor %*
if errorlevel 1 pause
exit /b %errorlevel%
