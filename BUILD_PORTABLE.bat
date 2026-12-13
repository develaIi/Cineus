@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python install_windows.py --portable
) else (
  py -3 install_windows.py --portable
)
if errorlevel 1 (
  echo Build failed. See install.log.
  start "" notepad "%LOCALAPPDATA%\CineusBuild\install.log"
) else (
  explorer "%~dp0Cineus_Portable"
)
set /p "DONE=Press ENTER to close: "
