@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Install.cmd first to install Resonance.
  pause
  exit /b 1
)
if not exist "%~dp0.venv\.installation-complete" (
  echo Resonance installation is incomplete. Run Install.cmd first.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 "%~dp0tools\ukrainian-voices\setup_ukrainian_voices.py" --interactive --pause %*
set "CARR_UK_VOICE_SETUP_EXIT=%ERRORLEVEL%"
if not "%CARR_UK_VOICE_SETUP_EXIT%"=="0" echo Ukrainian voice setup did not complete successfully.
exit /b %CARR_UK_VOICE_SETUP_EXIT%
