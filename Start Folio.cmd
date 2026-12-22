@echo off
cd /d "%~dp0"
echo Folio - http://127.0.0.1:8765/
set "FOLIO_PY=.local\python-31411\tools\python.exe"
if not exist "%FOLIO_PY%" set "FOLIO_PY=.venv\Scripts\python.exe"
"%FOLIO_PY%" -s launch.py
if errorlevel 1 pause
