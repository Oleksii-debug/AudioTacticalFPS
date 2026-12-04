@echo off
setlocal
if not exist "%~dp0runtime\python.exe" (
  echo This setup requires the complete Resonance bundle with its included Python runtime.
  pause
  exit /b 1
)
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0tools\install-setup\setup_local_install.py" --interactive --with-audio %*
set "CARR_LOCAL_INSTALL_EXIT=%ERRORLEVEL%"
if not "%CARR_LOCAL_INSTALL_EXIT%"=="0" echo Local installation did not complete. Read the details above and keep the new folder for review.
pause
exit /b %CARR_LOCAL_INSTALL_EXIT%
