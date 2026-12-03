@echo off
setlocal
if not exist "%~dp0runtime\python.exe" (
  echo The bundled Python runtime is missing. Extract the complete core package first.
  pause
  exit /b 1
)
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0tools\native-copy\setup_local_native_copy.py" --bundle "%~dp0." --interactive --install %*
set "CARR_NATIVE_SETUP_EXIT=%ERRORLEVEL%"
if not "%CARR_NATIVE_SETUP_EXIT%"=="0" echo Local setup did not complete. Read the details above.
pause
exit /b %CARR_NATIVE_SETUP_EXIT%
