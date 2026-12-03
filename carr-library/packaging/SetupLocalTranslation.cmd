@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Complete the Resonance installation before setting up local translation.
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 "%~dp0tools\translation-setup\madlad_companion_delivery.py" install --interactive
exit /b %errorlevel%
