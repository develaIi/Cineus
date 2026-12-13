@echo off
cd /d "%~dp0"
setlocal
where py >nul 2>nul
if not errorlevel 1 (set "PY=py -3") else (set "PY=python")
%PY% -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :fail
%PY% cineus.py
if errorlevel 1 goto :fail
exit /b 0
:fail
pause
exit /b 1
