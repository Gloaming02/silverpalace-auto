@echo off
set "SP_SCRIPT="
if exist "%~dp0app\session\make_shortcut.ps1" set "SP_SCRIPT=%~dp0app\session\make_shortcut.ps1"
if not defined SP_SCRIPT if exist "%~dp0SilverPalaceAuto\app\session\make_shortcut.ps1" set "SP_SCRIPT=%~dp0SilverPalaceAuto\app\session\make_shortcut.ps1"
if not defined SP_SCRIPT if exist "%~dp0session\make_shortcut.ps1" set "SP_SCRIPT=%~dp0session\make_shortcut.ps1"
if not defined SP_SCRIPT (
  echo make_shortcut.ps1 not found. Keep this file next to the SilverPalaceAuto folder or inside the install folder.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%SP_SCRIPT%"
if errorlevel 1 pause
