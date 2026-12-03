@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Install Resonance before setting up local translation.
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 -m carr_library.local_translation_runtime --interactive
exit /b %ERRORLEVEL%
