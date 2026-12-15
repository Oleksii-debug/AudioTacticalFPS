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
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 "%~dp0tools\research-model-setup\setup_local_research_model.py" --start-interactive
set "CARR_RESEARCH_MODEL_EXIT=%ERRORLEVEL%"
if not "%CARR_RESEARCH_MODEL_EXIT%"=="0" echo Local research model start ended. The details are shown above.
pause
exit /b %CARR_RESEARCH_MODEL_EXIT%
