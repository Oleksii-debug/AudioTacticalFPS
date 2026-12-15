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
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 "%~dp0tools\p8-setup\packaging\prepare_p8_windows.py" interactive
set "CARR_RETRIEVAL_SETUP_EXIT=%ERRORLEVEL%"
if not "%CARR_RETRIEVAL_SETUP_EXIT%"=="0" echo Retrieval resource preparation did not complete. The details are shown above.
pause
exit /b %CARR_RETRIEVAL_SETUP_EXIT%
