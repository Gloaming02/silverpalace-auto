@echo off
setlocal
cd /d "%TEMP%"
set "SP_SCRIPT="
set "SP_ROOT_HINT="
if exist "%LOCALAPPDATA%\SilverPalaceAuto\root.txt" set /p SP_ROOT_HINT=<"%LOCALAPPDATA%\SilverPalaceAuto\root.txt"
if exist "%~dp0app\session\cleanup_uninstall.ps1" set "SP_SCRIPT=%~dp0app\session\cleanup_uninstall.ps1"
if not defined SP_SCRIPT if exist "%~dp0SilverPalaceAuto\app\session\cleanup_uninstall.ps1" set "SP_SCRIPT=%~dp0SilverPalaceAuto\app\session\cleanup_uninstall.ps1"
if not defined SP_SCRIPT if exist "%~dp0session\cleanup_uninstall.ps1" set "SP_SCRIPT=%~dp0session\cleanup_uninstall.ps1"
if not defined SP_SCRIPT (
  echo cleanup_uninstall.ps1 not found. Keep this file inside the SilverPalaceAuto folder or next to it.
  pause
  exit /b 1
)
if defined SP_ROOT_HINT (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%SP_SCRIPT%" -Root "%SP_ROOT_HINT%" %*
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%SP_SCRIPT%" %*
)
exit /b %errorlevel%
