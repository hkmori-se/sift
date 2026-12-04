@echo off
rem Start Sift. Arguments go to the program: start.bat --demo
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" || exit /b 1
)
".venv\Scripts\python.exe" -m sift %*
pause
