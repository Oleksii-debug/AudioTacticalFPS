@echo off
setlocal
if not exist "%~dp0runtime\python.exe" (
  echo This setup requires the complete Windows package with its bundled Python.
  pause
  exit /b 1
)
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0tools\native-setup\setup_native_runtime.py" --interactive --install --launch %*
set "CARR_NATIVE_SETUP_EXIT=%ERRORLEVEL%"
if not "%CARR_NATIVE_SETUP_EXIT%"=="0" echo Local installation did not complete. Read the message above.
pause
exit /b %CARR_NATIVE_SETUP_EXIT%
