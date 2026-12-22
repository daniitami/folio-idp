@echo off
cd /d "%~dp0"
echo Folio - http://127.0.0.1:8765/
".venv\Scripts\python.exe" launch.py
if errorlevel 1 pause
