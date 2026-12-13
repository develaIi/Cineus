@echo off
setlocal
cd /d "%~dp0"
title Cineus - Windows installer
if not exist "install_windows.py" (
  echo Extract the entire ZIP archive before running this file.
  goto :fail
)
where py >nul 2>nul
if not errorlevel 1 (
  py -3 "%~dp0install_windows.py"
) else (
  python "%~dp0install_windows.py"
)
if errorlevel 1 goto :fail
echo.
set /p "DONE=Installation finished. Press ENTER to close: "
exit /b 0
:fail
echo.
echo Installation failed. The log will open in Notepad if available.
if exist "%LOCALAPPDATA%\CineusBuild\install.log" start "" notepad.exe "%LOCALAPPDATA%\CineusBuild\install.log"
set /p "DONE=Press ENTER to close this window: "
exit /b 1
