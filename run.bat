@echo off
REM CAB (cc.cab) - standalone browser window
cd /d "%~dp0"
python run-standalone.py %*
if errorlevel 1 pause
