@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Install.cmd in this folder first.
  pause
  exit /b 1
)
if not exist "%~dp0.venv\.installation-complete" (
  echo Installation is incomplete. Finish the reviewed install or Repair first.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 "%~dp0tools\qwen3-setup\setup_local_qwen3.py" --start-interactive
set "CARR_LOCAL_TRANSLATION_EXIT=%ERRORLEVEL%"
if not "%CARR_LOCAL_TRANSLATION_EXIT%"=="0" echo Qwen3 translation start ended. The details are shown above.
pause
exit /b %CARR_LOCAL_TRANSLATION_EXIT%
