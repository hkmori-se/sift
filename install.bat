@echo off
rem Install Sift on Windows (double-click). Options: -Autostart -NoAutostart -NoShortcut -Uninstall
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
if errorlevel 1 (
  echo.
  echo Installation failed - see the message above.
)
if "%~1"=="" pause
