@echo off
setlocal
set "CARR_OMNI_APP=%~dp0"
if not exist "%CARR_OMNI_APP%.venv\Scripts\python.exe" (
  echo Run Setup.cmd in this application before preparing the CPU voice package.
  pause
  exit /b 1
)
if not exist "%CARR_OMNI_APP%.venv\.installation-complete" (
  echo Finish application setup or Repair before preparing the CPU voice package.
  pause
  exit /b 1
)
"%CARR_OMNI_APP%.venv\Scripts\python.exe" -I -B -X utf8 "%CARR_OMNI_APP%tools\omnivoice-cpu-setup\setup_omnivoice_cpu.py" --interactive
set "CARR_OMNI_EXIT=%ERRORLEVEL%"
if not "%CARR_OMNI_EXIT%"=="0" echo CPU voice setup did not complete. The details are shown above.
pause
exit /b %CARR_OMNI_EXIT%
